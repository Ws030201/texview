"""Runtime inventory shared by the installer, archive builder and offline doctor."""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import shutil
import sys
from pathlib import Path

from . import ENTRY, HERE, STATIC, VERSION

# Explicit lists keep user manuscripts and personalized launchers out of archives.
CORE_FILES = """
    __init__.py application.py arguments.py assets.py auth.py catalog.py cli.py compiler.py
    control.py downloads.py files.py history.py http.py installation.py latex.py manuscripts.py
    process.py project.py qr.py scheduler.py settings.py shelf.py tex.py versions.py word.py
""".split()
WEB_FILES = """
    annotations.css annotations.js marks.js figure-notes.js app.js common.js compare.js compat.mjs
    delta.js desk.js diagnostics.js diff.js feedback.js figures.css figures.js index.html
    language.js library.css library.html library.js project.css project.js login.html mark.svg
    parallel.js parallel.css shelf-covers.js shelf-downloads.js shelf-state.js shelf-search.js
    navigation.js paper-layout.js reader.js reading.css reading.js records.js review.js start.js
    style.css text-search.js workbench.js worker.mjs
""".split()
PDFJS = Path("vendor/pdfjs")
MANIFEST_SHA256 = "bbc4c54727face840ab6c7b8883ef5744527b39c3a028237d4a0c21b3926a1f7"


def checker_path():
    standalone = HERE.parent / "skills" / "texview-paper-check" / "scripts" / "check_paper.py"
    installed = HERE / "check_paper.py"
    return installed if installed.is_file() else standalone


@functools.lru_cache(maxsize=1)
def implementation_digest():
    """Only reuse previews from the same implementation, independently of install path."""
    digest = hashlib.sha256()
    for path in (ENTRY, *(HERE / "texview_core" / name for name in CORE_FILES)):
        digest.update(path.name.encode())
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.digest()


def regular(path):
    try:
        return path.resolve(strict=True) == path and path.is_file()
    except (OSError, RuntimeError):
        return False


def vendor_files(static):
    """Trust the reviewed manifest only. Never enumerate arbitrary vendor files."""
    index = static / PDFJS / "SHA256SUMS"
    if not regular(index):
        raise ValueError("PDF.js 清单不可用")
    data = index.read_bytes()
    if hashlib.sha256(data).hexdigest() != MANIFEST_SHA256:
        raise ValueError("PDF.js 清单已变动，请核对来源与许可证后更新公开包校验值")
    for line in data.decode().splitlines():
        digest, name = line.split("  ", 1)
        yield name, digest


def verify_vendor(static):
    for name, digest in vendor_files(static):
        file = static / PDFJS / name
        if (
            not file.is_relative_to(static / PDFJS)
            or not regular(file)
            or hashlib.sha256(file.read_bytes()).hexdigest() != digest
        ):
            raise ValueError(f"PDF.js 文件校验失败 {name}")


def doctor(argv):
    parser = argparse.ArgumentParser(
        prog="texview doctor",
        description="Verify the local installation without opening a project or port.",
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    server = [ENTRY, *(HERE / "texview_core" / name for name in CORE_FILES)]
    reader = [STATIC / name for name in WEB_FILES]
    missing = [path.relative_to(HERE).as_posix() for path in server + reader if not regular(path)]
    checks = {
        "python": sys.version_info >= (3, 11),
        "linux": sys.platform.startswith("linux"),
        "checker": regular(checker_path()),
        "demo": regular(HERE / "demo.py"),
        "server": not any(not path.startswith("static/") for path in missing),
        "reader": not any(path.startswith("static/") for path in missing),
    }
    try:
        verify_vendor(STATIC)
        checks["pdfjs"] = True
    except (OSError, ValueError):
        checks["pdfjs"] = False
    tools = {
        tool: bool(shutil.which(tool))
        for tool in ("latexmk", "pdflatex", "xelatex", "lualatex", "git", "latexdiff", "ssh")
    }
    report = {
        "version": VERSION,
        "ok": all(checks.values()),
        "checks": checks,
        "optional": tools,
        "missing": missing,
    }
    if args.json:
        print(json.dumps(report, sort_keys=True))
    else:
        print("texview", VERSION, "·", "ready" if report["ok"] else "repair required")
        for name, value in checks.items():
            print("  " + ("[ok]   " if value else "[FAIL] ") + name)
        for path in missing:
            print("  Missing or unsafe file ·", path)
        print("Optional tools found ·", ", ".join(k for k, v in tools.items() if v) or "none")
        print("No project, account, network or service was accessed.")
    return 0 if report["ok"] else 1
