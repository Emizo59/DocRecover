"""Unit tests for Recycle Bin, NTFS MFT, FAT32, exFAT, Deep Carver, and multi-stage orchestrator."""

from __future__ import annotations

from pathlib import Path

from conftest import make_valid_docx, make_valid_pdf, make_valid_pptx
from docrecover.engine.drives import drive_info_from_image
from docrecover.engine.recycle_bin import scan_recycle_bin
from docrecover.engine.scanner import run_scan
from docrecover.models import ALL_CATEGORIES, FileCategory, RecoveryStatus, ScanConfig, ScanProgress


def test_scan_recycle_bin(synthetic_recycle_root: Path) -> None:
    found = scan_recycle_bin(
        str(synthetic_recycle_root),
        categories=set(ALL_CATEGORIES),
        include_invalid=True,
    )
    names = {f.filename for f in found}
    assert "Recycled_Letter.docx" in names
    assert "Tax_Form.pdf" in names
    for item in found:
        assert item.status == RecoveryStatus.FULLY_RECOVERED
        assert item.original_location.startswith(r"C:\Users\Demo")


def test_scan_ntfs_image_full_workflow(synthetic_ntfs_image: Path) -> None:
    drive = drive_info_from_image(str(synthetic_ntfs_image))
    progress_events: list[ScanProgress] = []

    summary = run_scan(
        ScanConfig(drive=drive, categories=ALL_CATEGORIES, deep_scan=False, include_invalid=True),
        progress_cb=progress_events.append,
    )
    assert not summary.cancelled
    assert not summary.error_key
    by_name = {f.filename: f for f in summary.files}

    assert "Proposal_2026.docx" in by_name
    assert by_name["Proposal_2026.docx"].status == RecoveryStatus.FULLY_RECOVERED
    assert "Users\\Documents" in by_name["Proposal_2026.docx"].original_location

    assert "Invoice_March.pdf" in by_name
    assert by_name["Invoice_March.pdf"].status == RecoveryStatus.FULLY_RECOVERED

    assert "Budget_2026.xlsx" in by_name
    assert by_name["Budget_2026.xlsx"].status == RecoveryStatus.FULLY_RECOVERED

    assert "Draft_Notes.docx" in by_name
    assert by_name["Draft_Notes.docx"].status == RecoveryStatus.PARTIALLY_RECOVERED

    assert "Old_Slides.pptx" in by_name
    assert by_name["Old_Slides.pptx"].status == RecoveryStatus.INVALID

    # Verify real monotonic progress reached 100%
    pcts = [p.percent for p in progress_events if p.percent is not None]
    assert pcts and pcts[-1] == 100.0
    assert pcts == sorted(pcts)


def test_scan_fat32_image(synthetic_fat32_image: Path) -> None:
    drive = drive_info_from_image(str(synthetic_fat32_image))
    summary = run_scan(ScanConfig(drive=drive, categories=(FileCategory.PDF,)))
    assert len(summary.files) == 1
    assert summary.files[0].filename == "USB_Contract.pdf"
    assert summary.files[0].status == RecoveryStatus.FULLY_RECOVERED


def test_scan_exfat_image(synthetic_exfat_image: Path) -> None:
    drive = drive_info_from_image(str(synthetic_exfat_image))
    summary = run_scan(ScanConfig(drive=drive, categories=(FileCategory.WORD,)))
    assert len(summary.files) == 1
    assert summary.files[0].filename == "ExfatMemo.docx"
    assert summary.files[0].status == RecoveryStatus.FULLY_RECOVERED


def test_deep_carver_on_raw_unformatted_image(tmp_path: Path) -> None:
    raw_img = tmp_path / "formatted_usb.raw"
    buf = bytearray(256 * 1024)
    pdf = make_valid_pdf(1)
    docx = make_valid_docx("Carved Word", "Recovered solely by raw signature carving!")
    pptx = make_valid_pptx("Carved Slide")
    buf[4096 : 4096 + len(pdf)] = pdf
    buf[65536 : 65536 + len(docx)] = docx
    buf[131072 : 131072 + len(pptx)] = pptx
    raw_img.write_bytes(bytes(buf))

    drive = drive_info_from_image(str(raw_img))
    summary = run_scan(ScanConfig(drive=drive, categories=ALL_CATEGORIES, deep_scan=True))
    cats = {f.category for f in summary.files}
    assert FileCategory.PDF in cats
    assert FileCategory.WORD in cats
    assert FileCategory.POWERPOINT in cats
    assert all(f.status == RecoveryStatus.FULLY_RECOVERED for f in summary.files)


def test_scan_cancellation_stops_promptly(synthetic_ntfs_image: Path) -> None:
    drive = drive_info_from_image(str(synthetic_ntfs_image))
    summary = run_scan(
        ScanConfig(drive=drive, categories=ALL_CATEGORIES, deep_scan=True),
        cancel_check=lambda: True,
    )
    assert summary.cancelled is True

