"""Immutable PDF snapshots and publication within the selected project."""

from __future__ import annotations

import contextlib
import datetime
import fcntl
import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import tempfile
import time
from pathlib import Path

from .files import (
    MAX_INPUT_SIZE,
    Problem,
    directory_fd,
    file_info,
    open_local,
    relative_parts,
    safe,
    valid_external_pdf,
    version,
)

HISTORY = ".texview/history"


def publish(root, rel, content, *, internal=False):
    """Write to a random sibling and rename via the pinned parent fd."""
    parts = relative_parts(rel, internal=internal)
    name = parts[-1]
    if not internal and Path(name).suffix.lower() != ".pdf":
        raise Problem(400, "只允许发布 PDF")
    with directory_fd(root, parts[:-1], create=True) as parent:
        try:
            existing = os.stat(name, dir_fd=parent, follow_symlinks=False)
            if not stat.S_ISREG(existing.st_mode) or internal:
                raise Problem(409, "发布目标无效或已存在")
        except FileNotFoundError:
            pass
        tmp = ".texview-" + secrets.token_hex(12)
        fd = os.open(
            tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent
        )
        try:
            with os.fdopen(fd, "wb") as f:
                if isinstance(content, bytes):
                    f.write(content)
                elif hasattr(content, "read"):
                    shutil.copyfileobj(content, f)
                else:
                    with content.open("rb") as src:
                        shutil.copyfileobj(src, f)
            os.replace(tmp, name, src_dir_fd=parent, dst_dir_fd=parent)
            return version(os.stat(name, dir_fd=parent, follow_symlinks=False))
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(tmp, dir_fd=parent)


def history_stamp(folder):
    st = os.fstat(folder)
    return (st.st_dev, st.st_ino, st.st_mtime_ns)


def history_catalog(p):
    """Reuse immutable entries while new snapshots are published by atomic rename.

    The catalog is only a listing cache. Serving a file still requires a fresh,
    root-confined descriptor and a metadata check in history_ref().
    """
    try:
        with directory_fd(p.root, HISTORY.split("/")) as folder:
            stamp = history_stamp(folder)
            with p.lock:
                if p.catalog[0] == stamp:
                    return p.catalog[1]
                previous = p.catalog[2]
            result, cache = [], {}
            partial = False
            with os.scandir(folder) as entries:
                for idx, entry in enumerate(entries):
                    if idx >= 20000:
                        partial = True
                        break
                    if not entry.name.endswith(".pdf"):
                        continue
                    stem = entry.name[:-4]
                    modern = re.fullmatch(r"v[0-9]+-[0-9a-f]{12}", stem)
                    legacy = not modern and re.fullmatch(r"(.+)_\d{8}_\d{6}", stem)
                    if not (modern or legacy):
                        continue
                    try:
                        st = entry.stat(follow_symlinks=False)
                        if not stat.S_ISREG(st.st_mode):
                            continue
                        fingerprint = version(st)
                        if modern:
                            meta_st = os.stat(stem + ".json", dir_fd=folder, follow_symlinks=False)
                            if not stat.S_ISREG(meta_st.st_mode) or meta_st.st_size > 65536:
                                continue
                            fingerprint += ":" + version(meta_st)
                        prior = previous.get(stem)
                        if prior and prior[0] == fingerprint:
                            item = prior[1]
                        elif modern:
                            with open_local(p.root, f"{HISTORY}/{stem}.json", internal=True) as f:
                                meta = json.loads(f.read(65536))
                            if not isinstance(meta, dict):
                                continue
                            relative_parts(meta.get("main"))
                            item = {
                                key: meta.get(key)
                                for key in (
                                    "t",
                                    "pages",
                                    "engine",
                                    "kind",
                                    "duration",
                                    "warnings",
                                    "source",
                                    "pdf_v",
                                    "main",
                                    "digest",
                                )
                            }
                            if any(
                                isinstance(x, (list, dict))
                                or (isinstance(x, str) and len(x) > 4096)
                                for x in item.values()
                            ):
                                continue
                        else:
                            item = {"kind": "legacy", "legacy": legacy[1]}
                            with contextlib.suppress(ValueError):
                                item["t"] = datetime.datetime.strptime(
                                    stem[-15:], "%Y%m%d_%H%M%S"
                                ).timestamp()
                        if not prior or prior[0] != fingerprint:
                            if (
                                not isinstance(item.get("t"), (float, int))
                                or not 0 < item["t"] < 1e12
                            ):
                                item["t"] = st.st_mtime
                            item.update(id=stem, size=st.st_size, v=version(st))
                        result.append(item)
                        cache[stem] = (fingerprint, item)
                    except (Problem, ValueError, OSError, RecursionError, OverflowError):
                        continue
            result.sort(key=lambda x: x["t"], reverse=True)
            if history_stamp(folder) == stamp:
                with p.lock:
                    p.catalog = (stamp, result, cache)
                    p.partial_history = partial
            return result
    except OSError:
        return []


def list_history(p, main):
    if main is None:
        return [x for x in history_catalog(p) if x.get("main")]
    if not main.lower().endswith((".tex", ".pdf")) or not safe(p.root, main):
        return []
    legacy = Path(main).stem if not p.paper and main.lower().endswith(".tex") else ""
    return [
        {k: v for k, v in item.items() if k not in ("main", "digest", "legacy")}
        for item in history_catalog(p)
        if item.get("main") == main or (legacy and item.get("legacy") == legacy)
    ]


def history_ref(p, main, key):
    if not main.lower().endswith((".tex", ".pdf")) or not safe(p.root, main):
        raise Problem(404, "版本不存在")
    prefix = f"{HISTORY}/{key}"
    if re.fullmatch(r"v[0-9]+-[0-9a-f]{12}", key):
        try:
            with open_local(p.root, prefix + ".json", internal=True) as f:
                meta = json.loads(f.read(65536))
            if not isinstance(meta, dict) or meta.get("main") != main:
                raise Problem(404, "版本不存在")
        except (ValueError, RecursionError) as e:
            raise Problem(404, "版本元数据无效") from e
    elif (
        p.paper
        or not main.lower().endswith(".tex")
        or not re.fullmatch(re.escape(Path(main).stem) + r"_\d{8}_\d{6}", key)
    ):
        raise Problem(404, "版本不存在")
    return prefix


def snapshot(p, main, source, pdf, dependencies, meta):
    key = "v" + str(time.time_ns()) + "-" + secrets.token_hex(6)
    prefix = f"{HISTORY}/{key}"
    meta["source"] = bool(p.args.snapshot_source and meta["kind"] == "build")
    meta["main"] = main
    if meta["source"]:
        for item in dependencies | {main}:
            if item.endswith(".tex") and (source / item).is_file():
                publish(p.root, f"{prefix}.src/{item}", source / item, internal=True)
    publish(p.root, prefix + ".json", json.dumps(meta, ensure_ascii=False).encode(), internal=True)
    publish(p.root, prefix + ".pdf", pdf, internal=True)
    return key


def capture_pdf(p, subject, path, expected, stop):
    if not p.args.track_pdf:
        raise Problem(403, "未开启外部 PDF 跟踪")

    def check():
        if stop.is_set() or not p.active:
            raise Problem(409, "已停止跟踪")
        if (file_info(p.root, path) or {}).get("v") != expected:
            raise Problem(409, "文件仍在变化")

    check()
    digest = hashlib.sha256()
    with open_local(p.root, path, allowed={".pdf"}) as original, tempfile.TemporaryFile() as staged:
        stat0 = os.fstat(original.fileno())
        if version(stat0) != expected or stat0.st_size > MAX_INPUT_SIZE:
            raise Problem(413, "文件已改变或超过快照大小上限")
        while chunk := original.read(512 * 1024):
            if stop.is_set() or not p.active or staged.tell() + len(chunk) > stat0.st_size:
                raise Problem(409, "文件正在更新或跟踪已结束")
            digest.update(chunk)
            staged.write(chunk)
        if (
            staged.tell() != stat0.st_size
            or version(os.fstat(original.fileno())) != expected
            or not valid_external_pdf(staged, stat0.st_size)
        ):
            raise Problem(409, "文件尚未写入完整的 PDF")
        check()
        fingerprint = digest.hexdigest()
        # Separate servers can watch the same manuscript. Serialize their final deduplication.
        with directory_fd(p.root, HISTORY.split("/"), create=True) as parent:
            fcntl.flock(parent, fcntl.LOCK_EX | fcntl.LOCK_NB)
            check()
            prior = next(
                (
                    x
                    for x in list_history(p, None)
                    if x.get("main") == subject and x.get("kind") != "revision"
                ),
                None,
            )
            if prior and prior.get("digest") == fingerprint:
                return prior["id"]
            staged.seek(0)
            return snapshot(
                p,
                subject,
                None,
                staged,
                set(),
                {"kind": "external", "t": time.time(), "digest": fingerprint, "pdf_v": expected},
            )
