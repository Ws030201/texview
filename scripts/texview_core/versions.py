"""Read-only source history, Git queries and structured text comparisons."""

from __future__ import annotations

import difflib
import re
import subprocess

from .files import Problem, read_text, relative_parts
from .history import history_ref
from .process import run_tool


def git_read(p, *argv):
    if not p.args.allow_git:
        raise Problem(403, "需要 --allow-git")
    dot = p.root / ".git"
    if not dot.is_dir() or dot.resolve() != dot:
        raise Problem(409, "需要位于项目根目录内的 Git 仓库")
    try:
        code, data = run_tool(
            ["git", "--no-pager", "--git-dir=.git", "--work-tree=.", *argv],
            cwd=p.root,
            source=dot,
            timeout=12,
            separate=True,
        )
    except subprocess.TimeoutExpired as e:
        raise Problem(504, "读取 Git 历史超时") from e
    if code:
        raise Problem(404, "未找到该 Git 版本或文件，或仓库不可读")
    return data.decode("utf-8", "replace")


def recent_commits(p, offset):
    if not 0 <= offset <= 10_000_000:
        raise Problem(400, "提交分页无效")
    result = []
    output = git_read(
        p,
        "log",
        "-n",
        "51",
        f"--skip={offset}",
        "--no-show-signature",
        "--format=%H%x00%ct%x00%s",
        "--all",
        "--",
    )
    for line in output.splitlines():
        fields = line.split("\x00", 2)
        if len(fields) == 3 and fields[1].isdigit():
            result.append({"id": fields[0], "t": int(fields[1]), "title": fields[2][:240]})
    return {"commits": result[:50], "next": offset + 50 if len(result) > 50 else None}


def source_text(p, main, ref, path):
    relative_parts(path)
    if ref == "work":
        return read_text(p.root, path)
    if not path.lower().endswith(".tex"):
        raise Problem(400, "历史版本仅支持 .tex 文件")
    if ref.startswith("git:"):
        oid = ref[4:]
        if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", oid):
            raise Problem(400, "提交 ID 无效")
        return git_read(p, "show", "--no-ext-diff", "--no-textconv", f"{oid}^{{commit}}:{path}")
    if ref.startswith("snap:"):
        prefix = history_ref(p, main, ref[5:])
        return read_text(p.root, prefix + ".src/" + path, internal=True)
    raise Problem(400, "未知的源码版本")


def source_diff(p, main, a, b, left, right):
    old = source_text(p, main, left, a).splitlines()
    new = source_text(p, main, right, b).splitlines()
    if len(old) + len(new) > 20000 or len(old) * len(new) > 25_000_000:
        raise Problem(413, "文件过大，请按章节选择更小的源文件")
    rows = []
    for _, x, y, u, v in difflib.SequenceMatcher(None, old, new).get_opcodes():
        for d in range(max(y - x, v - u)):
            i, j = x + d, u + d
            rows.append(
                [
                    i + 1 if i < y else None,
                    old[i] if i < y else None,
                    j + 1 if j < v else None,
                    new[j] if j < v else None,
                ]
            )
    return {"rows": rows, "a": a, "b": b}
