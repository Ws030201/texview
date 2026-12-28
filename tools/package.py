#!/usr/bin/env python3
"""Build and verify release archives in dist/ only when explicitly requested."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from tools import install, public_source

ARCHIVES=("texview-linux.tar.gz","texview-client.zip","texview-windows.zip","texview-skill.zip","texview-source.zip")
WINDOWS={"texview-library.cmd","texview.cmd","texview-example.cmd","texview-setup.cmd","texview-papers.cmd",
         "texview.ps1","texview-papers.ps1","texview-profiles.ps1","README.md"}


def check(ok,message):
    if not ok:
        raise ValueError(message)


def normalized(info):
    info.uid=info.gid=0
    info.uname=info.gname=""
    info.mtime=0
    if info.isdir():
        info.mode=0o755
    elif info.isreg():
        info.mode=0o755 if info.mode&0o111 else 0o644
    return info


def client_zip(source,path,windows=False):
    files=sorted((source/"client").iterdir())
    names={p.name for p in files}
    check(WINDOWS<=names,"缺少 Windows 入口或脚本")
    folder=path.stem
    with zipfile.ZipFile(path,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for p in files:
            check(p.is_file() and not p.is_symlink(),"客户端目录仅可包含普通文件")
            if windows and p.name not in WINDOWS:
                continue
            item=zipfile.ZipInfo.from_file(p,arcname=folder+"/"+p.name)
            item.date_time=(1980,1,1,0,0,0)
            z.writestr(item,p.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(path) as z:
        check(z.testzip() is None,"ZIP 数据校验失败")
        expected=WINDOWS if windows else names
        check(set(z.namelist())=={folder+"/"+name for name in expected},"ZIP 文件不完整")
        for name in expected:
            check(z.read(folder+"/"+name)==(source/"client"/name).read_bytes(),name+" 内容不一致")


def skill_zip(tmp,path):
    """Ship a skill folder with only its instructions, metadata and offline reader."""
    source=tmp/"skill"/"texview"
    # Start from the same explicitly approved files as the complete server.
    for name in ("scripts", "agents"):
        shutil.copytree(tmp/"texview"/name,source/name)
    shutil.copyfile(tmp/"texview/SKILL.md",source/"SKILL.md")
    with zipfile.ZipFile(path,"w") as z:
        for p in sorted(source.rglob("*")):
            check(not p.is_symlink() and not p.name.startswith("."),"技能包包含链接或隐藏文件")
            if p.is_dir():
                continue
            name=p.relative_to(source).as_posix()
            check(name in ("SKILL.md","agents/openai.yaml","scripts/texview.py") or
                  name.startswith("scripts/static/"),"技能包包含额外资源")
            entry=zipfile.ZipInfo("texview/"+name)
            entry.create_system=3
            entry.external_attr=(0o100755 if name=="scripts/texview.py" else 0o100644)<<16
            z.writestr(entry,p.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    extracted=tmp/"unpacked-skill"
    with zipfile.ZipFile(path) as z:
        check(z.testzip() is None,"技能包校验失败")
        z.extractall(extracted)
    skill=extracted/"texview"
    install.verify(skill)
    for p in source.rglob("*"):
        if p.is_file():
            check((skill/p.relative_to(source)).read_bytes()==p.read_bytes(),"技能包读取失败")
    check((skill/"scripts/static/figures.js").is_file(),"缺少图表阅读器")
    for name in ("library.html","library.js","library.css","project.js","project.css","parallel.js","parallel.css","shelf-state.js","shelf-search.js"):
        check((skill/"scripts/static"/name).is_file(),"缺少项目库 "+name)
    env={**os.environ,"TEXVIEW_HOME":str(tmp/"config"),"PYTHONDONTWRITEBYTECODE":"1"}
    cmd=[sys.executable,"-B",str(skill/"scripts/texview.py"),"list",".","--json"]
    result=json.loads(subprocess.check_output(cmd,env=env,cwd=tmp/"texview/examples/minimal"))
    check(result["minimal"][0]["path"]=="main.tex","技能无法从论文目录独立运行")
    entry=cmd[:3]
    work=tmp/"texview/examples/minimal"
    item=json.loads(subprocess.check_output([*entry,"add",".","--json"],env=env,cwd=work))
    rows=json.loads(subprocess.check_output([*entry,"projects","--json"],env=env,cwd=work))
    check(len(rows)==1 and rows[0]["id"]==item["id"] and rows[0]["main"]=="main.tex",
          "独立技能无法登记和读取论文")
    group=json.loads(subprocess.check_output([*entry,"add",".","--project","--main","main.tex","--json"],env=env,cwd=work))
    projects=json.loads(subprocess.check_output([*entry,"projects","--project","--json"],env=env,cwd=work))
    check(len(projects)==1 and group["project_id"]==projects[0]["id"] and group["paper_id"]==item["id"]
          and group["href"]==item["project_href"],"技能未将同目录内容合并到原项目")

def validate_release(source,tmp,server):
    for doc in (source/"SKILL.md",source/"README.md",source/"client"/"README.md"):
        for link in re.findall(r'\]\((?!https?://)([^)]+)\)',doc.read_text()):
            check((doc.parent/link).is_file(),"文档链接无效 "+link)
    check(not any((source/"examples").rglob("*.pdf")),"示例目录含有生成的 PDF")
    for p in source.rglob("*"):
        if p in (source/".gitignore",source/".gitattributes"):
            check(not p.is_symlink() and p.is_file(),"Git 规则必须是普通文件")
            continue
        check(not p.name.startswith(".") and p.name!="__pycache__","归档中出现缓存、配置或隐藏文件")
        if p.is_symlink():
            check(p==source/"texview.py" and os.readlink(p)=="scripts/texview.py","意外的符号链接")
    with server.open("wb") as out:
        with gzip.GzipFile(filename="",mode="wb",fileobj=out,mtime=0) as gz,tarfile.open(mode="w",fileobj=gz) as f:
            f.add(source,arcname="texview",filter=normalized)
    unpacked=tmp/"extracted"
    with tarfile.open(server) as f:
        f.extractall(unpacked,**({"filter":"data"} if hasattr(tarfile,"data_filter") else {}))
    delivered=unpacked/"texview"
    check((delivered/"texview.py").resolve()==delivered/"scripts"/"texview.py","命令行入口不完整")
    install.verify(delivered)
    env={**os.environ,"TEXVIEW_HOME":str(tmp/"config"),"PYTHONDONTWRITEBYTECODE":"1"}
    args=[sys.executable,"texview.py","list","examples/minimal","examples/chinese","--all","--json"]
    examples=json.loads(subprocess.check_output(args,env=env,cwd=delivered))
    check(all(examples[k]["mains"][0]["path"]=="main.tex" for k in ("minimal","chinese")),"未识别中英文示例")
    subprocess.run([sys.executable,"-m","unittest","discover","tests"],env=env,cwd=delivered,check=True)


def verify_source_zip(source,tmp,archive):
    public_source.write_zip(source,archive)
    parent=tmp/"unpacked-source"
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(parent)
        for member in bundle.infolist():
            # The stdlib deliberately ignores executable bits on ZIP extraction.
            if member.external_attr >> 16 & 0o111:
                (parent/member.filename).chmod(0o755)
    unpacked=parent/"texview"
    install.verify(unpacked)
    env={**os.environ,"TEXVIEW_HOME":str(tmp/"source-config"),"PYTHONDONTWRITEBYTECODE":"1"}
    args=[sys.executable,"-B","texview.py","list","examples/minimal","examples/chinese","--json"]
    found=json.loads(subprocess.check_output(args,env=env,cwd=unpacked))
    check(set(found)=={"minimal","chinese"},"源码包入口不可用")
    subprocess.run([sys.executable,"-B","-m","unittest","discover","tests"],env=env,cwd=unpacked,check=True)


def build():
    dist=ROOT/"dist"
    check(not dist.is_symlink(),"拒绝向目录符号链接发布")
    with tempfile.TemporaryDirectory(prefix="texview-package-") as work:
        tmp=Path(work)
        source=tmp/"texview"
        public_source.stage(ROOT,source)
        install.verify(source)
        server,client,windows,skill,public=(tmp/name for name in ARCHIVES)
        verify_source_zip(source,tmp,public)
        skill_zip(tmp,skill)
        client_zip(source,client)
        client_zip(source,windows,True)
        validate_release(source,tmp,server)
        sums="".join(hashlib.sha256(p.read_bytes()).hexdigest()+"  "+p.name+"\n"
                     for p in (server,client,windows,skill,public))
        (tmp/"SHA256SUMS").write_text(sums)
        dist.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dist,prefix=".package-") as stage:
            for name in (*ARCHIVES,"SHA256SUMS"):
                shutil.copyfile(tmp/name,Path(stage)/name)
            for name in (*ARCHIVES,"SHA256SUMS"):
                (Path(stage)/name).replace(dist/name)
        print("已在本机生成并校验",dist)
        print(sums,end="")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build",action="store_true",help="生成源码包、技能包、完整服务端和客户端发行包及 SHA256SUMS")
    if parser.parse_args().build:
        build()
    else:
        print("预览，使用 --build 生成并验证以下文件")
        for name in (*ARCHIVES,"SHA256SUMS"):
            print(ROOT/"dist"/name)
