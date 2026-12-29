"""Selection and in-memory state for a single project or pinned paper."""

from __future__ import annotations

import hashlib
import json
import os
import queue
import secrets
import threading
from pathlib import Path

from . import files
from .files import SCAN_LIMIT, Problem, directory_fd, file_info, safe
from .history import HISTORY, history_stamp, list_history
from .latex import BuildConfig
from .manuscripts import Index, Paper
from .tex import inspect_tex, is_main_tex


def choose_paper(root, config, output=None):
    """Resolve one unambiguous target before opening a port. No project writes."""
    if root == Path(root.anchor) or root == Path.home().resolve():
        raise ValueError("请选择具体的论文目录，不能分享根目录或整个主目录")
    main = config.main
    if output is not None:
        if not output.lower().endswith(".pdf") or not safe(root, output):
            raise ValueError("--pdf 应为项目内的 PDF 相对路径")
        if os.path.lexists(root / output) and not file_info(root, output):
            raise ValueError("指定的 PDF 不是项目内的普通文件")
    if main:
        if not is_main_tex(root / main, root):
            raise ValueError("指定的主稿不存在或缺少 \\documentclass，请检查 --main")
    else:
        budget = [SCAN_LIMIT]
        candidates = []
        auxiliary = []
        pdfs = []
        for rel, entry in files.walk(root, budget=budget, with_entry=True):
            ext = os.path.splitext(rel)[1].lower()
            if ext == ".tex":
                kind, _ = inspect_tex(root, rel)
                if kind:
                    (auxiliary if kind in {"standalone", "subfiles"} else candidates).append(rel)
            elif not output and ext == ".pdf" and file_info(root, rel, entry=entry):
                pdfs.append(rel)
        if budget[0] < 0:
            raise ValueError("项目较大，请用 --main 指定当前主稿，或选择更小的论文目录")
        candidates = candidates or auxiliary
        if len(candidates) > 1:
            names = json.dumps(sorted(candidates)[:12], ensure_ascii=False)
            raise ValueError("发现多份主稿，请为正在编辑的论文指定 --main 相对路径 " + names)
        if candidates:
            main = candidates[0]
        elif not output and len(pdfs) == 1:
            output = pdfs[0]
        elif not output:
            raise ValueError("未找到唯一主稿，请指定 --main 或用 --pdf 选择项目中的论文 PDF")
    if main and not output and config.output_dir:
        output = config.output(main)
    return Paper(main, output or "")


def preview_status(project, data=None):
    if data is None:
        data = project.index.data
    main = next(iter(data["mains"]), {})
    pdf = next(iter(data["pdfs"]), {})
    figures = main.get("figures", [])
    status = (
        "scanning"
        if data.get("scanning")
        else "ambiguous"
        if main.get("ambiguous")
        else "pending"
        if data.get("pendingPdf")
        else "missing"
        if not pdf
        else "stale"
        if main.get("stale")
        else "ready"
    )
    return {
        "project": project.name,
        "main": project.paper.main or None,
        "pdf": pdf.get("path"),
        "updated": pdf.get("mtime"),
        "status": status,
        "figures": sum(f["kind"] != "table" for f in figures),
        "tables": sum(f["kind"] == "table" for f in figures),
        "missing_figures": sum(f["kind"] == "missing" for f in figures),
        "partial_figures": bool(main.get("partialFigures")),
    }


class Project:
    def __init__(self, name, root, args, *, selected=None):
        self.name, self.root, self.args = name, root, args
        self.discovered = False
        self.config = BuildConfig() if selected else BuildConfig.load(root, args)
        pinned = (self.config.main,) if self.config.main else ()
        self.paper = (
            choose_paper(root, self.config, args.pdf) if args.cmd == "preview" else selected
        )
        self.index = Index(root, pinned, self.config, self.paper)
        self.lock = threading.RLock()
        self.builds = {}
        self.logs = {}
        self.log_cache = {}
        self.rev = 0
        self.dependencies = {}
        self.archives = {}
        self.tracked = {}
        self.catalog = (None, [], {})
        self.partial_history = False
        self.history_seen = False
        self.uid = hashlib.sha256(os.fsencode(root)).hexdigest()[:24]
        # A re-created reader can start at revision zero even for an updated PDF.
        self.instance = secrets.token_hex(8)
        self.seen = {}
        self.active = True

    def document_id(self, subject):
        """Stable browser-local notes and reading position across service restarts."""
        return hashlib.sha256((self.uid + "\0" + subject).encode()).hexdigest()[:24]

    def restore_archives(self):
        """Read associations after a restart or an update from another instance."""
        try:
            with directory_fd(self.root, HISTORY.split("/")) as folder:
                stamp = history_stamp(folder)
        except OSError:
            stamp = None
        if stamp == self.history_seen:
            return
        known = {}
        for item in list_history(self, None) if stamp is not None else ():
            subject = item.get("main")
            if (
                isinstance(subject, str)
                and isinstance(item.get("pdf_v"), str)
                and item.get("kind") != "revision"
            ):
                known.setdefault(subject, (item["pdf_v"], item["id"]))
        with self.lock:
            for subject, pair in self.archives.items():
                # Rewriting an identical external PDF can reuse its old immutable snapshot.
                if subject in known and known[subject][1] == pair[1]:
                    known[subject] = pair
            if self.history_seen is not False or known:
                self.rev += 1
            self.history_seen = stamp
            self.archives = known

    def observe_pdfs(self, jobs):
        data = self.index.data
        if data.get("scanning") or not self.active or not self.args.track_pdf:
            return
        candidates = {
            m["path"]: (m["pdf"], m["pdf_v"])
            for m in data["mains"]
            if m["pdf"] and not m.get("ambiguous")
        }
        if not data["mains"] and not self.config.main and not data.get("partial"):
            candidates = {x["path"]: (x["path"], x["v"]) for x in data["pdfs"]}
        with self.lock:
            for key in self.tracked.keys() - candidates.keys():
                del self.tracked[key]
            for subject, (path, v) in candidates.items():
                previous = self.tracked.get(subject)
                if self.archives.get(subject, (None,))[0] == v:
                    result = (v, "ready")
                elif not previous or previous[0] != v:
                    result = (v, "waiting")
                elif previous[1] == "waiting":
                    try:
                        jobs.put_nowait((self, subject, path, v))
                    except queue.Full:
                        break
                    result = (v, "saving")
                else:
                    continue
                if result != previous:
                    self.tracked[subject] = result
                    self.rev += 1

    def check_main(self, rel):
        if not isinstance(rel, str) or rel not in self.index.mains:
            raise Problem(400, "只能构建已发现的主稿")
        if not safe(self.root, rel):
            raise Problem(404, "主稿不存在")
        if self.config.output_dir:
            target = self.config.output(rel)
            if any(
                m["path"] != rel and self.config.output(m["path"]) == target
                for m in self.index.data["mains"]
            ):
                raise Problem(409, "不同主稿输出路径冲突，请单独指定 main")

    def set_build(self, rel, state, log=None):
        with self.lock:
            self.builds[rel] = state
            if log is not None:
                self.logs[rel] = log
            self.rev += 1

    def changes(self):
        """Track recorded inputs, sharing a single fallback set among unbuilt manuscripts."""
        data = self.index.data
        if data.get("scanning"):
            return []
        all_files = {e["path"]: e for k in ("sources", "docs", "pdfs") for e in data[k]}
        mains = {m["path"] for m in data["mains"]}
        fallback = {
            path: item["v"]
            for path, item in all_files.items()
            if path not in mains and path.endswith((".tex", ".sty", ".cls", ".bib"))
        }
        bibliography = {path: v for path, v in fallback.items() if path.endswith(".bib")}
        changed = fallback != getattr(self, "fallback", None)
        bib_changed = bibliography != getattr(self, "bibliography", None)
        self.fallback, self.bibliography = fallback, bibliography
        newest = max((all_files[name]["ns"] for name in fallback), default=0)
        result = []
        external = {}
        for m in data["mains"]:
            main = m["path"]
            with self.lock:
                deps = self.dependencies.get(main)
                failed = self.builds.get(main, {}).get("status") in ("failed", "timeout")
            tracked = {}
            for path in deps or ():
                info = all_files.get(path)
                if info is None:
                    if path not in external:
                        external[path] = file_info(self.root, path)
                    info = external[path]
                tracked[path] = info["v"] if info else None
            old = self.seen.get(main)
            if old is None:
                pdf = all_files.get(m["pdf"])
                dirty = not pdf or m["stale"] or m.get("ambiguous") or newest > pdf["ns"]
            else:
                previous, recorded = old
                dirty = m["v"] != previous or bib_changed
                if failed or not recorded:
                    dirty |= changed
                if recorded:
                    dirty |= any(tracked[k] != recorded[k] for k in tracked if k in recorded)
            if dirty:
                result.append(main)
            self.seen[main] = (m["v"], tracked)
        for deleted in self.seen.keys() - mains:
            del self.seen[deleted]
        return result
