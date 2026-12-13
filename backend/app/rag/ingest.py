"""文档文本抽取：把上传的文件字节转换为 `[{text, page}]` 列表。

支持格式：
- .md / .markdown / .txt：按编码探测解码（utf-8 → gb18030 → latin-1）
- .html / .htm：去标签（丢弃 script/style 等），块级元素换段，实体反转义
- .pdf：pypdf 按页抽取，page 从 1 开始
- .docx：zipfile 读取 word/document.xml 解析段落（标题样式转为 Markdown `#`）
- .csv：首行为表头，每行转换为「列: 值 | 列: 值」一段
- .json：对象展平为「路径: 值」行；对象数组每个元素一段

非分页格式 page 为 None。另外提供检索/核查共用的轻量文本相似度工具（grams / overlap_ratio）。
"""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from html.parser import HTMLParser
from typing import Any
from xml.etree import ElementTree as ET

from ..errors import DomainValueError

# 单个文件最大字节数（防止超大上传拖垮进程）
MAX_BYTES = 50 * 1024 * 1024
# docx 内 document.xml 解压后上限（防 zip 炸弹）
MAX_DOCX_XML = 200 * 1024 * 1024

SUPPORTED_EXTS: dict[str, str] = {
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".txt": "text/plain",
    ".html": "text/html",
    ".htm": "text/html",
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".csv": "text/csv",
    ".json": "application/json",
}


# ------------------------------------------------------------------ 文件名工具
def safe_basename(filename: str | None) -> str:
    """只取文件名部分（去掉任何目录成分，防止路径穿越类输入被后续误用）。"""
    if not filename:
        return ""
    name = str(filename).replace("\\", "/").rsplit("/", 1)[-1]
    name = name.replace("\x00", "").strip()
    return "" if name in (".", "..") else name


def file_ext(filename: str | None) -> str:
    """小写扩展名（含点），无扩展名返回空串。"""
    name = safe_basename(filename)
    if "." not in name.strip("."):
        return ""
    return "." + name.rsplit(".", 1)[-1].lower()


def guess_mime(filename: str | None) -> str:
    return SUPPORTED_EXTS.get(file_ext(filename), "application/octet-stream")


def title_from_filename(filename: str | None) -> str:
    """文件名去扩展名作为默认标题。"""
    name = safe_basename(filename)
    if not name:
        return ""
    ext = file_ext(name)
    return name[: -len(ext)] if ext else name


# ------------------------------------------------------------------ 解码
def decode_bytes(data: bytes) -> str:
    """按 utf-8(含 BOM) → utf-16(有 BOM 时) → gb18030 → latin-1 的顺序尝试解码。"""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            pass
    for enc in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _norm_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


# ------------------------------------------------------------------ HTML
class _HTMLText(HTMLParser):
    """极简 HTML → 文本转换器。"""

    SKIP = {"script", "style", "noscript", "template", "svg", "head", "iframe"}
    BLOCK = {"p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "table",
             "section", "article", "header", "footer", "blockquote", "pre", "hr", "dt", "dd", "dl",
             "main", "nav", "aside", "figure", "figcaption", "title", "td", "th"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0
        self._in_title = False
        self.title = ""

    def handle_starttag(self, tag: str, attrs) -> None:  # noqa: ANN001
        if tag == "title":
            self._in_title = True
        if tag in self.SKIP:
            self._skip_depth += 1
            return
        if tag in self.BLOCK:
            self.parts.append("\n")
        if tag in ("td", "th"):
            self.parts.append(" ")

    def handle_startendtag(self, tag: str, attrs) -> None:  # noqa: ANN001
        if tag in ("br", "hr"):
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        if tag in self.SKIP:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        if self._skip_depth:
            return
        self.parts.append(data)

    def text(self) -> str:
        raw = "".join(self.parts)
        lines = [re.sub(r"[ \t\u00a0\u3000]+", " ", ln).strip() for ln in raw.split("\n")]
        return "\n\n".join(ln for ln in lines if ln)


def html_to_text(html: str) -> str:
    """去标签，保留可读文本（块级元素分段）。"""
    p = _HTMLText()
    try:
        p.feed(html)
        p.close()
    except Exception:  # noqa: BLE001  HTMLParser 极少抛错，兜底用正则
        return re.sub(r"<[^>]+>", " ", html)
    return p.text()


# ------------------------------------------------------------------ PDF
def _extract_pdf(data: bytes) -> list[dict]:
    try:
        from pypdf import PdfReader
    except ImportError as e:  # pragma: no cover - 依赖已在 SPEC 中声明
        raise DomainValueError("ERR_INGEST_PYPDF_MISSING") from e
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                dec_ok = reader.decrypt("")
            except Exception as e:  # noqa: BLE001
                raise DomainValueError("ERR_INGEST_PDF_ENCRYPTED") from e
            if not dec_ok:
                raise DomainValueError("ERR_INGEST_PDF_ENCRYPTED")
        out: list[dict] = []
        for i, page in enumerate(reader.pages, start=1):
            try:
                txt = page.extract_text() or ""
            except Exception as e:  # noqa: BLE001
                if "decrypt" in type(e).__name__.lower() or "crypt" in str(e).lower():
                    raise DomainValueError("ERR_INGEST_PDF_ENCRYPTED") from e
                txt = ""
            txt = _norm_newlines(txt).strip()
            if txt:
                out.append({"text": txt, "page": i})
        return out
    except ValueError:
        raise
    except Exception as e:  # noqa: BLE001
        raise DomainValueError("ERR_INGEST_PDF_PARSE_FAILED", params={"reason": str(e)}) from e


# ------------------------------------------------------------------ DOCX
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _docx_heading_level(p: ET.Element) -> int:
    """从段落样式推断标题级别（Heading1 / 标题 1 / 1），非标题返回 0。"""
    ppr = p.find(f"{_W}pPr")
    if ppr is None:
        return 0
    style = ppr.find(f"{_W}pStyle")
    if style is None:
        return 0
    val = style.get(f"{_W}val") or ""
    m = re.match(r"^(?:heading|标题)\s*(\d)$", val.strip(), re.I)
    if m:
        return min(int(m.group(1)), 6)
    if val.lower() == "title":
        return 1
    return 0


def _extract_docx(data: bytes) -> list[dict]:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise DomainValueError("ERR_INGEST_DOCX_INVALID_ZIP") from e
    with zf:
        try:
            info = zf.getinfo("word/document.xml")
        except KeyError as e:
            raise DomainValueError("ERR_INGEST_DOCX_MISSING_XML") from e
        if info.file_size > MAX_DOCX_XML:
            raise DomainValueError("ERR_INGEST_DOCX_TOO_LARGE")
        try:
            with zf.open(info, "r") as fp:
                xml = fp.read(MAX_DOCX_XML + 1)
        except zipfile.BadZipFile as e:
            raise DomainValueError("ERR_INGEST_DOCX_INVALID_ZIP") from e
        if len(xml) > MAX_DOCX_XML:
            raise DomainValueError("ERR_INGEST_DOCX_TOO_LARGE")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        raise DomainValueError("ERR_INGEST_DOCX_PARSE_FAILED", params={"reason": str(e)}) from e
    paras: list[str] = []
    for p in root.iter(f"{_W}p"):
        buf: list[str] = []
        for el in p.iter():
            tag = el.tag
            if tag == f"{_W}t" and el.text:
                buf.append(el.text)
            elif tag == f"{_W}tab":
                buf.append("\t")
            elif tag in (f"{_W}br", f"{_W}cr"):
                buf.append("\n")
        line = "".join(buf).strip()
        if not line:
            continue
        level = _docx_heading_level(p)
        paras.append(("#" * level + " " + line) if level else line)
    text = "\n\n".join(paras)
    return [{"text": text, "page": None}] if text.strip() else []


# ------------------------------------------------------------------ CSV
def _extract_csv(text: str) -> list[dict]:
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|，")
    except csv.Error:
        dialect = csv.excel
    rows = [r for r in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in r)]
    if not rows:
        return []
    header = [h.strip() for h in rows[0]]
    if len(rows) == 1:
        return [{"text": " | ".join(header), "page": None}]
    lines: list[str] = []
    for r in rows[1:]:
        cells = []
        for i, v in enumerate(r):
            v = v.strip()
            if not v:
                continue
            h = header[i] if i < len(header) and header[i] else f"列{i + 1}"
            cells.append(f"{h}: {v}")
        if cells:
            lines.append(" | ".join(cells))
    return [{"text": "\n\n".join(lines), "page": None}] if lines else []


# ------------------------------------------------------------------ JSON
def _flatten_json(obj: Any, prefix: str, out: list[str], depth: int = 0) -> None:
    if depth > 30:  # 防止病态深嵌套
        out.append(f"{prefix}: {json.dumps(obj, ensure_ascii=False)[:500]}")
        return
    if isinstance(obj, dict):
        if not obj and prefix:
            out.append(f"{prefix}: {{}}")
        for k, v in obj.items():
            _flatten_json(v, f"{prefix}.{k}" if prefix else str(k), out, depth + 1)
    elif isinstance(obj, list):
        if not obj and prefix:
            out.append(f"{prefix}: []")
        for i, v in enumerate(obj):
            _flatten_json(v, f"{prefix}[{i}]", out, depth + 1)
    else:
        val = "" if obj is None else (obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False))
        out.append(f"{prefix}: {val}" if prefix else str(val))


def _extract_json(text: str) -> list[dict]:
    try:
        obj = json.loads(text)
    except ValueError as e:
        raise DomainValueError("ERR_INGEST_JSON_PARSE_FAILED", params={"reason": str(e)}) from e
    paras: list[str] = []
    if isinstance(obj, list) and obj and all(isinstance(x, dict) for x in obj):
        for item in obj:  # 对象数组：每个元素一段
            lines: list[str] = []
            _flatten_json(item, "", lines)
            if lines:
                paras.append("\n".join(lines))
    else:
        lines = []
        _flatten_json(obj, "", lines)
        if lines:
            paras.append("\n".join(lines))
    text_out = "\n\n".join(paras)
    return [{"text": text_out, "page": None}] if text_out.strip() else []


# ------------------------------------------------------------------ 入口
def extract_text(filename: str, data: bytes) -> list[dict]:
    """按扩展名抽取文本，返回 `[{text: str, page: int | None}]`（空页已剔除）。

    参数错误（不支持的格式、空数据、超大文件、损坏文件）抛出 ValueError。
    """
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise DomainValueError("ERR_INGEST_DATA_NOT_BYTES")
    data = bytes(data)
    if len(data) > MAX_BYTES:
        raise DomainValueError("ERR_FILE_TOO_LARGE", params={"max_mb": MAX_BYTES // (1024 * 1024)})
    ext = file_ext(filename)
    if ext not in SUPPORTED_EXTS:
        raise DomainValueError(
            "ERR_INGEST_FORMAT_UNSUPPORTED",
            params={"ext": ext or "(none)", "supported": " ".join(sorted(SUPPORTED_EXTS))},
        )
    if not data:
        return []
    if ext == ".pdf":
        return _extract_pdf(data)
    if ext == ".docx":
        return _extract_docx(data)
    text = _norm_newlines(decode_bytes(data))
    if ext in (".html", ".htm"):
        text = html_to_text(text)
    elif ext == ".csv":
        return _extract_csv(text)
    elif ext == ".json":
        return _extract_json(text)
    text = text.strip()
    return [{"text": text, "page": None}] if text else []


# ------------------------------------------------------------------ 文本相似度小工具（重排 / 核查的离线启发式共用）
_CJK_RUN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")
_CITE = re.compile(r"\[\d+(?:\s*[,，、\-–]\s*\d+)*\]")


def grams(text: str) -> set[str]:
    """特征集合：英文/数字词（≥2 字符）+ 中文二元组（单字串则取单字）。"""
    t = _CITE.sub(" ", (text or "").lower())
    out: set[str] = set(re.findall(r"[a-z0-9]{2,}", t))
    for run in _CJK_RUN.findall(t):
        if len(run) == 1:
            out.add(run)
        else:
            out.update(run[i:i + 2] for i in range(len(run) - 1))
    return out


def overlap_ratio(query: str, text: str) -> float:
    """query 的特征有多大比例出现在 text 中（0~1）。"""
    q = grams(query)
    if not q:
        return 0.0
    return len(q & grams(text)) / len(q)
