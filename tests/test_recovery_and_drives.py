"""Tests for drive enumeration, physical drive safety checks, previewer, and safe recovery."""

from __future__ import annotations

from pathlib import Path

from conftest import make_valid_docx, make_valid_pdf, make_valid_pptx, make_valid_xlsx
from docrecover.engine.drives import drive_info_from_image, is_same_physical_drive, list_drives
from docrecover.engine.previewer import generate_preview, render_pdf_page_png
from docrecover.engine.recovery import check_destination_safety, recover_files, sanitize_filename
from docrecover.engine.scanner import run_scan
from docrecover.models import (
    ALL_CATEGORIES,
    DataSource,
    DriveInfo,
    FileCategory,
    RecoveredFile,
    RecoveryStatus,
    ScanConfig,
)


def test_list_windows_drives_returns_real_drives() -> None:
    drives = list_drives()
    assert len(drives) >= 1
    letters = {d.drive_letter for d in drives}
    assert "C:" in letters
    for d in drives:
        assert d.total_bytes > 0
        assert d.available_bytes >= 0


def test_same_physical_drive_detection() -> None:
    src = DriveInfo(
        drive_letter="D:",
        root_path="D:\\",
        volume_name="Games",
        total_bytes=100_000,
        available_bytes=50_000,
        physical_disk_numbers=(0,),
    )
    # Same drive letter must ALWAYS trigger warning
    same_phys, same_ltr, _ = is_same_physical_drive(src, r"D:\Recovered")
    assert same_phys is True
    assert same_ltr is True

    # Real drives check: if two letters share a physical disk on this machine, verify detection!
    real_drives = list_drives()
    by_disk: dict[int, list[DriveInfo]] = {}
    for d in real_drives:
        for dn in d.physical_disk_numbers:
            by_disk.setdefault(dn, []).append(d)
    for _disk, parts in by_disk.items():
        if len(parts) >= 2:
            s_p, s_l, _ = is_same_physical_drive(parts[0], parts[1].root_path)
            assert s_p is True
            assert s_l is False
            break


def test_sanitize_filename() -> None:
    assert sanitize_filename('Bad<>:"/\\|?*Name.docx') == "Bad_________Name.docx"
    assert sanitize_filename("CON.pdf") == "_CON.pdf"
    assert sanitize_filename("   ", fallback_ext="pdf") == "Recovered_Document.pdf"


def test_previewer_all_document_types() -> None:
    docx_cand = RecoveredFile(
        candidate_id="1",
        filename="Report.docx",
        category=FileCategory.WORD,
        extension="docx",
        size_bytes=1000,
        status=RecoveryStatus.FULLY_RECOVERED,
        integrity_score=100,
        integrity_summary_key="val_ooxml_valid",
        source=DataSource(kind="memory", data=make_valid_docx("Executive Summary", "Key findings here.")),
    )
    prev_doc = generate_preview(docx_cand)
    assert prev_doc.kind == "html"
    assert "Executive Summary" in prev_doc.html_content

    xlsx_cand = RecoveredFile(
        candidate_id="2",
        filename="Sheet.xlsx",
        category=FileCategory.EXCEL,
        extension="xlsx",
        size_bytes=1000,
        status=RecoveryStatus.FULLY_RECOVERED,
        integrity_score=100,
        integrity_summary_key="val_ooxml_valid",
        source=DataSource(kind="memory", data=make_valid_xlsx()),
    )
    prev_xls = generate_preview(xlsx_cand)
    assert prev_xls.kind == "table"
    assert prev_xls.sheets[0][0] == "Budget"
    assert prev_xls.sheets[0][1][1][0] == "Engineering"

    pdf_cand = RecoveredFile(
        candidate_id="3",
        filename="Contract.pdf",
        category=FileCategory.PDF,
        extension="pdf",
        size_bytes=1000,
        status=RecoveryStatus.FULLY_RECOVERED,
        integrity_score=100,
        integrity_summary_key="val_pdf_valid",
        source=DataSource(kind="memory", data=make_valid_pdf(2)),
    )
    prev_pdf = generate_preview(pdf_cand)
    assert prev_pdf.kind == "pdf"
    assert prev_pdf.pdf_page_count == 2
    png = render_pdf_page_png(prev_pdf.pdf_bytes, 0)
    assert png is not None and png.startswith(b"\x89PNG")

    pptx_cand = RecoveredFile(
        candidate_id="4",
        filename="Deck.pptx",
        category=FileCategory.POWERPOINT,
        extension="pptx",
        size_bytes=1000,
        status=RecoveryStatus.FULLY_RECOVERED,
        integrity_score=100,
        integrity_summary_key="val_ooxml_valid",
        source=DataSource(kind="memory", data=make_valid_pptx("Slide One Title")),
    )
    prev_ppt = generate_preview(pptx_cand)
    assert prev_ppt.kind == "html"
    assert "Slide One Title" in prev_ppt.html_content


def test_recover_files_and_collision_handling(synthetic_ntfs_image: Path, tmp_path: Path) -> None:
    drive = drive_info_from_image(str(synthetic_ntfs_image))
    summary = run_scan(ScanConfig(drive=drive, categories=ALL_CATEGORIES))
    valid_files = [f for f in summary.files if f.status == RecoveryStatus.FULLY_RECOVERED]
    assert len(valid_files) == 3

    dest = tmp_path / "recovered_out"
    report1 = recover_files(valid_files, str(dest))
    assert report1.succeeded_count == 3
    assert report1.failed_count == 0
    for out in report1.outcomes:
        p = Path(out.saved_path)
        assert p.exists()
        assert p.stat().st_size == out.candidate.size_bytes

    # Second recovery to same folder must NOT overwrite existing files (appends (1))
    report2 = recover_files(valid_files, str(dest))
    assert report2.succeeded_count == 3
    assert any("(1)" in o.saved_path for o in report2.outcomes)

    # Safety check on same drive vs temp path
    safety = check_destination_safety(drive, str(dest), required_bytes=1024)
    assert safety.is_same_physical_drive is True  # Both live on tmp_path's drive!
