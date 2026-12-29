"""Root-relative access, bounded directory traversal and file signatures."""

from __future__ import annotations

import collections
import contextlib
import os
import re
import stat
import tomllib
from pathlib import Path

SKIP = {".git", "node_modules", "__pycache__", ".texview", "_minted", ".venv"}
TEXT = {".tex", ".md", ".txt", ".bib", ".csv", ".log", ".sty", ".cls", ".bst", ".bbl", ".ltx"}
SCAN_LIMIT = 12_000
MAX_TEXT = 2 * 1024 * 1024
MAX_INPUT_SIZE = 512 * 1024 * 1024
MIMES = {
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".svg": "image/svg+xml",
    ".wasm": "application/wasm",
    ".ico": "image/x-icon",
    ".pdf": "application/pdf",
    ".woff2": "font/woff2",
}


class Problem(Exception):
    """An expected request error with a safe, client-facing message."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def relative_parts(rel: str, *, internal=False) -> list[str]:
    if not isinstance(rel, str) or not rel or len(rel) > 4096 or "\\" in rel or "\0" in rel:
        raise Problem(404, "文件不存在")
    parts = rel.split("/")
    if any(p in {"", ".", ".."} or (not internal and p.startswith(".")) for p in parts):
        raise Problem(404, "文件不存在")
    return parts


def safe(root: Path, rel: str, *, internal=False) -> Path | None:
    """Resolve first, including file symlinks, then check both names under a fixed root."""
    try:
        parts = relative_parts(rel, internal=internal)
        p = root.joinpath(*parts).resolve()
        target = p.relative_to(root).as_posix()
        relative_parts(target, internal=internal)
        return p
    except (OSError, ValueError, RuntimeError, Problem):
        return None


@contextlib.contextmanager
def directory_fd(root, parts=(), *, create=False):
    """Pin resolved components before opening a file, also across rename races."""
    flags = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.open(root, flags)
    try:
        # Linux resolves this link from the opened descriptor. Comparing it directly
        # avoids a second path walk and rejects a renamed root or linked ancestor.
        if os.readlink(f"/proc/self/fd/{fd}") != os.fspath(root):
            raise OSError("root changed")
        for piece in parts:
            if create:
                with contextlib.suppress(FileExistsError):
                    os.mkdir(piece, 0o700, dir_fd=fd)
            new_fd = os.open(piece, flags, dir_fd=fd)
            os.close(fd)
            fd = new_fd
        yield fd
    finally:
        os.close(fd)


def open_local(root, rel, *, internal=False, allowed=None):
    """Open only a regular file. Internal paths (history, config) never follow links."""
    p = safe(root, rel, internal=internal)
    if p is None or (internal and root / rel != p):
        raise Problem(404, "文件不存在")
    if allowed is not None and (
        p.suffix.lower() not in allowed or p.suffix.lower() != Path(rel).suffix.lower()
    ):
        raise Problem(404, "文件不存在")
    parts = p.relative_to(root).parts
    try:
        with directory_fd(root, parts[:-1]) as parent:
            fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            raise Problem(404, "文件不存在")
        return os.fdopen(fd, "rb")
    except (OSError, ValueError) as e:
        raise Problem(404, "文件不存在") from e


def read_text(root, rel, *, internal=False, limit=MAX_TEXT):
    with open_local(root, rel, allowed=TEXT, internal=internal) as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise Problem(413, "文本超过预览上限，请缩小对比范围")
    return data.decode("utf-8-sig", "replace")


def directory_stamp(fd):
    st = os.fstat(fd)
    return st.st_dev, st.st_ino, st.st_mtime_ns, st.st_ctime_ns


def walk(
    root: Path, depth=32, *, budget=None, directories=None, skip=None, exclude=(), with_entry=False
):
    """Breadth first, without following directory links.

    By default yield Paths. With with_entry=True yield (relative_name, DirEntry).
    Consume the entry before advancing, while its directory is still pinned.
    """
    pending = collections.deque([(root, 0)])
    while pending:
        parent, level = pending.popleft()
        try:
            parts = parent.relative_to(root).parts
            prefix = "/".join(parts) + "/" if parts else ""
            with directory_fd(root, parts) as fd, os.scandir(fd) as entries:
                if directories is not None:
                    directories[parent] = directory_stamp(fd)
                for entry in entries:
                    if budget is not None:
                        if budget[0] <= 0:
                            budget[0] = -1
                            return
                        budget[0] -= 1
                    if (
                        entry.name.startswith(".")
                        or "\\" in entry.name
                        or entry.name in SKIP
                        or (skip and skip(entry.name))
                    ):
                        continue
                    if any(0xD800 <= ord(c) <= 0xDFFF for c in entry.name):
                        continue
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            child = parent / entry.name
                            if level < depth and child not in exclude:
                                pending.append((child, level + 1))
                        elif entry.is_file(follow_symlinks=False) or entry.is_symlink():
                            if with_entry:
                                yield prefix + entry.name, entry
                            else:
                                yield parent / entry.name
                    except OSError:
                        continue
        except OSError:
            continue


FIGURE_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".pdf": MIMES[".pdf"],
}


def graphic_signature(head, ext):
    return {
        ".pdf": head.startswith(b"%PDF-"),
        ".png": head.startswith(b"\x89PNG\r\n\x1a\n"),
        ".jpeg": head.startswith(b"\xff\xd8\xff"),
        ".jpg": head.startswith(b"\xff\xd8\xff"),
        ".webp": head.startswith(b"RIFF") and head[8:12] == b"WEBP",
    }.get(ext, False)


def version(st):
    return f"{st.st_ino:x}-{st.st_mtime_ns:x}-{st.st_ctime_ns:x}-{st.st_size:x}"


def file_info(root, rel, *, entry=None):
    """Reuse a pinned directory's stat during a walk. Links still need full validation."""
    try:
        st = None
        if entry is not None:
            relative_parts(rel)
            st = entry.stat(follow_symlinks=False)
        if st is None or stat.S_ISLNK(st.st_mode):
            p = safe(root, rel)
            if not p or p.suffix.lower() != Path(rel).suffix.lower():
                return None
            st = p.stat()
        if stat.S_ISREG(st.st_mode):
            return {
                "path": rel,
                "mtime": int(st.st_mtime),
                "ns": st.st_mtime_ns,
                "size": st.st_size,
                "v": version(st),
            }
    except (OSError, Problem):
        pass
    return None


class FileWatch:
    """Poll a generation by directory, without resolving every ordinary file on every tick.

    Only relative names from the completed index are retained, never descriptors. A change
    invalidates the index. Reads always go through open_local and recheck permissions.
    """

    def __init__(self, root, directories, versions, *, allow_links=True):
        self.root = root
        self.allow_links = allow_links
        self.directories = {p.relative_to(root).parts: stamp for p, stamp in directories.items()}
        self.groups = {parts: {} for parts in self.directories}
        for rel, expected in versions:
            try:
                parts = relative_parts(rel)
            except Problem:
                # Invalid literal references cannot become readable without a source edit.
                continue
            self.groups.setdefault(tuple(parts[:-1]), {})[parts[-1]] = expected

    def _resolved(self, parts, name):
        # Explicit papers may use a link to another file inside the same root.
        info = file_info(self.root, "/".join((*parts, name)))
        return info and info["v"]

    def _version(self, fd, parts, name):
        try:
            st = os.stat(name, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            return None
        if self.allow_links:
            if stat.S_ISLNK(st.st_mode):
                return self._resolved(parts, name)
            if not stat.S_ISREG(st.st_mode):
                return None
        return version(st)

    def changed(self):
        for parts, entries in self.groups.items():
            try:
                with directory_fd(self.root, parts) as fd:
                    if parts in self.directories and directory_stamp(fd) != self.directories[parts]:
                        return True
                    for name, expected in entries.items():
                        if self._version(fd, parts, name) != expected:
                            return True
            except FileNotFoundError:
                # A whole output directory may not exist yet. One failed open is
                # sufficient even when a manuscript references many files there.
                if parts in self.directories or any(v is not None for v in entries.values()):
                    return True
            except OSError:
                if parts in self.directories or not self.allow_links:
                    return True
                # An explicit link in a parent component needs full path validation.
                if any(self._resolved(parts, name) != v for name, v in entries.items()):
                    return True
        return False


def valid_external_pdf(stream, size):
    """Reject unfinished compiler writes. Full PDF decoding remains a browser task."""
    stream.seek(0)
    if stream.read(5) != b"%PDF-" or size < 30:
        return False
    stream.seek(max(0, size - 4096))
    trailer = re.search(rb"startxref\s+([0-9]{1,18})\s+%%EOF[\s\0]*$", stream.read())
    if not trailer or int(trailer[1]) >= size:
        return False
    stream.seek(int(trailer[1]))
    return bool(re.match(rb"(?:xref\b|\d+\s+\d+\s+obj\b)", stream.read(80).lstrip()))


def config_file(root, name):
    try:
        with open_local(root, name, internal=True) as stream:
            raw = stream.read(65537)
    except Problem as e:
        if not os.path.lexists(root / name):
            return {}
        raise ValueError(f"不能读取配置 {name}") from e
    if len(raw) > 65536:
        raise ValueError(f"{name} 超过 64 KiB")
    return tomllib.loads(raw.decode("utf-8"))
