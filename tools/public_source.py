"""Explicit inputs shared by all archives. Never walk a user's working tree."""
import hashlib
from pathlib import Path
import re
import zipfile

from tools import library_launcher


# Review new paths explicitly, including screenshots. Do not use extension globs
# to pick up arbitrary local manuscripts, settings or personalized launchers.
FILES = {
    "": """
        .gitattributes .gitignore README.md README.zh-CN.md SECURITY.md CONTRIBUTING.md CHANGELOG.md SKILL.md agents/openai.yaml scripts/texview.py scripts/demo.py
        references/library.md references/preview.md references/results.md
        texview.service.example texview-library.service.example examples/minimal/main.tex examples/minimal/observations.tex
        examples/chinese/main.tex
    """,
    "skills/texview-paper-check": """
        SKILL.md README.md agents/openai.yaml references/cases.md scripts/check_paper.py examples/trial.tex
    """,
    "client": """
        README.md texview-example.cmd texview-library.cmd texview-papers.cmd texview-papers.ps1
        texview-profiles.ps1 texview-setup.cmd texview.cmd texview.command texview.desktop
        texview.ps1 texview.sh
    """,
    "docs": """
        agents.md quickstart.md interaction-checks.md distribution.md marketplace.md
        demo-library.png demo-project.png demo-project-mobile.png demo-compare.png
        demo-reader.png demo-reader-mobile.png demo-login.png demo-add.png download-review.png
        demo-annotation.png demo-annotation-zh.png demo-figure-mobile.png demo-annotation-mobile.png
        demo-feedback.png login-ssh-en.png
        changes.png chinese.png column-mobile.png diagnostics.png diff.png figure-mobile.png
        gallery-mobile.png gallery.png library-add.png library-dark.png library-grid.png
        library-mobile.png library.png login-dark.png login-mobile.png login-ssh.png login-token.png
        mobile.png note-mobile.png paper-mobile.png paper.png private-site.png private-organize.png
        project.png project-mobile.png project-figure.png project-csv.png project-figure-mobile.png
        project-parallel.png project-parallel-mobile.png library-search.png
        reader.png versions.png
    """,
    "scripts/static": """
        annotations.css annotations.js marks.js figure-notes.js app.js common.js compare.js compat.mjs delta.js desk.js diagnostics.js diff.js feedback.js
        figures.css figures.js index.html language.js library.css library.html library.js project.css project.js login.html mark.svg
        parallel.js parallel.css shelf-state.js shelf-search.js
        navigation.js paper-layout.js reader.js reading.css reading.js records.js review.js start.js
        style.css text-search.js vendor/pdfjs/SHA256SUMS workbench.js worker.mjs
    """,
    "tests": """
        support.py test_build.py test_collections.py test_core.py test_external.py test_installer.py test_library.py
        test_login.py test_localization.py test_management.py test_preflight.py test_preview.py test_project_session.py test_site.py test_tracking.py
    """,
    "tools": """
        check_browser.py check_demo.py check_product.py check_launcher.ps1 check_library.py check_library_ssh.py check_live.py
        check_login.py check_preview.py check_ui.mjs configure_site.py connect.html install.py library_launcher.py
        library_windows.ps1 package.py public_source.py
    """,
}
VENDOR = Path("scripts/static/vendor/pdfjs")
MANIFEST_SHA256 = "bbc4c54727face840ab6c7b8883ef5744527b39c3a028237d4a0c21b3926a1f7"
SECRET = re.compile(rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----|\bgh[pousr]_[A-Za-z0-9]{30,}"
                    rb"|\bgithub_pat_[A-Za-z0-9_]{40,}|[?&](?:token|ticket)=[A-Za-z0-9_-]{24,}"
                    rb"|\b(?:token|organizer_token)\s*=\s*['\"][A-Za-z0-9_-]{20,128}['\"]")


def ordinary(root, rel):
    path = root / rel
    if rel.is_absolute() or ".." in rel.parts or path.resolve(strict=True) != path or not path.is_file():
        raise ValueError(f"公开包只接受项目内的普通文件 {rel}")
    return path


def names(root):
    paths = {Path(folder) / item for folder, group in FILES.items() for item in group.split()}
    index = ordinary(root, VENDOR / "SHA256SUMS").read_bytes()
    if hashlib.sha256(index).hexdigest() != MANIFEST_SHA256:
        raise ValueError("PDF.js 清单已变动，请核对来源与许可证后更新公开包校验值")
    for line in index.decode().splitlines():
        paths.add(VENDOR / line.split("  ", 1)[1])
    return sorted(paths)


def check_data(rel, data, root):
    local = [str(path).encode() + b"/" for path in (root, Path.home()) if path != Path("/")]
    if any(value in data for value in local) or SECRET.search(data):
        raise ValueError(f"疑似本机路径或凭据，已停止打包 {rel}")
    if rel == Path("client/texview-library.cmd") and data != library_launcher.render():
        raise ValueError("通用启动器含预填信息或版本不一致，请执行 python3 -B tools/library_launcher.py")


CHECKER = "skills/texview-paper-check"


def skill_files(root, paper_check=False):
    """Map the reviewed repository inputs to their paths inside a skill."""
    if paper_check:
        return {Path(CHECKER)/name:Path(name) for name in FILES[CHECKER].split()}
    selected={p:p for p in names(root)
              if p.as_posix()=="SKILL.md" or p.parts[0] in {"agents","references","scripts"}}
    selected[Path(CHECKER)/"scripts/check_paper.py"]=Path("scripts/check_paper.py")
    return selected


def copy_files(root, dest, mapping):
    for rel,name in mapping.items():
        path = ordinary(root,rel)
        data = path.read_bytes()
        check_data(rel,data,root)
        out = dest/name
        out.parent.mkdir(exist_ok=True,parents=True)
        out.write_bytes(data)
        out.chmod(0o755 if path.stat().st_mode & 0o111 else 0o644)


def stage(root, dest):
    """Copy only known files. The Linux entry remains an internal symlink."""
    root = root.resolve(strict=True)
    dest.mkdir()
    copy_files(root,dest,{path:path for path in names(root)})
    (dest / "texview.py").symlink_to("scripts/texview.py")


# Windows ZIP extraction and GitHub downloads do not reliably restore symlinks.
# Give the portable ZIP a real entry point that loads the same module for both
# 'python3 texview.py' and 'import texview' (including the CLI's subprocesses).
ENTRY = b'''#!/usr/bin/env python3
"""Portable entry point. Keep the implementation in scripts/texview.py."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys

spec = spec_from_file_location(__name__, Path(__file__).resolve().parent / "scripts" / "texview.py")
module = module_from_spec(spec)
sys.modules[__name__] = module
spec.loader.exec_module(module)
'''


def write_zip(source, path):
    names_in_zip = set()
    with zipfile.ZipFile(path, "w") as archive:
        for rel in sorted([*names(source), Path("texview.py")]):
            src = source / rel
            item = zipfile.ZipInfo("texview/" + rel.as_posix())
            names_in_zip.add(item.filename)
            item.create_system = 3
            item.external_attr = (0o100755 if src.stat().st_mode & 0o111 else 0o100644) << 16
            data = ENTRY if rel == Path("texview.py") else ordinary(source, rel).read_bytes()
            archive.writestr(item, data, compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(path) as archive:
        if archive.testzip() or set(archive.namelist()) != names_in_zip:
            raise ValueError("源码 ZIP 校验失败")
