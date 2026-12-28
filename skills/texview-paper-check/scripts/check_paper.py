#!/usr/bin/env python3
"""Local manuscript preflight. No writes, compilation, external commands or network."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
import json
import os
from pathlib import PurePosixPath as Path
import re
import stat
import sys

VERSION = "1.0.0"
ENTRIES, DEPTH, INPUTS = 4096, 12, 256
MAX_SOURCE, TOTAL_SOURCE, MAX_LOG = 1024**2, 4*1024**2, 2*1024**2
EXCLUDED = {"node_modules", "__pycache__", "venv", "vendor", "_minted"}
IMAGES = (".pdf", ".png", ".jpg", ".jpeg", ".eps", ".svg", ".webp")
DEPENDENCY = re.compile(
    r"\\(input|include|subfile|includegraphics|bibliography|addbibresource)\*?"
    r"\s*(?:\[[^\]]{0,1024}\]\s*)?\{([^{}\n]{1,600})\}")
COMMENT = re.compile(r"(?<!\\)%[^\n]*")
# Ignore examples and simple macro definitions instead of following paths in them.
# A scanner cannot expand TeX. Flag complex constructs rather than claim completeness.
DEFINITION = re.compile(r"\\(?:(?:re)?newcommand|providecommand|def|gdef|edef|xdef)\b")
NON_TEXT = re.compile(r"\\(begin|end)\{(verbatim\*?|lstlisting|minted|comment)\}")
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
NEXT = {
    "choose": "Select one of the listed paths explicitly. Do not guess.",
    "not_found": "Specify a TeX main or an exported PDF under this project.",
    "missing_pdf": "Locate the intended output or ask the author to compile it in the original project.",
    "incomplete_pdf": "Wait for the PDF writer to finish or check the export.",
    "stale": "Review newer inputs and rebuild in the existing workflow before sharing.",
    "unknown": "Resolve the unchecked inputs and repeat the check before calling this PDF current.",
    "pdf_only": "Confirm the source separately if freshness matters.",
    "current": "Review the PDF visually. Timestamps alone cannot prove matching content.",
    "old_log": "Check the matching build log. This log predates one or more inputs.",
    "error_log": "Hold the export. Inspect the first error in the selected log and verify the last build.",
    "warning_log": "Review the reported log messages and corresponding PDF pages before sharing.",
}


def next_action(status,log):
    if status=="current" and log:
        if log["older_than_inputs"]:
            return "old_log"
        if log["counts"].get("error"):
            return "error_log"
        if log["counts"]:
            return "warning_log"
    return status


def source_text(text):
    """Skip examples in one pass, preserving line numbers even for unfinished blocks."""
    text = COMMENT.sub("",text)
    visible = []
    start = 0
    hidden = None
    for match in NON_TEXT.finditer(text):
        op, name = match.groups()
        if not hidden and op=="begin":
            visible.append(text[start:match.start()])
            start = match.start()
            hidden = name
        elif hidden==name and op=="end":
            visible.append(" " + "\n"*text.count("\n",start,match.end()))
            start = match.end()
            hidden = None
    if not hidden:
        visible.append(text[start:])
    return "".join(visible), bool(hidden)


def safe_name(name):
    """No hidden components, parent traversal, host paths or control characters."""
    if not name or any(0xD800<=ord(c)<=0xDFFF for c in name) or len(name)>1024 or "\\" in name or ":" in name or CONTROL.search(name):
        return False
    parts = name.split("/")
    return len(parts)<=DEPTH+1 and all(
        part and not part.startswith(".") and part not in EXCLUDED for part in parts)


@contextmanager
def opened(root, name, *, directory=False):
    """Walk relative to an open root, refusing links even across renames."""
    if not safe_name(name):
        raise ValueError("Unsafe relative path. Use ordinary files inside the selected project.")
    parts = name.split("/")
    fd = os.dup(root)
    try:
        for i, part in enumerate(parts):
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            if directory or i < len(parts)-1:
                flags |= os.O_DIRECTORY
            nxt = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = nxt
        st = os.fstat(fd)
        if not directory and (not stat.S_ISREG(st.st_mode) or st.st_nlink!=1):
            raise ValueError("A selected file is linked or is not a regular file.")
        yield fd, st
        after = os.fstat(fd)
        if not directory and stamp(st)!=stamp(after):
            raise ValueError("A file changed while being checked. Retry after the writer finishes.")
    finally:
        os.close(fd)


def stamp(st):
    return st.st_dev, st.st_ino, st.st_ctime_ns, st.st_mtime_ns, st.st_size


def read_text(fd, limit):
    with os.fdopen(os.dup(fd),"rb") as stream:
        raw = stream.read(limit+1)
    return raw[:limit].decode("utf-8-sig","replace"), len(raw)>limit


def classify_log(text):
    """Return counts and locations only. Never echo raw log lines or absolute paths."""
    lines = text.splitlines()
    counts, samples = Counter(), []
    for index, raw in enumerate(lines):
        line = raw.strip()[:1600].lower()
        pos = re.search(r"\.(?:tex|sty|cls):([0-9]{1,8}):|\bline[s]? ([0-9]{1,8})", line)
        if "overfull \\" in line:
            kind = "overfull"
        elif "underfull \\" in line:
            kind = "underfull"
        elif ("citation" in line or "citekey" in line) and re.search("undefined|missing|not found",line):
            kind = "missing_citation"
        elif "reference" in line and "undefined" in line:
            kind = "undefined_reference"
        elif line.startswith("missing character:") or ("font" in line and re.search(
                r"not found|cannot be found|not loadable|missing|unavailable|does not exist|undefined",line)):
            kind = "missing_font"
        elif line.startswith(("!", "emergency stop", "fatal error")) or " error:" in line or (pos and pos[1]):
            kind = "error"
        elif "warning:" in line:
            kind = "warning"
        else:
            continue
        counts[kind] += 1
        if len(samples)<30:
            number = int(pos[1] or pos[2]) if pos else None
            if not number and kind in {"error","missing_font"}:
                for following in lines[index+1:index+10]:
                    marker = re.match(r"^\s*l\.([0-9]{1,8})\b",following[:250])
                    if marker:
                        number = int(marker[1])
                        break
            samples.append({"category":kind, "log_line":index+1, "source_line_hint":number})
    return {"counts":dict(counts), "samples":samples}


class Preflight:
    def __init__(self, root):
        self.root = root
        self.partial = False
        self.issues = []
        self.versions = {}
        self.sources = {}
        self.bytes_left = TOTAL_SOURCE
        self.pdfs = []
        self.mains = []
        self.scanned = False
        self.references = 0

    def issue(self, reason, source=None, line=None, name=None):
        self.partial = True
        if len(self.issues)<40:
            self.issues.append({"reason":reason,"source":source,"line":line,"input":name})

    def discover(self, *, find_mains=False, stem=None):
        if self.scanned:
            return
        self.scanned = True
        pending = [""]
        visited = probes = 0
        while pending:
            parent = pending.pop()
            try:
                with (opened(self.root,parent,directory=True) if parent else root_fd(self.root)) as (fd,_):
                    with os.scandir(fd) as entries:
                        for item in entries:
                            visited += 1
                            if visited>ENTRIES:
                                self.issue("scan_limit")
                                return
                            name = (parent+"/" if parent else "") + item.name
                            if not safe_name(name) or item.is_symlink():
                                continue
                            if item.is_dir(follow_symlinks=False):
                                if name.count("/")<DEPTH-1:
                                    pending.append(name)
                                else:
                                    self.issue("depth_limit")
                                continue
                            if not item.is_file(follow_symlinks=False):
                                continue
                            ext = Path(name).suffix.lower()
                            if ext==".pdf" and (stem is None or Path(name).stem==stem):
                                if item.stat(follow_symlinks=False).st_nlink==1:
                                    self.pdfs.append(name)
                            if find_mains and ext==".tex":
                                probes += 1
                                if probes>128:
                                    self.issue("main_probe_limit")
                                    return
                                try:
                                    with opened(self.root,name) as (src,_):
                                        head,cut = read_text(src,65536)
                                    if re.search(r"\\documentclass\b",source_text(head)[0]):
                                        self.mains.append(name)
                                    elif cut:
                                        self.issue("long_preamble",name)
                                except (OSError,ValueError):
                                    self.issue("unreadable_source",name)
            except (OSError,ValueError):
                self.issue("unreadable_directory")

    def find(self, choices):
        for name in dict.fromkeys(choices):
            if not safe_name(name):
                continue
            try:
                with opened(self.root,name) as (_,st):
                    self.versions[name] = stamp(st)
                return name
            except FileNotFoundError:
                continue
            except (OSError,ValueError):
                return None
        return None

    def follow(self, main):
        """Read literal inputs only. Macros and external paths are never expanded."""
        pending = [main]
        while pending:
            source = pending.pop()
            if source in self.sources:
                continue
            if self.bytes_left<=0:
                self.issue("source_budget",source)
                return
            with opened(self.root,source) as (fd,st):
                text,cut = read_text(fd,min(MAX_SOURCE,self.bytes_left))
                self.bytes_left -= min(MAX_SOURCE,st.st_size)
                self.versions[source] = stamp(st)
            plain,unfinished = source_text(text)
            if unfinished:
                self.issue("unterminated_environment",source)
            if DEFINITION.search(plain):
                kept = []
                hiding = 0
                for line_no,line in enumerate(plain.splitlines(keepends=True),1):
                    if hiding or DEFINITION.search(line):
                        if re.search(r"\\(?:input|include|subfile|includegraphics|bibliography|addbibresource)\b",line):
                            self.issue("macro_input",source,line_no)
                        hiding = max(0,hiding+line.count("{")-line.count("}"))
                        kept.append("\n")
                    else:
                        kept.append(line)
                plain = "".join(kept)
            self.sources[source] = True
            if cut or "\ufffd" in plain or "\x00" in plain:
                self.issue("source_incomplete",source)
            if re.search(r"\\(?:graphicspath|import|subimport|includeonly)\b",plain):
                self.issue("custom_input_resolution",source)
            if len(re.findall(r"\\(?:input|include|subfile|includegraphics|bibliography|addbibresource)\b",plain))!=len(DEPENDENCY.findall(plain)):
                self.issue("nonliteral_command",source)
            lineno,previous = 1,0
            for match in DEPENDENCY.finditer(plain):
                lineno += plain.count("\n",previous,match.start())
                previous = match.start()
                cmd,arg = match.groups()
                if cmd=="includegraphics":
                    extensions = IMAGES
                elif cmd in ("bibliography","addbibresource"):
                    extensions = (".bib",)
                else:
                    extensions = (".tex",)
                for value in (arg.split(",") if cmd=="bibliography" else [arg]):
                    self.references += 1
                    if self.references>INPUTS:
                        self.issue("input_limit",source,lineno)
                        return
                    name = value.strip().removeprefix("./")
                    suffix = Path(name).suffix.lower()
                    if not safe_name(name) or any(c in name for c in "#$~") or (suffix and suffix not in extensions):
                        self.issue("unchecked_reference",source,lineno)
                        continue
                    variants = [name] if suffix else [name+ext for ext in extensions]
                    choices = [(parent/v).as_posix() for parent in dict.fromkeys(
                        [Path(main).parent,Path("."),Path(source).parent]) for v in variants]
                    selected = self.find(choices)
                    if not selected:
                        self.issue("unresolved_input",source,lineno,name)
                    elif extensions==(".tex",):
                        pending.append(selected)

    def pdf(self, name):
        with opened(self.root,name) as (fd,st):
            head = os.read(fd,1024)
            os.lseek(fd,max(0,st.st_size-4096),os.SEEK_SET)
            tail = os.read(fd,4096)
            valid = b"%PDF-" in head and b"%%EOF" in tail
            return {"path":name,"bytes":st.st_size,"mtime_ns":st.st_mtime_ns,
                    "header_and_eof":valid}

    def run(self, main=None, pdf=None, log=None):
        out = {"schema":1,"main":main,"pdf":None,"requested_pdf":pdf,"inputs_checked":0,"newer_inputs":[],
               "issues":self.issues,"candidates":[],"log":None}
        def finish(status,candidates=()):
            out["status"] = status
            out["partial"] = self.partial or len(candidates)>40
            out["candidates"] = sorted(candidates)[:40]
            action = next_action(status,out["log"])
            out["next"] = NEXT[action]
            out["verdict"] = ("choose" if status=="choose" else
                              "blocked" if status in ("not_found","missing_pdf","incomplete_pdf") else
                              "review" if status!="current" or self.partial or action!=status else "pass")
            return out
        if not main and not pdf:
            self.discover(find_mains=True)
            options = self.mains or self.pdfs
            if len(options)>1 or self.partial:
                return finish("choose",options)
            if not options:
                return finish("not_found")
            if self.mains:
                main = out["main"] = options[0]
            else:
                pdf = options[0]
        if main:
            self.follow(main)
            out["inputs_checked"] = len(self.versions)
            if not pdf:
                pdf = self.find([str(Path(main).with_suffix(".pdf"))])
                if pdf:
                    self.versions.pop(pdf,None)
                else:
                    self.discover(stem=Path(main).stem)
                    matches = [p for p in self.pdfs if Path(p).stem==Path(main).stem]
                    if len(matches)>1 or (matches and any(
                        i["reason"] in {"scan_limit","depth_limit","unreadable_directory"} for i in self.issues)):
                        return finish("choose",matches)
                    if matches:
                        pdf = matches[0]
        if log:
            with opened(self.root,log) as (fd,st):
                text,cut = read_text(fd,MAX_LOG)
                if cut:
                    self.issue("log_incomplete",log)
                out["log"] = {"path":log, "truncated":cut, **classify_log(text),
                              "older_than_inputs":any(v[3]>st.st_mtime_ns for v in self.versions.values())}
        if not pdf:
            return finish("missing_pdf")
        try:
            out["pdf"] = self.pdf(pdf)
        except FileNotFoundError:
            return finish("missing_pdf")
        if not out["pdf"]["header_and_eof"]:
            return finish("incomplete_pdf")
        if not main:
            return finish("pdf_only")
        for name,original in sorted(self.versions.items()):
            with opened(self.root,name) as (_,st):
                if stamp(st)!=original:
                    self.issue("changed_during_check",name)
                if st.st_mtime_ns>out["pdf"]["mtime_ns"]:
                    out["newer_inputs"].append(name)
        if out["newer_inputs"]:
            return finish("stale")
        return finish("unknown" if self.partial else "current")


@contextmanager
def root_fd(fd):
    yield fd, None


def quoted(value):
    value = str(value)
    ticks = "`" * (1+max((len(r) for r in re.findall(r"`+",value)),default=0))
    space = " " if value.startswith(("`"," ")) or value.endswith(("`"," ")) else ""
    return ticks+space+value+space+ticks


# Keep machine codes stable across languages. Translate application-owned labels only.
LABELS = {
    "pass": ("No newer inputs found", "未发现更新的输入文件"),
    "review": ("Review before sharing", "发送前需要复核"),
    "blocked": ("Hold the export", "暂缓交付"),
    "choose": ("Choose the intended file", "请确认目标文件"),
    "not_found": ("No main or PDF found", "未找到主稿或 PDF"),
    "missing_pdf": ("PDF missing", "未找到 PDF"),
    "incomplete_pdf": ("Incomplete PDF markers", "PDF 头尾标记不完整"),
    "stale": ("Newer inputs found", "源文件或图表比 PDF 更新"),
    "unknown": ("Freshness unknown", "无法确认 PDF 是否最新"),
    "pdf_only": ("PDF supplied without source", "只有 PDF，无法核实源码新旧"),
    "current": ("PDF is no older than checked inputs", "PDF 不早于已核对的输入文件"),
    "scan_limit": ("Directory scan limit reached", "目录扫描达到上限"),
    "depth_limit": ("Folder depth limit reached", "目录深度达到上限"),
    "main_probe_limit": ("Main file search limit reached", "主稿检查达到上限"),
    "source_budget": ("Source size limit reached", "源码总量达到上限"),
    "input_limit": ("Input limit reached", "引用检查达到上限"),
    "unreadable_directory": ("Could not read a directory", "部分目录无法读取"),
    "unreadable_source": ("Could not read a source", "无法读取源码"),
    "long_preamble": ("Long preamble", "导言区过长"),
    "macro_input": ("Macro input skipped", "跳过宏定义中的引用"),
    "unterminated_environment": ("Unclosed example environment", "示例环境未结束"),
    "source_incomplete": ("Partial source", "源码读取不完整"),
    "custom_input_resolution": ("Check custom search paths", "请核实自定义搜索路径"),
    "nonliteral_command": ("Dynamic input skipped", "跳过动态引用"),
    "unchecked_reference": ("Reference outside supported scope", "引用超出检查范围"),
    "unresolved_input": ("Could not resolve input", "找不到引用文件"),
    "changed_during_check": ("File changed during check", "检查期间文件发生变化"),
    "log_incomplete": ("Partial log", "日志读取不完整"),
    "error": ("Error", "错误"), "warning": ("Warning", "警告"),
    "overfull": ("Overfull", "排版溢出"), "underfull": ("Underfull", "排版过松"),
    "missing_font": ("Missing font or glyph", "缺失字体或字形"),
    "missing_citation": ("Missing citation", "缺失文献引用"),
    "undefined_reference": ("Undefined reference", "未定义交叉引用"),
}
NEXT_ZH = {
    "choose": "请指定要检查的主稿或交付文件。多份导出可能来自不同构建。",
    "not_found": "请指定项目内的 TeX 主稿或导出的 PDF。",
    "missing_pdf": "请核对输出路径，或在原项目中按既有流程生成 PDF。",
    "incomplete_pdf": "请等待 PDF 写入完成，或重新检查导出结果。",
    "stale": "请核对上面列出的文件，按原流程重新编译后再检查 PDF。",
    "unknown": "请先核实未检查到的路径和命令，再判断 PDF 是否包含最新内容。",
    "pdf_only": "如需确认版本，请提供与 PDF 对应的主稿。",
    "current": "请在 PDF 里查看修改位置。单凭文件时间无法确认内容一致。",
    "old_log": "这份日志早于部分输入文件，请核对本次构建生成的日志。",
    "error_log": "请先查看所选日志的首个错误，确认最后一次构建结果。",
    "warning_log": "请核对日志提示和对应的 PDF 页面后再发送。",
}


def markdown(data, lang="en"):
    zh = lang=="zh"
    def label(code):
        return LABELS[code][int(zh)]
    def pair(english,chinese):
        return chinese if zh else english
    lines = ["## "+pair("Paper check","论文交付检查")+" · "+label(data["verdict"]), ""]
    if data["status"]!=data["verdict"]:
        lines.append("- "+label(data["status"]))
    if data["main"]:
        lines.append(pair("- Main — ","- 主稿　")+quoted(data["main"]))
    if data["pdf"]:
        lines.append("- PDF · "+quoted(data["pdf"]["path"])+" ("+str(data["pdf"]["bytes"])+pair(" bytes)"," 字节)"))
    elif data.get("requested_pdf"):
        lines.append(pair("- Requested PDF — ","- 指定的 PDF　")+quoted(data["requested_pdf"]))
    lines.extend(pair("- Candidate — ","- 候选　")+quoted(name) for name in data["candidates"])
    if data["inputs_checked"]:
        lines.append(pair("- Checked inputs — ","- 核对文件数　")+str(data["inputs_checked"]))
    for name in data["newer_inputs"]:
        lines.append(pair("- Newer input — ","- 更新的文件　")+quoted(name))
    for issue in data["issues"]:
        location = (issue["source"] or "")+(":"+str(issue["line"]) if issue["line"] else "")
        lines.append("- "+label(issue["reason"])+(" · "+quoted(location) if location else "")+
                     (" · "+quoted(issue["input"]) if issue["input"] else ""))
    log = data["log"]
    if log:
        older = pair(" (older than input)","（早于输入文件）") if log["older_than_inputs"] else ""
        lines.append(pair("- Log — ","- 日志　")+quoted(log["path"])+older)
        lines.extend("- "+label(name)+" × "+str(count) for name,count in sorted(log["counts"].items()))
        for sample in log["samples"][:5]:
            hint,num = sample["source_line_hint"],sample["log_line"]
            lines.append("  - "+label(sample["category"])+pair(f" at log line {num}",f" · 日志第 {num} 行")+
                         (pair(f", possible source line {hint}",f"，可能对应源文件第 {hint} 行") if hint else ""))
    if data["partial"]:
        lines.append(pair("- Coverage is partial.","- 仅检查了可识别的部分内容。"))
    lines.extend(["",NEXT_ZH[next_action(data["status"],log)] if zh else data["next"]])
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument("project",help="An explicitly selected project directory")
    parser.add_argument("--main",help="Project-relative .tex file")
    parser.add_argument("--pdf",help="Project-relative .pdf file, alone or paired with --main")
    parser.add_argument("--log",help="Optional project-relative .log to categorize without exposing its contents")
    parser.add_argument("--lang",choices=("en","zh"),default="en",help="Markdown report language")
    parser.add_argument("--json",action="store_true",help="Print a structured report instead of Markdown")
    parser.add_argument("--version",action="version",version="texview-paper-check "+VERSION)
    args = parser.parse_args(argv)
    try:
        if not all(hasattr(os,k) for k in ("O_NOFOLLOW","O_DIRECTORY")) or os.open not in os.supports_dir_fd:
            raise ValueError("File safety checks require Linux or macOS. On Windows run inside WSL.")
        for name,ext in ((args.main,".tex"),(args.pdf,".pdf"),(args.log,".log")):
            if name is not None and (not safe_name(name) or Path(name).suffix.lower()!=ext):
                raise ValueError("Use a project-relative "+ext+" path without links or hidden components.")
        root = os.open(os.path.normpath(args.project),os.O_DIRECTORY|os.O_RDONLY|os.O_NOFOLLOW)
        try:
            report = Preflight(root).run(args.main,args.pdf,args.log)
        finally:
            os.close(root)
    except (OSError, ValueError, OverflowError) as exc:
        message = str(exc) if isinstance(exc,ValueError) and not isinstance(exc,UnicodeError) else (
            "Cannot check the selected project or file. Verify paths, permissions and links.")
        if args.json:
            print(json.dumps({"schema":1,"verdict":"blocked","status":"unavailable","error":message}))
        else:
            print("Paper check · "+message,file=sys.stderr)
        return 2
    print(json.dumps(report,ensure_ascii=True,sort_keys=True) if args.json else markdown(report,args.lang))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
