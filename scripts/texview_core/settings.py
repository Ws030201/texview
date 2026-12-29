"""Instance identity, binding, SSH and private-site configuration."""

from __future__ import annotations

import dataclasses
import hashlib
import ipaddress
import json
import os
import re
import socket
import stat
import tomllib
from pathlib import Path

from . import HERE
from .files import directory_fd


def lan_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def lan_preview_ip():
    """Prefer the server address already used by this SSH session on a private LAN."""
    current = os.environ.get("SSH_CONNECTION", "").split()
    for candidate in ([current[2]] if len(current) == 4 else []) + [lan_ip()]:
        try:
            ip = ipaddress.IPv4Address(candidate)
        except ValueError:
            continue
        if (
            ip.is_private
            and not ip.is_loopback
            and not ip.is_link_local
            and not ip.is_unspecified
            and not ip.is_reserved
        ):
            return str(ip)
    return "127.0.0.1"


def management_home():
    return Path(os.environ.get("TEXVIEW_HOME", Path.home() / ".texview")).expanduser().absolute()


SITE_FILE = "site.toml"
PRIVATE_RANGES = tuple(
    map(ipaddress.IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8"))
)


def validate_site(settings):
    """A dedicated, explicit site, independent of project and global build settings."""
    required = {"bind", "port", "network", "token"}
    if not required <= settings.keys() <= required | {"organizer_token"}:
        raise ValueError("site.toml 需要 bind、port、network、token，可另设 organizer_token")
    try:
        if not all(isinstance(settings[k], str) for k in ("bind", "network")):
            raise ValueError
        host = ipaddress.IPv4Address(settings["bind"])
        network = ipaddress.IPv4Network(settings["network"], strict=True)
        if host not in network or not any(network.subnet_of(r) for r in PRIVATE_RANGES):
            raise ValueError
    except ValueError:
        raise ValueError(
            "请指定局域网 IPv4 和包含该地址的私有网段，例如主机所在的 /24 子网"
        ) from None
    if type(settings["port"]) is not int or not 1 <= settings["port"] <= 65535:
        raise ValueError("请在 site.toml 中指定固定端口 1 到 65535")
    for name in ("token", "organizer_token"):
        if name in settings:
            secret = settings[name]
            if not isinstance(secret, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{20,128}", secret):
                raise ValueError("站点口令需要 20 至 128 位字母、数字、下划线或连字符")
    if settings.get("organizer_token") == settings["token"]:
        raise ValueError("网站阅读口令与整理口令必须不同")
    return network


def read_site():
    """Never accept a public, linked or malformed site file, or log its contents."""
    try:
        with directory_fd(management_home()) as parent:
            directory = os.fstat(parent)
            if directory.st_uid != os.getuid() or directory.st_mode & 0o022:
                raise ValueError("请检查网站配置目录的属主和权限")
            fd = os.open(SITE_FILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, "rb") as stream:
            st = os.fstat(fd)
            if (
                not stat.S_ISREG(st.st_mode)
                or st.st_uid != os.getuid()
                or st.st_nlink != 1
                or st.st_mode & 0o077
                or st.st_size > 4096
            ):
                raise ValueError("site.toml 需要当前用户独有的普通文件，权限 0600，最大 4 KiB")
            raw = stream.read(4097)
        if len(raw) > 4096:
            raise ValueError("site.toml 过大")
        settings = tomllib.loads(raw.decode("utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError, RecursionError):
        raise ValueError("无法读取网站配置，请检查 site.toml 的路径、权限和 TOML 格式") from None
    return settings, validate_site(settings)


def ssh_project(stream, *, persistent=False):
    """Accept one bounded UTF-8 object over SSH stdin, never shell syntax."""
    raw = stream.readline(16385)
    if len(raw) > 16384 or not raw.endswith(b"\n"):
        raise ValueError("项目配置缺失或过长")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError, RecursionError) as e:
        raise ValueError("无法读取项目配置") from e
    if not isinstance(data, dict) or set(data) - {"path", "profile", "instance"}:
        raise ValueError("项目配置字段无效")
    path, profile, instance = (data.get(k, "") for k in ("path", "profile", "instance"))
    if not (
        isinstance(path, str)
        and path.startswith(("/", "~/"))
        and not re.search(r"[\x00-\x1f\x7f\ud800-\udfff]", path)
    ):
        raise ValueError("请输入服务器上以 / 或 ~/ 开头的论文目录")
    for key in (profile, instance):
        if not isinstance(key, str) or (key and not re.fullmatch(r"[0-9a-f]{32}", key)):
            raise ValueError("项目或服务标识无效")
    if persistent and not profile:
        raise ValueError("后台常驻服务需要项目标识")
    if instance and not persistent:
        raise ValueError("临时服务不能复用其他实例")
    try:
        root = Path(path).expanduser().resolve(strict=True)
    except (OSError, ValueError, RuntimeError) as e:
        raise ValueError("无法打开远端目录，请检查路径和权限") from e
    if not root.is_dir() or root == Path(root.anchor) or root == Path.home().resolve():
        raise ValueError("请选择具体的论文文件夹，避免共享整个主目录或根目录")
    return str(root), profile, instance


def managed_key(app):
    args = app.args
    if not args.keep_running:
        return ""
    (project,) = app.snapshot()
    fields = [
        os.getuid(),
        args.ssh_profile,
        str(project.root),
        str(HERE),
        args.build,
        args.track_pdf,
        args.pdf_only,
        args.snapshot_source,
        dataclasses.asdict(project.config),
        args.build_timeout,
        args.debounce,
        args.allow_git,
        args.allow_build_button,
        args.allow_latexdiff,
    ]
    return hashlib.sha256(json.dumps(fields, sort_keys=True, default=str).encode()).hexdigest()
