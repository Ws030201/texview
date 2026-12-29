"""Bounded, in-memory inspection of images and captions embedded in Word files."""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import struct
import time
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path

from .files import FIGURE_MIME, Problem, open_local, version

# Word is an optional caption/illustration source for an explicitly selected PDF.
# Nothing is extracted to disk. Only in-document, embedded pictures are eligible.
WORD_LIMIT = 16 * 1024**2
WORD_ERRORS = (
    ET.ParseError,
    OSError,
    KeyError,
    ValueError,
    RuntimeError,
    OverflowError,
    zipfile.BadZipFile,
    EOFError,
    zlib.error,
    Problem,
)


@contextlib.contextmanager
def word_package(root, doc, expected):
    with open_local(root, doc, allowed={".docx"}) as src:
        st = os.fstat(src.fileno())
        if version(st) != expected:
            raise Problem(412, "文档正在更新")
        if st.st_size > 256 * 1024**2 or src.read(4) != b"PK\x03\x04":
            raise ValueError("Word 文件过大或格式异常")
        # Limit the central directory before ZipFile allocates one object per entry.
        src.seek(max(0, st.st_size - 65557))
        tail = src.read(65557)
        pos = tail.rfind(b"PK\x05\x06")
        if (
            pos < 0
            or len(tail) - pos < 22
            or (pos >= 20 and tail[pos - 20 : pos - 16] == b"PK\x06\x07")
        ):
            raise ValueError("Word 压缩目录不完整")
        count, length = struct.unpack_from("<HI", tail, pos + 10)
        if count > 4096 or length > 2 * 1024**2:
            raise ValueError("Word 压缩目录过大")
        with zipfile.ZipFile(src) as z:
            entries = z.infolist()
            if len(entries) > 4096 or len({e.filename for e in entries}) != len(entries):
                raise ValueError("Word 附件过多或重名")
            yield z
        if version(os.fstat(src.fileno())) != expected:
            raise Problem(412, "文档正在更新")


def word_bytes(z, path, limit=WORD_LIMIT):
    info = z.getinfo(path)
    if info.file_size > limit or info.compress_type not in (
        zipfile.ZIP_STORED,
        zipfile.ZIP_DEFLATED,
    ):
        raise ValueError("Word 内容超过预览限制")
    with z.open(info) as stream:
        data = stream.read(limit + 1)
    if len(data) != info.file_size:
        raise ValueError("Word 写入未完成")
    return data


def word_xml(z, path):
    data = word_bytes(z, path, 12 * 1024**2).decode("utf-8-sig")
    if "<!DOCTYPE" in data or "<!ENTITY" in data or "\x00" in data:
        raise ValueError("不支持此 XML")
    return ET.fromstring(data)


def word_figures(root, doc, expected):
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    r = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    drawing = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    with word_package(root, doc, expected) as z:
        rels = (
            word_xml(z, "word/_rels/document.xml.rels")
            if "word/_rels/document.xml.rels" in z.NameToInfo
            else ()
        )
        media = {
            a.get("Id"): "word/" + a.get("Target")
            for a in rels
            if a.get("TargetMode", "Internal") == "Internal"
            and a.get("Type", "").endswith("/image")
            and re.fullmatch(r"media/[\w.-]+\.(?:png|jpe?g)", a.get("Target", ""), re.I)
        }
        body = word_xml(z, "word/document.xml").find(w + "body")
        if body is None:
            raise ValueError("缺少 Word 正文")
        stamp = int(time.mktime(z.getinfo("word/document.xml").date_time + (0, 0, -1)))
        figures, labels = [], set()
        partial = False
        pending = None
        for para in body.findall(w + "p"):
            blip = para.find(".//" + drawing + "blip")
            if blip is not None:
                pending = media.get(blip.get(r + "embed"))
            style = para.find(w + "pPr/" + w + "pStyle")
            if style is None or style.get(w + "val", "").casefold() not in ("caption", "题注"):
                continue
            title = " ".join("".join(v.text or "" for v in para.iter(w + "t")).split())[:650]
            match = re.match(r"^(Figure|Fig\.?|Table|图|表)\s*(\d{1,5})(?!\d)", title, re.I)
            if not match:
                continue
            if len(figures) >= 256:
                partial = True
                break
            table = match[1].lower() in ("table", "表")
            label = match[1] + " " + match[2]
            unique = label if label not in labels else label + "-" + str(len(figures))
            labels.add(label)
            ident = hashlib.sha256((doc + "\0" + unique).encode()).hexdigest()[:20]
            item = {
                "path": "",
                "id": ident,
                "label": label,
                "caption": title,
                "kind": "table" if table else "inline",
            }
            if not table and pending:
                member = z.NameToInfo.get(pending)
                if member and 0 < member.file_size <= WORD_LIMIT:
                    ext = Path(pending).suffix.lower()
                    v = hashlib.sha256((expected + "\0" + pending).encode()).hexdigest()[:28]
                    item.update(
                        kind="image",
                        path=f"Figure-{int(match[2]):02d}" + ext,
                        size=member.file_size,
                        mtime=stamp,
                        ns=stamp * 10**9,
                        v=v,
                        _word=(doc, expected, pending),
                    )
                else:
                    partial = True
                pending = None
            figures.append(item)
    return figures, stamp * 10**9, partial


def word_picture(root, item):
    doc, expected, member = item["_word"]
    try:
        with word_package(root, doc, expected) as z:
            data = word_bytes(z, member)
    except Problem:
        raise
    except WORD_ERRORS as e:
        raise Problem(415, "暂时无法读取 Word 插图") from e
    ext = Path(member).suffix.lower()
    if not data.startswith(b"\x89PNG\r\n\x1a\n" if ext == ".png" else b"\xff\xd8\xff"):
        raise Problem(415, "Word 插图格式不匹配")
    return data, FIGURE_MIME[ext]
