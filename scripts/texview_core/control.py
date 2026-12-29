"""Per-user local control protocol, peer identity and instance lookup."""

from __future__ import annotations

import json
import os
import re
import select
import socket
import struct
import threading
from urllib.parse import urlencode

from .project import preview_status
from .settings import lan_ip, managed_key


def control_name(port):
    return f"\0texview.v2.{os.getuid()}.{port}"


def preview_name(key):
    return f"\0texview.paper.{os.getuid()}.{key}"


def peer(sock):
    pid, uid, _ = struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    if uid != os.getuid():
        raise PermissionError("本地控制通道拒绝其他用户")
    return pid


def receive(sock):
    data = bytearray()
    while len(data) < 32768:
        part = sock.recv(4096)
        if not part:
            break
        data.extend(part)
        if b"\n" in part:
            break
    if not data.endswith(b"\n") or len(data) > 32768:
        raise ValueError("无效的控制通道响应")
    message = json.loads(data)
    if not isinstance(message, dict):
        raise ValueError("无效的控制通道响应")
    return message


def send_control(sock, data):
    sock.sendall(json.dumps(data, ensure_ascii=False).encode() + b"\n")


class Control:
    """Linux abstract local socket. No disk writes or public HTTP shutdown endpoint."""

    def __init__(self, app, port):
        self.app, self.port = app, port
        self.managed = managed_key(app)
        host = lan_ip() if app.args.bind == "0.0.0.0" else app.args.bind
        self.url = f"http://{host}:{port}/"
        app.viewer_origin = self.url
        self.listeners = []
        self.thread = None

    def info(self, include_url=False):
        projects = self.app.snapshot()
        url = self.url
        if include_url and self.app.auth.token:
            url += "?" + urlencode({"token": self.app.auth.token})
        return {
            "protocol": "texview/2",
            "id": self.app.identity,
            "port": self.port,
            "pid": os.getpid(),
            "url": url,
            "projects": len(self.app.shelf.groups) if self.app.library else len(projects),
            "mains": sum(len(p.index.data["mains"]) for p in projects),
            "build": self.app.args.build,
            "track_pdf": self.app.args.track_pdf,
            "token": bool(self.app.auth.token),
            "bind": self.app.args.bind,
            "pdf_only": self.app.args.pdf_only,
            "managed": self.managed,
            **({"library": True, "organize": self.app.args.organize} if self.app.library else {}),
            **({"site": True} if self.app.args.site else {}),
            **(
                {"preview": self.app.preview_key, **preview_status(projects[0])}
                if self.app.preview_key
                else {}
            ),
            "partial": any(p.index.data.get("partial", False) for p in projects),
            "scanning": any(p.index.data.get("scanning") for p in projects),
        }

    def answer(self, command):
        if command == "preview" and self.app.preview_key:
            (project,) = self.app.snapshot()
            project.index.update()
            return self.info(True)
        if command == "open":
            return self.info(True)
        if command == "ticket":
            return {**self.info(), "ticket": self.app.auth.ticket()}
        if command == "stop":
            self.app.stop_event.set()
            return {**self.info(), "stopping": True}
        if command == "status":
            return self.info()
        raise ValueError("未知控制命令")

    def run(self):
        while not self.app.stop_event.is_set():
            try:
                pending, _, _ = select.select(self.listeners, [], [], 0.3)
                if not pending:
                    continue
                conn, _ = pending[0].accept()
                with conn:
                    conn.settimeout(2)
                    peer(conn)
                    send_control(conn, self.info())
                    request = receive(conn)
                    if request.get("id") != self.app.identity:
                        continue
                    send_control(conn, self.answer(request.get("command")))
            except (OSError, ValueError, RecursionError):
                continue

    def __enter__(self):
        addresses = [control_name(self.port)]
        if self.app.preview_key:
            addresses.append(preview_name(self.app.preview_key))
        try:
            for address in addresses:
                listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                self.listeners.append(listener)
                listener.bind(address)
                listener.listen(8)
                listener.settimeout(0.3)
        except BaseException:
            for listener in self.listeners:
                listener.close()
            raise
        self.thread = threading.Thread(target=self.run, daemon=True, name="texview-control")
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.app.stop_event.set()
        for listener in self.listeners:
            listener.close()
        self.thread.join(timeout=3)


class NoInstance(ValueError):
    pass


class WrongInstance(ValueError):
    pass


def query_instance(port, command, *, expected=None, managed=None, preview=None):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(4)
        try:
            conn.connect(preview_name(preview) if preview else control_name(port))
        except (ConnectionRefusedError, FileNotFoundError) as e:
            raise NoInstance(
                f"当前用户在远端端口 {port} 上没有可连接的 texview 实例。请先启动服务，或检查客户端的远端端口。"
            ) from e
        pid = peer(conn)
        hello = receive(conn)
        if (
            hello.get("pid") != pid
            or (port is not None and hello.get("port") != port)
            or type(hello.get("port")) is not int
            or not 0 < hello["port"] <= 65535
            or hello.get("protocol") != "texview/2"
            or not re.fullmatch("[a-f0-9]{32}", str(hello.get("id", "")))
        ):
            raise ValueError("无法确认实例身份，未执行操作")
        if expected and hello["id"] != expected:
            raise WrongInstance("实例 ID 已变化，未执行操作")
        if preview and (
            hello.get("preview") != preview
            or not hello.get("pdf_only")
            or hello.get("build")
            or hello.get("projects") != 1
            or not hello.get("token")
        ):
            raise WrongInstance("文稿或权限不匹配，未连接到此实例")
        if managed and (
            hello.get("managed") != managed
            or hello.get("bind") != "127.0.0.1"
            or hello.get("projects") != 1
            or not hello.get("token")
        ):
            raise WrongInstance("项目或模式不匹配，未连接到此实例")
        send_control(conn, {"command": command, "id": hello["id"]})
        reply = receive(conn)
        if reply.get("id") != hello["id"]:
            raise ValueError("服务实例已变化")
        return reply
