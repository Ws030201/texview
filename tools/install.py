#!/usr/bin/env python3
"""Install a self-contained skill only on --apply. Dry run is the default."""
import argparse
import datetime
import hashlib
from pathlib import Path
import shutil
import tempfile

SOURCE=Path(__file__).resolve().parents[1]
TARGET=Path.home()/".agents"/"skills"/"texview"


def verify(base):
    vendor=base/"scripts"/"static"/"vendor"/"pdfjs"
    for line in (vendor/"SHA256SUMS").read_text().splitlines():
        digest,name=line.split("  ",1)
        path=(vendor/name).resolve(strict=True)
        if not path.is_relative_to(vendor) or digest!=hashlib.sha256(path.read_bytes()).hexdigest():
            raise ValueError(f"PDF.js 文件校验失败 {name}")


def install(target,apply,skill_only=False):
    target=target.expanduser().absolute()
    if target.is_symlink():
        raise ValueError("安装位置不能是符号链接")
    target=target.resolve()
    parent=target.parent
    if target.is_relative_to(SOURCE) or SOURCE.is_relative_to(target):
        raise ValueError("请使用源码目录之外的实际安装目录")
    if target.exists() and not ((target/"SKILL.md").is_file() and
                                (target/"scripts/texview.py").is_file()):
        raise ValueError("目标位置已存在且无法确认为 texview 技能，保留原状")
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
        for name in ("SKILL.md","agents/openai.yaml","scripts/texview.py"):
            (stage/name).parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(SOURCE/name,stage/name)
        ignore=shutil.ignore_patterns("__pycache__","*.pyc",".texview",".DS_Store")
        shutil.copytree(SOURCE/"scripts/static",stage/"scripts/static",ignore=ignore)
        if not skill_only:
            for name in ("README.md","texview.service.example","texview-library.service.example",".gitignore",".gitattributes"):
                shutil.copy2(SOURCE/name,stage/name)
            for name in ("client","docs","tests","tools"):
                shutil.copytree(SOURCE/name,stage/name,ignore=ignore)
            for name in ("minimal/main.tex","minimal/observations.tex","chinese/main.tex"):
                p=stage/"examples"/name
                p.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(SOURCE/"examples"/name,p)
            (stage/"texview.py").symlink_to("scripts/texview.py")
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
    p.add_argument("--skill-only",action="store_true",help="只安装技能和离线阅读器，省略示例、桌面客户端与开发工具")
    p.add_argument("--target",type=Path,default=TARGET)
    args=p.parse_args()
    try:
        install(args.target,args.apply,args.skill_only)
    except (ValueError,OSError) as e:
        p.exit(1,f"texview · {e}\n")
