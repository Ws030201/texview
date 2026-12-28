#!/usr/bin/env python3
"""Provision private site credentials. Never edit a running service or firewall."""
import argparse
import json
import os
from pathlib import Path
import secrets
import sys
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import texview as tv


def current_reader(address, port, expected_id):
    result = tv.query_instance(port, "open", expected=expected_id)
    if (not result.get("library") or not result.get("pdf_only") or not result.get("token")
            or result.get("bind") != address or result.get("site") or result.get("organize")
            or result.get("build") or result.get("track_pdf")):
        raise ValueError("仅允许保留同一地址、端口和账户下已确认的只读项目库口令")
    url = urlsplit(result["url"])
    if url.hostname != address or url.port != port:
        raise ValueError("项目库地址不匹配")
    values = parse_qs(url.query).get("token", [])
    if len(values) != 1:
        raise ValueError("未取得唯一的项目库阅读口令")
    return values[0]


def configure(bind, port, network, *, adopt_id=None, allow_organize=False, apply=False):
    config = dict(bind=bind, port=port, network=network, token=secrets.token_urlsafe(18))
    if allow_organize:
        config["organizer_token"] = secrets.token_urlsafe(18)
    tv.validate_site(config)
    home = tv.management_home()
    dest = home / tv.SITE_FILE
    if not apply:
        return dest
    if adopt_id is not None:
        if not adopt_id:
            raise ValueError("需要明确的实例 ID")
        config["token"] = current_reader(bind, port, adopt_id)
        tv.validate_site(config)
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tv.directory_fd(home) as parent:
        st = os.fstat(parent)
        if st.st_uid != os.getuid() or st.st_mode & 0o022:
            raise ValueError("请检查网站配置目录的属主和权限")
        tmp = ".site-" + secrets.token_hex(12)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fp:
                for key, value in config.items():
                    fp.write(f"{key} = {json.dumps(value)}\n")
                fp.flush()
                os.fsync(fp.fileno())
            # Publish atomically without overwriting an existing file or link.
            os.link(tmp, tv.SITE_FILE, src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
        finally:
            os.unlink(tmp, dir_fd=parent)
        os.fsync(parent)
    return dest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", required=True, help="本机局域网 IPv4")
    parser.add_argument("--port", type=int, default=8767)
    parser.add_argument("--network", required=True, help="允许访问的本地 IPv4 子网，使用 CIDR")
    parser.add_argument("--adopt-id", help="保留原只读项目库口令，须提供完整实例 ID")
    parser.add_argument("--allow-organize", action="store_true", help="另生成仅可整理清单的口令")
    parser.add_argument("--apply", action="store_true", help="首次创建 0600 配置，不覆盖现有文件")
    args = parser.parse_args()
    try:
        path = configure(**vars(args))
    except FileExistsError:
        parser.exit(1, "texview · 网站配置已存在，未改动原文件。\n")
    except (ValueError, OSError) as e:
        parser.exit(1, f"texview · {e}\n")
    print("已写入私人配置" if args.apply else "仅预览，加入 --apply 后才会创建", path)
    print("未启动或停止任何服务，未更改防火墙。")


if __name__ == "__main__":
    main()
