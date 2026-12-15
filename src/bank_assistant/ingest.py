"""Turn PDF, Word and Excel files into chunks that remember where they came from.

Every chunk keeps enough location data to build a citation:
PDF -> page and section heading, Word -> heading path, Excel -> sheet and row.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .text import looks_turkish

MAX_CHARS = 900  # target chunk size; sections longer than this are split on sentences
SUPPORTED = {".pdf", ".docx", ".xlsx"}


@dataclass
class Chunk:
    id: str
    doc_id: str
    doc_title: str
    doc_type: str
    lang: str
    text: str
    section: str | None = None
    page: int | None = None
    sheet: str | None = None
    row: int | None = None
    fields: dict = field(default_factory=dict)  # Excel rows: column -> value

    @property
    def location(self) -> str:
        if self.doc_type == "xlsx":
            return f"{self.sheet}, row {self.row}"
        parts = []
        if self.page:
            parts.append(f"p. {self.page}")
        if self.section:
            parts.append(self.section)
        return " · ".join(parts)

    @property
    def label(self) -> str:
        return f"{self.doc_title} — {self.location}"

    @property
    def search_text(self) -> str:
        """Text used for indexing: the chunk plus its document and section, so a
        chunk that only says "%40" still matches a query about card payments."""
        head = " / ".join(p for p in (self.doc_title, self.section or self.sheet) if p)
        return f"{head}\n{self.text}"

    def to_dict(self) -> dict:
        d = asdict(self)
        d["location"] = self.location
        d["label"] = self.label
        return d


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_SENTENCE_END = re.compile(r"(?<=[.!?:])\s+(?=[A-ZÇĞİÖŞÜ0-9\"(])")


def split_long(text: str, limit: int = MAX_CHARS) -> list[str]:
    if len(text) <= limit:
        return [text]
    pieces, current = [], ""
    for sentence in _SENTENCE_END.split(text):
        if current and len(current) + len(sentence) + 1 > limit:
            pieces.append(current.strip())
            current = ""
        current += sentence + " "
    if current.strip():
        pieces.append(current.strip())
    return pieces


def _doc_lang(text: str) -> str:
    return "tr" if looks_turkish(text[:3000]) else "en"


def _chunk_id(doc_id: str, n: int) -> str:
    stem = re.sub(r"[^a-z0-9]+", "-", Path(doc_id).stem.lower()).strip("-")
    return f"{stem}.{n}"


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------

_HEADING = re.compile(r"^(\d{1,2}(?:\.\d{1,2})*\.?)\s+\S.{0,80}$")


def _is_heading(line: str) -> bool:
    return bool(_HEADING.match(line)) and not line.rstrip().endswith((".", ",", ";")) and len(line) < 90


def load_pdf(path: Path) -> list[Chunk]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    title = (reader.metadata.title if reader.metadata else None) or path.stem
    pages = [(p.extract_text() or "").splitlines() for p in reader.pages]

    # Lines that repeat on most pages (running headers and footers) are noise.
    # Digits are masked so "Sayfa 1" and "Sayfa 2" count as the same line.
    def key(line: str) -> str:
        return re.sub(r"\d+", "#", line.strip())

    counts = Counter(key(l) for lines in pages for l in set(lines))
    repeated = {k for k, c in counts.items() if len(pages) > 1 and c >= max(2, len(pages) * 0.6)}

    lang = _doc_lang(" ".join(" ".join(p) for p in pages))
    chunks: list[Chunk] = []
    section: str | None = None
    buf: list[str] = []
    buf_page = 1

    def flush():
        nonlocal buf
        body = " ".join(buf).strip()
        body = re.sub(r"\s+", " ", body)
        if body:
            for piece in split_long(body):
                chunks.append(Chunk(_chunk_id(path.name, len(chunks)), path.name, title, "pdf", lang, piece,
                                    section=section, page=buf_page))
        buf = []

    for page_no, lines in enumerate(pages, start=1):
        for raw in lines:
            line = raw.strip()
            if not line or key(line) in repeated or line == title:
                continue
            if _is_heading(line):
                flush()
                section = line
                buf_page = page_no
                continue
            if not buf:
                buf_page = page_no
            buf.append(line)
        # A section that continues on the next page becomes a new chunk there,
        # so the page number in the citation is always right.
        flush()
    flush()
    return chunks


# ---------------------------------------------------------------------------
# Word
# ---------------------------------------------------------------------------


def load_docx(path: Path) -> list[Chunk]:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    d = docx.Document(str(path))
    title = d.core_properties.title or path.stem
    all_text = " ".join(p.text for p in d.paragraphs)
    lang = _doc_lang(all_text)

    chunks: list[Chunk] = []
    path_stack: list[tuple[int, str]] = []
    buf: list[str] = []

    def section_name() -> str | None:
        return " > ".join(t for _, t in path_stack) or None

    def flush():
        nonlocal buf
        body = "\n".join(buf).strip()
        if body:
            for piece in split_long(body):
                chunks.append(Chunk(_chunk_id(path.name, len(chunks)), path.name, title, "docx", lang, piece,
                                    section=section_name()))
        buf = []

    body = d.element.body
    for child in body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = Paragraph(child, d)
            text = para.text.strip()
            if not text:
                continue
            style = (para.style.name if para.style is not None else "") or ""
            if style == "Title" or text == title:
                continue
            m = re.match(r"Heading (\d)", style)
            if m:
                flush()
                level = int(m.group(1))
                path_stack[:] = [(lv, t) for lv, t in path_stack if lv < level]
                path_stack.append((level, text))
                continue
            buf.append(text)
        elif tag == "tbl":
            table = Table(child, d)
            rows = [[c.text.strip() for c in r.cells] for r in table.rows]
            if not rows:
                continue
            header, data = rows[0], rows[1:]
            # Each table row becomes a readable line: "Header: value; Header: value".
            for r in data:
                buf.append("; ".join(f"{h}: {v}" for h, v in zip(header, r)))
    flush()
    return chunks


# ---------------------------------------------------------------------------
# Excel
# ---------------------------------------------------------------------------


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def load_xlsx(path: Path) -> list[Chunk]:
    from openpyxl import load_workbook

    wb = load_workbook(str(path), read_only=True, data_only=True)
    title = wb.properties.title or path.stem
    chunks: list[Chunk] = []
    lang = "tr"
    for ws in wb.worksheets:
        rows = [[_cell(v) for v in r] for r in ws.iter_rows(values_only=True)]
        # The header is the first row with at least two filled cells (row 1 may be a note).
        header_idx = next((i for i, r in enumerate(rows) if sum(bool(c) for c in r) >= 2), None)
        if header_idx is None:
            continue
        header = rows[header_idx]
        for i in range(header_idx + 1, len(rows)):
            r = rows[i]
            if not any(r):
                continue
            fields = {h: v for h, v in zip(header, r) if h}
            text = f"{ws.title}: " + " | ".join(f"{h}: {v}" for h, v in fields.items() if v)
            chunks.append(Chunk(_chunk_id(path.name, len(chunks)), path.name, title, "xlsx", lang, text,
                                sheet=ws.title, row=i + 1, fields=fields))
    wb.close()
    return chunks


LOADERS = {".pdf": load_pdf, ".docx": load_docx, ".xlsx": load_xlsx}


def load_file(path: Path) -> list[Chunk]:
    return LOADERS[path.suffix.lower()](path)


def load_folder(folder: Path) -> list[Chunk]:
    chunks: list[Chunk] = []
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() in SUPPORTED and not path.name.startswith("~$"):
            chunks.extend(load_file(path))
    return chunks


def folder_fingerprint(folder: Path) -> str:
    h = hashlib.sha256()
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() in SUPPORTED:
            h.update(path.name.encode())
            h.update(path.read_bytes())
    return h.hexdigest()[:16]
