"""Bounded directory grants, strict asset access and text previews."""

from __future__ import annotations

import csv
import hashlib
import io
import os
import re
import threading
from pathlib import Path

from . import files as project_files
from .catalog import root_identity
from .files import (
    FIGURE_MIME,
    SCAN_LIMIT,
    Problem,
    graphic_signature,
    open_local,
    relative_parts,
    valid_external_pdf,
    version,
)

# A directory grant is separate from a pinned paper. Only its indexed identifiers
# can be opened. The HTTP client never supplies a directory or a text file path.
PROJECT_KINDS = {
    ".pdf": "pdf",
    ".png": "image",
    ".jpeg": "image",
    ".jpg": "image",
    ".webp": "image",
    ".md": "markdown",
    ".csv": "csv",
}
PROJECT_FILE_LIMIT = 1000
PROJECT_PDF_LIMIT = 120
PROJECT_TEXT_BYTES = 512 * 1024
PROJECT_SKIP = {
    "cache",
    "caches",
    "venv",
    "env",
    "vendor",
    "__macosx",
    "_build",
    "_cache",
    "_minted",
    "site-packages",
    "target",
    "__pycache__",
    "tmp",
    "temp",
    "secrets",
    "private",
    "credentials",
}
SENSITIVE_NAME = re.compile(
    r"(?i)(?:^|[-_.\s])(?:passwords?|passwd|secrets?|tokens?|credentials?|private|"
    r"api[-_]?keys?|id_rsa|id_ed25519)(?=[-_.\s]|$)|密码|口令|令牌|密钥|私钥"
)


def skip_project_name(name):
    return (
        name.lower() in PROJECT_SKIP
        or name.startswith(("~", "_minted-"))
        or "\\" in name
        or re.search(r"[\x00-\x1f\x7f]", name)
        or SENSITIVE_NAME.search(name)
    )


def strict_project_file(root, rel):
    """Directory discovery never follows file/directory links or shared inodes."""
    parts = relative_parts(rel)
    if Path(rel).suffix.lower() not in PROJECT_KINDS or any(skip_project_name(s) for s in parts):
        raise Problem(404, "项目文件不可用")
    stream = open_local(root, rel, internal=True, allowed=PROJECT_KINDS)
    try:
        if os.fstat(stream.fileno()).st_nlink != 1:
            raise Problem(404, "项目文件不可用")
        return stream
    except BaseException:
        stream.close()
        raise


class DirectoryIndex:
    """Bounded, in-memory, background-only index. A finished generation is swapped atomically."""

    def __init__(self, gid, row, exclude):
        self.gid = gid
        self.exclude = exclude
        self.root = Path(row["root"])
        self.identity = row["identity"]
        self.watch = None
        self.data = None
        self.lock = threading.Lock()

    def stale(self):
        return self.data is None or self.watch is None or self.watch.changed()

    def update(self):
        if not self.lock.acquire(False):
            return
        try:
            if root_identity(self.root) != self.identity:
                self.data = None
                return
            if not self.stale():
                return
            previous = self.data["entries"] if self.data else {}
            files = {}
            dirs, watched = {}, {}
            budget = [SCAN_LIMIT]
            partial = False
            pdfs = 0
            for rel, entry in project_files.walk(
                self.root,
                budget=budget,
                directories=dirs,
                skip=skip_project_name,
                exclude=self.exclude,
                with_entry=True,
            ):
                ext = os.path.splitext(rel)[1].lower()
                kind = PROJECT_KINDS.get(ext)
                if not kind:
                    continue
                if len(watched) >= PROJECT_FILE_LIMIT:
                    partial = True
                    break
                if kind == "pdf" and pdfs >= PROJECT_PDF_LIMIT:
                    partial = True
                    continue
                ident = hashlib.sha256(("file\0" + self.gid + "\0" + rel).encode()).hexdigest()[:20]
                old = previous.get(ident)
                pending = False
                try:
                    watched[rel] = version(entry.stat(follow_symlinks=False))
                    if old and old["v"] == watched[rel]:
                        files[ident] = old
                        pdfs += kind == "pdf"
                        continue
                    with strict_project_file(self.root, rel) as fp:
                        st = os.fstat(fp.fileno())
                        if kind == "pdf":
                            pending = not valid_external_pdf(fp, st.st_size)
                            if pending and not old:
                                continue
                            pdfs += 1
                        elif kind == "image":
                            if not graphic_signature(fp.read(16), ext):
                                continue
                        elif b"\0" in fp.read(4096):
                            continue
                except (OSError, Problem, ValueError):
                    continue
                files[ident] = {
                    "id": ident,
                    "kind": kind,
                    "path": rel,
                    "mtime": int(st.st_mtime),
                    **({"pending": True} if pending else {}),
                    "ns": st.st_mtime_ns,
                    "v": version(st),
                    "size": st.st_size,
                }
            if self.root not in dirs:
                self.data = None
                return
            self.watch = project_files.FileWatch(
                self.root, dirs, watched.items(), allow_links=False
            )
            self.data = {"entries": files, "partial": partial or budget[0] < 0}
        except (OSError, ValueError, Problem, RuntimeError):
            self.data = None
        finally:
            self.lock.release()


def project_text(stream, item):
    """Preview a bounded prefix only. JSON strings are rendered as text, never HTML."""
    raw = stream.read(PROJECT_TEXT_BYTES + 1)
    if version(os.fstat(stream.fileno())) != item["v"]:
        raise Problem(412, "文件已更新，请刷新")
    partial = len(raw) > PROJECT_TEXT_BYTES
    raw = raw[:PROJECT_TEXT_BYTES]
    if b"\x00" in raw:
        raise Problem(415, "不支持预览此编码或二进制内容")
    text = raw.decode("utf-8-sig", "replace")
    if item["kind"] == "markdown":
        return {"text": text, "partial": partial}
    rows = []
    try:
        for row in csv.reader(io.StringIO(text, newline="")):
            if len(rows) >= 201:
                partial = True
                break
            if len(row) > 50 or any(len(cell) > 512 for cell in row[:50]):
                partial = True
            rows.append([cell[:512] for cell in row[:50]])
    except csv.Error as e:
        raise Problem(415, "CSV 格式无效或单元格过长") from e
    return {"rows": rows, "partial": partial}


def open_figure(root, item, *, strict=False):
    """Only indexed graphics with the appropriate file signature can be served."""
    ext = Path(item["path"]).suffix.lower()
    if item["kind"] not in {"pdf", "image"} or ext not in FIGURE_MIME:
        raise Problem(404, "插图不可预览")
    fp = (
        strict_project_file(root, item["path"])
        if strict
        else open_local(root, item["path"], allowed=FIGURE_MIME)
    )
    try:
        if not graphic_signature(fp.read(16), ext):
            raise Problem(415, "插图内容与格式不匹配")
        fp.seek(0)
        return fp, FIGURE_MIME[ext]
    except BaseException:
        fp.close()
        raise
