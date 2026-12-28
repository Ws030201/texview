#!/usr/bin/env python3
"""texview — a read-only by default LAN viewer for LaTeX projects (Python 3.11+).

Use 'add DIR' to register a paper, 'library' for the project shelf and 'projects'
to inspect the catalog. 'preview' and 'serve' keep their own permission scopes.
All browser resources are siblings in static/.
"""
from __future__ import annotations

import argparse
import codecs
import collections
import ctypes
import csv
import contextlib
import dataclasses
import difflib
import datetime
import errno
import hmac
from html import escape
import fcntl
import hashlib
import queue
import ipaddress
import io
import json
import os
import platform
import resource
import selectors
import select
import struct
import re
import secrets
import shutil
import signal
import socket
import stat
import subprocess
import tempfile
import sys
import threading
import time
import tomllib
import xml.etree.ElementTree as ET
import zipfile
import zlib
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import runpy
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit

VERSION = "1.1.0"
HERE = Path(__file__).resolve().parent
STATIC = HERE / "static"
DEFAULT_PORT = 8766
SKIP = {".git", "node_modules", "__pycache__", ".texview", "_minted", ".venv"}
TEXT = {".tex", ".md", ".txt", ".bib", ".csv", ".log", ".sty", ".cls", ".bst", ".bbl", ".ltx"}
SCAN_LIMIT = 12_000
MAX_TEXT = 2 * 1024 * 1024
MIMES = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".mjs": "text/javascript; charset=utf-8", ".html": "text/html; charset=utf-8",
         ".svg": "image/svg+xml", ".wasm": "application/wasm", ".ico": "image/x-icon",
         ".pdf": "application/pdf", ".woff2": "font/woff2"}
CSP = ("default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; "
       "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data: blob:; "
       "worker-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
       "object-src 'none'; form-action 'self'")


class Problem(Exception):
    """An expected request error with a safe, client-facing message."""
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def relative_parts(rel: str, *, internal=False) -> list[str]:
    if not isinstance(rel, str) or not rel or len(rel) > 4096 or "\\" in rel or "\0" in rel:
        raise Problem(404, "文件不存在")
    parts = rel.split("/")
    if any(p in {"", ".", ".."} or (not internal and p.startswith(".")) for p in parts):
        raise Problem(404, "文件不存在")
    return parts


def safe(root: Path, rel: str, *, internal=False) -> Path | None:
    """Resolve first, including file symlinks, then check both names under a fixed root."""
    try:
        parts = relative_parts(rel, internal=internal)
        p = root.joinpath(*parts).resolve()
        target = p.relative_to(root).as_posix()
        relative_parts(target, internal=internal)
        return p
    except (OSError, ValueError, RuntimeError, Problem):
        return None


@contextlib.contextmanager
def directory_fd(root, parts=(), *, create=False):
    """Pin resolved components before opening a file, also across rename races."""
    flags = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.open(root, flags)
    try:
        if Path(os.path.realpath(f"/proc/self/fd/{fd}")) != root:
            raise OSError("root changed")
        for piece in parts:
            if create:
                with contextlib.suppress(FileExistsError):
                    os.mkdir(piece, 0o700, dir_fd=fd)
            new_fd = os.open(piece, flags, dir_fd=fd)
            os.close(fd)
            fd = new_fd
        yield fd
    finally:
        os.close(fd)


def open_local(root, rel, *, internal=False, allowed=None):
    """Open only a regular file. Internal paths (history, config) never follow links."""
    p = safe(root, rel, internal=internal)
    if p is None or (internal and root / rel != p):
        raise Problem(404, "文件不存在")
    if allowed is not None and (p.suffix.lower() not in allowed or
                                p.suffix.lower() != Path(rel).suffix.lower()):
        raise Problem(404, "文件不存在")
    parts = p.relative_to(root).parts
    try:
        with directory_fd(root, parts[:-1]) as parent:
            fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            raise Problem(404, "文件不存在")
        return os.fdopen(fd, "rb")
    except (OSError, ValueError) as e:
        raise Problem(404, "文件不存在") from e


def read_text(root, rel, *, internal=False, limit=MAX_TEXT):
    with open_local(root, rel, allowed=TEXT, internal=internal) as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise Problem(413, "文本超过预览上限，请缩小对比范围")
    return data.decode("utf-8-sig", "replace")


def walk(root: Path, depth=32, *, budget=None, directories=None, skip=None, exclude=()):
    """Breadth first. No materialization of a giant directory, no directory links."""
    pending = collections.deque([(root, 0)])
    while pending:
        parent, level = pending.popleft()
        try:
            with directory_fd(root, parent.relative_to(root).parts) as fd, os.scandir(fd) as entries:
                if directories is not None:
                    directories[parent] = os.fstat(fd).st_mtime_ns
                for entry in entries:
                    if budget is not None:
                        if budget[0] <= 0:
                            budget[0] = -1
                            return
                        budget[0] -= 1
                    if entry.name.startswith(".") or entry.name in SKIP or (skip and skip(entry.name)):
                        continue
                    if any(0xD800 <= ord(c) <= 0xDFFF for c in entry.name):
                        continue
                    p = parent / entry.name
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            if level < depth and p not in exclude:
                                pending.append((p, level + 1))
                        elif entry.is_file(follow_symlinks=False) or entry.is_symlink():
                            yield p
                    except OSError:
                        continue
        except OSError:
            continue


# -------- Literal TeX inputs and illustrations (never evaluate TeX) --------

FIGURE_MIME = {".png":"image/png", ".jpg":"image/jpeg", ".jpeg":"image/jpeg",
               ".webp":"image/webp", ".pdf":MIMES[".pdf"]}
GRAPHICS_EXT = (".pdf", ".png", ".jpg", ".jpeg", ".webp", ".PDF", ".PNG", ".JPG", ".JPEG")
TEX_ACTION = re.compile(r"\\(documentclass|input|include|subfile|graphicspath|includegraphics|"
                        r"DeclareGraphicsExtensions|caption|subcaption|label|begin|end|endinput|"
                        r"(?P<define>(?:new|renew|provide)command|(?:new|renew)environment|"
                        r"(?:New|Renew|Provide|Declare)Document(?:Command|Environment)|"
                        r"DeclareRobustCommand|[egx]?def))\b\*?")
TEX_SKIP = re.compile(r"\\begin\{(verbatim\*?|lstlisting|minted|comment|filecontents\*?)\}.*?\\end\{\1\}"
                      r"|\\verb\*?([^\w\s]).*?\2|\\iffalse\b.*?\\fi\b", re.S)


def tex_group(text, pos, left="{", right="}"):
    """Return the balanced argument (including nested braces inside optional arguments)."""
    while pos<len(text) and text[pos].isspace():
        pos+=1
    if pos>=len(text) or text[pos]!=left:
        return None,pos
    start=pos+1
    pos=start
    depth,braces=1,0
    while pos<min(len(text),start+8192):
        char=text[pos]
        if char=="\\":
            pos+=2
            continue
        if left=="[" and char in "{}":
            braces=max(0,braces+(1 if char=="{" else -1))
        elif not braces:
            if char==left:
                depth+=1
            elif char==right:
                depth-=1
                if not depth:
                    return text[start:pos].strip(),pos+1
        pos+=1
    return None,start


def definition_end(text,pos,action):
    """Do not publish files mentioned solely inside macro or environment definitions."""
    if action.endswith("def"):
        pos=text.find("{",pos)
        if pos<0:
            return len(text)
    else:
        name,pos=tex_group(text,pos)
        if name is None:
            raw=re.match(r"\\(?:[a-zA-Z@]+|.)",text[pos:pos+1024])
            if not raw:
                return len(text)
            pos+=len(raw[0])
        if "Document" in action:
            _,pos=tex_group(text,pos)
        else:
            for _ in range(2):
                _,pos=tex_group(text,pos,"[","]")
    for _ in range(2 if action.lower().endswith("environment") else 1):
        body,pos=tex_group(text,pos)
        if body is None:
            return len(text)
    return pos

def inspect_tex(root,rel):
    try:
        with open_local(root,rel,allowed={".tex"}) as f:
            text=f.read(1024*1024+1)
            limited=len(text)>1024*1024
            text=text[:1024*1024].decode("utf-8","ignore")
    except (OSError,Problem,ValueError):
        return "",()
    text=re.sub(r"(?<!\\)%[^\n]*","",text)
    text=TEX_SKIP.sub(lambda m:"\n"*m[0].count("\n"),text)
    events=[]
    docclass=""
    pos=last=0
    line=1
    while len(events)<4096 and (item:=TEX_ACTION.search(text,pos)):
        line+=text.count("\n",last,item.start())
        last=item.start()
        action=item[1]
        if action=="endinput":
            break
        if item["define"]:
            pos=definition_end(text,item.end(),action)
            if r"\includegraphics" in text[item.end():pos]:
                limited=True
            continue
        option,pos=tex_group(text,item.end(),"[","]")
        value,pos=tex_group(text,pos)
        if value is None and action=="input" and (plain:=re.match(r"[^\s{}%\\]+",text[pos:pos+1024])):
            value=plain[0]
            pos+=len(value)
        if not value:
            continue
        if action=="documentclass":
            if item.start()<65536:
                docclass=value[:100]
        elif action=="end" and value=="document":
            break
        elif action in ("begin","end") and value not in {"figure","figure*","wrapfigure","subfigure","sidewaysfigure","table","table*","sidewaystable","wraptable"}:
            continue
        else:
            events.append((action,value[:2048],line,(option or "")[:512]))
    if limited or len(events)>=4096:
        events.append(("partial","",line,""))
    return docclass,tuple(events)


def is_main_tex(p: Path, root=None) -> bool:
    root=root or p.parent
    return bool(inspect_tex(root,p.relative_to(root).as_posix())[0])


def literal_path(value):
    value=value.strip().strip('"')
    value=re.sub(r"\\([_ %&#])",r"\1",value)
    if (not value or value.startswith(("/","~")) or len(value)>1024 or
            re.search(r"[\\{}\x00-\x1f]|^[a-zA-Z]+:",value)):
        return ""
    return value


def project_relative(base,ref):
    path=os.path.normpath(base/ref)
    if path.startswith("/") or any(s.startswith(".") for s in path.split("/")):
        return ""
    return path


def plain_caption(text):
    text=re.sub(r"\\(?:label|index)\s*\{[^{}]*\}","",text)
    text=re.sub(r"\\(?:textbf|textit|texttt|textrm|textsf|emph|mbox|protect|small|footnotesize)\b","",text)
    text=re.sub(r"\\([_ %&#])",r"\1",text)
    return " ".join(text.translate(str.maketrans({"~":" ","{":"","}":"","$":""})).split())[:512]


def paper_inputs(root,main,cache,get_source,watched,budget):
    """Walk literal references in reading order. Preserve figure groups across inputs."""
    folders=[]
    extensions=GRAPHICS_EXT
    used=set()
    groups=[]
    figures=[]
    work=[(main,iter(cache[main][2]))]
    used.add(main)
    partial=False
    remaining=4096

    def resolve(key,value):
        nonlocal partial,remaining
        raw=literal_path(value)
        if not raw:
            partial=True
            return None
        bases=list(dict.fromkeys([Path(main).parent,Path(key).parent,Path(".")]))
        ext=Path(raw).suffix.lower()
        known=ext in FIGURE_MIME or ext in (".eps",".svg",".tiff",".tif",".ps",".bmp")
        endings=("",) if known else extensions
        first=""
        for base in bases:
            for folder in [*folders,""]:
                name=project_relative(base/folder,raw)
                if not name:
                    continue
                first=first or name
                for suffix in endings:
                    path=name+suffix
                    if remaining<=0 or budget[0]<=0:
                        partial=True
                        return None
                    remaining-=1
                    budget[0]-=1
                    info=file_info(root,path)
                    if watched is not None:
                        watched[path]=info["v"] if info else None
                    if info:
                        kind="pdf" if Path(path).suffix.lower()==".pdf" else "image"
                        if Path(path).suffix.lower() not in FIGURE_MIME:
                            kind="unsupported"
                        return {**info,"kind":kind}
        return {"path":first,"kind":"missing"} if first else None

    while work:
        key,events=work[-1]
        step=next(events,None)
        if step is None:
            work.pop()
            continue
        action,value,line,option=step
        if action=="partial":
            partial=True
        elif action in ("input","include","subfile"):
            ref=literal_path(value)
            if not ref or len(used)>=2048:
                partial=True
                continue
            if not ref.lower().endswith(".tex"):
                ref+=".tex"
            for base in dict.fromkeys((Path(main).parent,Path(key).parent,Path("."))):
                child=project_relative(base,ref)
                if child in used:
                    break
                if child and get_source(child):
                    used.add(child)
                    work.append((child,iter(cache[child][2])))
                    break
        elif action=="graphicspath":
            folders=[p for d in re.findall(r"\{([^{}]+)\}",value) if (p:=literal_path(d))][:20]
        elif action=="DeclareGraphicsExtensions":
            extensions=tuple(v.strip() for v in value.split(",") if v.strip().lower() in FIGURE_MIME)[:12] or GRAPHICS_EXT
        elif action=="begin":
            groups.append({"start":len(figures),"env":value,"source":key,"line":line})
        elif action=="end" and groups:
            group=groups.pop()
            start=group["start"]
            if start==len(figures) and group.get("caption") and group["env"]!="subfigure":
                if len(figures)>=256:
                    partial=True
                    break
                kind="table" if "table" in group["env"] else "inline"
                ident=hashlib.sha256(f"{key}\0{kind}\0{group['line']}".encode()).hexdigest()[:20]
                figures.append({"kind":kind,"id":ident,"source":group["source"],"line":group["line"],"path":""})
            for fig in figures[start:]:
                for k in ("caption","label"):
                    if k in group:
                        fig.setdefault(k,group[k])
        elif action in ("caption","subcaption","label") and groups:
            if action=="label":
                groups[-1]["label"]=value[:128]
            else:
                groups[-1]["caption"]=plain_caption(value)
                if label:=re.search(r"\\label\{([^{}]+)\}",value):
                    groups[-1]["label"]=label[1][:128]
        elif action=="includegraphics":
            if len(figures)>=256 or budget[0]<=0:
                partial=True
                break
            asset=resolve(key,value)
            if not asset:
                continue
            page=re.search(r"(?:^|,)\s*page\s*=\s*(\d{1,5})\b",option)
            page=max(1,int(page[1])) if page else 1
            ident=hashlib.sha256(f"{main}\0{key}\0{value}\0{len(figures)}".encode()).hexdigest()[:20]
            figures.append({**asset,"id":ident,"source":key,"line":line,"page":page})
    return used,figures,partial


def graphic_signature(head,ext):
    return {".pdf":head.startswith(b"%PDF-"),".png":head.startswith(b"\x89PNG\r\n\x1a\n"),
            ".jpeg":head.startswith(b"\xff\xd8\xff"),".jpg":head.startswith(b"\xff\xd8\xff"),
            ".webp":head.startswith(b"RIFF") and head[8:12]==b"WEBP"}.get(ext,False)


def open_figure(root,item,*,strict=False):
    """Only indexed graphics with the appropriate file signature can be served."""
    ext=Path(item["path"]).suffix.lower()
    if item["kind"] not in {"pdf","image"} or ext not in FIGURE_MIME:
        raise Problem(404,"插图不可预览")
    fp=(strict_project_file(root,item["path"]) if strict else
        open_local(root,item["path"],allowed=FIGURE_MIME))
    try:
        if not graphic_signature(fp.read(16),ext):
            raise Problem(415,"插图内容与格式不匹配")
        fp.seek(0)
        return fp,FIGURE_MIME[ext]
    except BaseException:
        fp.close()
        raise


@dataclasses.dataclass(frozen=True)
class Paper:
    """One manuscript and an optional explicit output path, relative to this project."""
    main: str
    pdf: str = ""


def version(st):
    return f"{st.st_ino:x}-{st.st_mtime_ns:x}-{st.st_ctime_ns:x}-{st.st_size:x}"


def file_info(root, rel):
    p = safe(root, rel)
    if not p or p.suffix.lower() != Path(rel).suffix.lower():
        return None
    try:
        st = p.stat()
        if stat.S_ISREG(st.st_mode):
            return {"path": rel, "mtime": int(st.st_mtime), "ns": st.st_mtime_ns,
                    "size": st.st_size, "v": version(st)}
    except OSError:
        pass
    return None


# Word is an optional caption/illustration source for an explicitly selected PDF.
# Nothing is extracted to disk. Only in-document, embedded pictures are eligible.
WORD_LIMIT = 16 * 1024**2
WORD_ERRORS = (ET.ParseError, OSError, KeyError, ValueError, RuntimeError, OverflowError,
               zipfile.BadZipFile, EOFError, zlib.error, Problem)


@contextlib.contextmanager
def word_package(root, doc, expected):
    with open_local(root,doc,allowed={".docx"}) as src:
        st=os.fstat(src.fileno())
        if version(st)!=expected:
            raise Problem(412,"文档正在更新")
        if st.st_size>256*1024**2 or src.read(4)!=b"PK\x03\x04":
            raise ValueError("Word 文件过大或格式异常")
        # Limit the central directory before ZipFile allocates one object per entry.
        src.seek(max(0,st.st_size-65557))
        tail=src.read(65557)
        pos=tail.rfind(b"PK\x05\x06")
        if pos<0 or len(tail)-pos<22 or (pos>=20 and tail[pos-20:pos-16]==b"PK\x06\x07"):
            raise ValueError("Word 压缩目录不完整")
        count,length=struct.unpack_from("<HI",tail,pos+10)
        if count>4096 or length>2*1024**2:
            raise ValueError("Word 压缩目录过大")
        with zipfile.ZipFile(src) as z:
            entries=z.infolist()
            if len(entries)>4096 or len({e.filename for e in entries})!=len(entries):
                raise ValueError("Word 附件过多或重名")
            yield z
        if version(os.fstat(src.fileno()))!=expected:
            raise Problem(412,"文档正在更新")


def word_bytes(z, path, limit=WORD_LIMIT):
    info=z.getinfo(path)
    if info.file_size>limit or info.compress_type not in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED):
        raise ValueError("Word 内容超过预览限制")
    with z.open(info) as stream:
        data=stream.read(limit+1)
    if len(data)!=info.file_size:
        raise ValueError("Word 写入未完成")
    return data


def word_xml(z, path):
    data=word_bytes(z,path,12*1024**2).decode("utf-8-sig")
    if "<!DOCTYPE" in data or "<!ENTITY" in data or "\x00" in data:
        raise ValueError("不支持此 XML")
    return ET.fromstring(data)


def word_figures(root, doc, expected):
    w="{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    r="{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    drawing="{http://schemas.openxmlformats.org/drawingml/2006/main}"
    with word_package(root,doc,expected) as z:
        rels=word_xml(z,"word/_rels/document.xml.rels") if "word/_rels/document.xml.rels" in z.NameToInfo else ()
        media={a.get("Id"):"word/"+a.get("Target") for a in rels if
               a.get("TargetMode","Internal")=="Internal" and a.get("Type","").endswith("/image")
               and re.fullmatch(r"media/[\w.-]+\.(?:png|jpe?g)",a.get("Target",""),re.I)}
        body=word_xml(z,"word/document.xml").find(w+"body")
        if body is None:
            raise ValueError("缺少 Word 正文")
        stamp=int(time.mktime(z.getinfo("word/document.xml").date_time+(0,0,-1)))
        figures,labels=[],set()
        partial=False
        pending=None
        for para in body.findall(w+"p"):
            blip=para.find(".//"+drawing+"blip")
            if blip is not None:
                pending=media.get(blip.get(r+"embed"))
            style=para.find(w+"pPr/"+w+"pStyle")
            if style is None or style.get(w+"val","").casefold() not in ("caption","题注"):
                continue
            title=" ".join("".join(v.text or "" for v in para.iter(w+"t")).split())[:650]
            match=re.match(r"^(Figure|Fig\.?|Table|图|表)\s*(\d{1,5})(?!\d)",title,re.I)
            if not match:
                continue
            if len(figures)>=256:
                partial=True
                break
            table=match[1].lower() in ("table","表")
            label=match[1]+" "+match[2]
            unique=label if label not in labels else label+"-"+str(len(figures))
            labels.add(label)
            ident=hashlib.sha256((doc+"\0"+unique).encode()).hexdigest()[:20]
            item={"path":"","id":ident,"label":label,"caption":title,"kind":"table" if table else "inline"}
            if not table and pending:
                member=z.NameToInfo.get(pending)
                if member and 0 < member.file_size <= WORD_LIMIT:
                    ext=Path(pending).suffix.lower()
                    v=hashlib.sha256((expected+"\0"+pending).encode()).hexdigest()[:28]
                    item.update(kind="image",path=f"Figure-{int(match[2]):02d}"+ext,
                                size=member.file_size,mtime=stamp,ns=stamp*10**9,v=v,
                                _word=(doc,expected,pending))
                else:
                    partial=True
                pending=None
            figures.append(item)
    return figures,stamp*10**9,partial


def word_picture(root, item):
    doc,expected,member=item["_word"]
    try:
        with word_package(root,doc,expected) as z:
            data=word_bytes(z,member)
    except Problem:
        raise
    except WORD_ERRORS as e:
        raise Problem(415,"暂时无法读取 Word 插图") from e
    ext=Path(member).suffix.lower()
    if not data.startswith(b"\x89PNG\r\n\x1a\n" if ext==".png" else b"\xff\xd8\xff"):
        raise Problem(415,"Word 插图格式不匹配")
    return data,FIGURE_MIME[ext]


def discover_word(root,paper,cache,watched):
    data=discover(root,paper=Paper("",paper.pdf),watched=watched)
    info=file_info(root,paper.main)
    if watched is not None:
        watched[paper.main]=info and info["v"]
    if info:
        cache={} if cache is None else cache
        if cache.get("word")!=info["v"]:
            try:
                cache["contents"]=word_figures(root,paper.main,info["v"])
            except WORD_ERRORS:
                cache["contents"]=([],info["ns"],True)
            cache["word"]=info["v"]
        figures,stamp,partial=cache["contents"]
        pdf=next(iter(data["pdfs"]),None)
        data["mains"]=[{**info,"pdf":pdf and paper.pdf,"pdf_v":pdf and pdf["v"],"input_ns":stamp,
                        "figures":figures,"stale":bool(pdf and stamp>pdf["ns"]),"partialFigures":partial}]
    return data


def discover(root: Path, *, cache=None, directories=None, limit=None, pinned=(),
             paper=None, watched=None) -> dict:
    """One bounded index pass. In preview mode, follow just the selected paper."""
    root = root.absolute()
    if paper and paper.main.lower().endswith(".docx"):
        return discover_word(root,paper,cache,watched)
    mains, pdfs, docs, sources = [], [], [], []
    seen, by_name, direct, tex = set(), {}, {}, {}
    budget = [SCAN_LIMIT if limit is None else limit]
    lookups = [SCAN_LIMIT]
    cache = cache if cache is not None else {}

    def add(rel):
        if not rel or rel in seen:
            return
        seen.add(rel)
        ext = Path(rel).suffix.lower()
        if ext not in TEXT and ext != ".pdf":
            return
        item = file_info(root, rel)
        if watched is not None and paper and not item:
            watched[rel]=None
        if not item:
            return
        if ext == ".tex":
            sources.append(item)
            tex[rel]=item
            prev = cache.get(rel)
            if prev is None or prev[0] != item["v"]:
                cache[rel] = (item["v"], *inspect_tex(root,rel))
            if cache[rel][1] and (not paper or paper.main==rel):
                mains.append(item.copy())
        elif ext == ".pdf":
            pdfs.append(item)
            direct[rel] = item
            stem = Path(rel).stem
            if (stem not in by_name or
                    (item["ns"], rel) > (by_name[stem]["ns"], by_name[stem]["path"])):
                by_name[stem] = item
        else:
            docs.append(item)

    def source(rel):
        if paper and rel not in seen and budget[0]>0:
            budget[0]-=1
            add(rel)
        return rel in tex

    if paper:
        add(paper.main)
        if paper.pdf:
            add(paper.pdf)
        elif paper.main:
            same=Path(paper.main).with_suffix(".pdf")
            add(same.as_posix())
            if not pdfs:
                # A first build can appear later. Observe directories, not every data file.
                for path in walk(root,budget=budget,directories=directories):
                    if path.name==same.name:
                        add(path.relative_to(root).as_posix())
    else:
        for rel in pinned:
            add(rel)
        for p in walk(root, budget=budget, directories=directories):
            add(p.relative_to(root).as_posix())
    declared = {Path(x["path"]).with_suffix(".pdf").as_posix() for x in mains}
    for item in mains:
        p = Path(item["path"])
        same = p.with_suffix(".pdf").as_posix()
        if not paper and same not in direct and budget[0] < 0:
            add(same)
        pdf = direct.get(paper.pdf) if paper and paper.pdf else direct.get(same) or by_name.get(p.stem)
        used,figures,limited = paper_inputs(root,item["path"],cache,source,watched,lookups)
        modified = max(tex[n]["ns"] for n in used)
        modified = max([modified]+[fig.get("ns",0) for fig in figures])
        if limited:
            item["partialFigures"]=True
        if paper and not paper.pdf and pdf and pdf["path"]!=same:
            # Never silently share a sibling manuscript, a figure or an arbitrary duplicate.
            sibling=Path(pdf["path"]).with_suffix(".tex").as_posix()
            if watched is not None:
                watched[sibling]=(file_info(root,sibling) or {}).get("v")
            if (len(pdfs)>1 or any(f["path"]==pdf["path"] for f in figures) or
                    is_main_tex(root/sibling,root)):
                item["ambiguous"]=True
                pdf=None
        item.update(pdf=pdf["path"] if pdf else None,pdf_v=pdf["v"] if pdf else None,
                    stale=bool(pdf and pdf["ns"] < modified),input_ns=modified,figures=figures)
        if pdf and pdf["path"]!=same and pdf["path"] in declared:
            item["ambiguous"] = True
    if paper and paper.main:
        selected={m["pdf"] for m in mains}
        if watched is not None:
            for x in pdfs:
                if x["path"] not in selected:
                    watched[x["path"]]=x["v"]
        pdfs=[x for x in pdfs if x["path"] in selected]
    pending=False
    if paper and pdfs:
        output=pdfs[0]
        try:
            with open_local(root,output["path"],allowed={".pdf"}) as stream:
                st=os.fstat(stream.fileno())
                pending=version(st)!=output["v"] or not valid_external_pdf(stream,st.st_size)
        except (OSError,Problem):
            pending=True
        if pending:
            if watched is not None:
                watched[output["path"]]=output["v"]
            pdfs=[]
            for m in mains:
                m.update(pdf=None,pdf_v=None,stale=False)
    for key in cache.keys() - set(tex):
        del cache[key]

    def ordered(seq):
        return sorted(seq, key=lambda x: (-x["ns"], x["path"]))
    return {"mains": ordered(mains), "pdfs": ordered(pdfs), "docs": ordered(docs),
            "sources": ordered(sources), "partial": budget[0] < 0,
            **({"pendingPdf":pending} if paper else {})}


class Index:
    """Readers get the last complete generation, never a partial scan or a scan lock."""
    def __init__(self, root, pinned=(), config=None, paper=None):
        self.paper = paper
        self.watched = {}
        self.root = root
        self.config = config
        self.pinned = pinned
        self.cache = {}
        self.dirs = {}
        self.dirty = threading.Event()
        self.dirty.set()
        self.lock = threading.Lock()
        self.data = {"mains": [], "pdfs": [], "docs": [], "sources": [], "scanning": True}
        self.rev = 0
        self.mains = set()

    def stale(self):
        if self.dirty.is_set():
            return True
        try:
            if any(p.resolve()!=p or p.stat().st_mtime_ns != m for p, m in self.dirs.items()):
                return True
            if any((file_info(self.root, path) or {}).get("v") != v for path,v in self.watched.items()):
                return True
            return any((file_info(self.root, x["path"]) or {}).get("v") != x["v"]
                       for k in ("pdfs", "docs", "sources") for x in self.data[k])
        except (OSError, RuntimeError):
            return True

    def update(self):
        if not self.lock.acquire(False):
            return
        try:
            if not self.stale():
                return
            self.dirty.clear()
            dirs,watched = {},{}
            data = discover(self.root, cache=self.cache, directories=dirs, pinned=self.pinned,
                            paper=self.paper,watched=watched)
            self.dirs,self.watched = dirs,watched
            if self.config and not self.paper:
                if self.config.main:
                    data["mains"] = [m for m in data["mains"] if m["path"]==self.config.main]
                if self.config.output_dir:
                    pdfs = {item["path"]:item for item in data["pdfs"]}
                    for m in data["mains"]:
                        preferred = pdfs.get(self.config.output(m["path"]))
                        if preferred:
                            m.update(pdf=preferred["path"],pdf_v=preferred["v"],
                                     stale=preferred["ns"]<m["input_ns"],ambiguous=False)
            if data != self.data:
                self.mains = {m["path"] for m in data["mains"]}
                self.data = data
                self.rev += 1
        finally:
            self.lock.release()


# -------- Build configuration and diagnostic parser --------

ENGINES = {"auto", "pdflatex", "xelatex", "latexmk", "latexmk-xelatex"}
EXTRA_OPTIONS = re.compile(
    r"-(?:synctex=-?[01]|file-line-error|halt-on-error|recorder|interaction=(?:nonstopmode|batchmode)"
    r"|draftmode|8bit|translate-file=cp[0-9a-z]+|no-shell-escape)\Z")
INPUT_EXTS = TEXT | {".eps",".png",".jpg",".jpeg",".pdf",".svg",".dat",".tikz",".pgf",
                     ".def",".cfg",".clo",".dtx",".fd",".bbx",".cbx",".lbx",".map",".enc",
                     ".ttf",".otf",".tfm",".pfb",".gnuplot",".tikzstyles",".ist",".lua"}


def config_file(root, name):
    try:
        with open_local(root, name, internal=True) as stream:
            raw = stream.read(65537)
    except Problem as e:
        if not os.path.lexists(root / name):
            return {}
        raise ValueError(f"不能读取配置 {name}") from e
    if len(raw) > 65536:
        raise ValueError(f"{name} 超过 64 KiB")
    return tomllib.loads(raw.decode("utf-8"))


@dataclasses.dataclass(frozen=True)
class BuildConfig:
    main: str = ""
    engine: str = "auto"
    extra_args: tuple = ()
    output_dir: str = ""

    @classmethod
    def load(cls, root, args):
        raw = config_file(root, ".texview.toml")
        options = raw.get("build", raw)
        if not isinstance(options, dict):
            raise ValueError(".texview.toml 中的 build 应为配置表")
        def opt(key, default):
            flag = getattr(args, key, None)
            return flag if flag is not None else options.get(key, default)
        main = opt("main", "")
        engine = opt("engine", "auto")
        extra = opt("extra_args", options.get("args", []))
        output = opt("output_dir", "")
        if not all(isinstance(s, str) for s in (engine, main, output)) or engine not in ENGINES:
            raise ValueError("请检查 engine、main、output_dir 的取值")
        if main and (not main.endswith(".tex") or not safe(root, main)):
            raise ValueError("主稿应为项目内的相对 .tex 路径")
        if output and output != "." and safe(root, output) != root / output:
            raise ValueError("输出目录必须是项目内的真实目录")
        if not isinstance(extra, list) or not all(isinstance(a, str) and EXTRA_OPTIONS.fullmatch(a) for a in extra):
            raise ValueError("额外编译参数不在允许列表中")
        return cls(main, engine, tuple(extra), output)

    def output(self, rel):
        pdf = Path(rel).with_suffix(".pdf")
        return (Path(self.output_dir) / pdf.name if self.output_dir else pdf).as_posix()


def pick_engine(tex: Path, config=None, out=None) -> list[str]:
    config = config or BuildConfig()
    with tex.open("r", errors="ignore") as f:
        txt = f.read(65536)
    cjk = bool(re.search(r"ctex|xeCJK|fontspec|TeX\s+program\s*=\s*xelatex", txt, re.I))
    if config.engine in ("xelatex", "latexmk-xelatex"):
        cjk = True
    elif config.engine == "pdflatex":
        cjk = False
    mk = config.engine.startswith("latexmk") or (config.engine == "auto" and shutil.which("latexmk"))
    if mk:
        command = ["latexmk", "-norc", "-xelatex" if cjk else "-pdf"]
    else:
        command = ["xelatex" if cjk else "pdflatex"]
    command += ["-interaction=nonstopmode", "-file-line-error", "-halt-on-error",
                "-no-shell-escape", "-recorder", *config.extra_args]
    if out:
        command.append(("-outdir=" if mk else "-output-directory=") + str(out))
    return [*command, "./" + tex.name]


LOCATION = re.compile(r"^(.*?\.(?:tex|sty|cls|ltx|bib)):(\d+):\s*(.+)$", re.I)
LINE = re.compile(r"(?:on (?:input )?line|lines?|at line)\s+(\d+)", re.I)


def parse_log(log, main="main.tex"):
    """Normalize engine output and file-line-error records without emitting HTML."""
    records, seen = [], set()
    lines = log.splitlines()
    source = main
    stack = []
    continued = 0
    for i, raw in enumerate(lines):
        if i < continued:
            continue
        line = raw.strip()[:2500]
        if not line:
            continue
        if re.search(r"(?:Error|Warning):", line, re.I):
            # LaTeX packages wrap messages across lines prefixed with the package name.
            for j in range(i+1, min(i+12,len(lines))):
                follow = re.match(r"^\s*\((?:fontspec|xeCJK|natbib|biblatex|hyperref|LaTeX|Font)\)\s*(.+)$",
                                  lines[j], re.I)
                if not follow:
                    break
                line = (line + " " + follow[1].strip())[:2500]
                continued = j+1
        location = LOCATION.match(line)
        # TeX logs enter and leave input files in parentheses.
        if line.startswith(")"):
            for _ in range(len(line) - len(line.lstrip(")"))):
                if stack:
                    source = stack.pop()
        for name in re.findall(r'\("?(?:\./)?([^()"\n]+?\.(?:tex|sty|cls))(?=["\s)]|$)', line):
            if not name.startswith("/"):
                stack.append(source)
                source = name
        file, num = source, None
        if location:
            file, num, line = location.groups()
            num = int(num[:8])
        else:
            found = LINE.search(line)
            if found:
                num = int(found[1][:8])
        lower = line.lower()
        if lower.startswith("==> fatal error") and records:
            continue
        if "overfull \\" in lower:
            category = "Overfull"
        elif "underfull \\" in lower:
            category = "Underfull"
        elif (("citation" in lower or "citekey" in lower or "bibtex" in lower)
              and re.search(r"undefined|not found|missing|didn.t find|not in", lower)):
            category = "missing citation"
        elif ("reference" in lower or "ref " in lower) and "undefined" in lower:
            category = "undefined reference"
        elif (("font" in lower and re.search(r"not found|cannot be found|not loadable|not available|missing|not contain|could not be found|does not exist|not installed|unavailable|font shape .*undefined",lower))
              or lower.startswith("missing character:")):
            category = "missing font"
        elif (line.startswith("!") or location or " error:" in lower or
              lower.startswith(("emergency stop", "fatal error"))):
            category = "Error"
        elif re.match(r"^(?:LaTeX|Package |Class |pdfTeX |LuaTeX |LaTeX Font ).*Warning",line):
            category = "Warning"
        else:
            continue
        if num is None and (category in {"Error","missing font"}):
            for follow in lines[i+1:i+14]:
                number = re.match(r"\s*l\.(\d+)",follow)
                if number:
                    num = int(number[1][:8])
                    break
        file = file.removeprefix("./")
        try:
            relative_parts(file)
        except Problem:
            file = main
        key = (category,file,num,line.lstrip("! "))
        if key not in seen:
            seen.add(key)
            records.append({"kind":category,"file":file,"line":num,"message":line})
        if len(records) >= 1000:
            break
    return records



# -------- Bounded, supervised execution for explicitly authorised commands --------

def restrict_filesystem(read, write, executables):
    """Landlock is applied in a separate, single-threaded child, never the HTTP process.

    ABI 3 covers truncation as well as file creation. The calling environment
    supplies only copied project inputs, scratch space and trusted runtime files.
    """
    if sys.platform != "linux" or platform.machine() not in {"x86_64", "aarch64", "riscv64"}:
        raise RuntimeError("编译隔离需要支持 Landlock 的 Linux 环境")
    libc = ctypes.CDLL(None, use_errno=True)

    def call(n, *args):
        code = libc.syscall(n, *args)
        if code < 0:
            raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()))
        return code

    class Rules(ctypes.Structure):
        _fields_ = [("fs", ctypes.c_uint64), ("network", ctypes.c_uint64)]

    class Beneath(ctypes.Structure):
        _layout_ = "ms"
        _pack_ = 1
        _fields_ = [("access", ctypes.c_uint64), ("parent", ctypes.c_int32)]

    create, add, enforce = 444, 445, 446
    abi = call(create, 0, 0, 1)
    if abi < 3:
        raise RuntimeError("Landlock ABI 需要 3 或更新版本")
    rules = Rules((1 << 15) - 1, 3 if abi >= 4 else 0)
    ruleset = call(create, ctypes.byref(rules), 16 if abi >= 4 else 8, 0)
    execute, read_file, read_dir = 1, 4, 8
    # Scratch files may be renamed and removed; links, devices and sockets are denied.
    rw = read_file | read_dir | 2 | 16 | 32 | 128 | 256 | 8192 | 16384

    def grant(path, access):
        try:
            fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
        except FileNotFoundError:
            return
        try:
            if not stat.S_ISDIR(os.fstat(fd).st_mode):
                access &= execute | 2 | read_file | 16384
            entry = Beneath(access, fd)
            call(add, ruleset, 1, ctypes.byref(entry), 0)
        finally:
            os.close(fd)
    try:
        for path in read:
            grant(path, read_file | read_dir)
        for path in write:
            grant(path, rw)
        for path in executables:
            grant(path, execute | read_file)
        grant("/dev/null", 2 | read_file | 16384)
        if libc.prctl(38, 1, 0, 0, 0):  # PR_SET_NO_NEW_PRIVS
            raise OSError(ctypes.get_errno(), "no_new_privs")
        call(enforce, ruleset, 0)
    finally:
        os.close(ruleset)


def isolated_child():
    try:
        spec = json.loads(sys.argv[2])
        resource.setrlimit(resource.RLIMIT_CORE, (0,0))
        resource.setrlimit(resource.RLIMIT_FSIZE, (512 << 20, 512 << 20))
        restrict_filesystem(spec["read"], spec["write"], spec["exec"])
        os.execv(spec["command"][0], spec["command"])
    except (RuntimeError, ValueError, OSError) as e:
        print(f"texview: 无法在隔离环境中执行命令 · {e}", file=sys.stderr)
        return 126


def runtime_paths(command, source, output=None):
    """No home directory, shell startup files or project-specific executable paths."""
    binary = shutil.which(command[0])
    if not binary:
        raise Problem(409, f"未安装 {command[0]}，请检查 PATH")
    binary = Path(binary).absolute()
    read = [str(source), "/usr/lib", "/usr/lib64", "/lib", "/lib64", "/usr/share/locale",
            "/etc/ld.so.cache", "/etc/localtime", "/usr/share/zoneinfo", "/dev/urandom"]
    executables = [str(binary)]
    # The ELF interpreter must be executable. The libraries themselves only need read access.
    for root in ("/lib","/lib64","/usr/lib","/usr/lib64"):
        for pattern in ("ld-linux*.so.*", "*-linux-gnu/ld-linux*.so.*"):
            executables.extend(str(p) for p in Path(root).glob(pattern))
    env = {"LANG":"C.UTF-8", "LC_ALL":"C.UTF-8", "HOME":str(output or "/nonexistent"),
           "PATH":os.pathsep.join(dict.fromkeys([str(binary.parent),"/usr/local/bin","/usr/bin","/bin"]))}
    if command[0] == "git":
        env.update(GIT_OPTIONAL_LOCKS="0", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null",
                   GIT_NO_REPLACE_OBJECTS="1", GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1",
                   GIT_LITERAL_PATHSPECS="1", GIT_PAGER="cat")
    else:
        read += ["/etc/texmf", "/var/lib/texmf", "/usr/share/texmf", "/usr/share/texlive",
                 "/usr/local/share/texmf", "/etc/fonts", "/etc/papersize", "/usr/share/fontconfig",
                 "/usr/share/fonts", "/usr/local/share/fonts", "/var/cache/fontconfig",
                 "/etc/perl", "/usr/share/perl", "/usr/share/perl5", "/usr/share/libpaper"]
        allowed = ("latexmk", "pdflatex", "xelatex", "bibtex", "bibtex8", "biber", "dvipdfmx",
                   "xdvipdfmx", "kpsewhich", "makeindex", "sh", "perl", "env", "texlua")
        # Respect discovery order even when latexmk, Perl and TeX come from separate installations.
        bin_dirs = {str(binary.parent),"/usr/bin","/bin"}
        for tool in allowed:
            found = shutil.which(tool)
            if not found:
                continue
            p = Path(found).absolute()
            executables.append(str(p))
            bin_dirs.add(str(p.parent))
            # TeX Live standalone installations have bin/<arch>/ and sibling texmf trees.
            if p.parent.parent.name == "bin":
                tl = p.parent.parent.parent
                if (tl/"texmf-dist").is_dir():
                    read.extend(str(tl/n) for n in ("texmf-dist","texmf-var","texmf-config",
                                                    "texmf-local","texmf.cnf","texmfcnf.lua"))
                    read.append(str(p.parent))
        original = os.environ.get("PATH",os.defpath).split(os.pathsep)
        env["PATH"] = os.pathsep.join(dict.fromkeys(d for d in [*original,*sorted(bin_dirs)] if d in bin_dirs))
        if output:
            env.update(TMPDIR=str(output), TEXMFVAR=str(output/"var"), TEXMFCONFIG=str(output/"config"),
                       TEXMFHOME=str(output/"local"), XDG_CACHE_HOME=str(output/"cache"),
                       TEXMFOUTPUT=str(output), openin_any="p", openout_any="p", shell_escape="f")
    spec = {"command":[str(binary),*command[1:]], "read":sorted(set(read)),
            "exec":sorted(set(executables)), "write":[str(output)] if output else []}
    return spec,env


def terminate_group(proc):
    """Operate only on the new session created by run_tool."""
    with contextlib.suppress(ProcessLookupError):
        os.killpg(proc.pid, signal.SIGTERM)
    try:
        proc.wait(timeout=.7)
    except subprocess.TimeoutExpired:
        pass
    with contextlib.suppress(ProcessLookupError):
        os.killpg(proc.pid, signal.SIGKILL)
    proc.wait()


def run_tool(command, *, cwd, source, output=None, timeout=20, stop=None, emit=None,
             separate=False, limit=MAX_TEXT):
    spec,env = runtime_paths(command,source,output)
    proc = subprocess.Popen([sys.executable, "-I", "-B", "-S", str(Path(__file__).resolve()),
                             "_isolated",json.dumps(spec)], cwd=cwd, env=env,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE if separate else subprocess.STDOUT,
                            start_new_session=True, bufsize=0)
    deadline = time.monotonic()+timeout
    stdout = bytearray()
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    try:
        with selectors.DefaultSelector() as poll:
            poll.register(proc.stdout, selectors.EVENT_READ)
            if separate:
                poll.register(proc.stderr, selectors.EVENT_READ)
            while poll.get_map() or proc.poll() is None:
                if stop and stop.is_set():
                    raise Problem(409, "任务已取消")
                if time.monotonic() >= deadline:
                    raise subprocess.TimeoutExpired(command, timeout)
                for event, _ in poll.select(.1):
                    block = os.read(event.fd, 65536)
                    if not block:
                        poll.unregister(event.fileobj)
                        continue
                    if event.fileobj is proc.stdout and (separate or not emit):
                        if len(stdout)+len(block)>limit:
                            raise Problem(413, "命令输出超过上限")
                        stdout.extend(block)
                    elif emit:
                        emit(decoder.decode(block))
            code = proc.wait()
            if emit:
                emit(decoder.decode(b"",final=True))
            return code, bytes(stdout)
    except BaseException:
        terminate_group(proc)
        raise
    finally:
        proc.stdout.close()
        if proc.stderr:
            proc.stderr.close()



# -------- Version store and compiler --------

HISTORY = ".texview/history"
MAX_INPUT_SIZE = 512 * 1024 * 1024
MAX_LOG = 512 * 1024


def publish(root, rel, content, *, internal=False):
    """Write to a random sibling and rename via the pinned parent fd."""
    parts = relative_parts(rel, internal=internal)
    name = parts[-1]
    if not internal and Path(name).suffix.lower() != ".pdf":
        raise Problem(400, "只允许发布 PDF")
    with directory_fd(root, parts[:-1], create=True) as parent:
        try:
            existing = os.stat(name, dir_fd=parent, follow_symlinks=False)
            if not stat.S_ISREG(existing.st_mode) or internal:
                raise Problem(409, "发布目标无效或已存在")
        except FileNotFoundError:
            pass
        tmp = ".texview-" + secrets.token_hex(12)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
        try:
            with os.fdopen(fd, "wb") as f:
                if isinstance(content, bytes):
                    f.write(content)
                elif hasattr(content, "read"):
                    shutil.copyfileobj(content, f)
                else:
                    with content.open("rb") as src:
                        shutil.copyfileobj(src, f)
            os.replace(tmp, name, src_dir_fd=parent, dst_dir_fd=parent)
            return version(os.stat(name,dir_fd=parent,follow_symlinks=False))
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(tmp, dir_fd=parent)


def history_stamp(folder):
    st = os.fstat(folder)
    return (st.st_dev,st.st_ino,st.st_mtime_ns)


def history_catalog(p):
    """Reuse immutable entries while new snapshots are published by atomic rename.

    The catalog is only a listing cache. Serving a file still requires a fresh,
    root-confined descriptor and a metadata check in history_ref().
    """
    try:
        with directory_fd(p.root,HISTORY.split("/")) as folder:
            stamp = history_stamp(folder)
            with p.lock:
                if p.catalog[0]==stamp:
                    return p.catalog[1]
                previous = p.catalog[2]
            result,cache = [],{}
            partial = False
            with os.scandir(folder) as entries:
                for idx,entry in enumerate(entries):
                    if idx>=20000:
                        partial = True
                        break
                    if not entry.name.endswith(".pdf"):
                        continue
                    stem = entry.name[:-4]
                    modern = re.fullmatch(r"v[0-9]+-[0-9a-f]{12}",stem)
                    legacy = not modern and re.fullmatch(r"(.+)_\d{8}_\d{6}",stem)
                    if not (modern or legacy):
                        continue
                    try:
                        st = entry.stat(follow_symlinks=False)
                        if not stat.S_ISREG(st.st_mode):
                            continue
                        fingerprint = version(st)
                        if modern:
                            meta_st = os.stat(stem+".json",dir_fd=folder,follow_symlinks=False)
                            if not stat.S_ISREG(meta_st.st_mode) or meta_st.st_size>65536:
                                continue
                            fingerprint += ":"+version(meta_st)
                        prior = previous.get(stem)
                        if prior and prior[0]==fingerprint:
                            item = prior[1]
                        elif modern:
                            with open_local(p.root,f"{HISTORY}/{stem}.json",internal=True) as f:
                                meta = json.loads(f.read(65536))
                            if not isinstance(meta,dict):
                                continue
                            relative_parts(meta.get("main"))
                            item = {key:meta.get(key) for key in
                                    ("t","pages","engine","kind","duration","warnings","source","pdf_v","main","digest")}
                            if any(isinstance(x,(list,dict)) or (isinstance(x,str) and len(x)>4096)
                                   for x in item.values()):
                                continue
                        else:
                            item = {"kind":"legacy","legacy":legacy[1]}
                            with contextlib.suppress(ValueError):
                                item["t"] = datetime.datetime.strptime(stem[-15:],"%Y%m%d_%H%M%S").timestamp()
                        if not prior or prior[0]!=fingerprint:
                            if not isinstance(item.get("t"),(float,int)) or not 0<item["t"]<1e12:
                                item["t"] = st.st_mtime
                            item.update(id=stem,size=st.st_size,v=version(st))
                        result.append(item)
                        cache[stem]=(fingerprint,item)
                    except (Problem,ValueError,OSError,RecursionError,OverflowError):
                        continue
            result.sort(key=lambda x:x["t"],reverse=True)
            if history_stamp(folder)==stamp:
                with p.lock:
                    p.catalog=(stamp,result,cache)
                    p.partial_history=partial
            return result
    except OSError:
        return []


def list_history(p, main):
    if main is None:
        return [x for x in history_catalog(p) if x.get("main")]
    if not main.lower().endswith((".tex",".pdf")) or not safe(p.root,main):
        return []
    legacy = Path(main).stem if not p.paper and main.lower().endswith(".tex") else ""
    return [{k:v for k,v in item.items() if k not in ("main","digest","legacy")}
            for item in history_catalog(p)
            if item.get("main")==main or (legacy and item.get("legacy")==legacy)]


def history_ref(p, main, key):
    if not main.lower().endswith((".tex",".pdf")) or not safe(p.root,main):
        raise Problem(404,"版本不存在")
    prefix = f"{HISTORY}/{key}"
    if re.fullmatch(r"v[0-9]+-[0-9a-f]{12}",key):
        try:
            with open_local(p.root,prefix+".json",internal=True) as f:
                meta=json.loads(f.read(65536))
            if not isinstance(meta,dict) or meta.get("main")!=main:
                raise Problem(404,"版本不存在")
        except (ValueError,RecursionError) as e:
            raise Problem(404,"版本元数据无效") from e
    elif p.paper or not main.lower().endswith(".tex") or not re.fullmatch(re.escape(Path(main).stem)+r"_\d{8}_\d{6}",key):
        raise Problem(404,"版本不存在")
    return prefix


def snapshot(p, main, source, pdf, dependencies, meta):
    key = "v"+str(time.time_ns())+"-"+secrets.token_hex(6)
    prefix = f"{HISTORY}/{key}"
    meta["source"] = bool(p.args.snapshot_source and meta["kind"]=="build")
    meta["main"] = main
    if meta["source"]:
        for item in dependencies | {main}:
            if item.endswith(".tex") and (source/item).is_file():
                publish(p.root, f"{prefix}.src/{item}", source/item, internal=True)
    publish(p.root,prefix+".json",json.dumps(meta,ensure_ascii=False).encode(),internal=True)
    publish(p.root,prefix+".pdf",pdf,internal=True)
    return key



def valid_external_pdf(stream, size):
    """Reject unfinished compiler writes. Full PDF decoding remains a browser task."""
    stream.seek(0)
    if stream.read(5) != b"%PDF-" or size<30:
        return False
    stream.seek(max(0, size-4096))
    trailer = re.search(rb"startxref\s+([0-9]{1,18})\s+%%EOF[\s\0]*$", stream.read())
    if not trailer or int(trailer[1]) >= size:
        return False
    stream.seek(int(trailer[1]))
    return bool(re.match(rb"(?:xref\b|\d+\s+\d+\s+obj\b)", stream.read(80).lstrip()))


def capture_pdf(p, subject, path, expected, stop):
    if not p.args.track_pdf:
        raise Problem(403, "未开启外部 PDF 跟踪")
    def check():
        if stop.is_set() or not p.active:
            raise Problem(409, "已停止跟踪")
        if (file_info(p.root,path) or {}).get("v") != expected:
            raise Problem(409, "文件仍在变化")
    check()
    digest = hashlib.sha256()
    with open_local(p.root,path,allowed={".pdf"}) as original, tempfile.TemporaryFile() as staged:
        stat0 = os.fstat(original.fileno())
        if version(stat0)!=expected or stat0.st_size>MAX_INPUT_SIZE:
            raise Problem(413, "文件已改变或超过快照大小上限")
        while chunk := original.read(512*1024):
            if stop.is_set() or not p.active or staged.tell()+len(chunk)>stat0.st_size:
                raise Problem(409, "文件正在更新或跟踪已结束")
            digest.update(chunk)
            staged.write(chunk)
        if (staged.tell()!=stat0.st_size or version(os.fstat(original.fileno()))!=expected or
                not valid_external_pdf(staged,stat0.st_size)):
            raise Problem(409, "文件尚未写入完整的 PDF")
        check()
        fingerprint = digest.hexdigest()
        # Separate servers can watch the same manuscript. Serialize their final deduplication.
        with directory_fd(p.root,HISTORY.split("/"),create=True) as parent:
            fcntl.flock(parent,fcntl.LOCK_EX|fcntl.LOCK_NB)
            check()
            prior = next((x for x in list_history(p,None)
                          if x.get("main")==subject and x.get("kind")!="revision"),None)
            if prior and prior.get("digest")==fingerprint:
                return prior["id"]
            staged.seek(0)
            return snapshot(p,subject,None,staged,set(),
                            {"kind":"external","t":time.time(),"digest":fingerprint,"pdf_v":expected})


def copy_inputs(p, src, main, stop=None, deadline=None):
    def check():
        if stop and stop.is_set():
            raise Problem(409, "任务已取消")
        if deadline is not None and time.monotonic() >= deadline:
            raise subprocess.TimeoutExpired(["prepare"], p.args.build_timeout)
    budget = [SCAN_LIMIT]
    total = 0
    output = p.config.output(main)
    for path in walk(p.root, budget=budget):
        check()
        rel = path.relative_to(p.root).as_posix()
        if path.suffix.lower() not in INPUT_EXTS or path.suffix.lower()==".log" or rel==output:
            continue
        try:
            f = open_local(p.root, rel, allowed=INPUT_EXTS)
        except Problem:
            if rel==main:
                raise
            continue
        with f:
            if total + os.fstat(f.fileno()).st_size > MAX_INPUT_SIZE:
                raise Problem(413, "项目输入超过 512 MiB，请缩小构建根目录")
            target = src / rel
            target.parent.mkdir(parents=True,exist_ok=True)
            with target.open("xb") as out:
                while chunk := f.read(256*1024):
                    check()
                    total += len(chunk)
                    if total > MAX_INPUT_SIZE:
                        raise Problem(413, "项目输入超过 512 MiB，请缩小构建根目录")
                    out.write(chunk)
    if budget[0] < 0:
        raise Problem(413, "构建目录超过扫描上限，请缩小项目范围")
    if not (src/main).is_file():
        raise Problem(404, "未找到主稿")


def recorded_inputs(src,tex,fls):
    inputs = {tex.relative_to(src).as_posix()}
    if fls.is_file():
        with fls.open(errors="replace") as stream:
            for n,line in enumerate(stream):
                if n>100000:
                    break
                if not line.startswith("INPUT "):
                    continue
                try:
                    item = (tex.parent/line[6:].strip()).resolve().relative_to(src)
                    if item.suffix.lower() in INPUT_EXTS:
                        inputs.add(item.as_posix())
                except (ValueError, OSError):
                    continue
    return inputs


class BuildLog:
    def __init__(self):
        self.lock = threading.Lock()
        self.buf = ""
        self.start = 0

    def append(self, text):
        with self.lock:
            self.buf += text
            if len(self.buf) > MAX_LOG:
                self.start += len(self.buf)-MAX_LOG
                self.buf = self.buf[-MAX_LOG:]

    def tail(self, offset=0):
        with self.lock:
            end = self.start+len(self.buf)
            reset = offset < self.start or offset > end
            return {"log":self.buf if reset else self.buf[offset-self.start:],
                    "offset":end, "reset":reset}


def matching_log(main, files):
    """Consider only same-stem logs indexed beside this manuscript or its PDF."""
    candidates = [main["path"]]
    if main.get("pdf") and not main.get("ambiguous"):
        candidates.append(main["pdf"])
    paths = (Path(item).with_suffix(".log").as_posix() for item in candidates)
    return max((files[x] for x in paths if x in files), default=None, key=lambda item:item["ns"])


def external_log(p, rel):
    index = p.index.data
    main = next((x for x in index["mains"] if x["path"]==rel), None)
    if not main:
        return None
    files = {x["path"]:x for category in ("docs","sources") for x in index[category]}
    match = matching_log(main, files)
    if not match:
        return None
    path = match["path"]
    key = (rel, path, match["v"], p.index.rev)
    with open_local(p.root,path,allowed={".log"}) as f:
        st = os.fstat(f.fileno())
        if version(st)!=match["v"]:
            return None
        with p.lock:
            if key in p.log_cache:
                return p.log_cache[key]
        f.seek(max(0,st.st_size-MAX_LOG))
        raw = f.read(MAX_LOG)
        if version(os.fstat(f.fileno()))!=match["v"]:
            return None
    text = raw.decode("utf-8-sig","replace")
    if st.st_size>MAX_LOG:
        text = "… 仅显示日志末尾 512 KiB …\n" + text
    issues = parse_log(text, rel)
    for issue in issues:
        local = (Path(rel).parent / issue["file"]).as_posix()
        issue["file"] = next((s for s in (local, issue["file"]) if s in files),rel)
    state = {"id":"log-"+match["v"], "status":"external", "external":path,
             "stale":match["ns"]<main["input_ns"],"t":match["mtime"],
             "truncated":st.st_size>MAX_LOG, "diagnostics":issues,
             "warnings":sum(d["kind"]!="Error" for d in issues)}
    stream = BuildLog()
    stream.append(text)
    with p.lock:
        if len(p.log_cache)>=4:
            p.log_cache.pop(next(iter(p.log_cache)))
        p.log_cache[key] = (state,stream)
    return state,stream

def build(p, rel, log, stop, revision=None):
    """Compile a private copy. Only the final, validated PDF is published."""
    started = time.monotonic()
    deadline = started + p.args.build_timeout
    with tempfile.TemporaryDirectory(prefix="texview-build-") as work:
        root = Path(work).resolve()
        src,out = root/"src",root/"out"
        src.mkdir()
        out.mkdir()
        copy_inputs(p,src,rel,stop,deadline)
        tex = src/rel
        if revision:
            prepare_revision(p,rel,revision,src,out,log,stop,deadline)
        cmd = pick_engine(tex, p.config, out)
        log.append(f"texview · {cmd[0]} · {rel}\n")
        code, _ = run_tool(cmd,cwd=tex.parent,source=src,output=out,
                           timeout=deadline-time.monotonic(),stop=stop,emit=log.append)
        pdf = out/tex.with_suffix(".pdf").name
        text = log.tail()["log"]
        diagnostics = parse_log(text,rel)
        # Normalize file-line-error locations relative to the project, not the process cwd.
        for record in diagnostics:
            path = record["file"]
            if path!=rel:
                absolute = (tex.parent/path).resolve()
                if absolute.is_relative_to(src) and absolute.is_file():
                    record["file"] = absolute.relative_to(src).as_posix()
                else:
                    record["file"] = rel
        warnings = sum(d["kind"]!="Error" for d in diagnostics)
        duration = round(time.monotonic()-started,3)
        result = {"status":"failed","diagnostics":diagnostics,"warnings":warnings,
                  "engine":cmd[0],"duration":duration,"t":time.time(),
                  "kind":"revision" if revision else "build"}
        valid = False
        if not code and pdf.is_file() and not pdf.is_symlink() and pdf.stat().st_size>8:
            with pdf.open("rb") as f:
                valid = f.read(5)==b"%PDF-"
                f.seek(max(0,pdf.stat().st_size-2048))
                valid = valid and b"%%EOF" in f.read()
        if not valid:
            result["error"] = f"编译退出码 {code}" if code else "未生成完整的 PDF"
            if not diagnostics:
                diagnostics.append({"kind":"Error","file":rel,"line":None,"message":result["error"]})
            return result
        if stop.is_set():
            raise Problem(409,"构建已取消")
        counts = re.findall(r"Output written on [\s\S]*?\((\d+) pages?\b",text)
        if counts:
            result["pages"] = int(counts[-1])
        deps = recorded_inputs(src,tex,out/tex.with_suffix(".fls").name)
        if revision and revision["b"] not in deps:
            raise Problem(409, "所选右侧文件未参与当前主稿编译，无法生成修订稿")
        result["status"] = "ok"
        meta = {k:v for k,v in result.items() if k!="diagnostics"}
        if not revision:
            target = p.config.output(rel)
            if safe(p.root,target)!=p.root/target:
                raise Problem(400,"拒绝向符号链接或根目录外发布 PDF")
            with p.lock:
                p.dependencies[rel] = deps
            published = publish(p.root,target,pdf)
            meta["pdf_v"] = published
            with pdf.open("rb") as stream:
                meta["digest"] = hashlib.file_digest(stream, "sha256").hexdigest()
        result["version"] = snapshot(p,rel,src,pdf,deps,meta)
        if not revision:
            with p.lock:
                p.archives[rel] = (published,result["version"])
        log.append(f"\ntexview · 完成 · {duration:.2f} s\n")
        return result



# -------- Source versions, Git and structured diffs --------

def git_read(p, *argv):
    if not p.args.allow_git:
        raise Problem(403,"需要 --allow-git")
    dot = p.root/".git"
    if not dot.is_dir() or dot.resolve()!=dot:
        raise Problem(409,"需要位于项目根目录内的 Git 仓库")
    try:
        code,data = run_tool(["git","--no-pager","--git-dir=.git","--work-tree=.",*argv],
                             cwd=p.root,source=dot,timeout=12,separate=True)
    except subprocess.TimeoutExpired as e:
        raise Problem(504,"读取 Git 历史超时") from e
    if code:
        raise Problem(404,"未找到该 Git 版本或文件，或仓库不可读")
    return data.decode("utf-8","replace")


def recent_commits(p, offset):
    if not 0 <= offset <= 10_000_000:
        raise Problem(400,"提交分页无效")
    result = []
    output = git_read(p,"log","-n","51",f"--skip={offset}","--no-show-signature",
                      "--format=%H%x00%ct%x00%s","--all","--")
    for line in output.splitlines():
        fields = line.split("\x00",2)
        if len(fields)==3 and fields[1].isdigit():
            result.append({"id":fields[0],"t":int(fields[1]),"title":fields[2][:240]})
    return {"commits":result[:50],"next":offset+50 if len(result)>50 else None}


def source_text(p, main, ref, path):
    relative_parts(path)
    if ref=="work":
        return read_text(p.root,path)
    if not path.lower().endswith(".tex"):
        raise Problem(400,"历史版本仅支持 .tex 文件")
    if ref.startswith("git:"):
        oid = ref[4:]
        if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?",oid):
            raise Problem(400,"提交 ID 无效")
        return git_read(p,"show","--no-ext-diff","--no-textconv",f"{oid}^{{commit}}:{path}")
    if ref.startswith("snap:"):
        prefix = history_ref(p,main,ref[5:])
        return read_text(p.root,prefix+".src/"+path,internal=True)
    raise Problem(400,"未知的源码版本")


def source_diff(p, main, a, b, left, right):
    old = source_text(p,main,left,a).splitlines()
    new = source_text(p,main,right,b).splitlines()
    if len(old)+len(new)>20000 or len(old)*len(new)>25_000_000:
        raise Problem(413,"文件过大，请按章节选择更小的源文件")
    rows = []
    for kind, x, y, u, v in difflib.SequenceMatcher(None,old,new).get_opcodes():
        for d in range(max(y-x,v-u)):
            i,j = x+d,u+d
            rows.append([i+1 if i<y else None,old[i] if i<y else None,
                         j+1 if j<v else None,new[j] if j<v else None])
    return {"rows":rows,"a":a,"b":b}


def document_start(text):
    """Return the index after a real document opening, skipping commented lines."""
    for hit in re.finditer(r"\\begin\s*\{\s*document\s*\}", text):
        line = text[text.rfind("\n", 0, hit.start()) + 1:hit.start()]
        if not re.search(r"(?<!\\)%", line):
            return hit.end()
    return None


def prepare_revision(p, main, spec, src, out, log, stop, deadline):
    # A chapter lacks a preamble. Wrap it for latexdiff, then put the generated
    # macros and the fragment back into their respective temporary files.
    paths = [spec["a"], spec["b"]]
    if not all(path.endswith(".tex") for path in paths):
        raise Problem(400, "修订稿仅支持 TeX")
    old, new = (source_text(p, main, spec[side], path)
                for side, path in zip(("left", "right"), paths))
    target = src / spec["b"]
    if not target.is_file():
        raise Problem(400, "修订目标应存在于当前项目中")
    fragment = document_start(new) is None
    if fragment != (document_start(old) is None):
        raise Problem(400, "请选择两份主稿或两份章节文件")
    if fragment:
        original = (src / main).read_text(encoding="utf-8-sig")
        start = document_start(original)
        if start is None or target == src / main:
            raise Problem(400, "未找到主稿中的文档起始标记")
    for key, text in (("left", old), ("right", new)):
        if fragment:
            text = original[:start] + "\n" + text + "\n\\end{document}\n"
        (src / (".texview-" + key + ".tex")).write_text(text, encoding="utf-8")
    code, data = run_tool(["latexdiff", "--encoding=utf8", "./.texview-left.tex", "./.texview-right.tex"],
                          cwd=src, source=src, output=out, timeout=deadline-time.monotonic(),
                          stop=stop, emit=log.append, separate=True, limit=MAX_TEXT*3)
    if code or not data.strip():
        raise Problem(409, "latexdiff 未能生成修订稿，请检查日志")
    if fragment:
        marked = data.decode("utf-8")
        end = marked.rfind(r"\end{document}")
        split = document_start(marked)
        if split is None or end < split:
            raise Problem(409, "无法拆分带标注的章节")
        (src / main).write_text(marked[:split] + original[start:], encoding="utf-8")
        target.write_text(marked[split:end], encoding="utf-8")
    else:
        target.write_bytes(data)


@dataclasses.dataclass
class Session:
    role: str
    csrf: str = dataclasses.field(default_factory=lambda: secrets.token_urlsafe(24))
    access: float = dataclasses.field(default_factory=time.monotonic)


class Auth:
    def __init__(self, token, admin, port, organizer=None):
        self.token, self.admin, self.organizer = token, admin, organizer
        self.cookie = f"texview_{port}_{secrets.token_hex(4)}"
        self.sessions, self.tickets = {}, {}
        self.lock = threading.Lock()

    @staticmethod
    def equal(value, expected):
        return bool(expected and value and
                    hmac.compare_digest(str(value).encode(), str(expected).encode()))

    def ticket(self):
        with self.lock:
            self.tickets = {k: v for k, v in self.tickets.items() if v > time.monotonic()}
            if len(self.tickets)>=256:
                del self.tickets[next(iter(self.tickets))]
            key = secrets.token_urlsafe(24)
            self.tickets[key] = time.monotonic() + 60
            return key

    def authenticate(self, headers, qs, password=None):
        """Return (session, new cookie). Never promote a URL credential to admin."""
        role = None
        with self.lock:
            now = time.monotonic()
            if password is not None:
                if self.equal(password, self.admin):
                    role = "admin"
                elif self.equal(password, self.organizer):
                    role = "organizer"
                elif self.equal(password, self.token):
                    role = "read"
                else:
                    return None, None
            elif "ticket" in qs:
                if self.tickets.pop(qs["ticket"][0], 0) <= now:
                    return None, None
                role = "read"
            elif "token" in qs:
                if not self.equal(qs["token"][0], self.token):
                    return None, None
                role = "read"
            else:
                auth = headers.get("Authorization", "")
                if auth.startswith("Bearer "):
                    if self.equal(auth[7:], self.admin):
                        return Session("admin"), None
                    if self.equal(auth[7:], self.token):
                        return Session("read"), None
                    return None, None
                jar = SimpleCookie()
                with contextlib.suppress(CookieError):
                    jar.load(headers.get("Cookie", ""))
                sid = jar[self.cookie].value if self.cookie in jar else ""
                existing = self.sessions.get(sid)
                if existing and now - existing.access < 86400:
                    existing.access = now
                    return existing, None
                if self.token:
                    return None, None
                role = "read"
            return self._issue_locked(role)

    def _issue_locked(self, role):
        if len(self.sessions) >= 512:
            del self.sessions[min(self.sessions, key=lambda k: self.sessions[k].access)]
        sid = secrets.token_urlsafe(32)
        self.sessions[sid] = Session(role)
        return self.sessions[sid], f"{self.cookie}={sid}; Path=/; HttpOnly; SameSite=Strict"

    def switch_library_access(self, current, body):
        """Rotate both the HttpOnly cookie and CSRF token on every role change."""
        role = body.get("role")
        if not self.organizer or role not in ("read", "organizer"):
            raise Problem(403, "此网站不允许切换整理权限")
        if role == "organizer" and not self.equal(body.get("token"), self.organizer):
            raise Problem(403, "整理口令不正确，请重试")
        with self.lock:
            key = next((k for k, session in self.sessions.items() if session is current), None)
            if key is None:
                raise Problem(403, "请在项目库中重新登录")
            del self.sessions[key]
            return self._issue_locked(role)


def choose_paper(root,config,output=None):
    """Resolve one unambiguous target before opening a port. No project writes."""
    if root==Path(root.anchor) or root==Path.home().resolve():
        raise ValueError("请选择具体的论文目录，不能分享根目录或整个主目录")
    main=config.main
    if output is not None:
        if not output.lower().endswith(".pdf") or not safe(root,output):
            raise ValueError("--pdf 应为项目内的 PDF 相对路径")
        if os.path.lexists(root/output) and not file_info(root,output):
            raise ValueError("指定的 PDF 不是项目内的普通文件")
    if main:
        if not is_main_tex(root/main,root):
            raise ValueError("指定的主稿不存在或缺少 \\documentclass，请检查 --main")
    else:
        budget=[SCAN_LIMIT]
        candidates=[]
        auxiliary=[]
        pdfs=[]
        for path in walk(root,budget=budget):
            rel=path.relative_to(root).as_posix()
            if path.suffix.lower()==".tex":
                kind,_=inspect_tex(root,rel)
                if kind:
                    (auxiliary if kind in {"standalone","subfiles"} else candidates).append(rel)
            elif not output and path.suffix.lower()==".pdf" and file_info(root,rel):
                pdfs.append(rel)
        if budget[0]<0:
            raise ValueError("项目较大，请用 --main 指定当前主稿，或选择更小的论文目录")
        candidates=candidates or auxiliary
        if len(candidates)>1:
            names=json.dumps(sorted(candidates)[:12],ensure_ascii=False)
            raise ValueError("发现多份主稿，请为正在编辑的论文指定 --main 相对路径 "+names)
        if candidates:
            main=candidates[0]
        elif not output and len(pdfs)==1:
            output=pdfs[0]
        elif not output:
            raise ValueError("未找到唯一主稿，请指定 --main 或用 --pdf 选择项目中的论文 PDF")
    if main and not output and config.output_dir:
        output=config.output(main)
    return Paper(main,output or "")


def preview_status(project,data=None):
    if data is None:
        data=project.index.data
    main=next(iter(data["mains"]),{})
    pdf=next(iter(data["pdfs"]),{})
    figures=main.get("figures",[])
    status=("scanning" if data.get("scanning") else "ambiguous" if main.get("ambiguous")
            else "pending" if data.get("pendingPdf") else "missing" if not pdf
            else "stale" if main.get("stale") else "ready")
    return {"project":project.name,"main":project.paper.main or None,"pdf":pdf.get("path"),
            "updated":pdf.get("mtime"),"status":status,"figures":sum(f["kind"]!="table" for f in figures),
            "tables":sum(f["kind"]=="table" for f in figures),
            "missing_figures":sum(f["kind"]=="missing" for f in figures),
            "partial_figures":bool(main.get("partialFigures"))}

class Project:
    def __init__(self, name, root, args, *, selected=None):
        self.name, self.root, self.args = name, root, args
        self.discovered = False
        self.config = BuildConfig() if selected else BuildConfig.load(root,args)
        pinned = (self.config.main,) if self.config.main else ()
        self.paper = choose_paper(root,self.config,args.pdf) if args.cmd=="preview" else selected
        self.index = Index(root,pinned,self.config,self.paper)
        self.lock = threading.RLock()
        self.builds = {}
        self.logs = {}
        self.log_cache = {}
        self.rev = 0
        self.dependencies = {}
        self.archives = {}
        self.tracked = {}
        self.catalog = (None,[],{})
        self.partial_history = False
        self.history_seen = False
        self.uid = hashlib.sha256(os.fsencode(root)).hexdigest()[:24]
        self.seen = {}
        self.active = True

    def restore_archives(self):
        """Read associations after a restart or an update from another instance."""
        try:
            with directory_fd(self.root,HISTORY.split("/")) as folder:
                stamp = history_stamp(folder)
        except OSError:
            stamp = None
        if stamp == self.history_seen:
            return
        known = {}
        for item in list_history(self,None) if stamp is not None else ():
            subject = item.get("main")
            if (isinstance(subject,str) and isinstance(item.get("pdf_v"),str)
                    and item.get("kind")!="revision"):
                known.setdefault(subject,(item["pdf_v"],item["id"]))
        with self.lock:
            for subject, pair in self.archives.items():
                # Rewriting an identical external PDF can reuse its old immutable snapshot.
                if subject in known and known[subject][1]==pair[1]:
                    known[subject] = pair
            if self.history_seen is not False or known:
                self.rev += 1
            self.history_seen = stamp
            self.archives = known

    def observe_pdfs(self, jobs):
        data = self.index.data
        if data.get("scanning") or not self.active or not self.args.track_pdf:
            return
        candidates = {m["path"]:(m["pdf"],m["pdf_v"]) for m in data["mains"]
                      if m["pdf"] and not m.get("ambiguous")}
        if not data["mains"] and not self.config.main and not data.get("partial"):
            candidates = {x["path"]:(x["path"],x["v"]) for x in data["pdfs"]}
        with self.lock:
            for key in self.tracked.keys()-candidates.keys():
                del self.tracked[key]
            for subject,(path,v) in candidates.items():
                previous = self.tracked.get(subject)
                if self.archives.get(subject,(None,))[0]==v:
                    result = (v,"ready")
                elif not previous or previous[0]!=v:
                    result = (v,"waiting")
                elif previous[1]=="waiting":
                    try:
                        jobs.put_nowait((self,subject,path,v))
                    except queue.Full:
                        break
                    result = (v,"saving")
                else:
                    continue
                if result!=previous:
                    self.tracked[subject]=result
                    self.rev+=1

    def check_main(self, rel):
        if not isinstance(rel,str) or rel not in self.index.mains:
            raise Problem(400,"只能构建已发现的主稿")
        if not safe(self.root,rel):
            raise Problem(404,"主稿不存在")
        if self.config.output_dir:
            if sum(self.config.output(m["path"])==self.config.output(rel)
                   for m in self.index.data["mains"])>1:
                raise Problem(409,"不同主稿输出路径冲突，请单独指定 main")

    def set_build(self, rel, state, log=None):
        with self.lock:
            self.builds[rel] = state
            if log is not None:
                self.logs[rel] = log
            self.rev += 1

    def changes(self):
        """Track recorded inputs, sharing a single fallback set among unbuilt manuscripts."""
        data = self.index.data
        if data.get("scanning"):
            return []
        all_files = {e["path"]:e for k in ("sources", "docs", "pdfs") for e in data[k]}
        mains = {m["path"] for m in data["mains"]}
        fallback = {path:item["v"] for path,item in all_files.items()
                    if path not in mains and path.endswith((".tex",".sty",".cls",".bib"))}
        bibliography = {path:v for path,v in fallback.items() if path.endswith(".bib")}
        changed = fallback != getattr(self, "fallback", None)
        bib_changed = bibliography != getattr(self, "bibliography", None)
        self.fallback, self.bibliography = fallback, bibliography
        newest = max((all_files[name]["ns"] for name in fallback), default=0)
        result = []
        external = {}
        for m in data["mains"]:
            main = m["path"]
            with self.lock:
                deps = self.dependencies.get(main)
                failed = self.builds.get(main, {}).get("status") in ("failed", "timeout")
            tracked = {}
            for path in deps or ():
                info = all_files.get(path)
                if info is None:
                    if path not in external:
                        external[path] = file_info(self.root, path)
                    info = external[path]
                tracked[path] = info["v"] if info else None
            old = self.seen.get(main)
            if old is None:
                pdf = all_files.get(m["pdf"])
                dirty = not pdf or m["stale"] or m.get("ambiguous") or newest > pdf["ns"]
            else:
                previous, recorded = old
                dirty = m["v"] != previous or bib_changed
                if failed or not recorded:
                    dirty |= changed
                if recorded:
                    dirty |= any(tracked[k] != recorded[k] for k in tracked if k in recorded)
            if dirty:
                result.append(main)
            self.seen[main] = (m["v"], tracked)
        for deleted in self.seen.keys() - mains:
            del self.seen[deleted]
        return result


@dataclasses.dataclass
class Job:
    project: Project
    rel: str
    due: float
    revision: dict | None = None
    stop: threading.Event = dataclasses.field(default_factory=threading.Event)


class BuildScheduler:
    """One active process group and at most one follow-up per canonical main."""
    def __init__(self, app):
        self.app = app
        self.condition = threading.Condition()
        self.pending = {}
        self.running = {}
        self.stopping = False
        self.workers = [threading.Thread(target=self.worker,daemon=True,name=f"texview-build-{n}")
                        for n in range(2)]

    def start(self):
        for worker in self.workers:
            worker.start()

    def submit(self, p, rel, *, auto=False, revision=None):
        p.check_main(rel)
        key = safe(p.root,rel)
        if not key:
            raise Problem(404,"主稿不存在")
        with self.condition:
            if self.stopping or not p.active:
                raise Problem(409,"项目正在关闭")
            if revision and (key in self.pending or key in self.running):
                raise Problem(409,"主稿正在构建，请稍后生成修订稿")
            if not auto and key in self.running:
                return "running"
            if len(self.pending)>=128 and key not in self.pending:
                raise Problem(429,"构建队列已满")
            due = time.monotonic() + (self.app.args.debounce if auto else 0)
            previous = self.pending.get(key)
            if not previous or not previous.revision:
                self.pending[key] = Job(p,rel,due,revision)
            if key not in self.running:
                p.set_build(rel, {"status":"queued","t":time.time(),"warnings":0}, BuildLog())
            self.condition.notify_all()
        return "queued"

    def take(self):
        with self.condition:
            while not self.stopping:
                ready = [(j.due,k) for k,j in self.pending.items() if k not in self.running]
                if ready:
                    due,key = min(ready)
                    delay = due - time.monotonic()
                    if delay<=0:
                        job = self.running[key] = self.pending.pop(key)
                        return key,job
                    self.condition.wait(delay)
                else:
                    self.condition.wait()
        return None

    def worker(self):
        while pair := self.take():
            key,job = pair
            p,rel = job.project,job.rel
            started = time.monotonic()
            log = BuildLog()
            state = {"status":"running","t":time.time(),"warnings":0,"id":secrets.token_hex(6)}
            p.set_build(rel,state,log)
            try:
                p.check_main(rel)
                result = build(p,rel,log,job.stop,job.revision)
            except subprocess.TimeoutExpired:
                result = {"status":"timeout","error":"构建已超时"}
            except Exception as e:
                result = {"status":"cancelled" if job.stop.is_set() else "failed","error":str(e)}
            if "error" in result:
                log.append("\ntexview · "+result["error"]+"\n")
            result.update(id=state["id"],duration=round(time.monotonic()-started,3))
            p.set_build(rel,{**state,**result})
            p.index.dirty.set()
            with self.condition:
                del self.running[key]
                self.condition.notify_all()

    def release(self, p):
        with self.condition:
            p.active = False
            self.pending = {k:j for k,j in self.pending.items() if j.project is not p}
            for j in self.running.values():
                if j.project is p:
                    j.stop.set()
            self.condition.notify_all()

    def close(self):
        with self.condition:
            self.stopping = True
            self.pending.clear()
            for j in self.running.values():
                j.stop.set()
            self.condition.notify_all()
        for worker in self.workers:
            if worker.is_alive():
                worker.join(timeout=5)


# -------- Personal project library, shared by independent writing agents --------

LIBRARY_FILE="library.json"
LIBRARY_LIMIT=300
LIBRARY_COMMANDS=("add","projects","archive","restore","star","unstar","remove")
LIBRARY_BYTES=4*1024**2


def library_title(value):
    if (not isinstance(value,str) or not 1<=len(value.strip())<=120 or
            re.search(r"[\x00-\x1f\x7f\ud800-\udfff]",value)):
        raise Problem(400,"项目名称需要 1 至 120 个可见字符")
    return value.strip()


def library_ids(ids):
    if (not isinstance(ids,list) or not 1<=len(ids)<=LIBRARY_LIMIT or
            not all(isinstance(i,str) and re.fullmatch("[0-9a-f]{20}",i) for i in ids)
            or len(set(ids))!=len(ids)):
        raise Problem(400,"请先选择有效的项目")
    return ids


def root_identity(root):
    if root in (Path(root.anchor),Path.home().resolve()) or not root.is_absolute():
        raise ValueError("请选择具体的论文目录")
    with directory_fd(root) as fd:
        st=os.fstat(fd)
        return [st.st_dev,st.st_ino]


def group_id(row):
    """Stable across edits and registration order, invalidated on root replacement."""
    scope=json.dumps([row["root"],row["identity"]],ensure_ascii=True)
    return hashlib.sha256(("project\0"+scope).encode()).hexdigest()[:20]


def group_link(ident):
    return "/#project="+ident


def project_membership(rows):
    """Group nested publications without granting discovery of their parent directory.

    A registered parent manuscript groups its pinned translations and supplements.
    Explicit directory grants always start distinct projects. Never infer a shared
    parent simply because two sibling projects have similar names.
    """
    roots={}
    grants={}
    for row in rows.values():
        root=Path(row["root"])
        gid=group_id(row)
        roots.setdefault(root,set()).add(gid)
        if row.get("directory"):
            grants[root]=gid
    ids={}
    for ident,row in rows.items():
        gid=group_id(row)
        root=Path(row["root"])
        if root not in grants:
            for ancestor in root.parents:
                if ancestor in grants:
                    gid=grants[ancestor]
                    break
                if ancestor in roots and len(roots[ancestor])==1:
                    gid=next(iter(roots[ancestor]))
        ids[ident]=gid
    return ids


def default_project_title(parent,values):
    if len(values)==1:
        return parent["name"]
    # A shared title from an actual display name is more useful than a generic
    # version directory. Require all outputs to support the same prefix.
    stems=[Path(v["pdf"] or v["main"]).stem.casefold() for v in values]
    for row in values:
        name=re.split(r"[\s(（·|]",row["name"],maxsplit=1)[0]
        if len(name)>=3 and all(s.startswith(name.casefold()) for s in stems):
            return name
    return Path(parent["root"]).name[:120]


def grouped_catalog(rows):
    """Compute the directory layer without rewriting a v1 personal library."""
    members={}
    for ident,gid in project_membership(rows).items():
        members.setdefault(gid,{})[ident]=rows[ident]
    result={}
    for gid,entries in members.items():
        # A child may have been pinned before its parent was added.
        ordered=sorted(entries,key=lambda i:group_id(entries[i])!=gid)
        values=[entries[i] for i in ordered]
        marker=next((ident for ident,row in entries.items() if row.get("directory")),None)
        first=entries[marker] if marker else values[0]
        name=next((row["project_name"] for row in values if row.get("project_name") and group_id(row)==gid),None)
        if not name:
            name=entries[marker]["name"] if marker else default_project_title(first,values)
        if name=="论文简称":
            name=Path(first["pdf"] or first["main"]).stem or Path(first["root"]).name[:120]
        result[gid]={"id":gid,"href":group_link(gid),"name":name,"members":ordered,
                     "directory":marker,"starred":any(v["starred"] for v in values),
                     "archived":all(v["archived"] for v in values),"added":min(v["added"] for v in values)}
    return result



def select_for_library(args):
    """Select an explicit directory grant or pin just one manuscript."""
    path=Path(args.dirs[0]).expanduser().absolute()
    if args.project:
        if path.is_symlink() or not path.is_dir():
            raise ValueError("--project 请选择实际项目目录")
        root=path.resolve(strict=True)
        return {"root":str(root),"identity":root_identity(root),"main":"","pdf":"","directory":True,
                "name":library_title(args.name if args.name is not None else root.name[:120])}
    main,pdf,doc=args.main,args.pdf,args.docx
    if path.is_file():
        if main or doc:
            raise ValueError("直接传入文稿时，无需再指定 --main 或 --docx")
        ext=path.suffix.lower()
        if ext==".tex":
            main=path.name
        elif ext==".docx":
            doc=path.name
        elif ext==".pdf" and not pdf:
            pdf=path.name
        else:
            raise ValueError("请选择一份 .tex、.docx 或 .pdf 文件")
        path=path.parent
    root=path.resolve(strict=True)
    identity=root_identity(root)
    if main and doc:
        raise ValueError("请选择一份 TeX 或 Word 主稿")
    if doc:
        with open_local(root,doc,allowed={".docx"}) as stream:
            if stream.read(4)!=b"PK\x03\x04":
                raise ValueError("Word 文稿格式异常")
        pdf=pdf or Path(doc).with_suffix(".pdf").as_posix()
    if pdf and not main:
        if Path(pdf).suffix.lower()!=".pdf" or not safe(root,pdf):
            raise ValueError("PDF 应为项目内的相对路径")
        if not doc or os.path.lexists(root/pdf):
            open_local(root,pdf,allowed={".pdf"}).close()
        paper=Paper(doc or "",pdf)
    else:
        args.main=main
        paper=choose_paper(root,BuildConfig.load(root,args),pdf)
    stem=Path(paper.main or paper.pdf).stem
    default=root.name if stem.casefold() in {"main","paper","article","manuscript","draft"} else stem
    return {"root":str(root),"identity":identity,"main":paper.main,"pdf":paper.pdf,
            "name":library_title(args.name if args.name is not None else default[:120])}


class Library:
    """Atomic JSON replacement + flock on a stable sibling. Readers never create files."""
    def __init__(self):
        self.home=management_home()

    def stamp(self):
        try:
            return version((self.home/LIBRARY_FILE).lstat())
        except FileNotFoundError:
            return ""
        except OSError:
            return None

    def read(self):
        try:
            with directory_fd(self.home) as parent:
                if os.fstat(parent).st_uid!=os.getuid() or os.fstat(parent).st_mode & 0o022:
                    raise ValueError("项目库目录需由当前用户所有，且其他用户不可写")
                fd=os.open(LIBRARY_FILE,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=parent)
            with os.fdopen(fd,"rb") as fp:
                st=os.fstat(fd)
                if (not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode & 0o077
                        or st.st_nlink!=1 or st.st_size>LIBRARY_BYTES):
                    raise ValueError("请检查项目库大小和文件权限（需要 0600）")
                obj=json.loads(fp.read(LIBRARY_BYTES+1))
        except FileNotFoundError:
            return {}
        try:
            rows=obj["projects"]
            if obj["version"]!=1 or not isinstance(rows,dict) or len(rows)>LIBRARY_LIMIT:
                raise ValueError
            for ident,row in rows.items():
                library_ids([ident])
                library_title(row["name"])
                if (not isinstance(row["root"],str) or not Path(row["root"]).is_absolute()
                        or not isinstance(row["identity"],list) or len(row["identity"])!=2
                        or not all(type(n) is int for n in row["identity"])
                        or not all(type(row[k]) is bool for k in ("starred","archived"))
                        or type(row["added"]) is not int):
                    raise ValueError
                main,pdf=row["main"],row["pdf"]
                if "project_name" in row:
                    library_title(row["project_name"])
                # Only an explicit, unambiguous directory grant may broaden access.
                if (not isinstance(main,str) or not isinstance(pdf,str) or
                        type(row.get("directory",False)) is not bool or
                        row.get("directory",False)==bool(main or pdf)):
                    raise ValueError
                if main:
                    relative_parts(main)
                    if Path(main).suffix.lower() not in (".tex",".docx"):
                        raise ValueError
                if pdf:
                    relative_parts(pdf)
                    if Path(pdf).suffix.lower()!=".pdf":
                        raise ValueError
        except (TypeError,KeyError,Problem,ValueError) as e:
            raise ValueError("项目库格式异常，未覆盖原文件") from e
        return rows

    @contextlib.contextmanager
    def edit(self):
        self.home.mkdir(mode=0o700,parents=True,exist_ok=True)
        with directory_fd(self.home) as parent:
            st=os.fstat(parent)
            if st.st_uid!=os.getuid() or st.st_mode & 0o022:
                raise ValueError("请检查项目库目录权限")
            lock=os.open("library.lock",os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o600,dir_fd=parent)
            with os.fdopen(lock,"r+b") as mutex:
                st=os.fstat(lock)
                if st.st_uid!=os.getuid() or not stat.S_ISREG(st.st_mode) or st.st_nlink!=1:
                    raise ValueError("项目库锁文件异常")
                fcntl.flock(mutex,fcntl.LOCK_EX)
                rows=self.read()
                before=json.dumps(rows,sort_keys=True)
                yield rows
                if before==json.dumps(rows,sort_keys=True):
                    return
                data=json.dumps({"version":1,"projects":rows},indent=2,ensure_ascii=False).encode()
                if len(rows)>LIBRARY_LIMIT or len(data)>LIBRARY_BYTES:
                    raise ValueError("项目库已满，请先移除不再需要的条目")
                tmp=".library-"+secrets.token_hex(10)
                fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=parent)
                try:
                    with os.fdopen(fd,"wb") as stream:
                        stream.write(data)
                        stream.flush()
                        os.fsync(fd)
                    os.replace(tmp,LIBRARY_FILE,src_dir_fd=parent,dst_dir_fd=parent)
                    os.fsync(parent)
                finally:
                    with contextlib.suppress(FileNotFoundError):
                        os.unlink(tmp,dir_fd=parent)

    @staticmethod
    def _store(rows,item,args):
        """Complete all changes for one entry under the caller's single catalog lock."""
        def key(x):
            return x["root"],x["main"] or x["pdf"]
        existing=next((k for k,v in rows.items() if key(item)==key(v)),None)
        ident=existing or secrets.token_hex(10)
        old=rows.get(ident,{})
        if existing and args.name is None:
            item["name"]=old["name"]
        if existing and not (args.pdf or args.output_dir) and old["main"] and not item["pdf"]:
            item["pdf"]=old["pdf"]
        if root_identity(Path(item["root"]))!=item["identity"]:
            raise ValueError("项目目录已更换，请重新检查")
        gid=group_id(item)
        group=[r for r in rows.values() if group_id(r)==gid]
        alias=next((r["project_name"] for r in group if r.get("project_name")),None)
        if args.project and args.name is not None:
            alias=item["name"]
            for row in group:
                row["project_name"]=alias
        if alias:
            item["project_name"]=alias
        rows[ident]={**item,"starred":old.get("starred",any(v["starred"] for v in group)),
                     "added":old.get("added",int(time.time())),"archived":False}
        gid=project_membership(rows)[ident]
        return {"id":ident,"name":alias if args.project and alias else item["name"],
                "created":not existing,"project_id":gid,"project_href":group_link(gid),
                "restored":old.get("archived",False)}

    def register(self,args):
        item=select_for_library(args)
        # A directory and a named TeX/Word paper can be granted in one operation.
        # Validate both first so a typo never silently grants the wider directory.
        if args.project and (args.main or args.docx):
            selection=argparse.Namespace(**{**vars(args),"project":False,"name":None})
            paper=select_for_library(selection)
            if group_id(paper)!=group_id(item):
                raise ValueError("项目目录已更换，请重新检查")
        else:
            selection,paper=args,item
        with self.edit() as rows:
            result=self._store(rows,item,args)
            doc=self._store(rows,paper,selection) if selection is not args else result
        if args.project and selection is args:
            return {**result,"href":result["project_href"],"status":"registered","directory":True}
        p=Project(doc["id"],Path(paper["root"]),selection,selected=Paper(paper["main"],paper["pdf"]))
        p.index.update()
        status=preview_status(p)
        href="/?p="+doc["id"]
        if args.project:
            return {**status,**result,"href":result["project_href"],"directory":True,
                    "paper_id":doc["id"],"paper_href":href}
        return {**status,**result,"href":href}

    def change(self,body,*,local=False):
        action,ids=body.get("action"),library_ids(body.get("ids"))
        choices={"archive":("archived",True),"restore":("archived",False),
                 "star":("starred",True),"unstar":("starred",False)}
        project=body.get("scope")=="project"
        if action=="rename" and len(ids)==1:
            choices["rename"]=("project_name" if project else "name",library_title(body.get("name")))
        remove=local and action=="remove" and not project
        keys={"action","ids"}
        if project:
            keys.add("scope")
        if action=="rename":
            keys.add("name")
        if not isinstance(action,str) or not (remove or action in choices) or set(body)!=keys:
            raise Problem(400,"项目库不支持此操作")
        with self.edit() as rows:
            index=grouped_catalog(rows) if project else rows
            if any(i not in index for i in ids):
                raise Problem(404,"项目已移除，请刷新")
            targets=[i for gid in ids for i in index[gid]["members"]] if project else ids
            for i in targets:
                if remove:
                    del rows[i]
                else:
                    field,val=choices[action]
                    if field!="project_name" or group_id(rows[i]) in ids:
                        rows[i][field]=val
        return {"ok":True,"action":action,"ids":ids}


def library_command(args):
    library=Library()
    if args.cmd=="add":
        result=library.register(args)
        # Return a stable address, never a login link. Registration still works
        # offline, including while the user's site is restarting.
        try:
            site, _ = read_site()
        except (ValueError, OSError):
            pass
        else:
            origin = f"http://{site['bind']}:{site['port']}"
            result["site_url"] = origin + "/"
            result["page_url"] = origin + result["href"]
            result["project_url"] = origin + result["project_href"]
            if result.get("paper_href"):
                result["paper_url"] = origin + result["paper_href"]
    elif args.cmd=="projects":
        rows=library.read()
        membership=project_membership(rows)
        result=list(grouped_catalog(rows).values()) if args.project else [
            {"id":i,**{k:x[k] for k in ("name","main","pdf","archived","starred")},
             "directory":bool(x.get("directory")),"project_id":membership[i],
             "href":group_link(group_id(x)) if x.get("directory") else "/?p="+i}
            for i,x in rows.items()]
    else:
        body={"action":args.cmd,"ids":args.dirs}
        if args.project:
            body["scope"]="project"
        result=library.change(body,local=True)
    if args.json:
        print(json.dumps(result,ensure_ascii=False))
    elif args.cmd=="add":
        print("已加入项目库 ·",result["name"],"·",result["status"],"·",result["id"])
        print("打开 texview 项目首页即可看到，当前已打开的页面会自动刷新。")
        if result.get("page_url"):
            print("项目地址" if args.project else "论文地址", result["page_url"])
    elif args.cmd=="projects":
        for item in result:
            print(item["id"],"已归档" if item["archived"] else "在读",item["name"],item.get("main") or item.get("pdf") or item["href"])
        print(len(result),"个项目" if args.project else "条登记")
    else:
        print("已更新",len(result["ids"]),"条记录，论文文件未改动。")
    return 0


# A directory grant is separate from a pinned paper. Only its indexed identifiers
# can be opened. The HTTP client never supplies a directory or a text file path.
PROJECT_KINDS={".pdf":"pdf",".png":"image",".jpeg":"image",".jpg":"image",".webp":"image",
               ".md":"markdown",".csv":"csv"}
PROJECT_FILE_LIMIT=1000
PROJECT_PDF_LIMIT=120
PROJECT_TEXT_BYTES=512*1024
PROJECT_SKIP={"cache","caches","venv","env","vendor","__macosx","_build","_cache","_minted",
              "site-packages","target","__pycache__","tmp","temp","secrets","private","credentials"}
SENSITIVE_NAME=re.compile(r"(?i)(?:^|[-_.\s])(?:passwords?|passwd|secrets?|tokens?|credentials?|private|"
                          r"api[-_]?keys?|id_rsa|id_ed25519)(?=[-_.\s]|$)|密码|口令|令牌|密钥|私钥")


def skip_project_name(name):
    return (name.lower() in PROJECT_SKIP or name.startswith(("~","_minted-")) or
            "\\" in name or re.search(r"[\x00-\x1f\x7f]",name) or SENSITIVE_NAME.search(name))


def strict_project_file(root,rel):
    """Directory discovery never follows file/directory links or shared inodes."""
    parts=relative_parts(rel)
    if Path(rel).suffix.lower() not in PROJECT_KINDS or any(skip_project_name(s) for s in parts):
        raise Problem(404,"项目文件不可用")
    stream=open_local(root,rel,internal=True,allowed=PROJECT_KINDS)
    try:
        if os.fstat(stream.fileno()).st_nlink!=1:
            raise Problem(404,"项目文件不可用")
        return stream
    except BaseException:
        stream.close()
        raise


class DirectoryIndex:
    """Bounded, in-memory, background-only index. A finished generation is swapped atomically."""
    def __init__(self,gid,row,exclude):
        self.gid=gid
        self.exclude=exclude
        self.root=Path(row["root"])
        self.identity=row["identity"]
        self.dirs={}
        self.watched={}
        self.data=None
        self.lock=threading.Lock()

    def stale(self):
        if self.data is None:
            return True
        for path,stamp in self.dirs.items():
            if path.resolve()!=path or path.stat().st_mtime_ns!=stamp:
                return True
        for path,v in self.watched.items():
            if version(path.lstat())!=v:
                return True
        return False

    def update(self):
        if not self.lock.acquire(False):
            return
        try:
            if root_identity(self.root)!=self.identity:
                self.data=None
                return
            try:
                if not self.stale():
                    return
            except (OSError,RuntimeError):
                pass
            previous=self.data["entries"] if self.data else {}
            files={}
            dirs,watched={},{}
            budget=[SCAN_LIMIT]
            partial=False
            pdfs=0
            for path in walk(self.root,budget=budget,directories=dirs,skip=skip_project_name,exclude=self.exclude):
                kind=PROJECT_KINDS.get(path.suffix.lower())
                if not kind:
                    continue
                if len(watched)>=PROJECT_FILE_LIMIT:
                    partial=True
                    break
                if kind=="pdf" and pdfs>=PROJECT_PDF_LIMIT:
                    partial=True
                    continue
                rel=path.relative_to(self.root).as_posix()
                ident=hashlib.sha256(("file\0"+self.gid+"\0"+rel).encode()).hexdigest()[:20]
                old=previous.get(ident)
                pending=False
                try:
                    watched[path]=version(path.lstat())
                    if old and old["v"]==watched[path]:
                        files[ident]=old
                        pdfs+=kind=="pdf"
                        continue
                    with strict_project_file(self.root,rel) as fp:
                        st=os.fstat(fp.fileno())
                        if kind=="pdf":
                            pending=not valid_external_pdf(fp,st.st_size)
                            if pending and not old:
                                continue
                            pdfs+=1
                        elif kind=="image":
                            if not graphic_signature(fp.read(16),path.suffix.lower()):
                                continue
                        elif b"\0" in fp.read(4096):
                            continue
                except (OSError,Problem,ValueError):
                    continue
                files[ident]={"id":ident,"kind":kind,"path":rel,"mtime":int(st.st_mtime),
                              **({"pending":True} if pending else {}),
                              "ns":st.st_mtime_ns,"v":version(st),"size":st.st_size}
            self.dirs,self.watched=dirs,watched
            self.data={"entries":files,"partial":partial or budget[0]<0}
        except (OSError,ValueError,Problem,RuntimeError):
            self.data=None
        finally:
            self.lock.release()


def project_text(stream,item):
    """Preview a bounded prefix only. JSON strings are rendered as text, never HTML."""
    raw=stream.read(PROJECT_TEXT_BYTES+1)
    if version(os.fstat(stream.fileno()))!=item["v"]:
        raise Problem(412,"文件已更新，请刷新")
    partial=len(raw)>PROJECT_TEXT_BYTES
    raw=raw[:PROJECT_TEXT_BYTES]
    if b"\x00" in raw:
        raise Problem(415,"不支持预览此编码或二进制内容")
    text=raw.decode("utf-8-sig","replace")
    if item["kind"]=="markdown":
        return {"text":text,"partial":partial}
    rows=[]
    try:
        for row in csv.reader(io.StringIO(text,newline="")):
            if len(rows)>=201:
                partial=True
                break
            if len(row)>50 or any(len(cell)>512 for cell in row[:50]):
                partial=True
            rows.append([cell[:512] for cell in row[:50]])
    except csv.Error as e:
        raise Problem(415,"CSV 格式无效或单元格过长") from e
    return {"rows":rows,"partial":partial}



class App:
    def __init__(self, args):
        self.args = args
        self.identity = secrets.token_hex(16)
        self.auth = Auth(args.token, args.admin_token, args.port, args.organizer_token)
        self.lock = threading.RLock()
        self.projects = {}
        self.revision = 0
        self.stop_event = threading.Event()
        self.threads = []
        self.scheduler = BuildScheduler(self)
        self.captures = queue.Queue(64)
        self.library=Library() if args.cmd=="library" else None
        self.catalog_lock=threading.RLock()
        self.library_rows={}
        self.library_groups={}
        self.directory_indexes={}
        self.library_assets={}
        self.library_error=False
        self.library_stamp=None
        self.packing=threading.BoundedSemaphore(1)
        if self.library:
            self.sync_library()
        for directory in args.dirs:
            self.add(directory)
        self.preview_key = ""
        if args.cmd=="preview":
            project,=self.snapshot()
            root=project.root.stat()
            fields=[str(project.root),root.st_dev,root.st_ino,dataclasses.asdict(project.paper),
                    args.track_pdf,args.bind,args.port]
            # Keep the preferred browser origin stable when the software changes.
            # A running process must still match the full server implementation.
            scope=json.dumps(fields,sort_keys=True).encode()
            self.preview_seed=int.from_bytes(hashlib.sha256(scope).digest()[:4],"big")
            self.preview_key=hashlib.sha256(scope+Path(__file__).read_bytes()).hexdigest()

    def sync_library(self,changes_only=False):
        """Only touch explicitly registered roots. Retain unchanged indexes across edits."""
        with self.catalog_lock:
            stamp=self.library.stamp()
            if changes_only and stamp is not None and stamp==self.library_stamp:
                return
            try:
                rows=self.library.read()
                error=False
            except (OSError,ValueError,Problem,RecursionError):
                rows={}
                error=True
            groups=grouped_catalog(rows)
            documents={i:dict(r) for i,r in rows.items() if not r.get("directory")}
            granted_roots={Path(r["root"]) for r in rows.values() if r.get("directory")}
            projects,folders,assets={},{},{}
            for gid,group in groups.items():
                members=group.pop("members")
                marker=group.pop("directory")
                group.update(directory=bool(marker),ids=[i for i in members if i!=marker],
                             available=False,scanning=False,partial=False)
                first=rows[marker or members[0]]
                root=Path(first["root"])
                try:
                    if root_identity(root)!=first["identity"]:
                        continue
                except (OSError,ValueError):
                    continue
                group["available"]=True
                # Prefer explicitly published papers and their captions over standalone copies.
                taken=set()
                for ident in group["ids"]:
                    row=documents[ident]
                    local=Path(row["root"])
                    prefix=""
                    if local!=root:
                        try:
                            if root_identity(local)!=row["identity"]:
                                continue
                            prefix=local.relative_to(root).as_posix()+"/"
                        except (OSError,ValueError):
                            continue
                    row.update(groupId=gid,prefix=prefix)
                    paper=Paper(row["main"],row["pdf"])
                    p=self.projects.get(ident)
                    if (not p or p.discovered or p.root!=local or p.paper!=paper or
                            self.library_rows[ident]["identity"]!=row["identity"]):
                        p=Project(ident,local,self.args,selected=paper)
                    projects[ident]=p
                    taken.add(prefix+paper.pdf)
                    taken.update(prefix+f["path"] for f in p.index.data["pdfs"])
                    for main in p.index.data["mains"]:
                        taken.update(prefix+f["path"] for f in main.get("figures",()) if "_word" not in f)
                if not marker:
                    continue
                exclude=frozenset(other for other in granted_roots if other!=root and other.is_relative_to(root))
                folder=self.directory_indexes.get(gid)
                if not folder or folder.exclude!=exclude:
                    folder=DirectoryIndex(gid,first,exclude)
                folders[gid]=folder
                data=folder.data
                if data is None:
                    group["scanning"]=True
                    continue
                grant=rows[marker]
                group["partial"]=data["partial"]
                assets[gid]={}
                for ident,f in data["entries"].items():
                    if f["path"] in taken or ident in documents:
                        continue
                    if f["kind"]!="pdf":
                        assets[gid][ident]=f
                        continue
                    # Reuse the full reader with a single already-verified PDF. No separate
                    # tree scans, no additional records on disk and no source access.
                    row={**grant,"pdf":f["path"],"name":Path(f["path"]).stem[:120],"groupId":gid}
                    group["ids"].append(ident)
                    documents[ident]=row
                    p=self.projects.get(ident)
                    if not p or not p.discovered or p.index.watched.get(f["path"])!=f["v"]:
                        p=Project(ident,root,self.args,selected=Paper("",f["path"]))
                        p.discovered=True
                        pdf={k:f[k] for k in ("path","v","size","mtime","ns")}
                        pending=f.get("pending",False)
                        p.index.watched[f["path"]]=f["v"]
                        p.index.data={"mains":[],"pdfs":[] if pending else [pdf],"sources":[],"docs":[],
                                      "partial":False,"pendingPdf":pending}
                    projects[ident]=p
            with self.lock:
                self.library_stamp=stamp
                self.directory_indexes=folders
                if (documents!=self.library_rows or projects!=self.projects or error!=self.library_error
                        or groups!=self.library_groups or assets!=self.library_assets):
                    self.projects,self.library_rows,self.library_error=projects,documents,error
                    self.library_groups,self.library_assets=groups,assets
                    self.revision+=1

    def library_view(self,detail=None):
        with self.lock:
            if self.library_error:
                raise Problem(503,"项目库暂不可读，请让 Agent 检查清单格式和权限")
            if detail is not None and detail not in self.library_groups:
                raise Problem(404,"项目不存在或已移除")
            # Capture the generation first, so an overlapping scan triggers another poll.
            generation=self.state_hash()
            items,groups,figures=[],[],[]
            for gid,group in self.library_groups.items():
                if detail is not None and gid!=detail:
                    continue
                assets=list(self.library_assets.get(gid,{}).values())
                documents=[]
                latest=max((f["mtime"] for f in assets),default=0)
                limited=group["partial"]
                for ident in group["ids"]:
                    row=self.library_rows[ident]
                    item={k:row[k] for k in ("name","starred","archived","added")}
                    item.update(id=ident,main=row["main"],pdf=None,status="unavailable",groupId=gid,
                                file=row["main"] or row["pdf"],figures=0,tables=0,
                                discovered=bool(row.get("directory")),prefix=row.get("prefix",""))
                    if item["name"]=="论文简称":
                        item["name"]=Path(row["pdf"] or row["main"]).stem
                    p=self.projects.get(ident)
                    if p:
                        index=p.index.data
                        item.update(preview_status(p,index))
                        pdf=next(iter(index["pdfs"]),None)
                        if pdf:
                            item.update(v=pdf["v"],size=pdf["size"])
                            latest=max(latest,pdf["mtime"])
                        subject=row["main"] or row["pdf"]
                        item["docId"]=hashlib.sha256((p.uid+"\0"+subject).encode()).hexdigest()[:24]
                        limited|=bool(index.get("partial") or item["partial_figures"])
                        for main in index["mains"]:
                            latest=max(latest,main["input_ns"]//10**9)
                            if detail is not None:
                                for f in main.get("figures",()):
                                    entry={k:v for k,v in f.items() if k not in {"source","line","_word"}}
                                    figures.append({**entry,"paper":ident,"main":main["path"]})
                    documents.append(item)
                items.extend(documents)
                groups.append({**group,"updated":latest,"partial":limited,
                               "documents":len(documents),"pdfs":sum(bool(d["pdf"]) for d in documents),
                               "figures":sum(d["figures"] for d in documents)+sum(f["kind"]=="image" for f in assets),
                               "tables":sum(d["tables"] for d in documents),
                               "notes":sum(f["kind"]=="markdown" for f in assets),
                               "data":sum(f["kind"]=="csv" for f in assets)})
            if detail is not None:
                return {"project":groups[0],"items":items,"figures":figures,"assets":assets,"h":generation}
            return {"items":items,"projects":groups,"h":generation}

    def collection_asset(self,gid,ident):
        with self.lock:
            folder=self.directory_indexes.get(gid)
            item=self.library_assets.get(gid,{}).get(ident)
        if folder and item:
            try:
                if root_identity(folder.root)==folder.identity:
                    return folder,item
            except (ValueError,OSError):
                pass
        raise Problem(404,"项目文件不可用")

    def organize(self,body):
        try:
            result=self.library.change(body)
        except (OSError,ValueError,RecursionError) as e:
            raise Problem(503,"项目库写入失败，请检查权限和磁盘空间") from e
        self.sync_library()
        return result


    def add(self, directory, *, expected=None):
        root = Path(directory).expanduser().resolve(strict=True)
        if expected is not None and root != expected:
            raise Problem(403, "项目路径已更改，请重新选择目录")
        if not root.is_dir():
            raise ValueError(f"需要项目目录 {directory}")
        with self.lock:
            for n, p in self.projects.items():
                if p.root == root:
                    return n
            name = root.name if root.name and not root.name.startswith(".") else "project"
            name = re.sub(r"[\x00-\x1f/\\]", "_", name)
            while name in self.projects:
                name += "_"
            self.projects[name] = Project(name, root, self.args)
            self.revision += 1
            return name

    def modify_projects(self, body):
        action = body.get("action")
        if action=="add":
            root_id = body.get("root",0)
            roots = self.args.allow_projects_under
            if type(root_id) is not int or not 0<=root_id<len(roots):
                raise Problem(400,"无效的目录授权")
            root = roots[root_id]
            rel = body.get("path")
            target = safe(root,rel)
            if not target or target==root or not target.is_dir() or target!=root/rel:
                raise Problem(403,"请使用授权目录内的实际子目录")
            name = self.add(target, expected=root / rel)
        elif action=="remove":
            name = body.get("p")
            with self.lock:
                p = self.project(name)
                self.scheduler.release(p)
                del self.projects[name]
                self.revision += 1
        else:
            raise Problem(400,"未知的项目操作")
        return {"ok":True,"p":name,"projects":[p.name for p in self.snapshot()]}

    def project(self, name):
        if not isinstance(name,str):
            raise Problem(400,"项目名无效")
        with self.lock:
            if name not in self.projects:
                raise Problem(404, "项目不存在")
            p=self.projects[name]
            row=self.library_rows.get(name)
        if row:
            try:
                if root_identity(p.root)!=row["identity"]:
                    raise ValueError
            except (OSError,ValueError) as e:
                raise Problem(404,"项目目录已更换或不可用") from e
        return p

    def snapshot(self):
        with self.lock:
            return list(self.projects.values())

    def scan(self):
        if self.library:
            self.sync_library()
        for p in self.snapshot():
            if p.discovered:
                continue
            try:
                p.index.update()
                if not p.paper or self.args.track_pdf:
                    p.restore_archives()
            except (OSError, ValueError, Problem):
                p.index.dirty.set()
        if self.directory_indexes:
            # Never walk a directory in a request or hold the catalog lock during I/O.
            for directory in list(self.directory_indexes.values()):
                if self.stop_event.is_set():
                    return
                directory.update()
            self.sync_library()

    def watch(self):
        while not self.stop_event.is_set():
            self.scan()
            if self.args.track_pdf:
                for p in self.snapshot():
                    p.observe_pdfs(self.captures)
            if self.args.build:
                for p in self.snapshot():
                    for rel in p.changes():
                        try:
                            self.scheduler.submit(p,rel,auto=True)
                        except Problem as e:
                            p.set_build(rel,{"status":"failed","error":str(e),"t":time.time()})
            self.stop_event.wait(.6 if self.args.build else 1)

    def archive_worker(self):
        while not self.stop_event.is_set():
            try:
                p,subject,path,v = self.captures.get(timeout=.2)
            except queue.Empty:
                continue
            key = None
            try:
                key=capture_pdf(p,subject,path,v,self.stop_event)
                status="ready"
            except BlockingIOError:
                status="waiting"
            except Problem as e:
                status=str(e)
            except (OSError,ValueError):
                status="快照保存失败，请检查目录权限及磁盘空间"
            finally:
                self.captures.task_done()
            with p.lock:
                if p.tracked.get(subject)==(v,"saving"):
                    if key:
                        p.archives[subject]=(v,key)
                    p.tracked[subject]=(v,status)
                    p.rev+=1

    def start(self):
        if self.args.track_pdf:
            t=threading.Thread(target=self.archive_worker,daemon=True,name="texview-capture")
            self.threads.append(t)
            t.start()
        if self.args.build or self.args.allow_build_button or self.args.allow_latexdiff:
            self.scheduler.start()
        t = threading.Thread(target=self.watch, daemon=True, name="texview-index")
        self.threads.append(t)
        t.start()

    def close(self):
        self.stop_event.set()
        self.scheduler.close()
        for t in self.threads:
            t.join(timeout=3)

    def state_hash(self, projects=None):
        scope=self.snapshot() if projects is None else projects
        return "-".join([self.identity,str(self.revision)] +
                        [f"{p.index.rev}.{p.rev}" for p in scope])

    def capabilities(self, session):
        return {"preview": self.args.cmd in ("preview","library"),"library":bool(self.library),
                "organize":bool(self.library and (self.args.organize or session.role == "organizer")),
                "pair": self.args.cmd=="preview" and not ipaddress.ip_address(self.args.bind).is_loopback,
                "source": session.role == "admin" or not self.args.pdf_only,
                "admin": session.role == "admin", "canLogin": bool(self.args.admin_token),
                "track": self.args.track_pdf, "auto": self.args.build, "build": session.role=="admin" and self.args.allow_build_button,
                "snapshot": self.args.snapshot_source,
                "manage": session.role=="admin" and bool(self.args.allow_projects_under),
                "roots": [p.name for p in self.args.allow_projects_under] if session.role=="admin" else [],
                "git": self.args.allow_git and bool(shutil.which("git")),
                "latexdiff": session.role=="admin" and self.args.allow_latexdiff and bool(shutil.which("latexdiff")),
                "hasLatexdiff": bool(shutil.which("latexdiff"))}

    def files(self, p, source):
        data = dict(p.index.data)
        by_path = {item["path"]: item for category in ("sources", "docs", "pdfs") for item in data[category]}
        data["projectId"] = p.uid
        if self.library:
            row=self.library_rows.get(p.name,{})
            data["name"]=row.get("name","")
            if row:
                data["groupId"]=row["groupId"]
        with p.lock:
            archives,tracked = dict(p.archives),dict(p.tracked)
            data["partialHistory"] = p.partial_history
        def describe(item,v):
            row=dict(item)
            subject=item["path"]
            row["docId"]=hashlib.sha256((p.uid+"\0"+subject).encode()).hexdigest()[:24]
            archive = archives.get(subject)
            if archive and archive[0]==v:
                row["archive"]=archive[1]
            elif self.args.track_pdf and archive:
                row["lastArchive"]=archive[1]
            if tracked.get(subject,(None,))[0]==v and v:
                row["tracking"]=tracked[subject][1]
            elif v and self.args.track_pdf and not row.get("archive"):
                if (item.get("pdf") and not item.get("ambiguous")) or (
                        not data["mains"] and not p.config.main and not data.get("partial")):
                    row["tracking"]="waiting"
            return row
        data["pdfs"] = [describe(x,x["v"]) for x in data["pdfs"]]
        data["mains"] = [describe(m,m["pdf_v"]) for m in data["mains"]]
        for main in data["mains"]:
            if not source:
                main["figures"]=[{k:v for k,v in f.items() if k not in {"source","line","_word"}}
                                 for f in main.get("figures",())] if p.paper else []
            if source and (log := matching_log(main,by_path)):
                main["externalLog"] = {"path":log["path"],"t":log["mtime"],"stale":log["ns"]<main["input_ns"]}
            pdf = by_path.get(main["pdf"])
            with p.lock:
                deps = p.dependencies.get(main["path"],set())
            if pdf and any(by_path[path]["ns"]>pdf["ns"] for path in deps if path in by_path):
                main["stale"] = True
        if not source:
            data.update(docs=[], sources=[])
        with p.lock:
            data["builds"] = {rel:{k:v for k,v in state.items()
                                   if k not in {"diagnostics","error"} or source}
                              for rel,state in p.builds.items()}
        data["git"] = self.args.allow_git and (p.root/".git").is_dir() and not (p.root/".git").is_symlink()
        for item in list(data["builds"].values()):
            item.pop("diagnostics",None)
        return data


# Downloads always use the same indexed publication and figures as the reader.
# A ZIP is bounded and assembled in memory so a mid-build change can be rejected
# before any response bytes leave the server, without writing a temporary file.
ZIP_LIMIT=128*1024**2
ZIP_COUNT=30


def portable_name(name):
    name=re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*]','_',name).strip(" .")[:60].rstrip(" .") or "paper"
    return "_"+name if re.match(r"(?i)^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)",name) else name


def attachment(name):
    return {"Content-Disposition":"attachment; filename=\"texview"+Path(name).suffix+
            "\"; filename*=UTF-8''"+quote(name,safe="")}


def library_bundle(app, ids, versions, mode, *, groups=None, preview=False, expected=None):
    """Resolve the same ordered, versioned file list for preview and download.

    A digest is only a change detector. Recheck grants on every request and
    version the actual file descriptor before and after copying the bytes.
    """
    if mode not in ("pdf","figures") or (versions and len(ids)!=len(versions)):
        raise Problem(400,"下载参数无效")
    extra,skipped=[],[]
    partial=False
    if groups is not None:
        library_ids(groups)
        if ids or versions or len(groups)>ZIP_COUNT:
            raise Problem(400,"一次最多选择 30 个项目，请勿混合选择文稿")
        ids,versions=[],[]
        with app.lock:
            for gid in groups:
                group=app.library_groups.get(gid)
                if not group or not group["available"]:
                    raise Problem(404,"项目不可用，请刷新")
                partial|=bool(group["partial"] or group.get("scanning"))
                for ident in group["ids"]:
                    project=app.projects.get(ident)
                    if project and (pdfs:=project.index.data["pdfs"]):
                        ids.append(ident)
                        versions.append(pdfs[0]["v"])
                    else:
                        skipped.append(app.library_rows[ident]["name"])
                if mode=="figures":
                    for f in app.library_assets.get(gid,{}).values():
                        if f["kind"]=="image":
                            extra.append((gid,group["name"],f))
        if not ids and not extra:
            raise Problem(409,"所选项目暂无可下载的 PDF 或插图")
        if len(extra)>PROJECT_FILE_LIMIT:
            raise Problem(413,"独立插图过多，请减少选择的项目")
    else:
        library_ids(ids)
    if len(ids)>ZIP_COUNT:
        raise Problem(413,f"一次最多打包 {ZIP_COUNT} 篇论文")
    remaining=ZIP_LIMIT
    files,inputs,revisions=[],[],[]
    papers=[]
    def add(owner, item, path, kind, ident):
        nonlocal remaining
        generated=isinstance(item,bytes)
        size=len(item) if generated else item["size"]
        if size>remaining:
            raise Problem(413,"打包上限为 128 MB，请减少选择的项目或单独下载 PDF")
        remaining-=size
        files.append({"path":path,"size":size,"kind":kind,"owner":ident})
        inputs.append((owner,item))
        revisions.append(hashlib.sha256(item).hexdigest() if generated else item["v"])

    for n,ident in enumerate(ids):
        p=app.project(ident)
        row=app.library_rows.get(ident)
        data=p.index.data
        pdf=next(iter(data["pdfs"]),None)
        if not row or not pdf:
            raise Problem(409,"所选论文中有暂时无法下载的 PDF")
        if versions and versions[n]!=pdf["v"]:
            raise Problem(412,"论文已更新，请刷新后重试")
        title=portable_name(row["name"])
        prefix=(f"{n+1:02d}-" if len(ids)>1 else "")+title
        base=prefix+"/" if mode=="figures" else ""
        status=preview_status(p,data)
        partial|=bool(data.get("partial") or (mode=="figures" and status["partial_figures"]))
        papers.append({"id":ident,"name":row["name"],"pdf":row.get("prefix","")+pdf["path"],
                       "status":status["status"],"missing":status["missing_figures"] if mode=="figures" else 0})
        add(p,{**pdf,"kind":"pdf"},base+(title if base else prefix)+".pdf","paper",ident)
        if mode=="figures":
            entries=[]
            for j,f in enumerate(next(iter(data["mains"]),{}).get("figures",())):
                entry={k:f[k] for k in ("label","caption","kind") if k in f}
                if f["kind"] in ("image","pdf"):
                    file=Path(f["path"])
                    dest=f"figures/{j+1:03d}-"+portable_name(file.stem)+file.suffix.lower()
                    add(p,f,base+dest,"figure",ident)
                    entry["file"]=dest
                entries.append(entry)
            if entries:
                captions=json.dumps(entries,indent=2,ensure_ascii=False).encode()
                index="\n\n".join(
                    f"{j+1:03d}  "+(entry.get("file") or "见论文正文")+"\n"
                    + " · ".join(s for s in (entry.get("label"),entry.get("caption")) if s)
                    for j,entry in enumerate(entries)).encode("utf-8-sig")
                add(p,captions,base+"captions.json","index",ident)
                add(p,index,base+"图表目录.txt","index",ident)
    for j,(gid,name,item) in enumerate(extra,1):
        folder,current=app.collection_asset(gid,item["id"])
        if current["v"]!=item["v"]:
            raise Problem(412,"项目已更新，请刷新后重试")
        file=Path(item["path"])
        dest=f"figures/{j:04d}-"+portable_name(name)+"-"+portable_name(file.stem)+file.suffix.lower()
        add(folder,item,dest,"image",gid)
    if groups is not None:
        filename=portable_name(group["name"]) if len(groups)==1 else "texview-"+str(len(groups))
    else:
        filename=title if len(ids)==1 else "texview-"+str(len(ids))
    name=filename+("-figures" if mode=="figures" else "")+".zip"
    plan={"name":name,"size":ZIP_LIMIT-remaining,"papers":papers,"files":files,
          "skipped":skipped,"partial":partial}
    fingerprint=json.dumps([plan,groups,mode,revisions],sort_keys=True,separators=(",",":")).encode()
    plan["digest"]=hashlib.sha256(fingerprint).hexdigest()
    if expected is not None and expected!=plan["digest"]:
        raise Problem(412,"下载清单已变化，请重新核对后下载")
    if preview:
        return plan
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_STORED) as z:
        for entry,(p,item) in zip(files,inputs):
            path,ident=entry["path"],entry["owner"]
            if isinstance(item,bytes):
                z.writestr(path,item)
            elif "_word" in item:
                z.writestr(path,word_picture(p.root,item)[0])
            else:
                fp,_=open_figure(p.root,item,strict=isinstance(p,DirectoryIndex) or p.discovered)
                with fp:
                    if version(os.fstat(fp.fileno()))!=item["v"]:
                        raise Problem(412,"文件已更新，请刷新后重新下载")
                    with z.open(path,"w") as dest:
                        left=entry["size"]
                        while left:
                            chunk=fp.read(min(256*1024,left))
                            if not chunk:
                                raise Problem(412,"文件写入中，请稍后下载")
                            dest.write(chunk)
                            left-=len(chunk)
                    if version(os.fstat(fp.fileno()))!=item["v"]:
                        raise Problem(412,"文件已更新，请刷新后重新下载")
            if isinstance(p,DirectoryIndex):
                folder,current=app.collection_asset(ident,item["id"])
                if folder is not p or current["v"]!=item["v"]:
                    raise Problem(412,"项目已更新，请刷新后重试")
            elif not p.active or app.project(ident) is not p:
                raise Problem(412,"项目已更换，请刷新后重试")
    return out,name


def byte_range(header, size):
    """Return a single closed interval. Ignore multipart requests per RFC 9110."""
    if not header or not header.startswith("bytes=") or "," in header:
        return None
    match = re.fullmatch(r"bytes=([0-9]{0,20})-([0-9]{0,20})", header.strip())
    if not match or not any(match.groups()) or size == 0:
        raise Problem(416, "Range 无效")
    left, right = match.groups()
    if left:
        start, end = int(left), min(size - 1, int(right) if right else size - 1)
    else:
        start, end = max(0, size - int(right)), size - 1
    if start >= size or start > end:
        raise Problem(416, "Range 无效")
    return start, end


def clean_query(query):
    try:
        values=parse_qs(query, keep_blank_values=True, max_num_fields=40, errors="strict")
        if any(len(entries)!=1 for entries in values.values()):
            raise Problem(400,"请勿重复指定请求参数")
        return values
    except (ValueError, UnicodeError) as e:
        raise Problem(400, "请求参数无效") from e


class H(BaseHTTPRequestHandler):
    server_version = "texview/3"
    sys_version = ""
    timeout = 20

    @property
    def app(self):
        return self.server.app

    def log_message(self, fmt, *a):
        if self.app.args.verbose:
            path = getattr(self, "path", "").split("?")[0]
            print(f"{self.address_string()} {getattr(self, 'command', '?')} {ascii(path)} "
                  f"{getattr(self, 'status', '-')}", file=sys.stderr, flush=True)

    def send_head(self, code, length, ctype, headers=None, cache="no-store"):
        self.status = code
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", cache)
        policy = CSP
        if getattr(self, "login_nonce", None):
            policy = (f"default-src 'none'; script-src 'nonce-{self.login_nonce}'; "
                      f"style-src 'nonce-{self.login_nonce}'; img-src data:; connect-src 'self'; "
                      "frame-ancestors 'none'; form-action 'self'; base-uri 'none'")
        self.send_header("Content-Security-Policy", policy)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Texview-Instance",self.app.identity)
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        if getattr(self, "new_cookie", None):
            self.send_header("Set-Cookie", self.new_cookie)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()

    def send(self, code, body=b"", ctype="text/plain; charset=utf-8", headers=None):
        self.send_head(code, len(body), ctype, headers)
        if self.command != "HEAD" and body:
            self.wfile.write(body)

    def send_error(self, code, message=None, explain=None):
        self.send(code, b"HTTP error")

    def js(self, obj, code=200):
        self.send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def file(self, fp, ctype, *, static=False, want_version=None, status=200, download=None):
        with fp:
            st = os.fstat(fp.fileno())
            size, start, end = st.st_size, 0, st.st_size - 1
            etag = '"' + version(st) + '"'
            headers = {"ETag": etag}
            if download:
                headers.update(attachment(download))
            if ((want_version and version(st) != want_version) or
                    self.headers.get("If-Match") not in (None, "*", etag)):
                return self.send(412, b"File has changed")
            if status == 200 and self.headers.get("If-None-Match") == etag:
                return self.send(304, headers=headers)
            if ctype in FIGURE_MIME.values():
                headers["Accept-Ranges"] = "bytes"
                if self.headers.get("If-Range", etag) == etag:
                    try:
                        interval = byte_range(self.headers.get("Range"), size)
                    except Problem:
                        return self.send(416, headers={**headers, "Content-Range": f"bytes */{size}"})
                    if interval:
                        status = 206
                        start, end = interval
                        headers["Content-Range"] = f"bytes {start}-{end}/{size}"
            length = end - start + 1
            cache = "private, no-cache" if static else "no-store"
            self.send_head(status, length, ctype, headers, cache)
            if self.command == "HEAD":
                return
            fp.seek(start)
            while length:
                chunk = fp.read(min(128 * 1024, length))
                if not chunk:
                    break
                self.wfile.write(chunk)
                length -= len(chunk)

    def login_page(self,issue=""):
        self.login_nonce = secrets.token_urlsafe(24)
        with open_local(STATIC, "login.html") as page:
            template = page.read().decode("utf-8")
        if self.app.args.site:
            # Keep usable generic labels for other, already running processes
            # that share this template across an in-place skill upgrade.
            labels = dict(title="登录私人论文库", intro="输入访问口令，查看最新论文和图表。",
                          hint="仅限局域网访问，请使用 texview 口令。")
            if self.app.auth.organizer:
                labels["hint"] = "使用整理口令登录，还可收藏、改名和归档。论文原文件始终只读。"
            template = re.sub(r"<!--site:(\w+)-->[^<]*<!--/site-->", lambda m: escape(labels[m[1]]), template)
        body = template.replace("{{nonce}}", self.login_nonce).replace("{{issue}}",escape(issue)).encode()
        return self.send(401, body, MIMES[".html"])

    def read_body(self, form=False):
        if self.headers.get("Transfer-Encoding"):
            raise Problem(400, "不支持该传输方式")
        length = int(self.headers.get("Content-Length", "0"))
        if length < 0 or length > 16384:
            raise Problem(413, "请求过大")
        raw = self.rfile.read(length)
        if form:
            return {k: v[0] for k, v in clean_query(raw.decode()).items()}
        if not raw:
            return {}
        if self.headers.get_content_type() != "application/json":
            raise Problem(415, "需要 JSON")
        obj = json.loads(raw)
        if not isinstance(obj, dict):
            raise Problem(400, "请求无效")
        return obj

    def check_origin(self):
        origin = self.headers.get("Origin")
        if origin and origin not in ("http://" + self.headers.get("Host", ""),
                                     "https://" + self.headers.get("Host", "")):
            raise Problem(403, "拒绝跨站操作")
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            raise Problem(403, "拒绝跨站操作")

    def route(self, method):
        if self.app.args.site:
            address, port = self.app.args.bind, self.app.args.port
            allowed = {f"{address}:{port}"}
            if port == 80:
                allowed.add(address)
            if len(self.headers.get_all("Host", [])) != 1 or self.headers.get("Host") not in allowed:
                raise Problem(421, "请使用网站的局域网地址")
        if len(self.path) > 16384 or self.path.startswith("//"):
            raise Problem(404, "地址无效")
        u = urlsplit(self.path)
        if u.netloc or u.scheme:
            raise Problem(404, "地址无效")
        path, qs = unquote(u.path, errors="strict"), clean_query(u.query)
        value = lambda k: qs.get(k, [""])[0]
        if method == "POST":
            self.check_origin()
        if path == "/api/login" and method == "POST":
            form = self.headers.get_content_type() == "application/x-www-form-urlencoded"
            data = self.read_body(form)
            self.session, self.new_cookie = self.app.auth.authenticate(
                self.headers, {}, str(data.get("token", "")))
            if not self.session:
                if form:
                    return self.login_page("访问口令不正确，请重试。")
                raise Problem(401, "口令错误")
            if form:
                return self.send(303, headers={"Location": "/"})
            return self.js({"role": self.session.role})

        self.session, self.new_cookie = self.app.auth.authenticate(self.headers, qs)
        if not self.session:
            if path == "/" and method == "GET":
                issue=("本次 SSH 登录票据已使用或已过期，请重新打开启动器。" if "ticket" in qs
                       else "链接中的访问口令无效，请重新获取阅读链接。" if "token" in qs else "")
                return self.login_page(issue)
            raise Problem(401, "需要有效的访问口令")
        caps = self.app.capabilities(self.session)
        if self.app.library and not path.startswith("/static/"):
            self.app.sync_library(changes_only=True)
        if method == "POST":
            bearer = self.headers.get("Authorization", "").startswith("Bearer ")
            if not bearer and not self.app.auth.equal(self.headers.get("X-Texview-CSRF"), self.session.csrf):
                raise Problem(403, "请求校验失败")
            if path == "/api/logout":
                self.new_cookie = f"{self.app.auth.cookie}=; Max-Age=0; Path=/; HttpOnly; SameSite=Strict"
                with self.app.auth.lock:
                    for key, sess in list(self.app.auth.sessions.items()):
                        if sess is self.session:
                            del self.app.auth.sessions[key]
                return self.js({"ok": True})
            if path=="/api/pair" and caps["pair"]:
                # The advertised origin comes from the listener, never from a Host header.
                origin=getattr(self.app,"viewer_origin","")
                if not origin:
                    raise Problem(503,"暂时无法生成手机链接")
                location=self.read_body()
                page=location.get("page",1)
                if type(page) is not int or not 1<=page<=20000:
                    raise Problem(400,"页码无效")
                target={"page":page}
                if "offset" in location:
                    offset=location["offset"]
                    if type(offset) is not int or not 0<=offset<=1000:
                        raise Problem(400,"页内位置无效")
                    target["offset"]=offset
                if "column" in location:
                    if location["column"] not in ("left","right"):
                        raise Problem(400,"栏位无效")
                    target["column"]=location["column"]
                if "figure" in location:
                    project,=self.app.snapshot()
                    ident=location["figure"]
                    if not isinstance(ident,str) or not any(
                            f["id"]==ident for m in project.index.data["mains"] for f in m.get("figures",())):
                        raise Problem(404,"图表已更新，请重新打开")
                    target["figure"]=ident
                ticket=self.app.auth.ticket()
                url=origin+"?"+urlencode({"ticket":ticket})+"#"+urlencode(target)
                return self.js({"matrix":qr_matrix(url),"expires":60,"page":page})
            if path == "/api/library/access" and self.app.args.site:
                self.session, self.new_cookie = self.app.auth.switch_library_access(self.session, self.read_body())
                return self.js({"role": self.session.role})
            if path=="/api/library" and caps["organize"]:
                return self.js(self.app.organize(self.read_body()))
            if not caps["admin"]:
                raise Problem(403, "需要管理权限")
            return self.manage(path, value, self.read_body(), caps)
        if path == "/":
            page="library.html" if caps["library"] and not value("p") else "index.html"
            return self.file(open_local(STATIC,page),MIMES[".html"])
        if caps["library"] and path=="/api/library":
            return self.js({**self.app.library_view(), "csrf": self.session.csrf,
                            "organize": caps["organize"], "site": self.app.args.site,
                            "canOrganize": bool(self.app.auth.organizer)})
        if caps["library"] and path=="/api/project":
            return self.js(self.app.library_view(value("id")))
        if caps["library"] and path=="/api/project/file":
            folder,item=self.app.collection_asset(value("project"),value("id"))
            if value("v") and value("v")!=item["v"]:
                raise Problem(412,"文件已更新，请刷新")
            if item["kind"]=="image":
                fp,mime=open_figure(folder.root,item,strict=True)
                return self.file(fp,mime,want_version=item["v"])
            with strict_project_file(folder.root,item["path"]) as stream:
                return self.js(project_text(stream,item))
        if caps["library"] and path=="/api/download":
            p=self.app.project(value("p"))
            pdf=next(iter(p.index.data["pdfs"]),None)
            row=self.app.library_rows.get(p.name)
            if not pdf or not row:
                raise Problem(404,"论文暂不可下载")
            fp,mime=open_figure(p.root,{**pdf,"kind":"pdf"},strict=p.discovered)
            return self.file(fp,mime,want_version=value("v") or pdf["v"],
                             download=portable_name(row["name"])+".pdf")
        if caps["library"] and path in ("/api/bundle","/api/bundle/plan"):
            if not self.app.packing.acquire(False):
                raise Problem(429,"正在打包其他论文，请稍后重试")
            try:
                versions=value("v").split(",") if value("v") else []
                ids=value("ids").split(",") if value("ids") else []
                groups=value("projects").split(",") if "projects" in qs else None
                preview=path=="/api/bundle/plan"
                result=library_bundle(self.app,ids,versions,value("mode") or "figures",groups=groups,
                                      preview=preview,expected=value("expected") if "expected" in qs else None)
                if preview:
                    return self.js(result)
                stream,name=result
                with stream,stream.getbuffer() as data:
                    return self.send(200,data,"application/zip",attachment(name))
            finally:
                self.app.packing.release()
        if path.startswith("/static/"):
            rel = path[len("/static/"):]
            ext = Path(rel).suffix.lower()
            return self.file(open_local(STATIC, rel), MIMES.get(ext, "application/octet-stream"),
                             static=True)
        if path == "/api/projects":
            return self.js([p.name for p in self.app.snapshot()])
        if path == "/api/state":
            with self.app.lock:
                projects=self.app.snapshot()
                if self.app.library and value("p"):
                    # A tab watching one paper need not reload its index on unrelated builds.
                    projects=[p for p in projects if p.name==value("p")]
                state={"h": self.app.state_hash(projects), "csrf": self.session.csrf,
                       "caps": caps, "projects": [p.name for p in projects]}
            return self.js(state)
        if path == "/api/files":
            return self.js(self.app.files(self.app.project(value("p")), caps["source"]))
        if path=="/api/figure":
            if not (caps["source"] or caps["preview"]):
                raise Problem(403,"此链接仅分享 PDF")
            p=self.app.project(value("p"))
            main=next((m for m in p.index.data["mains"] if m["path"]==value("m")),None)
            asset=next((f for f in main.get("figures",()) if f["id"]==value("id")),None) if main else None
            if not asset:
                raise Problem(404,"找不到对应插图")
            if value("v") and value("v")!=asset.get("v"):
                raise Problem(412,"插图已更新")
            if "_word" in asset:
                data,mime=word_picture(p.root,asset)
                return self.send(200,data,mime)
            fp,mime=open_figure(p.root,asset)
            return self.file(fp,mime,want_version=asset.get("v"))
        if path in ("/api/log","/api/history","/api/version"):
            p = self.app.project(value("p"))
            rel = value("m")
            if rel and not safe(p.root,rel):
                raise Problem(404,"文稿不存在")
            if path == "/api/log":
                if not caps["source"]:
                    raise Problem(403,"当前链接仅分享 PDF")
                with p.lock:
                    state = p.builds.get(rel,{})
                    stream = p.logs.get(rel)
                if not state and stream is None:
                    state,stream = external_log(p,rel) or ({},None)
                offset = int(value("offset") or "0") if value("id")==state.get("id") else 0
                return self.js({**state,**(stream or BuildLog()).tail(offset)})
            if p.paper:
                if not rel or rel!=(p.paper.main or p.paper.pdf):
                    raise Problem(404,"文稿不存在")
                if not self.app.args.track_pdf:
                    if path=="/api/history":
                        return self.js([])
                    raise Problem(404,"未共享历史快照")
            if path == "/api/history":
                return self.js(list_history(p,rel))
            prefix = history_ref(p,rel,value("id"))
            return self.file(open_local(p.root,prefix+".pdf",internal=True), MIMES[".pdf"],
                             want_version=value("v"))
        m = re.fullmatch(r"/(f|src)/([^/]+)/(.+)", path)
        if m:
            kind, name, rel = m.groups()
            p = self.app.project(name)
            if kind == "f" and Path(rel).suffix.lower() == ".pdf":
                if p.paper:
                    item=next((x for x in p.index.data["pdfs"] if x["path"]==rel),None)
                    if not item:
                        raise Problem(404,"文稿不存在")
                    fp,mime=open_figure(p.root,{**item,"kind":"pdf"},strict=p.discovered)
                    return self.file(fp,mime,want_version=value("v") or item["v"])
                return self.file(open_local(p.root, rel, allowed={".pdf"}), MIMES[".pdf"],
                                 want_version=value("v"))
            if not caps["source"]:
                raise Problem(403, "当前链接仅分享 PDF")
            return self.file(open_local(p.root, rel, allowed=TEXT), "text/plain; charset=utf-8")
        if path in ("/diff","/api/diff","/api/commits"):
            if not caps["source"]:
                raise Problem(403, "当前链接仅分享 PDF")
            p = self.app.project(value("p"))
            if path=="/api/commits":
                return self.js(recent_commits(p,int(value("offset") or "0")))
            a,b = value("a"),value("b")
            if not a or not b:
                raise Problem(400,"请选择两个文本文件")
            left,right = value("left") or "work",value("right") or "work"
            if path=="/diff":
                for ref,rel in ((left,a),(right,b)):
                    relative_parts(rel)
                    if ref=="work":
                        open_local(p.root,rel,allowed=TEXT).close()
                return self.file(open_local(STATIC,"index.html"),MIMES[".html"])
            return self.js(source_diff(p,value("m"),a,b,left,right))
        raise Problem(404, "地址不存在")

    def manage(self, path, value, body, caps):
        if path == "/api/projects" and caps["manage"]:
            return self.js(self.app.modify_projects(body))
        if path == "/api/latexdiff" and caps["latexdiff"]:
            if not all(isinstance(body.get(k),str) for k in ("p","m","a","b","left","right")):
                raise Problem(400,"请选择两个 TeX 源码版本")
            p = self.app.project(body["p"])
            for k in ("a","b"):
                relative_parts(body[k])
            return self.js({"status":self.app.scheduler.submit(p,body["m"],revision=body)},202)
        if path == "/api/build" and caps["build"]:
            p = self.app.project(body.get("p",value("p")))
            rel = body.get("m",value("m"))
            return self.js({"ok":True,"status":self.app.scheduler.submit(p,rel)},202)
        raise Problem(403, "此功能尚未启用")

    def dispatch(self, method):
        self.new_cookie = None
        try:
            self.route(method)
        except Problem as e:
            self.js({"error": str(e)}, e.status)
        except (ValueError, UnicodeError, RecursionError):
            self.js({"error": "请求参数无效"}, 400)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except OSError:
            self.js({"error": "文件读取失败"}, 404)

    def do_GET(self):
        self.dispatch("GET")

    def do_HEAD(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")



# -------- Pure Python QR Code Model 2, byte mode, error correction level L --------
# ISO/IEC 18004 block parameters, indexed by QR version.
QR_ECC = (0,7,10,15,20,26,18,20,24,30,18,20,24,26,30,22,24,28,30,28,28,
          28,28,30,30,26,28,30,30,30,30,30,30,30,30,30,30,30,30,30,30)
QR_BLOCKS = (0,1,1,1,1,1,2,2,2,2,4,4,4,4,4,6,6,6,6,7,8,
             8,9,9,10,12,12,12,13,14,15,16,17,18,19,19,20,21,22,24,25)


def qr_ecc(data, count):
    def multiply(a,b):
        product = 0
        while b:
            if b & 1:
                product ^= a
            b >>= 1
            a = (a<<1) ^ (0x11d if a & 128 else 0)
        return product

    divisor, root = [1],1
    for _ in range(count):
        new = [*divisor,0]
        for i,c in enumerate(divisor):
            new[i+1] ^= multiply(c,root)
        divisor,root = new,multiply(root,2)
    packet = list(data) + [0]*count
    for i in range(len(data)):
        lead = packet[i]
        if lead:
            for j,c in enumerate(divisor):
                packet[i+j] ^= multiply(lead,c)
    return packet[-count:]


def qr_payload(text):
    raw = text.encode("utf-8")
    for ver in range(1,41):
        bits = 8 if ver<10 else 16
        modules = (16*ver+128)*ver+64
        if ver>=2:
            n = ver//7+2
            modules -= 25*n*n-10*n-55
        if ver>=7:
            modules -= 36
        per, blocks = QR_ECC[ver],QR_BLOCKS[ver]
        capacity = modules//8 - per*blocks
        if len(raw)*8 + 4 + bits <= capacity*8:
            break
    else:
        raise ValueError("链接过长，请改用较短的口令")
    stream = "0100"+format(len(raw),f"0{bits}b")+"".join(f"{b:08b}" for b in raw)+"0000"
    data = [int(stream[i:i+8],2) for i in range(0,len(stream),8)]
    data.extend((0xec,0x11)[i%2] for i in range(capacity-len(data)))
    small, extra = divmod(capacity,blocks)
    packets, checks = [],[]
    start = 0
    for pos in range(blocks):
        length = small+int(pos>=blocks-extra)
        packets.append(data[start:start+length])
        checks.append(qr_ecc(packets[-1],per))
        start += length
    seq = [block[i] for group in (packets,checks) for i in range(max(map(len,group)))
           for block in group if i<len(block)]
    return ver, "".join(f"{b:08b}" for b in seq)


def qr_matrix(text):
    ver,bits = qr_payload(text)
    size = 4*ver+17
    matrix = [[None]*size for _ in range(size)]

    def square(cx,cy,radius,dark):
        for y in range(max(0,cy-radius),min(size,cy+radius+1)):
            for x in range(max(0,cx-radius),min(size,cx+radius+1)):
                matrix[y][x] = int(max(abs(x-cx),abs(y-cy)) in dark)
    for n in range(size):
        matrix[n][6] = matrix[6][n] = 1 - n%2
    for x,y in ((3,3),(size-4,3),(3,size-4)):
        square(x,y,4,{0,1,3})
    if ver>=2:
        count = ver//7+2
        step = 26 if ver==32 else (ver*4+count*2+1)//(2*count-2)*2
        centers = [6]+[size-7-i*step for i in reversed(range(count-1))]
        for y in centers:
            for x in centers:
                if (x,y) not in {(6,6),(6,size-7),(size-7,6)}:
                    square(x,y,2,{0,2})

    def bch(value,poly,width):
        remainder = value<<width
        while remainder.bit_length()>width:
            remainder ^= poly << (remainder.bit_length()-width-1)
        return value<<width | remainder

    if ver>=7:
        encoded = bch(ver,0x1f25,12)
        for i in range(18):
            p,q = size-11+i%3,i//3
            matrix[q][p] = matrix[p][q] = (encoded>>i)&1

    def format_bits(target,mask):
        fmt = bch(8|mask,0x537,10)^0x5412
        coords = [(8,i) for i in range(6)]+[(8,7),(8,8),(7,8)]+[(i,8) for i in range(5,-1,-1)]
        mirror = [(size-1-i,8) for i in range(8)]+[(8,size-7+i) for i in range(7)]
        for i,((x,y),(u,v)) in enumerate(zip(coords,mirror)):
            target[y][x] = target[v][u] = (fmt>>i)&1
        target[size-8][8] = 1
    format_bits(matrix,0)
    points = []
    col,up = size-1,True
    while col>0:
        if col==6:
            col -= 1
        for row in (range(size-1,-1,-1) if up else range(size)):
            for x in (col,col-1):
                if matrix[row][x] is None:
                    points.append((x,row))
        up = not up
        col -= 2

    def penalty(m):
        total = 0
        for line in [*m,*zip(*m)]:
            s = "".join(map(str,line))
            total += sum(len(repeat[0])-2 for repeat in re.finditer(r"0{5,}|1{5,}",s))
            total += 40*(s.count("00001011101")+s.count("10111010000"))
        total += sum(3 for a,b in zip(m,m[1:]) for x in range(size-1)
                     if a[x]==a[x+1]==b[x]==b[x+1])
        total += 10*(abs(sum(map(sum,m))*20-size*size*10)//(size*size))
        return total

    best,score = None,None
    for mask in range(8):
        trial = [row.copy() for row in matrix]
        for i,(x,y) in enumerate(points):
            test = ((x+y)%2,y%2,x%3,(x+y)%3,(y//2+x//3)%2,
                    x*y%2+x*y%3,(x*y%2+x*y%3)%2,((x+y)%2+x*y%3)%2)[mask]
            trial[y][x] = int(i<len(bits) and bits[i]=="1") ^ int(test==0)
        format_bits(trial,mask)
        value = penalty(trial)
        if score is None or value<score:
            best,score = trial,value
    return best


def qr_text(url, ansi=False):
    rows = qr_matrix(url)
    quiet = [0]*(len(rows)+8)
    padded = [quiet]*4 + [[0]*4 + r + [0]*4 for r in rows] + [quiet]*5
    lines = []
    for a,b in zip(padded[::2],padded[1::2]):
        line = "".join(" ▀▄█"[top+2*bottom] for top,bottom in zip(a,b))
        lines.append("\033[30;107m"+line+"\033[0m" if ansi else line)
    return "\n".join(lines)


def lan_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def lan_preview_ip():
    """Prefer the server address already used by this SSH session on a private LAN."""
    current=os.environ.get("SSH_CONNECTION","").split()
    for candidate in ([current[2]] if len(current)==4 else [])+[lan_ip()]:
        try:
            ip=ipaddress.IPv4Address(candidate)
        except ValueError:
            continue
        if (ip.is_private and not ip.is_loopback and not ip.is_link_local and
                not ip.is_unspecified and not ip.is_reserved):
            return str(ip)
    return "127.0.0.1"

def management_home():
    return Path(os.environ.get("TEXVIEW_HOME", Path.home()/".texview")).expanduser().absolute()


SITE_FILE = "site.toml"
PRIVATE_RANGES = tuple(map(ipaddress.IPv4Network, (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8"
)))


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
        raise ValueError("请指定局域网 IPv4 和包含该地址的私有网段，例如主机所在的 /24 子网") from None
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
            if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_nlink != 1
                    or st.st_mode & 0o077 or st.st_size > 4096):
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
    if len(raw)>16384 or not raw.endswith(b"\n"):
        raise ValueError("项目配置缺失或过长")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError, RecursionError) as e:
        raise ValueError("无法读取项目配置") from e
    if not isinstance(data,dict) or set(data)-{"path","profile","instance"}:
        raise ValueError("项目配置字段无效")
    path, profile, instance = (data.get(k,"") for k in ("path","profile","instance"))
    if not (isinstance(path,str) and path.startswith(("/","~/")) and
            not re.search(r"[\x00-\x1f\x7f\ud800-\udfff]",path)):
        raise ValueError("请输入服务器上以 / 或 ~/ 开头的论文目录")
    for key in (profile,instance):
        if not isinstance(key,str) or (key and not re.fullmatch(r"[0-9a-f]{32}",key)):
            raise ValueError("项目或服务标识无效")
    if persistent and not profile:
        raise ValueError("后台常驻服务需要项目标识")
    if instance and not persistent:
        raise ValueError("临时服务不能复用其他实例")
    try:
        root = Path(path).expanduser().resolve(strict=True)
    except (OSError,ValueError,RuntimeError) as e:
        raise ValueError("无法打开远端目录，请检查路径和权限") from e
    if not root.is_dir() or root==Path(root.anchor) or root==Path.home().resolve():
        raise ValueError("请选择具体的论文文件夹，避免共享整个主目录或根目录")
    return str(root),profile,instance


def managed_key(app):
    args = app.args
    if not args.keep_running:
        return ""
    project, = app.snapshot()
    fields=[os.getuid(),args.ssh_profile,str(project.root),str(HERE),args.build,args.track_pdf,
            args.pdf_only,args.snapshot_source,dataclasses.asdict(project.config),args.build_timeout,
            args.debounce,args.allow_git,args.allow_build_button,args.allow_latexdiff]
    return hashlib.sha256(json.dumps(fields,sort_keys=True,default=str).encode()).hexdigest()

def options(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,allow_abbrev=False,
        epilog="Also available: check DIR [--main / --pdf / --log] [--json], doctor [--json], demo [--port N].")
    ap.add_argument("--version",action="version",version="texview "+VERSION)
    ap.add_argument("cmd", choices=[*LIBRARY_COMMANDS,"library","preview","serve","list","status","stop","open"])
    ap.add_argument("dirs", nargs="*", metavar="DIR")
    ap.add_argument("--port", type=int, help="服务端口，默认 8766")
    ap.add_argument("--bind", help="监听 IPv4，默认 0.0.0.0")
    ap.add_argument("--detach",action="store_true",help="后台运行并写入 PID 文件")
    ap.add_argument("--close",action="store_true",help="preview 仅关闭与当前论文和模式完全匹配的预览")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--build", action="store_true", help="自动编译可信项目")
    mode.add_argument("--track-pdf",action="store_true",help="保存外部编译的 PDF 历史，不运行编译器")
    ap.add_argument("--allow-build-button",action="store_true",help="允许管理会话手动构建")
    ap.add_argument("--allow-git",action="store_true",help="允许只读 Git 历史查询")
    ap.add_argument("--allow-latexdiff",action="store_true",help="允许管理会话生成修订 PDF")
    ap.add_argument("--allow-projects-under",type=Path,metavar="DIR",action="append",default=[],
                    help="授权动态增删此目录内的子项目，可重复")
    ap.add_argument("--snapshot-source",action="store_true",help="在构建快照中保留 TeX 输入")
    ap.add_argument("--engine",choices=sorted(ENGINES))
    ap.add_argument("--main",help="限制构建和索引的主稿相对路径")
    ap.add_argument("--extra-arg",dest="extra_args",action="append",help="如 --extra-arg=-synctex=1")
    ap.add_argument("--pdf",metavar="PATH",help="preview / add 指定项目内的实际 PDF，如 build/final.pdf")
    ap.add_argument("--docx",metavar="PATH",help="add 读取 Word 题注及内嵌插图，正文仍由指定或同名 PDF 提供")
    ap.add_argument("--name",help="add 的文稿名，或 add --project 的项目名")
    ap.add_argument("--project",action="store_true",help="按项目目录登记可预览内容，或按项目列出、收藏与归档")
    ap.add_argument("--site",action="store_true",help="library 按受保护的 site.toml 配置启动常驻私人站点")
    ap.add_argument("--organize",action="store_true",help="library 在本机或 SSH 中允许收藏、重命名和可恢复归档")
    focus=ap.add_mutually_exclusive_group()
    focus.add_argument("--page",type=int,metavar="N",help="preview 直接打开第 N 页")
    focus.add_argument("--figure",metavar="LABEL",help="preview 直达图表标签、文件名或序号")
    focus.add_argument("--find",metavar="TEXT",help="preview 在正文中定位短句")
    ap.add_argument("--output-dir",help="项目内 PDF 发布目录")
    ap.add_argument("--build-timeout",type=float,default=600)
    ap.add_argument("--debounce",type=float,default=.8,help="保存合并间隔（秒）")
    auth = ap.add_mutually_exclusive_group()
    auth.add_argument("--token", help="查看口令，默认随机生成")
    auth.add_argument("--no-token", action="store_true", help="明确允许匿名阅读")
    ap.add_argument("--admin-token", help="独立管理口令")
    ap.add_argument("--pdf-only", action="store_true", help="访客仅可查看 PDF")
    ap.add_argument("--verbose", action="store_true", help="打印脱敏访问日志")
    ap.add_argument("--quiet-start",action="store_true",help="不输出口令和二维码，适合 systemd")
    ap.add_argument("--require-projects",action="store_true",help="未指定项目时拒绝隐式分享当前目录")
    ap.add_argument("--ssh-session",action="store_true",help="供 SSH 启动器领取票据，serve 模式随 SSH 退出")
    ap.add_argument("--project-stdin",action="store_true",help="SSH 项目启动器通过标准输入传递目录")
    ap.add_argument("--keep-running",action="store_true",help="SSH 断开后保留此项目的回环服务")
    ap.add_argument("--if-id",metavar="ID",help="stop 仅在实例 ID 完全相同时停止")
    ap.add_argument("--example",choices=("minimal","chinese"),help="直接选择随附的示例目录")
    ap.add_argument("--json",action="store_true",help="以 JSON 输出管理命令结果")
    ap.add_argument("--all",action="store_true",help="list 同时列出独立 PDF、历史、源码和扫描限制")
    args = ap.parse_intermixed_args(argv)
    preview=args.cmd=="preview"
    library=args.cmd=="library"
    catalog=args.cmd in LIBRARY_COMMANDS
    args.organizer_token = args.site_network = None
    if args.site:
        if (not library or args.ssh_session or args.organize or args.token is not None
                or args.bind is not None or args.port is not None or args.detach or args.json):
            ap.error("library --site 使用 site.toml 的固定地址和口令，请直接以前台方式运行")
        try:
            site, args.site_network = read_site()
        except ValueError as e:
            ap.error(str(e))
        args.bind, args.port = site["bind"], site["port"]
        args.token, args.organizer_token = site["token"], site.get("organizer_token")
        args.quiet_start = True
    if args.organize and not library:
        ap.error("--organize 仅用于 library")
    if args.project and (not catalog or args.cmd=="remove"):
        ap.error("--project 仅用于 add、projects、archive、restore、star、unstar")
    if args.cmd!="add" and (args.docx is not None or args.name is not None):
        ap.error("--docx、--name 仅用于 add")
    if library or catalog:
        if (args.no_token or args.admin_token is not None or args.build or args.track_pdf or args.allow_projects_under
                or args.allow_build_button or args.allow_git or args.allow_latexdiff or args.snapshot_source
                or args.engine or args.extra_args or args.project_stdin or args.keep_running or args.example
                or args.close or args.require_projects or args.page is not None or args.figure or args.find
                or args.if_id is not None or args.all):
            ap.error("项目库仅阅读指定的论文和图表，不接收编译、源码、匿名访问或项目执行参数")
        if args.cmd!="add" and any(x is not None for x in (args.main,args.pdf,args.output_dir)):
            ap.error("请使用 add 在项目库中选择论文")
        if catalog:
            if (args.port is not None or args.ssh_session or args.bind is not None or args.detach
                    or args.token is not None or args.quiet_start):
                ap.error("项目登记命令只操作当前用户的清单，不启动服务")
            if args.cmd=="add":
                args.dirs=args.dirs or ["."]
                if args.project and (args.pdf or args.output_dir) and not (args.main or args.docx):
                    ap.error("add DIR --project 默认发现目录中的 PDF。指定输出时请同时指定 --main 或 --docx")
                if (len(args.dirs)!=1 or (args.pdf and args.output_dir) or (args.docx and args.output_dir)
                        or any(x=="" for x in (args.main,args.pdf,args.docx))):
                    ap.error("add DIR [--main 论文.tex | --docx 稿件.docx] [--pdf 输出.pdf] [--name 名称]")
            elif args.cmd=="projects":
                if args.dirs:
                    ap.error("projects 不需要路径")
            else:
                library_ids(args.dirs)
            return args
        if args.dirs or (args.ssh_session and (args.detach or args.token is not None)):
            ap.error("先用 add 登记论文，library 无需指定项目，SSH 窗口使用一次性票据并随窗口退出")
        args.bind=args.bind or "127.0.0.1"
        args.port=8767 if args.port is None else args.port
        args.pdf_only=True
    args.fragment=""
    for key in ("page","figure","find"):
        value=getattr(args,key)
        if value is None:
            continue
        if not preview:
            ap.error("定向链接仅用于 preview")
        if key=="page":
            if not 1<=value<=20000:
                ap.error("--page 应为 1 至 20000 之间的页码")
        else:
            value=value.strip()
            if not value or len(value)>180 or re.search(r"[\x00-\x1f\x7f\ud800-\udfff]",value):
                ap.error("请使用 1 至 180 个字符的图表标签、名称或短句")
        args.fragment="#"+urlencode({key:value})
    if (args.cmd not in ("serve","preview","library") and args.detach) or (args.ssh_session and args.cmd not in ("open","serve","library")):
        ap.error("--detach 仅适用于 serve、library 和 preview，--ssh-session 仅适用于 open、library 或 serve")
    if args.close and not preview:
        ap.error("--close 仅用于 preview")
    if preview:
        if len(args.dirs)>1 or args.detach==args.close:
            ap.error("使用 preview DIR --detach [--json] 打开，或用 preview DIR --close 关闭")
        if (args.no_token or args.token is not None or args.admin_token is not None or args.build
                or args.allow_projects_under or args.allow_build_button or args.allow_git
                or args.allow_latexdiff or args.snapshot_source or args.engine or args.extra_args
                or args.ssh_session or args.project_stdin or args.keep_running or args.quiet_start):
            ap.error("preview 自动设置独立的阅读口令，只展示单篇论文与插图。自定义权限请使用 serve")
        if args.pdf and args.output_dir:
            ap.error("--pdf 与 --output-dir 请选择一项")
        args.dirs=args.dirs or ["."]
        args.pdf_only=True
        args.port=0 if args.port is None else args.port
        args.bind=args.bind or lan_preview_ip()
    elif args.pdf is not None:
        ap.error("--pdf 仅适用于 preview")
    args.ssh_profile = args.ssh_expected = ""
    if args.if_id is not None and (args.cmd!="stop" or not re.fullmatch("[a-f0-9]{32}",args.if_id)):
        ap.error("--if-id 仅用于 stop，须指定完整的实例标识")
    if args.keep_running and not args.project_stdin:
        ap.error("--keep-running 只适用于 SSH 项目启动器")
    if args.project_stdin:
        if (args.cmd!="serve" or not args.ssh_session or args.dirs or args.example or args.detach
                or args.allow_projects_under or args.no_token or args.bind not in (None,"127.0.0.1","localhost")):
            ap.error("--project-stdin 须使用 serve --ssh-session 并指定单个独立的回环项目")
        root,args.ssh_profile,args.ssh_expected = ssh_project(sys.stdin.buffer,persistent=args.keep_running)
        args.dirs = [root]
    if args.example:
        if args.cmd not in ("serve","list") or args.dirs:
            ap.error("--example 适用于 serve 或 list，不能同时指定其他目录")
        example = HERE.parent / "examples" / args.example
        if not example.is_dir() or example.resolve() != example:
            ap.error("找不到随附示例，请使用完整的 texview 目录")
        args.dirs = [str(example)]
    if args.cmd=="serve" and args.ssh_session:
        if not args.dirs or args.detach or args.no_token or args.bind not in (None,"127.0.0.1","localhost"):
            ap.error("SSH 临时服务需要明确指定项目或示例，必须前台运行、启用口令并只监听回环")
        args.bind = "127.0.0.1"
    if args.cmd not in ("serve","list","preview") and args.dirs:
        ap.error("管理命令使用 --port 指定服务实例")
    settings = {} if preview or library else config_file(management_home(),"config.toml")
    if args.port is None:
        args.port = settings.get("port",DEFAULT_PORT)
    if type(args.port) is not int or not 0<=args.port<=65535 or (args.port==0 and (args.cmd not in ("serve","preview","library") or args.project_stdin)):
        ap.error("端口超出范围")
    if args.cmd in ("open","stop","status"):
        return args
    if not args.dirs and not library:
        projects = settings.get("projects",[])
        if not isinstance(projects,list) or any(not isinstance(p,str) or not p for p in projects):
            ap.error("全局 projects 应为目录字符串数组")
        if args.require_projects and not projects:
            ap.error("请在全局配置中指定 projects 或传入项目目录")
        args.dirs = [str(Path(p).expanduser()) for p in projects] or ["."]
    args.bind = args.bind if args.bind is not None else settings.get("bind","0.0.0.0")
    try:
        args.bind = str(ipaddress.IPv4Address("127.0.0.1" if args.bind=="localhost" else args.bind))
    except (ValueError,TypeError):
        ap.error("--bind 需要 IPv4 地址")
    if library:
        ip=ipaddress.IPv4Address(args.bind)
        if not ip.is_private or ip.is_unspecified or ip.is_reserved:
            ap.error("项目库请使用本机回环地址或指定局域网私有 IPv4")
        if (args.organize or args.ssh_session) and args.bind!="127.0.0.1":
            ap.error("整理权限及 SSH 仅限回环地址 127.0.0.1，局域网项目库只读")
    if preview:
        ip=ipaddress.IPv4Address(args.bind)
        if not ip.is_private or ip.is_unspecified or ip.is_reserved:
            ap.error("preview 请指定本机的局域网 IPv4 地址，或使用 --bind 127.0.0.1")
    if not (0 < args.build_timeout <= 86400 and 0 <= args.debounce <= 60):
        ap.error("构建超时或防抖参数无效")
    args.allow_projects_under = [p.expanduser().resolve(strict=True) for p in args.allow_projects_under]
    if any(not p.is_dir() or p==Path("/") for p in args.allow_projects_under):
        ap.error("--allow-projects-under 需要明确的父目录")
    if args.token is None and not args.no_token:
        args.token = settings.get("token")
    if args.admin_token is None:
        args.admin_token = settings.get("admin_token")
    for value in (args.token,args.admin_token):
        if value is not None and (not isinstance(value,str) or not value or len(value)>1024 or
                                  any(ord(c)<32 for c in value)):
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
    return args


def control_name(port):
    return f"\0texview.v2.{os.getuid()}.{port}"


def preview_name(key):
    return f"\0texview.paper.{os.getuid()}.{key}"


def peer(sock):
    pid,uid,_ = struct.unpack("3i",sock.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
    if uid!=os.getuid():
        raise PermissionError("本地控制通道拒绝其他用户")
    return pid


def receive(sock):
    data = bytearray()
    while len(data)<32768:
        part = sock.recv(4096)
        if not part:
            break
        data.extend(part)
        if b"\n" in part:
            break
    if not data.endswith(b"\n") or len(data)>32768:
        raise ValueError("无效的控制通道响应")
    message = json.loads(data)
    if not isinstance(message,dict):
        raise ValueError("无效的控制通道响应")
    return message


def send_control(sock,data):
    sock.sendall(json.dumps(data,ensure_ascii=False).encode()+b"\n")


class Control:
    """Linux abstract local socket. No disk writes or public HTTP shutdown endpoint."""
    def __init__(self,app,port):
        self.app,self.port = app,port
        self.managed = managed_key(app)
        host = lan_ip() if app.args.bind=="0.0.0.0" else app.args.bind
        self.url = f"http://{host}:{port}/"
        app.viewer_origin = self.url
        self.listeners = []
        self.thread = None

    def info(self, include_url=False):
        projects = self.app.snapshot()
        url = self.url
        if include_url and self.app.auth.token:
            url += "?" + urlencode({"token":self.app.auth.token})
        return {"protocol":"texview/2","id":self.app.identity,"port":self.port,"pid":os.getpid(),
                "url":url,"projects":len(self.app.library_groups) if self.app.library else len(projects),
                "mains":sum(len(p.index.data["mains"]) for p in projects),
                "build":self.app.args.build,"track_pdf":self.app.args.track_pdf,"token":bool(self.app.auth.token),
                "bind":self.app.args.bind,"pdf_only":self.app.args.pdf_only,"managed":self.managed,
                **({"library":True,"organize":self.app.args.organize} if self.app.library else {}),
                **({"site":True} if self.app.args.site else {}),
                **({"preview":self.app.preview_key,**preview_status(projects[0])} if self.app.preview_key else {}),
                "partial":any(p.index.data.get("partial",False) for p in projects),
                "scanning":any(p.index.data.get("scanning") for p in projects)}

    def answer(self,command):
        if command=="preview" and self.app.preview_key:
            project,=self.app.snapshot()
            project.index.update()
            return self.info(True)
        if command=="open":
            return self.info(True)
        if command=="ticket":
            return {**self.info(),"ticket":self.app.auth.ticket()}
        if command=="stop":
            self.app.stop_event.set()
            return {**self.info(),"stopping":True}
        if command=="status":
            return self.info()
        raise ValueError("未知控制命令")

    def run(self):
        while not self.app.stop_event.is_set():
            try:
                pending,_,_=select.select(self.listeners,[],[],.3)
                if not pending:
                    continue
                conn,_ = pending[0].accept()
                with conn:
                    conn.settimeout(2)
                    peer(conn)
                    send_control(conn,self.info())
                    request = receive(conn)
                    if request.get("id")!=self.app.identity:
                        continue
                    send_control(conn,self.answer(request.get("command")))
            except (OSError,ValueError,RecursionError):
                continue

    def __enter__(self):
        addresses=[control_name(self.port)]
        if self.app.preview_key:
            addresses.append(preview_name(self.app.preview_key))
        try:
            for address in addresses:
                listener=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
                self.listeners.append(listener)
                listener.bind(address)
                listener.listen(8)
                listener.settimeout(.3)
        except BaseException:
            for listener in self.listeners:
                listener.close()
            raise
        self.thread = threading.Thread(target=self.run,daemon=True,name="texview-control")
        self.thread.start()
        return self

    def __exit__(self,*_):
        self.app.stop_event.set()
        for listener in self.listeners:
            listener.close()
        self.thread.join(timeout=3)


class NoInstance(ValueError):
    pass


class WrongInstance(ValueError):
    pass


def query_instance(port,command,*,expected=None,managed=None,preview=None):
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as conn:
        conn.settimeout(4)
        try:
            conn.connect(preview_name(preview) if preview else control_name(port))
        except (ConnectionRefusedError,FileNotFoundError) as e:
            raise NoInstance(f"当前用户在远端端口 {port} 上没有可连接的 texview 实例。请先启动服务，或检查客户端的远端端口。") from e
        pid=peer(conn)
        hello=receive(conn)
        if (hello.get("pid")!=pid or (port is not None and hello.get("port")!=port)
                or type(hello.get("port")) is not int or not 0<hello["port"]<=65535
                or hello.get("protocol")!="texview/2"
                or not re.fullmatch("[a-f0-9]{32}",str(hello.get("id","")))):
            raise ValueError("无法确认实例身份，未执行操作")
        if expected and hello["id"]!=expected:
            raise WrongInstance("实例 ID 已变化，未执行操作")
        if preview and (hello.get("preview")!=preview or not hello.get("pdf_only") or hello.get("build")
                        or hello.get("projects")!=1 or not hello.get("token")):
            raise WrongInstance("文稿或权限不匹配，未连接到此实例")
        if managed and (hello.get("managed")!=managed or hello.get("bind")!="127.0.0.1"
                        or hello.get("projects")!=1 or not hello.get("token")):
            raise WrongInstance("项目或模式不匹配，未连接到此实例")
        send_control(conn,{"command":command,"id":hello["id"]})
        reply=receive(conn)
        if reply.get("id")!=hello["id"]:
            raise ValueError("服务实例已变化")
        return reply


def show_info(info, *, include_qr=True, admin=None, quiet=False):
    if not quiet:
        print("texview · "+info["url"])
    count = "索引中" if info["scanning"] else f"{info['mains']} 份主稿"
    print(f"{info['projects']} 个项目 · {count} · 自动构建{'开启' if info['build'] else '关闭'}"
          f" · 口令{'开启' if info['token'] else '关闭'} · PID {info['pid']}",flush=True)
    if info.get("track_pdf"):
        print("外部 PDF 跟踪已开启，将保存历史快照。",flush=True)
    scope="项目库 · 论文与插图" if info.get("library") else "当前论文与插图" if info.get("preview") else "仅 PDF" if info["pdf_only"] else "PDF 与源码等文本"
    print("监听",info["bind"],"·",scope,
          "· 扫描已限流" if info.get("partial") else "",flush=True)
    if not quiet and include_qr:
        if ipaddress.ip_address(urlsplit(info["url"]).hostname).is_loopback:
            print("当前仅供本机或 SSH 隧道访问，手机无法直接访问此回环地址。")
        try:
            print(qr_text(info["url"],sys.stdout.isatty() and "NO_COLOR" not in os.environ),flush=True)
        except (ValueError,UnicodeEncodeError):
            print("终端无法显示二维码，请使用上方链接。",flush=True)
        if admin:
            print("管理口令（请勿分享） "+admin,flush=True)


def keep_ssh(port,result):
    # Issue no long-lived credential. The browser will consume the ticket once.
    print("TEXVIEW1",result["id"],result["ticket"],flush=True)
    while not select.select([sys.stdin],[],[],5)[0]:
        try:
            query_instance(port,"status",expected=result["id"])
        except (NoInstance,WrongInstance):
            # A deliberate stop must not trigger the client reconnect loop.
            return 0
        except (OSError,ValueError):
            return 1
    return 0


def show_preview(info,reused,as_json,fragment=""):
    # A view target belongs to this link. It must never change the shared service.
    base=info["url"]
    info={**info,"url":base+fragment}
    if as_json:
        gallery=base+"#figures" if info["figures"] or info["tables"] else None
        print(json.dumps({**info,"reused":reused,"paper_url":base,"figures_url":gallery},
                         ensure_ascii=False),flush=True)
    else:
        status={"missing":"待生成 PDF","stale":"待重新编译","ready":"最新","pending":"PDF 尚未写完",
                "scanning":"扫描中","ambiguous":"同名 PDF 待选择"}[info["status"]]
        print("沿用原链接" if reused else "已启动预览","·",info.get("pdf") or info.get("main") or "论文",
              "·",status,"·",info["figures"],"张插图 ·",info["tables"],"个表格")
        show_info(info)
    return 0


def preview_session(args,app):
    """One private control address per paper. No registry containing URLs or credentials."""
    def reconnect():
        try:
            result=query_instance(None,"preview",preview=app.preview_key)
        except NoInstance:
            return False
        show_preview(result,True,args.json,args.fragment)
        return True

    if args.close:
        try:
            info=query_instance(None,"stop",preview=app.preview_key)
        except NoInstance:
            info={"stopping":False}
        if args.json:
            print(json.dumps(info,ensure_ascii=False))
        else:
            print("已通知该论文预览退出。" if info["stopping"] else "当前论文没有匹配的预览实例。")
        return 0
    if reconnect():
        return 0
    project,=app.snapshot()
    if args.fragment:
        # A plain fork would leave the quoted passage in the long-running
        # viewer's /proc/cmdline. Start only the untargeted, pinned paper.
        launch=[sys.executable,"-IB",str(HERE/"texview.py"),"preview",str(project.root),
                "--bind",args.bind,"--port",str(args.port),"--detach","--json"]
        if project.paper.main:
            launch.append("--main="+project.paper.main)
        if project.paper.pdf:
            launch.append("--pdf="+project.paper.pdf)
        if args.track_pdf:
            launch.append("--track-pdf")
        if args.verbose:
            launch.append("--verbose")
        result=subprocess.run(launch,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE)
        if result.returncode:
            return result.returncode
        info=json.loads(result.stdout)
        return show_preview(info,info["reused"],args.json,args.fragment)
    project.index.update()
    if preview_status(project)["status"]=="ambiguous":
        raise ValueError("同名 PDF 无法唯一匹配，请用 --pdf 指定当前论文的实际输出")
    # A stable origin preserves browser-side annotations even across restarts.
    seed=app.preview_seed
    ports=[args.port] if args.port else [24000+(seed+i*997)%8000 for i in range(16)]
    for port in ports:
        args.port=port
        try:
            return detached(args,app)
        except OSError as e:
            if e.errno!=errno.EADDRINUSE:
                raise
            # Another Agent may have acquired this paper while we were starting.
            if reconnect():
                return 0
            if len(ports)==1:
                raise
    raise ValueError("未找到空闲端口，请用 --port 指定其他端口")

def managed_session(args,app):
    """Start or reconnect only to this launcher profile and exact capability set."""
    key=managed_key(app)
    try:
        result=query_instance(args.port,"ticket",expected=args.ssh_expected,managed=key)
    except NoInstance:
        return detached(args,app)
    except WrongInstance as e:
        raise OSError(errno.EADDRINUSE,"另一个实例正在使用此端口") from e
    return keep_ssh(args.port,result)


def manage_instance(args):
    result=query_instance(args.port,"ticket" if args.ssh_session else args.cmd,expected=args.if_id)
    if args.ssh_session:
        return keep_ssh(args.port,result)
    if args.json:
        print(json.dumps(result,ensure_ascii=False))
    elif args.cmd=="stop":
        print(f"已通知 texview 实例 {args.port} 正常退出。")
    else:
        show_info(result,include_qr=args.cmd=="open")
    return 0


@contextlib.contextmanager
def pid_record(port, enabled):
    if not enabled:
        yield
        return
    home = management_home()
    home.mkdir(mode=0o700,parents=True,exist_ok=True)
    with directory_fd(home) as parent:
        if os.fstat(parent).st_uid!=os.getuid() or os.fstat(parent).st_mode & 0o022:
            raise PermissionError("管理目录必须归当前用户所有，且其他用户不可写")
        name = f"texview-{port}.pid"
        temp = name+"."+secrets.token_hex(8)
        fd = os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=parent)
        inode = os.fstat(fd).st_ino
        try:
            with os.fdopen(fd,"w") as f:
                f.write(f"{os.getpid()}\n")
            try:
                old = os.stat(name,dir_fd=parent,follow_symlinks=False)
                if not stat.S_ISREG(old.st_mode) or old.st_uid!=os.getuid():
                    raise PermissionError("PID 文件不是当前用户的普通文件")
            except FileNotFoundError:
                pass
            os.replace(temp,name,src_dir_fd=parent,dst_dir_fd=parent)
            yield
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(temp,dir_fd=parent)
            with contextlib.suppress(FileNotFoundError):
                if os.stat(name,dir_fd=parent,follow_symlinks=False).st_ino==inode:
                    os.unlink(name,dir_fd=parent)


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
            print(f"连接异常 · {client_address[0]}",file=sys.stderr)


def serve(args, app, ready=None):
    # Binding must succeed before watchers, detached state or builds can start.
    with Server((args.bind,args.port),H) as srv:
        srv.app = app
        srv.timeout = .25
        port = srv.server_port
        with Control(app,port) as local,pid_record(port,args.detach):
            if threading.current_thread() is threading.main_thread():
                signal.signal(signal.SIGTERM,lambda *_:app.stop_event.set())
                if args.ssh_session:
                    signal.signal(signal.SIGHUP,lambda *_:app.stop_event.set())
            try:
                app.start()
                deadline = time.monotonic()+1.5
                while any(p.index.data.get("scanning") for p in app.snapshot()) and time.monotonic()<deadline:
                    if app.stop_event.wait(.03):
                        break
                info = local.info(True)
                if args.ssh_session:
                    # Only a one-time reader credential crosses the SSH channel.
                    print("TEXVIEW1",app.identity,app.auth.ticket(),flush=True)
                elif ready:
                    ready.write(json.dumps(info,ensure_ascii=False).encode()+b"\n")
                    ready.close()
                elif app.library and args.json:
                    print(json.dumps(info,ensure_ascii=False),flush=True)
                else:
                    show_info(info,quiet=args.quiet_start,admin=args.admin_token if args.show_admin else None)
                while not app.stop_event.is_set():
                    if args.ssh_session and select.select([sys.stdin],[],[],0)[0]:
                        if not os.read(sys.stdin.fileno(),4096):
                            break
                    srv.handle_request()
            except KeyboardInterrupt:
                pass
            finally:
                app.close()


def detached(args,app):
    # Fork before starting any worker threads. The parent reports readiness only
    # after both listeners have bound and the PID file is live.
    read_fd,write_fd=os.pipe()
    pid=os.fork()
    if pid:
        os.close(write_fd)
        with os.fdopen(read_fd,"rb") as pipe:
            line=pipe.readline(32769)
        if not line:
            raise ValueError("后台实例未完成初始化")
        info=json.loads(line)
        if "error" in info:
            os.waitpid(pid,0)
            if info.get("busy"):
                raise OSError(errno.EADDRINUSE,"端口已占用")
            raise ValueError(info["error"])
        if app.library and args.json:
            print(json.dumps(info,ensure_ascii=False))
            return 0
        if app.preview_key:
            return show_preview(info,False,args.json,args.fragment)
        if args.keep_running:
            try:
                result=query_instance(args.port,"ticket",expected=info["id"],managed=managed_key(app))
                return keep_ssh(args.port,result)
            finally:
                with contextlib.suppress(ChildProcessError):
                    os.waitpid(pid,os.WNOHANG)
        show_info(info,quiet=args.quiet_start,admin=args.admin_token if args.show_admin else None)
        return 0
    os.close(read_fd)
    with os.fdopen(write_fd,"wb") as ready:
        try:
            os.setsid()
            os.umask(0o077)
            with open(os.devnull,"r+b",buffering=0) as null:
                for fd in (0,1,2):
                    os.dup2(null.fileno(),fd)
            if args.keep_running:
                args.ssh_session=False
                args.detach=True
            serve(args,app,ready)
        except Exception as e:
            if not ready.closed:
                ready.write(json.dumps({"error":startup_error(e,args.port),
                                        "busy":getattr(e,"errno",None)==errno.EADDRINUSE}).encode()+b"\n")
            return 1
    return 0


def startup_error(e,port):
    if getattr(e,"errno",None)==errno.EADDRINUSE:
        return f"端口 {port} 已被占用，请使用 --port 选择其他端口。"
    if getattr(e,"errno",None)==errno.EPERM:
        return "当前运行环境不允许此操作，请检查网络监听和文件权限。"
    return str(e)


def checker_path():
    # The standalone market skill and the full installation share one source.
    standalone = HERE.parent/"skills"/"texview-paper-check"/"scripts"/"check_paper.py"
    return HERE/"check_paper.py" if (HERE/"check_paper.py").is_file() else standalone


def doctor(argv):
    parser=argparse.ArgumentParser(prog="texview doctor",description="Verify the local installation without opening a project or port.")
    parser.add_argument("--json",action="store_true")
    args=parser.parse_args(argv)
    vendor=STATIC/"vendor/pdfjs"
    checks={"python":sys.version_info>=(3,11),"linux":sys.platform.startswith("linux"),
            "checker":checker_path().is_file(),"demo":(HERE/"demo.py").is_file(),
            "reader":all((STATIC/name).is_file() for name in (
                "index.html","reader.js","app.js","style.css","worker.mjs","library.html",
                "library.js","language.js","annotations.css","annotations.js","marks.js","figure-notes.js",
                "feedback.js","records.js","login.html","project.js","parallel.js","project.css","library.css"))}
    try:
        index=(vendor/"SHA256SUMS").read_bytes()
        ok=hashlib.sha256(index).hexdigest()=="bbc4c54727face840ab6c7b8883ef5744527b39c3a028237d4a0c21b3926a1f7"
        for line in index.decode().splitlines() if ok else ():
            digest,name=line.split("  ",1)
            file=vendor/name
            if (not file.is_relative_to(vendor) or file.resolve(strict=True)!=file
                    or not file.is_file() or hashlib.sha256(file.read_bytes()).hexdigest()!=digest):
                ok=False
                break
        checks["pdfjs"]=ok
    except (OSError,ValueError):
        checks["pdfjs"]=False
    tools={tool:bool(shutil.which(tool)) for tool in ("latexmk","pdflatex","xelatex","lualatex","git","latexdiff","ssh")}
    report={"version":VERSION,"ok":all(checks.values()),"checks":checks,"optional":tools}
    if args.json:
        print(json.dumps(report,sort_keys=True))
    else:
        print("texview",VERSION,"·","ready" if report["ok"] else "repair required")
        for name,value in checks.items():
            print("  "+("[ok]   " if value else "[FAIL] ")+name)
        print("Optional tools found ·",", ".join(k for k,v in tools.items() if v) or "none")
        print("No project, account, network or service was accessed.")
    return 0 if report["ok"] else 1


def demo(argv):
    parser=argparse.ArgumentParser(prog="texview demo",description="Run a temporary sample library on this machine only.")
    parser.add_argument("--port",type=int,default=0,help="Use a free port by default")
    parser.add_argument("--json",action="store_true")
    opts=parser.parse_args(argv)
    local=options(["library","--bind","127.0.0.1","--port",str(opts.port),"--organize",
                   *(["--json"] if opts.json else [])])
    previous=os.environ.get("TEXVIEW_HOME")
    with tempfile.TemporaryDirectory(prefix="texview-demo-") as tmp:
        base=Path(tmp)
        os.environ["TEXVIEW_HOME"]=str(base/"state")
        try:
            runpy.run_path(str(HERE/"demo.py"))["populate"](base,Library(),options)
            if not opts.json:
                print("Temporary demo · 仅本机示例，按 Ctrl+C 退出并清除临时文件。",flush=True)
            serve(local,App(local))
        finally:
            if previous is None:
                os.environ.pop("TEXVIEW_HOME",None)
            else:
                os.environ["TEXVIEW_HOME"]=previous
    return 0


def main(argv=None):
    args = None
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        if argv[:1]==["check"]:
            return runpy.run_path(str(checker_path()))["main"](argv[1:])
        if argv[:1]==["doctor"]:
            return doctor(argv[1:])
        if argv[:1]==["demo"]:
            return demo(argv[1:])
        args = options(argv)
        if args.cmd in ("status","stop","open"):
            return manage_instance(args)
        if args.cmd in LIBRARY_COMMANDS:
            return library_command(args)
        app = App(args)
        if args.cmd == "list":
            app.scan()
            report={}
            for p in app.snapshot():
                data=p.index.data
                if args.all:
                    data={**data,"history":{m["path"]:list_history(p,m["path"]) for m in data["mains"]},
                          "root":str(p.root)}
                report[p.name]=data if args.all else data["mains"]
            if args.json:
                print(json.dumps(report,ensure_ascii=False))
            else:
                for name,items in report.items():
                    print(name,json.dumps(items,ensure_ascii=False,indent=1))
            return 0
        if app.preview_key:
            return preview_session(args,app)
        if args.keep_running:
            return managed_session(args,app)
        if args.detach:
            return detached(args,app)
        serve(args,app)
        return 0
    except (OSError, ValueError, Problem) as e:
        if (args and args.cmd in ("serve","library") and args.ssh_session and
                getattr(e,"errno",None)==errno.EADDRINUSE):
            print("TEXVIEW_PORT_BUSY",flush=True)
        if args and args.cmd=="stop" and args.if_id and isinstance(e,(NoInstance,WrongInstance)):
            print("TEXVIEW_NOT_RUNNING",flush=True)
        print("texview · "+startup_error(e,args.port if args else None),file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(isolated_child() if sys.argv[1:2] == ["_isolated"] else main())
