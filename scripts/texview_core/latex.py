"""Build settings, engine selection and structured LaTeX diagnostics."""

from __future__ import annotations

import dataclasses
import os
import re
import shutil
import threading
from pathlib import Path

from .files import TEXT, Problem, config_file, open_local, relative_parts, safe, version

ENGINES = {"auto", "pdflatex", "xelatex", "latexmk", "latexmk-xelatex"}
EXTRA_OPTIONS = re.compile(
    r"-(?:synctex=-?[01]|file-line-error|halt-on-error|recorder|interaction=(?:nonstopmode|batchmode)"
    r"|draftmode|8bit|translate-file=cp[0-9a-z]+|no-shell-escape)\Z"
)
INPUT_EXTS = TEXT | {
    ".eps",
    ".png",
    ".jpg",
    ".jpeg",
    ".pdf",
    ".svg",
    ".dat",
    ".tikz",
    ".pgf",
    ".def",
    ".cfg",
    ".clo",
    ".dtx",
    ".fd",
    ".bbx",
    ".cbx",
    ".lbx",
    ".map",
    ".enc",
    ".ttf",
    ".otf",
    ".tfm",
    ".pfb",
    ".gnuplot",
    ".tikzstyles",
    ".ist",
    ".lua",
}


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
        if not isinstance(extra, list) or not all(
            isinstance(a, str) and EXTRA_OPTIONS.fullmatch(a) for a in extra
        ):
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
    mk = config.engine.startswith("latexmk") or (
        config.engine == "auto" and shutil.which("latexmk")
    )
    if mk:
        command = ["latexmk", "-norc", "-xelatex" if cjk else "-pdf"]
    else:
        command = ["xelatex" if cjk else "pdflatex"]
    command += [
        "-interaction=nonstopmode",
        "-file-line-error",
        "-halt-on-error",
        "-no-shell-escape",
        "-recorder",
        *config.extra_args,
    ]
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
            for j in range(i + 1, min(i + 12, len(lines))):
                follow = re.match(
                    r"^\s*\((?:fontspec|xeCJK|natbib|biblatex|hyperref|LaTeX|Font)\)\s*(.+)$",
                    lines[j],
                    re.I,
                )
                if not follow:
                    break
                line = (line + " " + follow[1].strip())[:2500]
                continued = j + 1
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
        elif ("citation" in lower or "citekey" in lower or "bibtex" in lower) and re.search(
            r"undefined|not found|missing|didn.t find|not in", lower
        ):
            category = "missing citation"
        elif ("reference" in lower or "ref " in lower) and "undefined" in lower:
            category = "undefined reference"
        elif (
            "font" in lower
            and re.search(
                r"not found|cannot be found|not loadable|not available|missing|not contain|could not be found|does not exist|not installed|unavailable|font shape .*undefined",
                lower,
            )
        ) or lower.startswith("missing character:"):
            category = "missing font"
        elif (
            line.startswith("!")
            or location
            or " error:" in lower
            or lower.startswith(("emergency stop", "fatal error"))
        ):
            category = "Error"
        elif re.match(r"^(?:LaTeX|Package |Class |pdfTeX |LuaTeX |LaTeX Font ).*Warning", line):
            category = "Warning"
        else:
            continue
        if num is None and (category in {"Error", "missing font"}):
            for follow in lines[i + 1 : i + 14]:
                number = re.match(r"\s*l\.(\d+)", follow)
                if number:
                    num = int(number[1][:8])
                    break
        file = file.removeprefix("./")
        try:
            relative_parts(file)
        except Problem:
            file = main
        key = (category, file, num, line.lstrip("! "))
        if key not in seen:
            seen.add(key)
            records.append({"kind": category, "file": file, "line": num, "message": line})
        if len(records) >= 1000:
            break
    return records


MAX_LOG = 512 * 1024


class BuildLog:
    def __init__(self):
        self.lock = threading.Lock()
        self.buf = ""
        self.start = 0

    def append(self, text):
        with self.lock:
            self.buf += text
            if len(self.buf) > MAX_LOG:
                self.start += len(self.buf) - MAX_LOG
                self.buf = self.buf[-MAX_LOG:]

    def tail(self, offset=0):
        with self.lock:
            end = self.start + len(self.buf)
            reset = offset < self.start or offset > end
            return {
                "log": self.buf if reset else self.buf[offset - self.start :],
                "offset": end,
                "reset": reset,
            }


def matching_log(main, files):
    """Consider only same-stem logs indexed beside this manuscript or its PDF."""
    candidates = [main["path"]]
    if main.get("pdf") and not main.get("ambiguous"):
        candidates.append(main["pdf"])
    paths = (Path(item).with_suffix(".log").as_posix() for item in candidates)
    return max((files[x] for x in paths if x in files), default=None, key=lambda item: item["ns"])


def external_log(p, rel):
    index = p.index.data
    main = next((x for x in index["mains"] if x["path"] == rel), None)
    if not main:
        return None
    files = {x["path"]: x for category in ("docs", "sources") for x in index[category]}
    match = matching_log(main, files)
    if not match:
        return None
    path = match["path"]
    key = (rel, path, match["v"], p.index.rev)
    with open_local(p.root, path, allowed={".log"}) as f:
        st = os.fstat(f.fileno())
        if version(st) != match["v"]:
            return None
        with p.lock:
            if key in p.log_cache:
                return p.log_cache[key]
        f.seek(max(0, st.st_size - MAX_LOG))
        raw = f.read(MAX_LOG)
        if version(os.fstat(f.fileno())) != match["v"]:
            return None
    text = raw.decode("utf-8-sig", "replace")
    if st.st_size > MAX_LOG:
        text = "… 仅显示日志末尾 512 KiB …\n" + text
    issues = parse_log(text, rel)
    for issue in issues:
        local = (Path(rel).parent / issue["file"]).as_posix()
        issue["file"] = next((s for s in (local, issue["file"]) if s in files), rel)
    state = {
        "id": "log-" + match["v"],
        "status": "external",
        "external": path,
        "stale": match["ns"] < main["input_ns"],
        "t": match["mtime"],
        "truncated": st.st_size > MAX_LOG,
        "diagnostics": issues,
        "warnings": sum(d["kind"] != "Error" for d in issues),
    }
    stream = BuildLog()
    stream.append(text)
    with p.lock:
        if len(p.log_cache) >= 4:
            p.log_cache.pop(next(iter(p.log_cache)))
        p.log_cache[key] = (state, stream)
    return state, stream
