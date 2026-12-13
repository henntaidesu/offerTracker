"""The text of an uploaded document (PDF, Word, Excel, PowerPoint, TXT / CSV / Markdown), for the AI 分析 of the 其他资料 of
the entry sheet page (media.py). PDF needs pypdf (requirements.txt; imported when used, so an install without it still
starts); the Office files are zip archives of XML and are read with the standard library. The old binary .doc / .xls / .ppt
are not read: the user is asked to save them as .docx / .xlsx / .pptx. A scanned PDF has no text layer and gives "".
"""
import re
import zipfile
from xml.etree import ElementTree

# documents kept next to the images and videos (PDF, Word, ...): stored and opened. The page sends the type by the file's
# extension, since browsers name some of them differently (a .csv can come as application/vnd.ms-excel)
DOC_TYPES = {
    "application/pdf": ".pdf", "application/msword": ".doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.ms-excel": ".xls", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.ms-powerpoint": ".ppt", "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "text/plain": ".txt", "text/csv": ".csv", "text/markdown": ".md",
}
LEGACY = {"application/msword", "application/vnd.ms-excel", "application/vnd.ms-powerpoint"}
MAX_CHARS = 200_000  # read at most this much; the AI gets less (media.TRANSCRIPT_CHARS)

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


class DocTextError(Exception):
    """code = a media.* code the frontend translates."""

    def __init__(self, code: str, **params):
        super().__init__(code)
        self.code = code
        self.params = params


def extract(path, mime: str) -> str:
    """The document's text, pages / slides / sheets in order; '' when it has none (a scanned PDF)."""
    if mime in LEGACY:
        raise DocTextError("media.doc_legacy")
    if mime.startswith("text/"):
        text = _decode(path.read_bytes())
    elif mime == "application/pdf":
        text = _pdf(path)
    else:
        try:
            with zipfile.ZipFile(path) as z:
                text = _docx(z) if "word" in mime else _xlsx(z) if "sheet" in mime else _pptx(z)
        except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as e:
            raise DocTextError("media.doc_unreadable", detail=str(e)[:300]) from e
    return re.sub(r"\n{3,}", "\n\n", text).strip()[:MAX_CHARS]


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp932", "gb18030"):  # Japanese and Chinese files saved by Excel / Notepad are often not UTF-8
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _pdf(path) -> str:
    try:
        from pypdf import PdfReader
        from pypdf.errors import PyPdfError
    except ImportError as e:
        raise DocTextError("media.pdf_reader_missing") from e
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted and not reader.decrypt(""):
            raise DocTextError("media.doc_encrypted")
        pages, size = [], 0
        for i, page in enumerate(reader.pages, 1):
            text = (page.extract_text() or "").strip()
            if text:
                pages.append(f"--- {i} ---\n{text}")
                size += len(text)
            if size > MAX_CHARS:
                break
        return "\n\n".join(pages)
    except PyPdfError as e:
        raise DocTextError("media.doc_unreadable", detail=str(e)[:300]) from e


def _docx(z: zipfile.ZipFile) -> str:
    root = ElementTree.fromstring(z.read("word/document.xml"))
    lines = []
    for p in root.iter(f"{W}p"):  # paragraphs, table cells included; a tab or break inside one stays a space / new line
        parts = []
        for el in p.iter():
            if el.tag == f"{W}t" and el.text:
                parts.append(el.text)
            elif el.tag == f"{W}tab":
                parts.append("\t")
            elif el.tag in (f"{W}br", f"{W}cr"):
                parts.append("\n")
        lines.append("".join(parts))
    return "\n".join(lines)


def _pptx(z: zipfile.ZipFile) -> str:
    def number(name):
        return int(re.search(r"(\d+)\.xml$", name).group(1))

    slides = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=number)
    out = []
    for name in slides:
        root = ElementTree.fromstring(z.read(name))
        paras = ["".join(t.text or "" for t in p.iter(f"{A}t")) for p in root.iter(f"{A}p")]
        out.append(f"--- {number(name)} ---\n" + "\n".join(x for x in paras if x.strip()))
    return "\n\n".join(out)


def _xlsx(z: zipfile.ZipFile) -> str:
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ElementTree.fromstring(z.read("xl/sharedStrings.xml")).iter(f"{S}si"):
            shared.append("".join(t.text or "" for t in si.iter(f"{S}t")))
    names = _sheet_names(z)
    out = []
    for i, name in enumerate(sorted((n for n in z.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)),
                                    key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1))), 1):
        rows = []
        for row in ElementTree.fromstring(z.read(name)).iter(f"{S}row"):
            cells = []
            for c in row.iter(f"{S}c"):
                v = c.find(f"{S}v")
                if c.get("t") == "s" and v is not None and v.text and v.text.isdigit() and int(v.text) < len(shared):
                    cells.append(shared[int(v.text)])
                elif c.get("t") == "inlineStr":
                    cells.append("".join(t.text or "" for t in c.iter(f"{S}t")))
                else:
                    cells.append(v.text if v is not None and v.text else "")
            if any(x.strip() for x in cells):
                rows.append("\t".join(cells).rstrip())
        out.append(f"--- {names[i - 1] if i <= len(names) else i} ---\n" + "\n".join(rows))
    return "\n\n".join(out)


def _sheet_names(z: zipfile.ZipFile) -> list[str]:
    try:
        return [s.get("name", "") for s in ElementTree.fromstring(z.read("xl/workbook.xml")).iter(f"{S}sheet")]
    except KeyError:
        return []
