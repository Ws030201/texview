"""Literal TeX inputs and figures. No macro expansion or execution."""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

from .files import FIGURE_MIME, Problem, file_info, open_local

GRAPHICS_EXT = (".pdf", ".png", ".jpg", ".jpeg", ".webp", ".PDF", ".PNG", ".JPG", ".JPEG")
TEX_ACTION = re.compile(
    r"\\(documentclass|input|include|subfile|graphicspath|includegraphics|"
    r"DeclareGraphicsExtensions|caption|subcaption|label|begin|end|endinput|"
    r"(?P<define>(?:new|renew|provide)command|(?:new|renew)environment|"
    r"(?:New|Renew|Provide|Declare)Document(?:Command|Environment)|"
    r"DeclareRobustCommand|[egx]?def))\b\*?"
)
TEX_SKIP = re.compile(
    r"\\begin\{(verbatim\*?|lstlisting|minted|comment|filecontents\*?)\}.*?\\end\{\1\}"
    r"|\\verb\*?([^\w\s]).*?\2|\\iffalse\b.*?\\fi\b",
    re.S,
)


def tex_group(text, pos, left="{", right="}"):
    """Return the balanced argument (including nested braces inside optional arguments)."""
    while pos < len(text) and text[pos].isspace():
        pos += 1
    if pos >= len(text) or text[pos] != left:
        return None, pos
    start = pos + 1
    pos = start
    depth, braces = 1, 0
    while pos < min(len(text), start + 8192):
        char = text[pos]
        if char == "\\":
            pos += 2
            continue
        if left == "[" and char in "{}":
            braces = max(0, braces + (1 if char == "{" else -1))
        elif not braces:
            if char == left:
                depth += 1
            elif char == right:
                depth -= 1
                if not depth:
                    return text[start:pos].strip(), pos + 1
        pos += 1
    return None, start


def definition_end(text, pos, action):
    """Do not publish files mentioned solely inside macro or environment definitions."""
    if action.endswith("def"):
        pos = text.find("{", pos)
        if pos < 0:
            return len(text)
    else:
        name, pos = tex_group(text, pos)
        if name is None:
            raw = re.match(r"\\(?:[a-zA-Z@]+|.)", text[pos : pos + 1024])
            if not raw:
                return len(text)
            pos += len(raw[0])
        if "Document" in action:
            _, pos = tex_group(text, pos)
        else:
            for _ in range(2):
                _, pos = tex_group(text, pos, "[", "]")
    for _ in range(2 if action.lower().endswith("environment") else 1):
        body, pos = tex_group(text, pos)
        if body is None:
            return len(text)
    return pos


def inspect_tex(root, rel):
    try:
        with open_local(root, rel, allowed={".tex"}) as f:
            text = f.read(1024 * 1024 + 1)
            limited = len(text) > 1024 * 1024
            text = text[: 1024 * 1024].decode("utf-8", "ignore")
    except (OSError, Problem, ValueError):
        return "", ()
    text = re.sub(r"(?<!\\)%[^\n]*", "", text)
    text = TEX_SKIP.sub(lambda m: "\n" * m[0].count("\n"), text)
    events = []
    docclass = ""
    pos = last = 0
    line = 1
    while len(events) < 4096 and (item := TEX_ACTION.search(text, pos)):
        line += text.count("\n", last, item.start())
        last = item.start()
        action = item[1]
        if action == "endinput":
            break
        if item["define"]:
            pos = definition_end(text, item.end(), action)
            if r"\includegraphics" in text[item.end() : pos]:
                limited = True
            continue
        option, pos = tex_group(text, item.end(), "[", "]")
        value, pos = tex_group(text, pos)
        if (
            value is None
            and action == "input"
            and (plain := re.match(r"[^\s{}%\\]+", text[pos : pos + 1024]))
        ):
            value = plain[0]
            pos += len(value)
        if not value:
            continue
        if action == "documentclass":
            if item.start() < 65536:
                docclass = value[:100]
        elif action == "end" and value == "document":
            break
        elif action in ("begin", "end") and value not in {
            "figure",
            "figure*",
            "wrapfigure",
            "subfigure",
            "sidewaysfigure",
            "table",
            "table*",
            "sidewaystable",
            "wraptable",
        }:
            continue
        else:
            events.append((action, value[:2048], line, (option or "")[:512]))
    if limited or len(events) >= 4096:
        events.append(("partial", "", line, ""))
    return docclass, tuple(events)


def is_main_tex(p: Path, root=None) -> bool:
    root = root or p.parent
    return bool(inspect_tex(root, p.relative_to(root).as_posix())[0])


def literal_path(value):
    value = value.strip().strip('"')
    value = re.sub(r"\\([_ %&#])", r"\1", value)
    if (
        not value
        or value.startswith(("/", "~"))
        or len(value) > 1024
        or re.search(r"[\\{}\x00-\x1f]|^[a-zA-Z]+:", value)
    ):
        return ""
    return value


def project_relative(base, ref):
    path = os.path.normpath(base / ref)
    if path.startswith("/") or any(s.startswith(".") for s in path.split("/")):
        return ""
    return path


def plain_caption(text):
    text = re.sub(r"\\(?:label|index)\s*\{[^{}]*\}", "", text)
    text = re.sub(
        r"\\(?:textbf|textit|texttt|textrm|textsf|emph|mbox|protect|small|footnotesize)\b", "", text
    )
    text = re.sub(r"\\([_ %&#])", r"\1", text)
    return " ".join(text.translate(str.maketrans({"~": " ", "{": "", "}": "", "$": ""})).split())[
        :512
    ]


def paper_inputs(root, main, cache, get_source, watched, budget):
    """Walk literal references in reading order. Preserve figure groups across inputs."""
    folders = []
    extensions = GRAPHICS_EXT
    used = set()
    groups = []
    figures = []
    work = [(main, iter(cache[main][2]))]
    used.add(main)
    partial = False
    remaining = 4096

    def resolve(key, value):
        nonlocal partial, remaining
        raw = literal_path(value)
        if not raw:
            partial = True
            return None
        bases = list(dict.fromkeys([Path(main).parent, Path(key).parent, Path(".")]))
        ext = Path(raw).suffix.lower()
        known = ext in FIGURE_MIME or ext in (".eps", ".svg", ".tiff", ".tif", ".ps", ".bmp")
        endings = ("",) if known else extensions
        first = ""
        for base in bases:
            for folder in [*folders, ""]:
                name = project_relative(base / folder, raw)
                if not name:
                    continue
                first = first or name
                for suffix in endings:
                    path = name + suffix
                    if remaining <= 0 or budget[0] <= 0:
                        partial = True
                        return None
                    remaining -= 1
                    budget[0] -= 1
                    info = file_info(root, path)
                    if watched is not None:
                        watched[path] = info["v"] if info else None
                    if info:
                        kind = "pdf" if Path(path).suffix.lower() == ".pdf" else "image"
                        if Path(path).suffix.lower() not in FIGURE_MIME:
                            kind = "unsupported"
                        return {**info, "kind": kind}
        return {"path": first, "kind": "missing"} if first else None

    while work:
        key, events = work[-1]
        step = next(events, None)
        if step is None:
            work.pop()
            continue
        action, value, line, option = step
        if action == "partial":
            partial = True
        elif action in ("input", "include", "subfile"):
            ref = literal_path(value)
            if not ref or len(used) >= 2048:
                partial = True
                continue
            if not ref.lower().endswith(".tex"):
                ref += ".tex"
            for base in dict.fromkeys((Path(main).parent, Path(key).parent, Path("."))):
                child = project_relative(base, ref)
                if child in used:
                    break
                if child and get_source(child):
                    used.add(child)
                    work.append((child, iter(cache[child][2])))
                    break
        elif action == "graphicspath":
            folders = [p for d in re.findall(r"\{([^{}]+)\}", value) if (p := literal_path(d))][:20]
        elif action == "DeclareGraphicsExtensions":
            extensions = (
                tuple(v.strip() for v in value.split(",") if v.strip().lower() in FIGURE_MIME)[:12]
                or GRAPHICS_EXT
            )
        elif action == "begin":
            groups.append({"start": len(figures), "env": value, "source": key, "line": line})
        elif action == "end" and groups:
            group = groups.pop()
            start = group["start"]
            if start == len(figures) and group.get("caption") and group["env"] != "subfigure":
                if len(figures) >= 256:
                    partial = True
                    break
                kind = "table" if "table" in group["env"] else "inline"
                ident = hashlib.sha256(f"{key}\0{kind}\0{group['line']}".encode()).hexdigest()[:20]
                figures.append(
                    {
                        "kind": kind,
                        "id": ident,
                        "source": group["source"],
                        "line": group["line"],
                        "path": "",
                    }
                )
            for fig in figures[start:]:
                for k in ("caption", "label"):
                    if k in group:
                        fig.setdefault(k, group[k])
        elif action in ("caption", "subcaption", "label") and groups:
            if action == "label":
                groups[-1]["label"] = value[:128]
            else:
                groups[-1]["caption"] = plain_caption(value)
                if label := re.search(r"\\label\{([^{}]+)\}", value):
                    groups[-1]["label"] = label[1][:128]
        elif action == "includegraphics":
            if len(figures) >= 256 or budget[0] <= 0:
                partial = True
                break
            asset = resolve(key, value)
            if not asset:
                continue
            page = re.search(r"(?:^|,)\s*page\s*=\s*(\d{1,5})\b", option)
            page = max(1, int(page[1])) if page else 1
            ident = hashlib.sha256(f"{main}\0{key}\0{value}\0{len(figures)}".encode()).hexdigest()[
                :20
            ]
            figures.append({**asset, "id": ident, "source": key, "line": line, "page": page})
    return used, figures, partial
