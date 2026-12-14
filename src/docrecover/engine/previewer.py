"""In-memory, strictly read-only document preview generator for PDF, Word, Excel, and PowerPoint."""

from __future__ import annotations

import html
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from typing import Optional

from docrecover.engine.raw_volume import read_data_source
from docrecover.models import FileCategory, RecoveredFile, RecoveryStatus

_MAX_PREVIEW_READ_BYTES = 40 * 1024 * 1024
_MAX_EXCEL_ROWS = 120
_MAX_EXCEL_COLS = 30
_MAX_HTML_CHARS = 80_000


@dataclass
class DocumentPreview:
    """Rendered preview payload for PreviewDialog."""

    kind: str  # "pdf" | "html" | "table" | "encrypted" | "unavailable"
    html_content: str = ""
    sheets: list[tuple[str, list[list[str]]]] = field(default_factory=list)
    pdf_bytes: bytes = b""
    pdf_page_count: int = 0
    pdf_fallback_text: str = ""
    truncated: bool = False
    reason_key: str = ""


def render_pdf_page_png(pdf_bytes: bytes, page_index: int, scale: float = 1.6) -> Optional[bytes]:
    """Render a single PDF page to PNG bytes in memory using pypdfium2."""
    try:
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(pdf_bytes)
        try:
            if page_index < 0 or page_index >= len(doc):
                return None
            page = doc[page_index]
            bitmap = page.render(scale=scale)
            pil_img = bitmap.to_pil()
            out = io.BytesIO()
            pil_img.save(out, format="PNG")
            return out.getvalue()
        finally:
            doc.close()
    except Exception:
        return None


def generate_preview(candidate: RecoveredFile, slide_label_template: str = "Slide {num}") -> DocumentPreview:
    """Load candidate bytes strictly in memory and produce a safe preview payload."""
    if candidate.status == RecoveryStatus.INVALID:
        return DocumentPreview(kind="unavailable", reason_key="preview_unavailable_invalid")

    data = read_data_source(candidate.source, max_bytes=_MAX_PREVIEW_READ_BYTES)
    if not data:
        return DocumentPreview(kind="unavailable", reason_key="val_unreadable")

    ext = candidate.extension.lower().lstrip(".")

    if candidate.category == FileCategory.PDF or ext == "pdf":
        return _preview_pdf(data)
    if candidate.category == FileCategory.WORD:
        if ext == "docx":
            return _preview_docx(data)
        return _preview_legacy_text(data)
    if candidate.category == FileCategory.EXCEL:
        if ext == "xlsx":
            return _preview_xlsx(data)
        return _preview_legacy_text(data)
    if candidate.category == FileCategory.POWERPOINT:
        if ext == "pptx":
            return _preview_pptx(data, slide_label_template)
        return _preview_legacy_text(data)

    return DocumentPreview(kind="unavailable", reason_key="preview_unavailable_generic")


def _preview_pdf(data: bytes) -> DocumentPreview:
    header_pos = data.find(b"%PDF-", 0, 1024)
    pdf_bytes = data[header_pos:] if header_pos >= 0 else data

    # Check encryption first via pypdf
    fallback_text = ""
    pypdf_pages = 0
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(pdf_bytes), strict=False)
        if reader.is_encrypted:
            return DocumentPreview(kind="encrypted", reason_key="preview_encrypted_pdf")
        pypdf_pages = len(reader.pages)
        snippets: list[str] = []
        for idx in range(min(pypdf_pages, 5)):
            try:
                txt = (reader.pages[idx].extract_text() or "").strip()
                if txt:
                    snippets.append(txt)
            except Exception:
                continue
        fallback_text = "\n\n---\n\n".join(snippets)
    except Exception:
        pass

    # Prefer visual page rendering via pypdfium2
    try:
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(pdf_bytes)
        try:
            count = len(doc)
        finally:
            doc.close()
        if count > 0:
            return DocumentPreview(
                kind="pdf",
                pdf_bytes=pdf_bytes,
                pdf_page_count=count,
                pdf_fallback_text=fallback_text,
            )
    except Exception:
        pass

    if fallback_text:
        escaped = html.escape(fallback_text).replace("\n", "<br>")
        return DocumentPreview(
            kind="html",
            html_content=f"<div style='font-family:Segoe UI,Tahoma,sans-serif;line-height:1.6;'>{escaped}</div>",
        )

    return DocumentPreview(kind="unavailable", reason_key="preview_unavailable_generic")


def _preview_docx(data: bytes) -> DocumentPreview:
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            xml_bytes = zf.read("word/document.xml")
    except Exception:
        return _preview_legacy_text(data)

    try:
        root = ET.fromstring(xml_bytes)
    except Exception:
        return _preview_legacy_text(data)

    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    parts: list[str] = []
    total_chars = 0
    truncated = False

    body = root.find(f"{w_ns}body")
    children = list(body) if body is not None else list(root)

    for child in children:
        if total_chars >= _MAX_HTML_CHARS:
            truncated = True
            break

        if child.tag == f"{w_ns}p":
            texts = [t.text for t in child.iter(f"{w_ns}t") if t.text]
            para_text = "".join(texts).strip()
            if not para_text:
                continue
            total_chars += len(para_text)
            # Detect heading styles
            style_el = child.find(f"{w_ns}pPr/{w_ns}pStyle")
            style_val = (style_el.attrib.get(f"{w_ns}val", "") if style_el is not None else "").lower()
            safe = html.escape(para_text)
            if "heading1" in style_val or "title" in style_val:
                parts.append(f"<h2 style='margin:12px 0 6px 0;'>{safe}</h2>")
            elif "heading2" in style_val or "heading3" in style_val:
                parts.append(f"<h3 style='margin:10px 0 4px 0;'>{safe}</h3>")
            else:
                parts.append(f"<p style='margin:4px 0 8px 0;line-height:1.6;'>{safe}</p>")

        elif child.tag == f"{w_ns}tbl":
            rows_html: list[str] = []
            for tr in child.findall(f"{w_ns}tr")[:40]:
                cells_html: list[str] = []
                for tc in tr.findall(f"{w_ns}tc")[:15]:
                    cell_txt = " ".join("".join(t.text or "" for t in p.iter(f"{w_ns}t")) for p in tc.findall(f"{w_ns}p")).strip()
                    total_chars += len(cell_txt)
                    cells_html.append(f"<td>{html.escape(cell_txt)}</td>")
                if cells_html:
                    rows_html.append("<tr>" + "".join(cells_html) + "</tr>")
            if rows_html:
                parts.append(
                    "<table border='1' cellspacing='0' cellpadding='6' width='100%' "
                    "style='border-color:#94A3B8;margin:10px 0;'>"
                    + "".join(rows_html)
                    + "</table>"
                )

    if not parts:
        return DocumentPreview(kind="unavailable", reason_key="preview_unavailable_generic")

    return DocumentPreview(
        kind="html",
        html_content="<div style='font-family:Segoe UI,Tahoma,sans-serif;font-size:13px;'>" + "".join(parts) + "</div>",
        truncated=truncated,
    )


def _preview_xlsx(data: bytes) -> DocumentPreview:
    try:
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        return DocumentPreview(kind="unavailable", reason_key="preview_unavailable_generic")

    sheets: list[tuple[str, list[list[str]]]] = []
    truncated = False
    try:
        for name in wb.sheetnames[:10]:
            ws = wb[name]
            rows: list[list[str]] = []
            for r_idx, row in enumerate(ws.iter_rows(values_only=True)):
                if r_idx >= _MAX_EXCEL_ROWS:
                    truncated = True
                    break
                cells = ["" if v is None else str(v) for v in row[:_MAX_EXCEL_COLS]]
                if len(row) > _MAX_EXCEL_COLS:
                    truncated = True
                rows.append(cells)
            # Trim trailing empty rows
            while rows and all(c == "" for c in rows[-1]):
                rows.pop()
            sheets.append((name, rows))
    finally:
        wb.close()

    if not sheets:
        return DocumentPreview(kind="unavailable", reason_key="preview_unavailable_generic")

    return DocumentPreview(kind="table", sheets=sheets, truncated=truncated)


def _slide_sort_key(name: str) -> int:
    m = re.search(r"slide(\d+)\.xml$", name.lower())
    return int(m.group(1)) if m else 999999


def _preview_pptx(data: bytes, slide_label_template: str) -> DocumentPreview:
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            slide_names = sorted(
                [n for n in zf.namelist() if re.match(r"^ppt/slides/slide\d+\.xml$", n, re.IGNORECASE)],
                key=_slide_sort_key,
            )
            if not slide_names:
                return DocumentPreview(kind="unavailable", reason_key="preview_unavailable_generic")

            a_ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
            cards: list[str] = []
            truncated = len(slide_names) > 40

            for idx, sname in enumerate(slide_names[:40], start=1):
                try:
                    root = ET.fromstring(zf.read(sname))
                except Exception:
                    continue
                paragraphs: list[str] = []
                for p in root.iter(f"{a_ns}p"):
                    line = "".join(t.text for t in p.iter(f"{a_ns}t") if t.text).strip()
                    if line:
                        paragraphs.append(line)

                slide_title = html.escape(slide_label_template.format(num=idx))
                if paragraphs:
                    body_html = "".join(f"<p style='margin:4px 0;'>{html.escape(p)}</p>" for p in paragraphs)
                else:
                    body_html = "<p style='opacity:0.6;'>(Visual slide / no text)</p>"

                cards.append(
                    "<div style='border:1px solid #8884;border-radius:8px;padding:12px 16px;margin:0 0 12px 0;'>"
                    f"<div style='font-weight:700;font-size:12px;opacity:0.75;margin-bottom:6px;'>{slide_title}</div>"
                    f"{body_html}</div>"
                )
    except Exception:
        return DocumentPreview(kind="unavailable", reason_key="preview_unavailable_generic")

    if not cards:
        return DocumentPreview(kind="unavailable", reason_key="preview_unavailable_generic")

    return DocumentPreview(
        kind="html",
        html_content="<div style='font-family:Segoe UI,Tahoma,sans-serif;font-size:13px;'>" + "".join(cards) + "</div>",
        truncated=truncated,
    )


def _preview_legacy_text(data: bytes) -> DocumentPreview:
    """Extract clean readable UTF-16LE / ASCII text snippets from legacy .doc/.xls/.ppt OLE2 binaries."""
    snippets: list[str] = []

    # Extract UTF-16LE readable strings (common in Word/PowerPoint/Excel OLE2 streams, including Arabic!)
    utf16_pattern = re.compile(rb"(?:(?:[\x20-\x7E\x0A\x0D]\x00)|(?:[\x00-\xFF]\x06)){6,}")
    for match in utf16_pattern.finditer(data[: 2 * 1024 * 1024]):
        try:
            text = match.group(0).decode("utf-16-le", errors="ignore").strip()
            cleaned = re.sub(r"\s+", " ", text)
            if len(cleaned) >= 6 and not cleaned.startswith(("Root Entry", "WordDocument", "SummaryInformation")):
                snippets.append(cleaned)
        except Exception:
            continue
        if len(snippets) >= 120:
            break

    if not snippets:
        # Fallback ASCII printable strings
        ascii_pattern = re.compile(rb"[\x20-\x7E]{8,}")
        for match in ascii_pattern.finditer(data[: 2 * 1024 * 1024]):
            text = match.group(0).decode("ascii", errors="ignore").strip()
            if text and not text.startswith(("Root Entry", "Microsoft")):
                snippets.append(text)
            if len(snippets) >= 120:
                break

    if not snippets:
        return DocumentPreview(kind="unavailable", reason_key="preview_unavailable_generic")

    seen: set[str] = set()
    unique: list[str] = []
    for s in snippets:
        if s not in seen:
            seen.add(s)
            unique.append(s)

    body = "".join(f"<p style='margin:4px 0 8px 0;line-height:1.5;'>{html.escape(line)}</p>" for line in unique[:80])
    return DocumentPreview(
        kind="html",
        html_content=f"<div style='font-family:Segoe UI,Tahoma,sans-serif;font-size:13px;'>{body}</div>",
        truncated=len(unique) > 80,
    )
