"""Raw deep signature carver for PDF, OOXML (.docx/.xlsx/.xlsm/.pptx), and OLE2 (.doc/.xls/.ppt)."""

from __future__ import annotations

import struct
import uuid
from typing import Callable, Optional

from docrecover.engine.filename_matcher import (
    classify_candidate,
    match_internal_metadata,
    normalize_query,
)
from docrecover.engine.raw_volume import RawVolumeReader
from docrecover.engine.validator import (
    OLE2_MAGIC,
    ZIP_MAGIC,
    parse_ole2_directory_names,
    validate_document_bytes,
)
from docrecover.models import (
    DataSource,
    FileCategory,
    FilenameMatchKind,
    RecoveredFile,
    RecoveryStatus,
)

PDF_MAGIC = b"%PDF-"
ZIP_EOCD_MAGIC = b"PK\x05\x06"


def _find_all(buf: bytes, needle: bytes, limit: int) -> list[int]:
    positions: list[int] = []
    start = 0
    while start < limit:
        idx = buf.find(needle, start, limit)
        if idx < 0:
            break
        positions.append(idx)
        start = idx + 1
    return positions


def _carve_pdf(
    reader: RawVolumeReader,
    abs_offset: int,
    max_bytes: int,
) -> Optional[tuple[bytes, int]]:
    head = reader.read_at(abs_offset, min(max_bytes, 64 * 1024))
    if len(head) < 16 or not head.startswith(PDF_MAGIC):
        return None
    if head[5:6] not in (b"1", b"2") or head[6:7] != b".":
        return None

    window_size = min(max_bytes, 2 * 1024 * 1024)
    data = head if len(head) >= window_size else reader.read_at(abs_offset, window_size)
    eof_idx = data.rfind(b"%%EOF")
    if eof_idx < 0 and max_bytes > window_size:
        data = reader.read_at(abs_offset, max_bytes)
        eof_idx = data.rfind(b"%%EOF")

    if eof_idx >= 0:
        if eof_idx + 5 < len(data) and data[eof_idx + 5 : eof_idx + 7] == b"\r\n":
            end = eof_idx + 7
        elif eof_idx + 5 < len(data) and data[eof_idx + 5 : eof_idx + 6] in (b"\n", b"\r"):
            end = eof_idx + 6
        else:
            end = eof_idx + 5
        carved = data[: min(len(data), end)]
        return carved, len(carved)

    next_pdf = data.find(PDF_MAGIC, 16)
    end = next_pdf if next_pdf > 0 else min(len(data), 1024 * 1024)
    return data[:end], end


def _carve_ooxml(
    reader: RawVolumeReader,
    abs_offset: int,
    max_bytes: int,
    wanted_categories: set[FileCategory],
) -> Optional[tuple[bytes, int, FileCategory, str]]:
    probe = reader.read_at(abs_offset, 16384)
    if len(probe) < 64 or not probe.startswith(ZIP_MAGIC):
        return None

    lower_probe = probe.lower()
    if (
        b"[content_types].xml" not in lower_probe
        and b"word/" not in lower_probe
        and b"xl/" not in lower_probe
        and b"ppt/" not in lower_probe
        and b"_rels/" not in lower_probe
    ):
        return None

    window = min(max_bytes, 4 * 1024 * 1024)
    data = reader.read_at(abs_offset, window)
    eocd_pos = _locate_zip_eocd(data)

    if eocd_pos < 0 and max_bytes > window:
        data = reader.read_at(abs_offset, max_bytes)
        eocd_pos = _locate_zip_eocd(data)

    if eocd_pos >= 0:
        comment_len = struct.unpack_from("<H", data, eocd_pos + 20)[0]
        end = min(len(data), eocd_pos + 22 + comment_len)
        carved = data[:end]
    else:
        carved = data[: min(len(data), 2 * 1024 * 1024)]

    lower_all = carved.lower()
    if b"word/document.xml" in lower_all or b"word/" in lower_all:
        cat, ext = FileCategory.WORD, "docx"
    elif b"xl/workbook.xml" in lower_all or b"xl/" in lower_all:
        is_macro = b"xl/vbaproject.bin" in lower_all or b"macroenabled" in lower_all
        cat, ext = FileCategory.EXCEL, ("xlsm" if is_macro else "xlsx")
    elif b"ppt/presentation.xml" in lower_all or b"ppt/" in lower_all:
        cat, ext = FileCategory.POWERPOINT, "pptx"
    else:
        return None

    if cat not in wanted_categories:
        return None
    return carved, len(carved), cat, ext


def _locate_zip_eocd(data: bytes) -> int:
    pos = 0
    size = len(data)
    while pos < size:
        idx = data.find(ZIP_EOCD_MAGIC, pos)
        if idx < 0 or idx + 22 > size:
            return -1
        cd_size, cd_offset = struct.unpack_from("<II", data, idx + 12)
        if (
            cd_size > 0
            and cd_offset + cd_size <= idx + 16
            and cd_offset + 4 <= idx
            and data[cd_offset : cd_offset + 4] == b"PK\x01\x02"
        ):
            return idx
        pos = idx + 4
    return -1


def _carve_ole2(
    reader: RawVolumeReader,
    abs_offset: int,
    max_bytes: int,
    wanted_categories: set[FileCategory],
) -> Optional[tuple[bytes, int, FileCategory, str]]:
    probe = reader.read_at(abs_offset, min(max_bytes, 128 * 1024))
    header_ok, names, est_bytes = parse_ole2_directory_names(probe)
    if not header_ok:
        return None

    lower = {n.lower() for n in names}
    if "worddocument" in lower:
        cat, ext = FileCategory.WORD, "doc"
    elif "workbook" in lower or "book" in lower:
        cat, ext = FileCategory.EXCEL, "xls"
    elif "powerpoint document" in lower:
        cat, ext = FileCategory.POWERPOINT, "ppt"
    else:
        return None

    if cat not in wanted_categories:
        return None

    target_size = max(len(probe), min(max_bytes, est_bytes if est_bytes > 512 else 512 * 1024))
    data = probe if target_size <= len(probe) else reader.read_at(abs_offset, target_size)
    return data, len(data), cat, ext


def _offset_in_ranges(offset: int, ranges: list[tuple[int, int]]) -> bool:
    for start, end in ranges:
        if start <= offset < end:
            return True
    return False


def carve_raw_volume(
    reader: RawVolumeReader,
    categories: set[FileCategory],
    max_file_size_mb: int = 50,
    include_invalid: bool = True,
    filename_query: str = "",
    known_offsets: Optional[set[int]] = None,
    known_ranges: Optional[list[tuple[int, int]]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    on_found: Optional[Callable[[RecoveredFile], None]] = None,
) -> list[RecoveredFile]:
    """Scan raw volume bytes for recoverable document signatures.

    Never fabricates or assigns a target filename to an unverified carved file.
    Inspects genuine internal workbook metadata (title/subject/sheet names) only when reliable evidence exists.
    """
    total_bytes = reader.length
    if total_bytes <= 0:
        return []

    max_bytes = max(1, max_file_size_mb) * 1024 * 1024
    want_pdf = FileCategory.PDF in categories
    want_ooxml = bool(categories & {FileCategory.WORD, FileCategory.EXCEL, FileCategory.POWERPOINT})
    want_ole2 = want_ooxml
    skip_offsets = known_offsets or set()
    skip_ranges = known_ranges or []
    has_query = bool(normalize_query(filename_query))

    chunk_size = 4 * 1024 * 1024
    overlap = 64
    pos = 0
    results: list[RecoveredFile] = []
    carved_counter = 0

    if progress_cb:
        progress_cb(0, total_bytes)

    while pos < total_bytes:
        if cancel_check and cancel_check():
            break

        read_len = min(chunk_size + overlap, total_bytes - pos)
        buf = reader.read_at(pos, read_len)
        if not buf:
            break

        scan_limit = min(len(buf), chunk_size)
        hits: list[tuple[int, str]] = []

        if want_pdf:
            for idx in _find_all(buf, PDF_MAGIC, scan_limit):
                hits.append((idx, "pdf"))
        if want_ooxml:
            for idx in _find_all(buf, ZIP_MAGIC, scan_limit):
                hits.append((idx, "zip"))
        if want_ole2:
            for idx in _find_all(buf, OLE2_MAGIC, scan_limit):
                hits.append((idx, "ole2"))

        hits.sort(key=lambda x: x[0])
        last_carved_end = -1

        for rel_off, kind in hits:
            if cancel_check and cancel_check():
                break

            abs_off = pos + rel_off
            if abs_off < last_carved_end or abs_off in skip_offsets or _offset_in_ranges(abs_off, skip_ranges):
                continue

            carved_data: Optional[bytes] = None
            carved_size = 0
            cat: Optional[FileCategory] = None
            ext = ""

            if kind == "pdf":
                res = _carve_pdf(reader, abs_off, max_bytes)
                if res is not None:
                    carved_data, carved_size = res
                    cat, ext = FileCategory.PDF, "pdf"
            elif kind == "zip":
                res = _carve_ooxml(reader, abs_off, max_bytes, categories)
                if res is not None:
                    carved_data, carved_size, cat, ext = res
            elif kind == "ole2":
                res = _carve_ole2(reader, abs_off, max_bytes, categories)
                if res is not None:
                    carved_data, carved_size, cat, ext = res

            if carved_data is None or cat is None or carved_size <= 0:
                continue

            val = validate_document_bytes(carved_data, expected_ext=ext, expected_category=cat)
            if val.status == RecoveryStatus.INVALID:
                if not include_invalid or val.integrity_score < 5:
                    continue

            carved_counter += 1
            final_cat = val.detected_category or cat
            final_ext = val.detected_extension or ext
            prefix = {
                FileCategory.WORD: "Recovered_Word",
                FileCategory.EXCEL: "Recovered_Excel",
                FileCategory.PDF: "Recovered_PDF",
                FileCategory.POWERPOINT: "Recovered_PowerPoint",
            }[final_cat]
            # Always keep an honest unknown-name identifier — NEVER pretend we recovered the original filename!
            filename = f"{prefix}_{carved_counter:04d}.{final_ext}"

            mk = FilenameMatchKind.NONE
            evidence = ""
            if has_query and val.internal_metadata_text:
                matched_meta, excerpt = match_internal_metadata(val.internal_metadata_text, filename_query)
                if matched_meta:
                    mk = FilenameMatchKind.METADATA_EVIDENCE
                    evidence = excerpt

            source = DataSource(
                kind="runs",
                path=reader.path,
                runs=((abs_off, carved_size),),
                real_size=carved_size,
            )
            cand = RecoveredFile(
                candidate_id=f"carve_{uuid.uuid4().hex[:12]}",
                filename=filename,
                category=final_cat,
                extension=final_ext,
                size_bytes=carved_size,
                status=val.status,
                integrity_score=val.integrity_score,
                integrity_summary_key=val.summary_key,
                integrity_summary_params=val.summary_params,
                original_location="",
                discovery_method="carved",
                source=source,
                dedup_key=f"carve:{abs_off}:{carved_size}",
                match_kind=mk,
                has_content=True,
                sheet_names=val.sheet_names,
                evidence_note=evidence,
            )
            mc, conf, prev_ok = classify_candidate(cand, filename_query)
            cand.match_classification = mc
            cand.confidence = conf
            cand.preview_available = prev_ok

            results.append(cand)
            last_carved_end = abs_off + carved_size
            if on_found:
                on_found(cand)

        pos += min(chunk_size, len(buf))
        if progress_cb:
            progress_cb(min(pos, total_bytes), total_bytes)

    return results
