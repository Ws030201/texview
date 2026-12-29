"""Command-line parsing, configuration overrides and validation."""

from __future__ import annotations

import argparse
import ipaddress
import re
import secrets
import sys
from pathlib import Path
from urllib.parse import urlencode

from . import CLI_HELP, DEFAULT_PORT, HERE, VERSION
from .catalog import LIBRARY_COMMANDS, library_ids
from .files import config_file
from .latex import ENGINES
from .settings import lan_preview_ip, management_home, read_site, ssh_project


def _parser():
    ap = argparse.ArgumentParser(
        description=CLI_HELP,
        allow_abbrev=False,
        epilog="Also available: check DIR [--main / --pdf / --log] [--json], doctor [--json], demo [--port N].",
    )
    ap.add_argument("--version", action="version", version="texview " + VERSION)
    ap.add_argument(
        "cmd",
        choices=[
            *LIBRARY_COMMANDS,
            "library",
            "preview",
            "serve",
            "list",
            "status",
            "stop",
            "open",
        ],
    )
    ap.add_argument("dirs", nargs="*", metavar="DIR")
    ap.add_argument("--port", type=int, help="服务端口，默认 8766")
    ap.add_argument("--bind", help="监听 IPv4，默认 0.0.0.0")
    ap.add_argument("--detach", action="store_true", help="后台运行并写入 PID 文件")
    ap.add_argument(
        "--close", action="store_true", help="preview 仅关闭与当前论文和模式完全匹配的预览"
    )
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--build", action="store_true", help="自动编译可信项目")
    mode.add_argument(
        "--track-pdf", action="store_true", help="保存外部编译的 PDF 历史，不运行编译器"
    )
    ap.add_argument("--allow-build-button", action="store_true", help="允许管理会话手动构建")
    ap.add_argument("--allow-git", action="store_true", help="允许只读 Git 历史查询")
    ap.add_argument("--allow-latexdiff", action="store_true", help="允许管理会话生成修订 PDF")
    ap.add_argument(
        "--allow-projects-under",
        type=Path,
        metavar="DIR",
        action="append",
        default=[],
        help="授权动态增删此目录内的子项目，可重复",
    )
    ap.add_argument("--snapshot-source", action="store_true", help="在构建快照中保留 TeX 输入")
    ap.add_argument("--engine", choices=sorted(ENGINES))
    ap.add_argument("--main", help="限制构建和索引的主稿相对路径")
    ap.add_argument(
        "--extra-arg", dest="extra_args", action="append", help="如 --extra-arg=-synctex=1"
    )
    ap.add_argument(
        "--pdf", metavar="PATH", help="preview / add 指定项目内的实际 PDF，如 build/final.pdf"
    )
    ap.add_argument(
        "--docx", metavar="PATH", help="add 读取 Word 题注及内嵌插图，正文仍由指定或同名 PDF 提供"
    )
    ap.add_argument("--name", help="add 的文稿名，或 add --project 的项目名")
    ap.add_argument(
        "--project", action="store_true", help="按项目目录登记可预览内容，或按项目列出、收藏与归档"
    )
    ap.add_argument(
        "--site", action="store_true", help="library 按受保护的 site.toml 配置启动常驻私人站点"
    )
    ap.add_argument(
        "--organize",
        action="store_true",
        help="library 在本机或 SSH 中允许收藏、重命名和可恢复归档",
    )
    focus = ap.add_mutually_exclusive_group()
    focus.add_argument("--page", type=int, metavar="N", help="preview 直接打开第 N 页")
    focus.add_argument("--figure", metavar="LABEL", help="preview 直达图表标签、文件名或序号")
    focus.add_argument("--find", metavar="TEXT", help="preview 在正文中定位短句")
    ap.add_argument("--output-dir", help="项目内 PDF 发布目录")
    ap.add_argument("--build-timeout", type=float, default=600)
    ap.add_argument("--debounce", type=float, default=0.8, help="保存合并间隔（秒）")
    auth = ap.add_mutually_exclusive_group()
    auth.add_argument("--token", help="查看口令，默认随机生成")
    auth.add_argument("--no-token", action="store_true", help="明确允许匿名阅读")
    ap.add_argument("--admin-token", help="独立管理口令")
    ap.add_argument("--pdf-only", action="store_true", help="访客仅可查看 PDF")
    ap.add_argument("--verbose", action="store_true", help="打印脱敏访问日志")
    ap.add_argument("--quiet-start", action="store_true", help="不输出口令和二维码，适合 systemd")
    ap.add_argument(
        "--require-projects", action="store_true", help="未指定项目时拒绝隐式分享当前目录"
    )
    ap.add_argument(
        "--ssh-session", action="store_true", help="供 SSH 启动器领取票据，serve 模式随 SSH 退出"
    )
    ap.add_argument(
        "--project-stdin", action="store_true", help="SSH 项目启动器通过标准输入传递目录"
    )
    ap.add_argument("--keep-running", action="store_true", help="SSH 断开后保留此项目的回环服务")
    ap.add_argument("--if-id", metavar="ID", help="stop 仅在实例 ID 完全相同时停止")
    ap.add_argument("--example", choices=("minimal", "chinese"), help="直接选择随附的示例目录")
    ap.add_argument("--json", action="store_true", help="以 JSON 输出管理命令结果")
    ap.add_argument(
        "--all", action="store_true", help="list 同时列出独立 PDF、历史、源码和扫描限制"
    )
    return ap


def _publication_flags(ap, args):
    args.organizer_token = args.site_network = None
    if args.site:
        if (
            args.cmd != "library"
            or args.ssh_session
            or args.organize
            or args.token is not None
            or args.bind is not None
            or args.port is not None
            or args.detach
            or args.json
        ):
            ap.error("library --site 使用 site.toml 的固定地址和口令，请直接以前台方式运行")
        try:
            site, args.site_network = read_site()
        except ValueError as e:
            ap.error(str(e))
        args.bind, args.port = site["bind"], site["port"]
        args.token, args.organizer_token = site["token"], site.get("organizer_token")
        args.quiet_start = True
    if args.organize and args.cmd != "library":
        ap.error("--organize 仅用于 library")
    if args.project and (args.cmd not in LIBRARY_COMMANDS or args.cmd == "remove"):
        ap.error("--project 仅用于 add、projects、archive、restore、star、unstar")
    if args.cmd != "add" and (args.docx is not None or args.name is not None):
        ap.error("--docx、--name 仅用于 add")


def _serve_only_options(args):
    """Capabilities that a reader link must never inherit."""
    return (
        args.no_token
        or args.admin_token is not None
        or args.build
        or args.allow_projects_under
        or args.allow_build_button
        or args.allow_git
        or args.allow_latexdiff
        or args.snapshot_source
        or args.engine
        or args.extra_args
        or args.project_stdin
        or args.keep_running
    )


def _check_library_flags(ap, args):
    if (
        _serve_only_options(args)
        or args.track_pdf
        or args.example
        or args.close
        or args.require_projects
        or args.page is not None
        or args.figure
        or args.find
        or args.if_id is not None
        or args.all
    ):
        ap.error("项目库仅阅读指定的论文和图表，不接收编译、源码、匿名访问或项目执行参数")
    if args.cmd != "add" and any(x is not None for x in (args.main, args.pdf, args.output_dir)):
        ap.error("请使用 add 在项目库中选择论文")


def _catalog_command(ap, args):
    if (
        args.port is not None
        or args.ssh_session
        or args.bind is not None
        or args.detach
        or args.token is not None
        or args.quiet_start
    ):
        ap.error("项目登记命令只操作当前用户的清单，不启动服务")
    if args.cmd == "add":
        args.dirs = args.dirs or ["."]
        if args.project and (args.pdf or args.output_dir) and not (args.main or args.docx):
            ap.error(
                "add DIR --project 默认发现目录中的 PDF。指定输出时请同时指定 --main 或 --docx"
            )
        if (
            len(args.dirs) != 1
            or (args.pdf and args.output_dir)
            or (args.docx and args.output_dir)
            or any(x == "" for x in (args.main, args.pdf, args.docx))
        ):
            ap.error("add DIR [--main 论文.tex | --docx 稿件.docx] [--pdf 输出.pdf] [--name 名称]")
    elif args.cmd == "projects":
        if args.dirs:
            ap.error("projects 不需要路径")
    else:
        library_ids(args.dirs)


def _library_server(ap, args):
    if args.dirs or (args.ssh_session and (args.detach or args.token is not None)):
        ap.error("先用 add 登记论文，library 无需指定项目，SSH 窗口使用一次性票据并随窗口退出")
    args.bind = args.bind or "127.0.0.1"
    args.port = 8767 if args.port is None else args.port
    args.pdf_only = True


def _fragment(ap, args):
    args.fragment = ""
    for key in ("page", "figure", "find"):
        value = getattr(args, key)
        if value is None:
            continue
        if args.cmd != "preview":
            ap.error("定向链接仅用于 preview")
        if key == "page":
            if not 1 <= value <= 20000:
                ap.error("--page 应为 1 至 20000 之间的页码")
        else:
            value = value.strip()
            if not value or len(value) > 180 or re.search(r"[\x00-\x1f\x7f\ud800-\udfff]", value):
                ap.error("请使用 1 至 180 个字符的图表标签、名称或短句")
        args.fragment = "#" + urlencode({key: value})


def _preview(ap, args):
    if len(args.dirs) > 1 or args.detach == args.close:
        ap.error("使用 preview DIR --detach [--json] 打开，或用 preview DIR --close 关闭")
    if _serve_only_options(args) or args.token is not None or args.ssh_session or args.quiet_start:
        ap.error("preview 自动设置独立的阅读口令，只展示单篇论文与插图。自定义权限请使用 serve")
    if args.pdf and args.output_dir:
        ap.error("--pdf 与 --output-dir 请选择一项")
    args.dirs = args.dirs or ["."]
    args.pdf_only = True
    args.port = 0 if args.port is None else args.port
    args.bind = args.bind or lan_preview_ip()


def _session(ap, args):
    if (args.cmd not in ("serve", "preview", "library") and args.detach) or (
        args.ssh_session and args.cmd not in ("open", "serve", "library")
    ):
        ap.error(
            "--detach 仅适用于 serve、library 和 preview，--ssh-session 仅适用于 open、library 或 serve"
        )
    if args.close and args.cmd != "preview":
        ap.error("--close 仅用于 preview")
    args.ssh_profile = args.ssh_expected = ""
    if args.if_id is not None and (
        args.cmd != "stop" or not re.fullmatch("[a-f0-9]{32}", args.if_id)
    ):
        ap.error("--if-id 仅用于 stop，须指定完整的实例标识")
    if args.keep_running and not args.project_stdin:
        ap.error("--keep-running 只适用于 SSH 项目启动器")
    if args.project_stdin:
        if (
            args.cmd != "serve"
            or not args.ssh_session
            or args.dirs
            or args.example
            or args.detach
            or args.allow_projects_under
            or args.no_token
            or args.bind not in (None, "127.0.0.1", "localhost")
        ):
            ap.error("--project-stdin 须使用 serve --ssh-session 并指定单个独立的回环项目")
        root, args.ssh_profile, args.ssh_expected = ssh_project(
            sys.stdin.buffer, persistent=args.keep_running
        )
        args.dirs = [root]
    if args.example:
        if args.cmd not in ("serve", "list") or args.dirs:
            ap.error("--example 适用于 serve 或 list，不能同时指定其他目录")
        example = HERE.parent / "examples" / args.example
        if not example.is_dir() or example.resolve() != example:
            ap.error("找不到随附示例，请使用完整的 texview 目录")
        args.dirs = [str(example)]
    if args.cmd == "serve" and args.ssh_session:
        if (
            not args.dirs
            or args.detach
            or args.no_token
            or args.bind not in (None, "127.0.0.1", "localhost")
        ):
            ap.error("SSH 临时服务需要明确指定项目或示例，必须前台运行、启用口令并只监听回环")
        args.bind = "127.0.0.1"
    if args.cmd not in ("serve", "list", "preview") and args.dirs:
        ap.error("管理命令使用 --port 指定服务实例")


def _port(ap, args, settings):
    if args.port is None:
        args.port = settings.get("port", DEFAULT_PORT)
    if (
        type(args.port) is not int
        or not 0 <= args.port <= 65535
        or (
            args.port == 0
            and (args.cmd not in ("serve", "preview", "library") or args.project_stdin)
        )
    ):
        ap.error("端口超出范围")


def _projects_and_address(ap, args, settings):
    if not args.dirs and args.cmd != "library":
        projects = settings.get("projects", [])
        if not isinstance(projects, list) or any(not isinstance(p, str) or not p for p in projects):
            ap.error("全局 projects 应为目录字符串数组")
        if args.require_projects and not projects:
            ap.error("请在全局配置中指定 projects 或传入项目目录")
        args.dirs = [str(Path(p).expanduser()) for p in projects] or ["."]
    args.bind = args.bind if args.bind is not None else settings.get("bind", "0.0.0.0")
    try:
        args.bind = str(
            ipaddress.IPv4Address("127.0.0.1" if args.bind == "localhost" else args.bind)
        )
    except (ValueError, TypeError):
        ap.error("--bind 需要 IPv4 地址")
    if args.cmd == "library":
        ip = ipaddress.IPv4Address(args.bind)
        if not ip.is_private or ip.is_unspecified or ip.is_reserved:
            ap.error("项目库请使用本机回环地址或指定局域网私有 IPv4")
        if (args.organize or args.ssh_session) and args.bind != "127.0.0.1":
            ap.error("整理权限及 SSH 仅限回环地址 127.0.0.1，局域网项目库只读")
    if args.cmd == "preview":
        ip = ipaddress.IPv4Address(args.bind)
        if not ip.is_private or ip.is_unspecified or ip.is_reserved:
            ap.error("preview 请指定本机的局域网 IPv4 地址，或使用 --bind 127.0.0.1")


def _execution(ap, args):
    if not (0 < args.build_timeout <= 86400 and 0 <= args.debounce <= 60):
        ap.error("构建超时或防抖参数无效")
    args.allow_projects_under = [
        p.expanduser().resolve(strict=True) for p in args.allow_projects_under
    ]
    if any(not p.is_dir() or p == Path("/") for p in args.allow_projects_under):
        ap.error("--allow-projects-under 需要明确的父目录")


def _credentials(ap, args, settings):
    if args.token is None and not args.no_token:
        args.token = settings.get("token")
    if args.admin_token is None:
        args.admin_token = settings.get("admin_token")
    for value in (args.token, args.admin_token):
        if value is not None and (
            not isinstance(value, str)
            or not value
            or len(value) > 1024
            or any(ord(c) < 32 for c in value)
        ):
            ap.error("口令应为非空字符串，最多 1024 字符，不含控制字符")
    args.token = "" if args.no_token else (args.token or secrets.token_urlsafe(18))
    if args.admin_token and args.token == args.admin_token:
        ap.error("阅读和管理口令需要不同")
    needs_admin = args.allow_build_button or args.allow_latexdiff or args.allow_projects_under
    args.show_admin = bool(needs_admin and not args.admin_token)
    if args.show_admin:
        if args.quiet_start or args.ssh_session:
            ap.error("静默或 SSH 临时启动时请先在全局配置中指定 admin_token")
        args.admin_token = secrets.token_urlsafe(24)


def options(argv=None):
    """Validate the selected publication mode before applying any global settings."""
    ap = _parser()
    args = ap.parse_intermixed_args(argv)
    _publication_flags(ap, args)
    if args.cmd == "library" or args.cmd in LIBRARY_COMMANDS:
        _check_library_flags(ap, args)
        if args.cmd in LIBRARY_COMMANDS:
            _catalog_command(ap, args)
            return args
        _library_server(ap, args)

    _fragment(ap, args)
    if args.cmd == "preview":
        _preview(ap, args)
    elif args.pdf is not None:
        ap.error("--pdf 仅适用于 preview")
    _session(ap, args)

    # A preview or a library must not pick up serve's roots, tokens or write settings.
    settings = (
        {} if args.cmd in ("preview", "library") else config_file(management_home(), "config.toml")
    )
    _port(ap, args, settings)
    if args.cmd in ("open", "stop", "status"):
        return args
    _projects_and_address(ap, args, settings)
    _execution(ap, args)
    _credentials(ap, args, settings)
    return args
