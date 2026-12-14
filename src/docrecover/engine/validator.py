"""Real structural and integrity validation for Word, Excel, PDF, and PowerPoint documents."""

from __future__ import annotations

import io
import struct
import xml.etree.ElementTree as ET
import zipfile
import zlib
from typing import Optional

from docrecover.models import FileCategory, RecoveryStatus, ValidationResult

ZIP_MAGIC = b"PK\x03\x04"
OLE2_MAGIC = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"


def _is_all_zero(data: bytes) -> bool:
    if not data:
        return True
    # Sample start, middle, end first for speed
    sample = data[:4096]
    if any(sample):
        return False
    return not any(data)


def validate_document_bytes(
    data: bytes,
    expected_ext: str = "",
    expected_category: Optional[FileCategory] = None,
) -> ValidationResult:
    """Validate document bytes and return truthful RecoveryStatus + integrity score (0..100)."""
    if not data or _is_all_zero(data):
        return ValidationResult(
            status=RecoveryStatus.INVALID,
            integrity_score=0,
            summary_key="val_empty",
            detected_category=expected_category,
            detected_extension=expected_ext.lower().lstrip("."),
        )

    ext = expected_ext.lower().lstrip(".")

    # Route by expected format first, then fallback to content signature detection
    if ext == "pdf" or expected_category == FileCategory.PDF or b"%PDF-" in data[:1024]:
        if ext in ("", "pdf") or expected_category == FileCategory.PDF:
            return _validate_pdf(data)

    if ext in ("docx", "xlsx", "pptx") or data.startswith(ZIP_MAGIC):
        if ext in ("", "docx", "xlsx", "pptx"):
            return _validate_ooxml(data, ext)

    if ext in ("doc", "xls", "ppt") or data.startswith(OLE2_MAGIC):
        if ext in ("", "doc", "xls", "ppt"):
            return _validate_ole2(data, ext)

    # Signature mismatch with expected extension
    if ext == "pdf":
        return _validate_pdf(data)
    if ext in ("docx", "xlsx", "pptx"):
        return _validate_ooxml(data, ext)
    if ext in ("doc", "xls", "ppt"):
        return _validate_ole2(data, ext)

    return ValidationResult(
        status=RecoveryStatus.INVALID,
        integrity_score=0,
        summary_key="val_ooxml_invalid",
        detected_category=expected_category,
        detected_extension=ext,
    )


def _detect_ooxml_type_from_names(names: set[str]) -> tuple[Optional[FileCategory], str]:
    lower_names = {n.lower() for n in names}
    if any(n.startswith("word/") for n in lower_names):
        return FileCategory.WORD, "docx"
    if any(n.startswith("xl/") for n in lower_names):
        return FileCategory.EXCEL, "xlsx"
    if any(n.startswith("ppt/") for n in lower_names):
        return FileCategory.POWERPOINT, "pptx"
    return None, ""


def _validate_ooxml(data: bytes, expected_ext: str) -> ValidationResult:
    if not data.startswith(ZIP_MAGIC):
        return ValidationResult(
            status=RecoveryStatus.INVALID,
            integrity_score=0,
            summary_key="val_ooxml_invalid",
            detected_category=FileCategory.from_extension(expected_ext),
            detected_extension=expected_ext,
        )

    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            infos = zf.infolist()
            names = {info.filename for info in infos}
            detected_cat, detected_ext = _detect_ooxml_type_from_names(names)
            if detected_cat is None:
                return ValidationResult(
                    status=RecoveryStatus.INVALID,
                    integrity_score=5,
                    summary_key="val_ooxml_invalid",
                    detected_category=FileCategory.from_extension(expected_ext),
                    detected_extension=expected_ext,
                )

            if expected_ext and detected_ext != expected_ext:
                # Extension mismatch vs actual OOXML payload — still honor actual detected type
                pass

            required_xml = {
                "docx": "word/document.xml",
                "xlsx": "xl/workbook.xml",
                "pptx": "ppt/presentation.xml",
            }[detected_ext]

            has_required = any(n.lower() == required_xml for n in names)
            required_xml_ok = False
            valid_entries = 0
            total_entries = max(1, len(infos))

            for info in infos:
                try:
                    raw_part = zf.read(info.filename)
                    valid_entries += 1
                    if info.filename.lower() == required_xml:
                        ET.fromstring(raw_part)
                        required_xml_ok = True
                except Exception:
                    continue

            ratio = valid_entries / total_entries
            if has_required and required_xml_ok and ratio >= 0.95:
                return ValidationResult(
                    status=RecoveryStatus.FULLY_RECOVERED,
                    integrity_score=int(round(ratio * 100)),
                    summary_key="val_ooxml_valid",
                    detected_category=detected_cat,
                    detected_extension=detected_ext,
                )

            if required_xml_ok or (valid_entries > 0 and ratio >= 0.25):
                score = max(25, min(92, int(round(ratio * 90))))
                return ValidationResult(
                    status=RecoveryStatus.PARTIALLY_RECOVERED,
                    integrity_score=score,
                    summary_key="val_ooxml_partial",
                    detected_category=detected_cat,
                    detected_extension=detected_ext,
                )

            return ValidationResult(
                status=RecoveryStatus.INVALID,
                integrity_score=10,
                summary_key="val_ooxml_invalid",
                detected_category=detected_cat,
                detected_extension=detected_ext,
            )

    except (zipfile.BadZipFile, zlib.error, EOFError, struct.error):
        # Central directory may be truncated; inspect local file headers directly to detect partial recovery
        return _validate_truncated_ooxml(data, expected_ext)


def _validate_truncated_ooxml(data: bytes, expected_ext: str) -> ValidationResult:
    """Check local ZIP headers when EOCD/central directory is missing due to partial overwrite."""
    pos = 0
    found_names: set[str] = set()
    readable_parts = 0
    inferred_cat: Optional[FileCategory] = None
    inferred_ext = ""
    size = len(data)

    while pos + 30 <= size and len(found_names) < 64:
        idx = data.find(ZIP_MAGIC, pos)
        if idx < 0 or idx + 30 > size:
            break
        try:
            (
                _sig,
                _ver,
                _flags,
                method,
                _mtime,
                _mdate,
                _crc,
                comp_size,
                _uncomp_size,
                name_len,
                extra_len,
            ) = struct.unpack_from("<IHHHHHIIIHH", data, idx)
        except struct.error:
            break

        name_start = idx + 30
        name_end = name_start + name_len
        if name_len == 0 or name_len > 512 or name_end > size:
            pos = idx + 4
            continue

        try:
            entry_name = data[name_start:name_end].decode("utf-8", errors="ignore")
        except Exception:
            pos = idx + 4
            continue

        found_names.add(entry_name)
        data_start = name_end + extra_len
        if comp_size > 0 and data_start + comp_size <= size:
            payload = data[data_start : data_start + comp_size]
            decompressed: Optional[bytes] = None
            if method == 0:
                decompressed = payload
                readable_parts += 1
            elif method == 8:
                try:
                    decompressed = zlib.decompress(payload, -zlib.MAX_WBITS)
                    readable_parts += 1
                except Exception:
                    pass
            if decompressed and inferred_cat is None and entry_name.lower() == "[content_types].xml":
                low = decompressed.lower()
                if b"wordprocessingml" in low or b"/word/document.xml" in low:
                    inferred_cat, inferred_ext = FileCategory.WORD, "docx"
                elif b"spreadsheetml" in low or b"/xl/workbook.xml" in low:
                    inferred_cat, inferred_ext = FileCategory.EXCEL, "xlsx"
                elif b"presentationml" in low or b"/ppt/presentation.xml" in low:
                    inferred_cat, inferred_ext = FileCategory.POWERPOINT, "pptx"
            pos = data_start + comp_size
        else:
            pos = name_end + extra_len

    detected_cat, detected_ext = _detect_ooxml_type_from_names(found_names)
    if detected_cat is None:
        detected_cat, detected_ext = inferred_cat, inferred_ext
    if detected_cat is None and expected_ext in ("docx", "xlsx", "pptx") and "[content_types].xml" in {n.lower() for n in found_names}:
        detected_cat, detected_ext = FileCategory.from_extension(expected_ext), expected_ext

    if detected_cat is not None and readable_parts >= 1:
        score = min(75, 30 + readable_parts * 12)
        return ValidationResult(
            status=RecoveryStatus.PARTIALLY_RECOVERED,
            integrity_score=score,
            summary_key="val_ooxml_partial",
            detected_category=detected_cat,
            detected_extension=detected_ext,
        )

    return ValidationResult(
        status=RecoveryStatus.INVALID,
        integrity_score=0,
        summary_key="val_ooxml_invalid",
        detected_category=FileCategory.from_extension(expected_ext),
        detected_extension=expected_ext,
    )


def _validate_pdf(data: bytes) -> ValidationResult:
    header_pos = data.find(b"%PDF-", 0, 1024)
    if header_pos < 0:
        return ValidationResult(
            status=RecoveryStatus.INVALID,
            integrity_score=0,
            summary_key="val_pdf_invalid",
            detected_category=FileCategory.PDF,
            detected_extension="pdf",
        )

    pdf_bytes = data[header_pos:]
    tail_window = pdf_bytes[max(0, len(pdf_bytes) - 4096) :]
    has_eof = b"%%EOF" in tail_window

    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(pdf_bytes), strict=False)
        if reader.is_encrypted:
            score = 95 if has_eof else 65
            return ValidationResult(
                status=RecoveryStatus.FULLY_RECOVERED if has_eof else RecoveryStatus.PARTIALLY_RECOVERED,
                integrity_score=score,
                summary_key="val_pdf_valid_encrypted" if has_eof else "val_pdf_partial",
                detected_category=FileCategory.PDF,
                detected_extension="pdf",
            )

        page_count = len(reader.pages)
        if page_count == 0:
            if b"endobj" in pdf_bytes:
                return ValidationResult(
                    status=RecoveryStatus.PARTIALLY_RECOVERED,
                    integrity_score=35,
                    summary_key="val_pdf_partial",
                    detected_category=FileCategory.PDF,
                    detected_extension="pdf",
                )
            return ValidationResult(
                status=RecoveryStatus.INVALID,
                integrity_score=10,
                summary_key="val_pdf_invalid",
                detected_category=FileCategory.PDF,
                detected_extension="pdf",
            )

        # Verify at least first page (and sample pages) can be resolved
        readable_pages = 0
        sample_indices = list(range(min(page_count, 5)))
        if page_count > 5:
            sample_indices.append(page_count - 1)
        for idx in sample_indices:
            try:
                page = reader.pages[idx]
                _ = page.mediabox
                _ = page.extract_text()
                readable_pages += 1
            except Exception:
                continue

        if has_eof and readable_pages == len(sample_indices):
            return ValidationResult(
                status=RecoveryStatus.FULLY_RECOVERED,
                integrity_score=100,
                summary_key="val_pdf_valid",
                summary_params={"pages": page_count},
                detected_category=FileCategory.PDF,
                detected_extension="pdf",
            )

        if readable_pages > 0:
            score = 80 if (readable_pages == len(sample_indices) and has_eof) else 65
            return ValidationResult(
                status=RecoveryStatus.PARTIALLY_RECOVERED,
                integrity_score=score,
                summary_key="val_pdf_partial",
                summary_params={"pages": page_count},
                detected_category=FileCategory.PDF,
                detected_extension="pdf",
            )

    except Exception:
        pass

    # Fallback check: valid PDF header + internal PDF objects -> partial
    if b"obj" in pdf_bytes[:65536] and b"endobj" in pdf_bytes:
        return ValidationResult(
            status=RecoveryStatus.PARTIALLY_RECOVERED,
            integrity_score=40,
            summary_key="val_pdf_partial",
            detected_category=FileCategory.PDF,
            detected_extension="pdf",
        )

    return ValidationResult(
        status=RecoveryStatus.INVALID,
        integrity_score=5,
        summary_key="val_pdf_invalid",
        detected_category=FileCategory.PDF,
        detected_extension="pdf",
    )


def parse_ole2_directory_names(data: bytes) -> tuple[bool, set[str], int]:
    """Lightweight pure-Python OLE2 / Compound File Binary directory reader.

    Returns: (header_valid, set_of_stream_names, expected_min_bytes)
    """
    if len(data) < 512 or not data.startswith(OLE2_MAGIC):
        return False, set(), 0

    try:
        byte_order = struct.unpack_from("<H", data, 0x1C)[0]
        if byte_order != 0xFFFE:
            return False, set(), 0
        sector_shift = struct.unpack_from("<H", data, 0x1E)[0]
        if sector_shift not in (9, 12):
            return False, set(), 0
        sector_size = 1 << sector_shift
        num_fat_sectors = struct.unpack_from("<I", data, 0x2C)[0]
        first_dir_sector = struct.unpack_from("<I", data, 0x30)[0]

        # Read first FAT sectors from DIFAT in header (up to 109 entries at offset 0x4C)
        difat = struct.unpack_from("<109I", data, 0x4C)
        fat: list[int] = []
        max_sector_in_file = (len(data) - 512) // sector_size

        for sec_id in difat[: min(num_fat_sectors, 109)]:
            if sec_id >= 0xFFFFFFFC:
                break
            sec_offset = 512 + sec_id * sector_size
            if sec_offset + sector_size > len(data):
                break
            entries = struct.unpack_from(f"<{sector_size // 4}I", data, sec_offset)
            fat.extend(entries)

        # Follow directory sector chain (capped at 64 sectors to stay safe against loops)
        names: set[str] = set()
        visited: set[int] = set()
        curr = first_dir_sector
        max_needed_bytes = 512

        while curr < 0xFFFFFFFC and curr not in visited and len(visited) < 64:
            visited.add(curr)
            sec_offset = 512 + curr * sector_size
            if sec_offset + sector_size > len(data):
                break
            max_needed_bytes = max(max_needed_bytes, sec_offset + sector_size)
            for entry_off in range(0, sector_size, 128):
                base = sec_offset + entry_off
                name_len = struct.unpack_from("<H", data, base + 64)[0]
                obj_type = data[base + 66]
                if obj_type == 0 or name_len < 2 or name_len > 64:
                    continue
                raw_name = data[base : base + name_len - 2]
                try:
                    name = raw_name.decode("utf-16-le", errors="ignore").strip("\x00")
                    if name:
                        names.add(name)
                except Exception:
                    continue
                stream_size = struct.unpack_from("<I", data, base + 120)[0]
                if obj_type == 2 and stream_size < 512 * 1024 * 1024:
                    max_needed_bytes = max(max_needed_bytes, 512 + stream_size)

            if curr < len(fat):
                curr = fat[curr]
            else:
                break

        # Also estimate file size from highest allocated FAT sector
        highest_alloc = 0
        for idx, val in enumerate(fat):
            if val != 0xFFFFFFFF:  # FREESECT
                highest_alloc = idx
        if highest_alloc > 0:
            max_needed_bytes = max(max_needed_bytes, 512 + (highest_alloc + 1) * sector_size)

        return True, names, max_needed_bytes
    except Exception:
        return False, set(), 0


def _validate_ole2(data: bytes, expected_ext: str) -> ValidationResult:
    header_ok, names, expected_min_bytes = parse_ole2_directory_names(data)
    if not header_ok:
        return ValidationResult(
            status=RecoveryStatus.INVALID,
            integrity_score=0,
            summary_key="val_ole_invalid",
            detected_category=FileCategory.from_extension(expected_ext),
            detected_extension=expected_ext,
        )

    lower_names = {n.lower() for n in names}
    detected_cat: Optional[FileCategory] = None
    detected_ext = expected_ext

    if "worddocument" in lower_names:
        detected_cat, detected_ext = FileCategory.WORD, "doc"
    elif "workbook" in lower_names or "book" in lower_names:
        detected_cat, detected_ext = FileCategory.EXCEL, "xls"
    elif "powerpoint document" in lower_names:
        detected_cat, detected_ext = FileCategory.POWERPOINT, "ppt"

    if detected_cat is None:
        # Valid OLE2 container, maybe directory was partially overwritten
        if expected_ext in ("doc", "xls", "ppt") and len(data) >= 2048:
            return ValidationResult(
                status=RecoveryStatus.PARTIALLY_RECOVERED,
                integrity_score=35,
                summary_key="val_ole_partial",
                detected_category=FileCategory.from_extension(expected_ext),
                detected_extension=expected_ext,
            )
        return ValidationResult(
            status=RecoveryStatus.INVALID,
            integrity_score=10,
            summary_key="val_ole_invalid",
            detected_category=FileCategory.from_extension(expected_ext),
            detected_extension=expected_ext,
        )

    # Check truncation against expected allocated bytes
    if expected_min_bytes > 0 and len(data) < int(expected_min_bytes * 0.85):
        ratio = max(0.30, min(0.84, len(data) / expected_min_bytes))
        return ValidationResult(
            status=RecoveryStatus.PARTIALLY_RECOVERED,
            integrity_score=int(round(ratio * 100)),
            summary_key="val_ole_partial",
            detected_category=detected_cat,
            detected_extension=detected_ext,
        )

    return ValidationResult(
        status=RecoveryStatus.FULLY_RECOVERED,
        integrity_score=98,
        summary_key="val_ole_valid",
        detected_category=detected_cat,
        detected_extension=detected_ext,
    )
