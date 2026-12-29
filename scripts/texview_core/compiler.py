"""Temporary build trees, controlled publication and latexdiff."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from . import files
from .files import MAX_INPUT_SIZE, MAX_TEXT, SCAN_LIMIT, Problem, open_local, safe
from .history import publish, snapshot
from .latex import INPUT_EXTS, parse_log, pick_engine
from .process import run_tool
from .versions import source_text


def copy_inputs(p, src, main, stop=None, deadline=None):
    def check():
        if stop and stop.is_set():
            raise Problem(409, "任务已取消")
        if deadline is not None and time.monotonic() >= deadline:
            raise subprocess.TimeoutExpired(["prepare"], p.args.build_timeout)

    budget = [SCAN_LIMIT]
    total = 0
    output = p.config.output(main)
    for rel, _ in files.walk(p.root, budget=budget, with_entry=True):
        check()
        ext = os.path.splitext(rel)[1].lower()
        if ext not in INPUT_EXTS or ext == ".log" or rel == output:
            continue
        try:
            f = open_local(p.root, rel, allowed=INPUT_EXTS)
        except Problem:
            if rel == main:
                raise
            continue
        with f:
            if total + os.fstat(f.fileno()).st_size > MAX_INPUT_SIZE:
                raise Problem(413, "项目输入超过 512 MiB，请缩小构建根目录")
            target = src / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as out:
                while chunk := f.read(256 * 1024):
                    check()
                    total += len(chunk)
                    if total > MAX_INPUT_SIZE:
                        raise Problem(413, "项目输入超过 512 MiB，请缩小构建根目录")
                    out.write(chunk)
    if budget[0] < 0:
        raise Problem(413, "构建目录超过扫描上限，请缩小项目范围")
    if not (src / main).is_file():
        raise Problem(404, "未找到主稿")


def recorded_inputs(src, tex, fls):
    inputs = {tex.relative_to(src).as_posix()}
    if fls.is_file():
        with fls.open(errors="replace") as stream:
            for n, line in enumerate(stream):
                if n > 100000:
                    break
                if not line.startswith("INPUT "):
                    continue
                try:
                    item = (tex.parent / line[6:].strip()).resolve().relative_to(src)
                    if item.suffix.lower() in INPUT_EXTS:
                        inputs.add(item.as_posix())
                except (ValueError, OSError):
                    continue
    return inputs


def build(p, rel, log, stop, revision=None):
    """Compile a private copy. Only the final, validated PDF is published."""
    started = time.monotonic()
    deadline = started + p.args.build_timeout
    with tempfile.TemporaryDirectory(prefix="texview-build-") as work:
        root = Path(work).resolve()
        src, out = root / "src", root / "out"
        src.mkdir()
        out.mkdir()
        copy_inputs(p, src, rel, stop, deadline)
        tex = src / rel
        if revision:
            prepare_revision(p, rel, revision, src, out, log, stop, deadline)
        cmd = pick_engine(tex, p.config, out)
        log.append(f"texview · {cmd[0]} · {rel}\n")
        code, _ = run_tool(
            cmd,
            cwd=tex.parent,
            source=src,
            output=out,
            timeout=deadline - time.monotonic(),
            stop=stop,
            emit=log.append,
        )
        pdf = out / tex.with_suffix(".pdf").name
        text = log.tail()["log"]
        diagnostics = parse_log(text, rel)
        # Normalize file-line-error locations relative to the project, not the process cwd.
        for record in diagnostics:
            path = record["file"]
            if path != rel:
                absolute = (tex.parent / path).resolve()
                if absolute.is_relative_to(src) and absolute.is_file():
                    record["file"] = absolute.relative_to(src).as_posix()
                else:
                    record["file"] = rel
        warnings = sum(d["kind"] != "Error" for d in diagnostics)
        duration = round(time.monotonic() - started, 3)
        result = {
            "status": "failed",
            "diagnostics": diagnostics,
            "warnings": warnings,
            "engine": cmd[0],
            "duration": duration,
            "t": time.time(),
            "kind": "revision" if revision else "build",
        }
        valid = False
        if not code and pdf.is_file() and not pdf.is_symlink() and pdf.stat().st_size > 8:
            with pdf.open("rb") as f:
                valid = f.read(5) == b"%PDF-"
                f.seek(max(0, pdf.stat().st_size - 2048))
                valid = valid and b"%%EOF" in f.read()
        if not valid:
            result["error"] = f"编译退出码 {code}" if code else "未生成完整的 PDF"
            if not diagnostics:
                diagnostics.append(
                    {"kind": "Error", "file": rel, "line": None, "message": result["error"]}
                )
            return result
        if stop.is_set():
            raise Problem(409, "构建已取消")
        counts = re.findall(r"Output written on [\s\S]*?\((\d+) pages?\b", text)
        if counts:
            result["pages"] = int(counts[-1])
        deps = recorded_inputs(src, tex, out / tex.with_suffix(".fls").name)
        if revision and revision["b"] not in deps:
            raise Problem(409, "所选右侧文件未参与当前主稿编译，无法生成修订稿")
        result["status"] = "ok"
        meta = {k: v for k, v in result.items() if k != "diagnostics"}
        if not revision:
            target = p.config.output(rel)
            if safe(p.root, target) != p.root / target:
                raise Problem(400, "拒绝向符号链接或根目录外发布 PDF")
            with p.lock:
                p.dependencies[rel] = deps
            published = publish(p.root, target, pdf)
            meta["pdf_v"] = published
            with pdf.open("rb") as stream:
                meta["digest"] = hashlib.file_digest(stream, "sha256").hexdigest()
        result["version"] = snapshot(p, rel, src, pdf, deps, meta)
        if not revision:
            with p.lock:
                p.archives[rel] = (published, result["version"])
        log.append(f"\ntexview · 完成 · {duration:.2f} s\n")
        return result


def document_start(text):
    """Return the index after a real document opening, skipping commented lines."""
    for hit in re.finditer(r"\\begin\s*\{\s*document\s*\}", text):
        line = text[text.rfind("\n", 0, hit.start()) + 1 : hit.start()]
        if not re.search(r"(?<!\\)%", line):
            return hit.end()
    return None


def prepare_revision(p, main, spec, src, out, log, stop, deadline):
    # A chapter lacks a preamble. Wrap it for latexdiff, then put the generated
    # macros and the fragment back into their respective temporary files.
    paths = [spec["a"], spec["b"]]
    if not all(path.endswith(".tex") for path in paths):
        raise Problem(400, "修订稿仅支持 TeX")
    old = source_text(p, main, spec["left"], spec["a"])
    new = source_text(p, main, spec["right"], spec["b"])
    target = src / spec["b"]
    if not target.is_file():
        raise Problem(400, "修订目标应存在于当前项目中")
    fragment = document_start(new) is None
    if fragment != (document_start(old) is None):
        raise Problem(400, "请选择两份主稿或两份章节文件")
    if fragment:
        original = (src / main).read_text(encoding="utf-8-sig")
        start = document_start(original)
        if start is None or target == src / main:
            raise Problem(400, "未找到主稿中的文档起始标记")
    for key, text in (("left", old), ("right", new)):
        if fragment:
            text = original[:start] + "\n" + text + "\n\\end{document}\n"
        (src / (".texview-" + key + ".tex")).write_text(text, encoding="utf-8")
    code, data = run_tool(
        ["latexdiff", "--encoding=utf8", "./.texview-left.tex", "./.texview-right.tex"],
        cwd=src,
        source=src,
        output=out,
        timeout=deadline - time.monotonic(),
        stop=stop,
        emit=log.append,
        separate=True,
        limit=MAX_TEXT * 3,
    )
    if code or not data.strip():
        raise Problem(409, "latexdiff 未能生成修订稿，请检查日志")
    if fragment:
        marked = data.decode("utf-8")
        end = marked.rfind(r"\end{document}")
        split = document_start(marked)
        if split is None or end < split:
            raise Problem(409, "无法拆分带标注的章节")
        (src / main).write_text(marked[:split] + original[start:], encoding="utf-8")
        target.write_text(marked[split:end], encoding="utf-8")
    else:
        target.write_bytes(data)
