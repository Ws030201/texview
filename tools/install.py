#!/usr/bin/env python3
"""Install a self-contained skill only on --apply. Dry run is the default."""
import argparse
import datetime
import hashlib
from pathlib import Path
import sys
import tempfile

SOURCE=Path(__file__).resolve().parents[1]
if __name__=="__main__":
    sys.dont_write_bytecode=True
    sys.path.insert(0,str(SOURCE))
from tools import public_source

TARGET=Path.home()/".agents"/"skills"/"texview"


def verify(base):
    vendor=base/"scripts"/"static"/"vendor"/"pdfjs"
    index=public_source.ordinary(base,public_source.VENDOR/"SHA256SUMS").read_bytes()
    if hashlib.sha256(index).hexdigest()!=public_source.MANIFEST_SHA256:
        raise ValueError("PDF.js 清单校验失败")
    for line in index.decode().splitlines():
        digest,name=line.split("  ",1)
        path=public_source.ordinary(base,public_source.VENDOR/name)
        if not path.is_relative_to(vendor) or digest!=hashlib.sha256(path.read_bytes()).hexdigest():
            raise ValueError(f"PDF.js 文件校验失败 {name}")


def install(target,apply,skill_only=False,paper_check=False):
    target=target.expanduser().absolute()
    if target.is_symlink() or target.resolve()!=target:
        raise ValueError("安装位置不能是符号链接")
    target=target.resolve()
    parent=target.parent
    if target.is_relative_to(SOURCE) or SOURCE.is_relative_to(target):
        raise ValueError("请使用源码目录之外的实际安装目录")
    marker="scripts/check_paper.py" if paper_check else "scripts/texview.py"
    if target.exists() and (not (target/"SKILL.md").is_file() or not (target/marker).is_file()
                            or (paper_check and (target/"scripts/texview.py").exists())):
        raise ValueError("目标位置已存在且无法确认为 texview 技能，保留原状")
    if not paper_check:
        verify(SOURCE)
    stamp=datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup=target.with_name(f".{target.name}.backup-{stamp}") if target.exists() else None
    print("安装到",target)
    if backup:
        print("将完整保留旧版于",backup)
    if not apply:
        print("仅预览。显式添加 --apply 后才会写入。")
        return
    parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent,prefix=".texview-install-") as tmp:
        stage=Path(tmp)/"texview"
        stage.mkdir(mode=0o700)
        if skill_only or paper_check:
            mapping=public_source.skill_files(SOURCE,paper_check)
        else:
            mapping={p:p for p in public_source.names(SOURCE)}
        public_source.copy_files(SOURCE,stage,mapping)
        if not skill_only and not paper_check:
            (stage/"texview.py").symlink_to("scripts/texview.py")
        if not paper_check:
            verify(stage.resolve())
        if backup:
            if backup.exists() or backup.is_symlink():
                raise ValueError("备份名已被占用，原安装目录保持不变")
            target.rename(backup)
        try:
            stage.rename(target)
        except BaseException:
            if backup and not target.exists():
                backup.rename(target)
            raise
    print("安装完成，运行中的服务未重启。")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply",action="store_true")
    modes=p.add_mutually_exclusive_group()
    modes.add_argument("--paper-check",action="store_true",help="仅安装独立的只读论文检查技能")
    modes.add_argument("--skill-only",action="store_true",help="只安装技能和离线阅读器，省略示例、桌面客户端与开发工具")
    p.add_argument("--target",type=Path,help="技能目录本身，默认安装到 ~/.agents/skills 下")
    args=p.parse_args()
    try:
        target=args.target or (TARGET.with_name("texview-paper-check") if args.paper_check else TARGET)
        install(target,args.apply,args.skill_only,args.paper_check)
    except (ValueError,OSError) as e:
        p.exit(1,f"texview · {e}\n")
