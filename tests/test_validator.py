"""Unit tests for real document integrity validation."""

from __future__ import annotations

from conftest import (
    make_valid_docx,
    make_valid_ole2_doc,
    make_valid_pdf,
    make_valid_pptx,
    make_valid_xlsx,
)
from docrecover.engine.validator import validate_document_bytes
from docrecover.models import FileCategory, RecoveryStatus


def test_validate_valid_documents() -> None:
    res_doc = validate_document_bytes(make_valid_docx(), "docx")
    assert res_doc.status == RecoveryStatus.FULLY_RECOVERED
    assert res_doc.detected_category == FileCategory.WORD
    assert res_doc.integrity_score == 100

    res_xls = validate_document_bytes(make_valid_xlsx(), "xlsx")
    assert res_xls.status == RecoveryStatus.FULLY_RECOVERED
    assert res_xls.detected_category == FileCategory.EXCEL
    assert res_xls.integrity_score == 100

    res_ppt = validate_document_bytes(make_valid_pptx(), "pptx")
    assert res_ppt.status == RecoveryStatus.FULLY_RECOVERED
    assert res_ppt.detected_category == FileCategory.POWERPOINT
    assert res_ppt.integrity_score == 100

    res_pdf = validate_document_bytes(make_valid_pdf(3), "pdf")
    assert res_pdf.status == RecoveryStatus.FULLY_RECOVERED
    assert res_pdf.detected_category == FileCategory.PDF
    assert res_pdf.summary_params.get("pages") == 3

    res_ole = validate_document_bytes(make_valid_ole2_doc(), "doc")
    assert res_ole.status == RecoveryStatus.FULLY_RECOVERED
    assert res_ole.detected_category == FileCategory.WORD


def test_validate_partial_documents() -> None:
    full_docx = make_valid_docx("Partial Doc", "Readable start before truncation.")
    truncated_docx = full_docx[: max(120, len(full_docx) // 2)]
    res_docx = validate_document_bytes(truncated_docx, "docx")
    assert res_docx.status == RecoveryStatus.PARTIALLY_RECOVERED
    assert 25 <= res_docx.integrity_score <= 90

    full_pdf = make_valid_pdf(2)
    truncated_pdf = full_pdf.replace(b"%%EOF", b"     ")
    res_pdf = validate_document_bytes(truncated_pdf, "pdf")
    assert res_pdf.status == RecoveryStatus.PARTIALLY_RECOVERED


def test_validate_invalid_and_empty() -> None:
    assert validate_document_bytes(b"", "docx").status == RecoveryStatus.INVALID
    assert validate_document_bytes(b"\x00" * 4096, "pdf").status == RecoveryStatus.INVALID
    assert validate_document_bytes(b"OVERWRITTEN GARBAGE DATA" * 50, "xlsx").status == RecoveryStatus.INVALID
    assert validate_document_bytes(b"NOT A PDF AT ALL" * 20, "pdf").status == RecoveryStatus.INVALID
