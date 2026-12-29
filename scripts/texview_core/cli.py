"""Command-line operations, server lifetime, instance management and demo data."""

from __future__ import annotations

import argparse
import contextlib
import errno
import ipaddress
import json
import os
import runpy
import secrets
import select
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from . import ENTRY, HERE
from .application import App
from .arguments import options
from .catalog import LIBRARY_COMMANDS, Library, library_command
from .control import Control, NoInstance, WrongInstance, query_instance
from .files import Problem, directory_fd
from .history import list_history
from .http import H
from .project import preview_status
from .qr import qr_text
from .settings import managed_key, management_home


def show_info(info, *, include_qr=True, admin=None, quiet=False):
    if not quiet:
        print("texview · " + info["url"])
    count = "索引中" if info["scanning"] else f"{info['mains']} 份主稿"
    print(
        f"{info['projects']} 个项目 · {count} · 自动构建{'开启' if info['build'] else '关闭'}"
        f" · 口令{'开启' if info['token'] else '关闭'} · PID {info['pid']}",
        flush=True,
    )
    if info.get("track_pdf"):
        print("外部 PDF 跟踪已开启，将保存历史快照。", flush=True)
    scope = (
        "项目库 · 论文与插图"
        if info.get("library")
        else "当前论文与插图"
        if info.get("preview")
        else "仅 PDF"
        if info["pdf_only"]
        else "PDF 与源码等文本"
    )
    print(
        "监听", info["bind"], "·", scope, "· 扫描已限流" if info.get("partial") else "", flush=True
    )
    if not quiet and include_qr:
        if ipaddress.ip_address(urlsplit(info["url"]).hostname).is_loopback:
            print("当前仅供本机或 SSH 隧道访问，手机无法直接访问此回环地址。")
        try:
            print(
                qr_text(info["url"], sys.stdout.isatty() and "NO_COLOR" not in os.environ),
                flush=True,
            )
        except (ValueError, UnicodeEncodeError):
            print("终端无法显示二维码，请使用上方链接。", flush=True)
        if admin:
            print("管理口令（请勿分享） " + admin, flush=True)


def keep_ssh(port, result):
    # Issue no long-lived credential. The browser will consume the ticket once.
    print("TEXVIEW1", result["id"], result["ticket"], flush=True)
    while not select.select([sys.stdin], [], [], 5)[0]:
        try:
            query_instance(port, "status", expected=result["id"])
        except (NoInstance, WrongInstance):
            # A deliberate stop must not trigger the client reconnect loop.
            return 0
        except (OSError, ValueError):
            return 1
    return 0


def show_preview(info, reused, as_json, fragment=""):
    # A view target belongs to this link. It must never change the shared service.
    base = info["url"]
    info = {**info, "url": base + fragment}
    if as_json:
        gallery = base + "#figures" if info["figures"] or info["tables"] else None
        print(
            json.dumps(
                {**info, "reused": reused, "paper_url": base, "figures_url": gallery},
                ensure_ascii=False,
            ),
            flush=True,
        )
    else:
        status = {
            "missing": "待生成 PDF",
            "stale": "待重新编译",
            "ready": "最新",
            "pending": "PDF 尚未写完",
            "scanning": "扫描中",
            "ambiguous": "同名 PDF 待选择",
        }[info["status"]]
        print(
            "沿用原链接" if reused else "已启动预览",
            "·",
            info.get("pdf") or info.get("main") or "论文",
            "·",
            status,
            "·",
            info["figures"],
            "张插图 ·",
            info["tables"],
            "个表格",
        )
        show_info(info)
    return 0


def preview_session(args, app):
    """One private control address per paper. No registry containing URLs or credentials."""

    def reconnect():
        try:
            result = query_instance(None, "preview", preview=app.preview_key)
        except NoInstance:
            return False
        show_preview(result, True, args.json, args.fragment)
        return True

    if args.close:
        try:
            info = query_instance(None, "stop", preview=app.preview_key)
        except NoInstance:
            info = {"stopping": False}
        if args.json:
            print(json.dumps(info, ensure_ascii=False))
        else:
            print("已通知该论文预览退出。" if info["stopping"] else "当前论文没有匹配的预览实例。")
        return 0
    if reconnect():
        return 0
    (project,) = app.snapshot()
    if args.fragment:
        # A plain fork would leave the quoted passage in the long-running
        # viewer's /proc/cmdline. Start only the untargeted, pinned paper.
        launch = [
            sys.executable,
            "-IB",
            str(ENTRY),
            "preview",
            str(project.root),
            "--bind",
            args.bind,
            "--port",
            str(args.port),
            "--detach",
            "--json",
        ]
        if project.paper.main:
            launch.append("--main=" + project.paper.main)
        if project.paper.pdf:
            launch.append("--pdf=" + project.paper.pdf)
        if args.track_pdf:
            launch.append("--track-pdf")
        if args.verbose:
            launch.append("--verbose")
        result = subprocess.run(launch, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
        if result.returncode:
            return result.returncode
        info = json.loads(result.stdout)
        return show_preview(info, info["reused"], args.json, args.fragment)
    project.index.update()
    if preview_status(project)["status"] == "ambiguous":
        raise ValueError("同名 PDF 无法唯一匹配，请用 --pdf 指定当前论文的实际输出")
    # A stable origin preserves browser-side annotations even across restarts.
    seed = app.preview_seed
    ports = [args.port] if args.port else [24000 + (seed + i * 997) % 8000 for i in range(16)]
    for port in ports:
        args.port = port
        try:
            return detached(args, app)
        except OSError as e:
            if e.errno != errno.EADDRINUSE:
                raise
            # Another Agent may have acquired this paper while we were starting.
            if reconnect():
                return 0
            if len(ports) == 1:
                raise
    raise ValueError("未找到空闲端口，请用 --port 指定其他端口")


def managed_session(args, app):
    """Start or reconnect only to this launcher profile and exact capability set."""
    key = managed_key(app)
    try:
        result = query_instance(args.port, "ticket", expected=args.ssh_expected, managed=key)
    except NoInstance:
        return detached(args, app)
    except WrongInstance as e:
        raise OSError(errno.EADDRINUSE, "另一个实例正在使用此端口") from e
    return keep_ssh(args.port, result)


def manage_instance(args):
    result = query_instance(
        args.port, "ticket" if args.ssh_session else args.cmd, expected=args.if_id
    )
    if args.ssh_session:
        return keep_ssh(args.port, result)
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    elif args.cmd == "stop":
        print(f"已通知 texview 实例 {args.port} 正常退出。")
    else:
        show_info(result, include_qr=args.cmd == "open")
    return 0


@contextlib.contextmanager
def pid_record(port, enabled):
    if not enabled:
        yield
        return
    home = management_home()
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    with directory_fd(home) as parent:
        if os.fstat(parent).st_uid != os.getuid() or os.fstat(parent).st_mode & 0o022:
            raise PermissionError("管理目录必须归当前用户所有，且其他用户不可写")
        name = f"texview-{port}.pid"
        temp = name + "." + secrets.token_hex(8)
        fd = os.open(
            temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent
        )
        inode = os.fstat(fd).st_ino
        try:
            with os.fdopen(fd, "w") as f:
                f.write(f"{os.getpid()}\n")
            try:
                old = os.stat(name, dir_fd=parent, follow_symlinks=False)
                if not stat.S_ISREG(old.st_mode) or old.st_uid != os.getuid():
                    raise PermissionError("PID 文件不是当前用户的普通文件")
            except FileNotFoundError:
                pass
            os.replace(temp, name, src_dir_fd=parent, dst_dir_fd=parent)
            yield
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(temp, dir_fd=parent)
            with contextlib.suppress(FileNotFoundError):
                if os.stat(name, dir_fd=parent, follow_symlinks=False).st_ino == inode:
                    os.unlink(name, dir_fd=parent)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 60

    def verify_request(self, request, client_address):
        # Restrict the persistent listener before spawning a handler thread. Only
        # use the peer address seen by the socket, never forwarded request headers.
        network = self.app.args.site_network
        return network is None or ipaddress.IPv4Address(client_address[0]) in network

    def handle_error(self, request, client_address):
        if self.app.args.verbose:
            print(f"连接异常 · {client_address[0]}", file=sys.stderr)


def serve(args, app, ready=None):
    # Binding must succeed before watchers, detached state or builds can start.
    with Server((args.bind, args.port), H) as srv:
        srv.app = app
        srv.timeout = 0.25
        port = srv.server_port
        with Control(app, port) as local, pid_record(port, args.detach):
            if threading.current_thread() is threading.main_thread():
                signal.signal(signal.SIGTERM, lambda *_: app.stop_event.set())
                if args.ssh_session:
                    signal.signal(signal.SIGHUP, lambda *_: app.stop_event.set())
            try:
                app.start()
                deadline = time.monotonic() + 1.5
                while (
                    any(p.index.data.get("scanning") for p in app.snapshot())
                    and time.monotonic() < deadline
                ):
                    if app.stop_event.wait(0.03):
                        break
                info = local.info(True)
                if args.ssh_session:
                    # Only a one-time reader credential crosses the SSH channel.
                    print("TEXVIEW1", app.identity, app.auth.ticket(), flush=True)
                elif ready:
                    ready.write(json.dumps(info, ensure_ascii=False).encode() + b"\n")
                    ready.close()
                elif app.library and args.json:
                    print(json.dumps(info, ensure_ascii=False), flush=True)
                else:
                    show_info(
                        info,
                        quiet=args.quiet_start,
                        admin=args.admin_token if args.show_admin else None,
                    )
                while not app.stop_event.is_set():
                    if args.ssh_session and select.select([sys.stdin], [], [], 0)[0]:
                        if not os.read(sys.stdin.fileno(), 4096):
                            break
                    srv.handle_request()
            except KeyboardInterrupt:
                pass
            finally:
                app.close()


def detached(args, app):
    # Fork before starting any worker threads. The parent reports readiness only
    # after both listeners have bound and the PID file is live.
    read_fd, write_fd = os.pipe()
    pid = os.fork()
    if pid:
        os.close(write_fd)
        with os.fdopen(read_fd, "rb") as pipe:
            line = pipe.readline(32769)
        if not line:
            raise ValueError("后台实例未完成初始化")
        info = json.loads(line)
        if "error" in info:
            os.waitpid(pid, 0)
            if info.get("busy"):
                raise OSError(errno.EADDRINUSE, "端口已占用")
            raise ValueError(info["error"])
        if app.library and args.json:
            print(json.dumps(info, ensure_ascii=False))
            return 0
        if app.preview_key:
            return show_preview(info, False, args.json, args.fragment)
        if args.keep_running:
            try:
                result = query_instance(
                    args.port, "ticket", expected=info["id"], managed=managed_key(app)
                )
                return keep_ssh(args.port, result)
            finally:
                with contextlib.suppress(ChildProcessError):
                    os.waitpid(pid, os.WNOHANG)
        show_info(info, quiet=args.quiet_start, admin=args.admin_token if args.show_admin else None)
        return 0
    os.close(read_fd)
    with os.fdopen(write_fd, "wb") as ready:
        try:
            os.setsid()
            os.umask(0o077)
            with open(os.devnull, "r+b", buffering=0) as null:
                for fd in (0, 1, 2):
                    os.dup2(null.fileno(), fd)
            if args.keep_running:
                args.ssh_session = False
                args.detach = True
            serve(args, app, ready)
        except Exception as e:
            if not ready.closed:
                ready.write(
                    json.dumps(
                        {
                            "error": startup_error(e, args.port),
                            "busy": getattr(e, "errno", None) == errno.EADDRINUSE,
                        }
                    ).encode()
                    + b"\n"
                )
            return 1
    return 0


def startup_error(e, port):
    if getattr(e, "errno", None) == errno.EADDRINUSE:
        return f"端口 {port} 已被占用，请使用 --port 选择其他端口。"
    if getattr(e, "errno", None) == errno.EPERM:
        return "当前运行环境不允许此操作，请检查网络监听和文件权限。"
    return str(e)


def demo(argv):
    parser = argparse.ArgumentParser(
        prog="texview demo", description="Run a temporary sample library on this machine only."
    )
    parser.add_argument("--port", type=int, default=0, help="Use a free port by default")
    parser.add_argument("--json", action="store_true")
    opts = parser.parse_args(argv)
    local = options(
        [
            "library",
            "--bind",
            "127.0.0.1",
            "--port",
            str(opts.port),
            "--organize",
            *(["--json"] if opts.json else []),
        ]
    )
    previous = os.environ.get("TEXVIEW_HOME")
    with tempfile.TemporaryDirectory(prefix="texview-demo-") as tmp:
        base = Path(tmp)
        os.environ["TEXVIEW_HOME"] = str(base / "state")
        try:
            runpy.run_path(str(HERE / "demo.py"))["populate"](base, Library(), options)
            if not opts.json:
                print("Temporary demo · 仅本机示例，按 Ctrl+C 退出并清除临时文件。", flush=True)
            serve(local, App(local))
        finally:
            if previous is None:
                os.environ.pop("TEXVIEW_HOME", None)
            else:
                os.environ["TEXVIEW_HOME"] = previous
    return 0


def run(argv):
    args = None
    try:
        if argv[:1] == ["demo"]:
            return demo(argv[1:])
        args = options(argv)
        if args.cmd in ("status", "stop", "open"):
            return manage_instance(args)
        if args.cmd in LIBRARY_COMMANDS:
            return library_command(args)
        app = App(args)
        if args.cmd == "list":
            app.scan()
            report = {}
            for p in app.snapshot():
                data = p.index.data
                if args.all:
                    data = {
                        **data,
                        "history": {m["path"]: list_history(p, m["path"]) for m in data["mains"]},
                        "root": str(p.root),
                    }
                report[p.name] = data if args.all else data["mains"]
            if args.json:
                print(json.dumps(report, ensure_ascii=False))
            else:
                for name, items in report.items():
                    print(name, json.dumps(items, ensure_ascii=False, indent=1))
            return 0
        if app.preview_key:
            return preview_session(args, app)
        if args.keep_running:
            return managed_session(args, app)
        if args.detach:
            return detached(args, app)
        serve(args, app)
        return 0
    except (OSError, ValueError, Problem) as e:
        if (
            args
            and args.cmd in ("serve", "library")
            and args.ssh_session
            and getattr(e, "errno", None) == errno.EADDRINUSE
        ):
            print("TEXVIEW_PORT_BUSY", flush=True)
        if (
            args
            and args.cmd == "stop"
            and args.if_id
            and isinstance(e, (NoInstance, WrongInstance))
        ):
            print("TEXVIEW_NOT_RUNNING", flush=True)
        print("texview · " + startup_error(e, args.port if args else None), file=sys.stderr)
        return 1
