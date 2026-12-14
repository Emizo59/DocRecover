"""Comprehensive non-destructive tests for Exact Filename Recovery ('sales and paymend 2026')."""

from __future__ import annotations

import io
import struct
import zipfile
from pathlib import Path

import openpyxl
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from conftest import _build_mft_record
from docrecover.engine.drives import drive_info_from_image
from docrecover.engine.filename_matcher import match_filename, match_internal_metadata
from docrecover.engine.previewer import generate_preview
from docrecover.engine.recovery import find_existing_conflicts, recover_files
from docrecover.engine.scanner import run_scan
from docrecover.engine.validator import validate_document_bytes
from docrecover.models import (
    ALL_CATEGORIES,
    ConfidenceLevel,
    DataSource,
    DriveInfo,
    DriveMediaType,
    FileCategory,
    FilenameMatchKind,
    MatchClassification,
    RecoveredFile,
    RecoveryStatus,
    ScanConfig,
)
from docrecover.settings import AppSettings
from docrecover.ui.main_window import PAGE_HOME, PAGE_RECOVER, PAGE_RESULTS, MainWindow
from docrecover.ui.widgets.preview_dialog import PreviewDialog


def make_sales_xlsx_with_formulas(core_title: str = "") -> bytes:
    """Create a real .xlsx workbook with real cell values, formulas, and optional core metadata."""
    wb = openpyxl.Workbook()
    if core_title:
        wb.properties.title = core_title
    ws = wb.active
    ws.title = "Sales 2026"
    ws.append(["Client", "Sales", "Paid", "Balance"])
    ws.append(["Acme Corp", 15000, 12000, "=B2-C2"])
    ws.append(["Delta LLC", 22000, 22000, "=B3-C3"])
    ws.append(["Total", "=SUM(B2:B3)", "=SUM(C2:C3)", "=SUM(D2:D3)"])
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def make_sales_xlsm() -> bytes:
    """Create a valid macro-enabled .xlsm workbook (OOXML + vbaProject.bin + macroEnabled content type)."""
    base = make_sales_xlsx_with_formulas()
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(base), "r") as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            raw = zin.read(item.filename)
            if item.filename == "[Content_Types].xml":
                raw = raw.replace(
                    b"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml",
                    b"application/vnd.ms-excel.sheet.macroEnabled.main+xml",
                )
            zout.writestr(item, raw)
        zout.writestr("xl/vbaProject.bin", b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1" + b"\x00" * 120)
    return out.getvalue()


def make_real_biff8_xls() -> bytes:
    """Build a minimal 100% valid BIFF8 OLE2 .xls binary that xlrd genuinely parses with real cells."""

    def rec(opcode: int, payload: bytes) -> bytes:
        return struct.pack("<HH", opcode, len(payload)) + payload

    # BOF (Workbook globals, BIFF8 = 0x0600, type = 0x0005)
    bof_global = rec(0x0809, struct.pack("<HHHHII", 0x0600, 0x0005, 0x0DBB, 0x07CC, 0, 0x00000006))
    codepage = rec(0x0042, struct.pack("<H", 1200))  # UTF-16LE
    # Placeholder BOUNDSHEET (we'll patch offset right after building global stream)
    sheet_name = b"Sales2026"
    bs_payload_prefix = struct.pack("<IBBBB", 0, 0, 0, len(sheet_name), 0) + sheet_name
    boundsheet_placeholder = rec(0x0085, bs_payload_prefix)
    eof_rec = rec(0x000A, b"")

    sheet_start_offset = len(bof_global) + len(codepage) + len(boundsheet_placeholder) + len(eof_rec)
    bs_payload = struct.pack("<IBBBB", sheet_start_offset, 0, 0, len(sheet_name), 0) + sheet_name
    boundsheet = rec(0x0085, bs_payload)

    # Worksheet substream (BOF worksheet=0x0010, LABELSST/LABEL, NUMBER, EOF)
    bof_sheet = rec(0x0809, struct.pack("<HHHHII", 0x0600, 0x0010, 0x0DBB, 0x07CC, 0, 0x00000006))
    # LABEL record (0x0204): row=0, col=0, xf=0, str="Sales"
    lbl_text = b"Sales"
    label0 = rec(0x0204, struct.pack("<HHHHB", 0, 0, 0, len(lbl_text), 0) + lbl_text)
    # NUMBER record (0x0203): row=0, col=1, xf=0, val=2026.0
    num0 = rec(0x0203, struct.pack("<HHHd", 0, 1, 0, 2026.0))

    workbook_stream = bof_global + codepage + boundsheet + eof_rec + bof_sheet + label0 + num0 + eof_rec
    # Pad workbook stream to >= 4096 bytes so it lives in regular FAT sectors (not MiniFAT)
    if len(workbook_stream) < 4096:
        workbook_stream += b"\x00" * (4096 - len(workbook_stream))

    sector_size = 512
    wb_sectors = (len(workbook_stream) + sector_size - 1) // sector_size
    wb_padded = workbook_stream.ljust(wb_sectors * sector_size, b"\x00")

    # OLE2 Header
    header = bytearray(512)
    header[0:8] = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"
    struct.pack_into("<H", header, 0x18, 0x003E)
    struct.pack_into("<H", header, 0x1A, 0x0003)
    struct.pack_into("<H", header, 0x1C, 0xFFFE)
    struct.pack_into("<H", header, 0x1E, 9)  # 512 bytes
    struct.pack_into("<H", header, 0x20, 6)
    struct.pack_into("<I", header, 0x2C, 1)  # 1 FAT sector
    struct.pack_into("<I", header, 0x30, 1)  # Directory sector = 1
    struct.pack_into("<I", header, 0x38, 0x1000)
    struct.pack_into("<I", header, 0x3C, 0xFFFFFFFE)
    struct.pack_into("<I", header, 0x44, 0xFFFFFFFE)
    struct.pack_into("<I", header, 0x4C, 0)  # DIFAT[0] = FAT sector 0
    for i in range(1, 109):
        struct.pack_into("<I", header, 0x4C + i * 4, 0xFFFFFFFF)

    # Sector 0: FAT
    fat_entries = [0xFFFFFFFF] * 128
    fat_entries[0] = 0xFFFFFFFD  # FATSECT
    fat_entries[1] = 0xFFFFFFFE  # Directory EOC
    for i in range(wb_sectors):
        sec_no = 2 + i
        fat_entries[sec_no] = (sec_no + 1) if (i + 1 < wb_sectors) else 0xFFFFFFFE
    fat = struct.pack("<128I", *fat_entries)

    # Sector 1: Directory (Root Entry + Workbook)
    dir_sec = bytearray(512)
    root_nm = "Root Entry\x00".encode("utf-16-le")
    dir_sec[0 : len(root_nm)] = root_nm
    struct.pack_into("<H", dir_sec, 64, len(root_nm))
    dir_sec[66] = 5  # Root Storage
    struct.pack_into("<I", dir_sec, 76, 1)  # Child SID = 1
    struct.pack_into("<I", dir_sec, 116, 0xFFFFFFFE)

    wb_nm = "Workbook\x00".encode("utf-16-le")
    b = 128
    dir_sec[b : b + len(wb_nm)] = wb_nm
    struct.pack_into("<H", dir_sec, b + 64, len(wb_nm))
    dir_sec[b + 66] = 2  # Stream
    struct.pack_into("<I", dir_sec, b + 68, 0xFFFFFFFF)
    struct.pack_into("<I", dir_sec, b + 72, 0xFFFFFFFF)
    struct.pack_into("<I", dir_sec, b + 76, 0xFFFFFFFF)
    struct.pack_into("<I", dir_sec, b + 116, 2)  # Start sector 2
    struct.pack_into("<I", dir_sec, b + 120, len(workbook_stream))

    return bytes(header) + fat + bytes(dir_sec) + wb_padded


def make_sales_csv() -> bytes:
    text = "Date,Customer,Sales,Paymend,Notes\n2026-01-15,Ahmed,5000,4500,Partial\n2026-02-10,Sara,8000,8000,Done\n"
    return text.encode("utf-8-sig")


def test_exact_spelling_preserved_never_autocorrects_paymend() -> None:
    q = "sales and paymend 2026"
    assert match_filename("sales and paymend 2026.xlsx", q) == FilenameMatchKind.EXACT
    assert match_filename("SALES AND PAYMEND 2026.XLS", q) == FilenameMatchKind.EXACT
    assert match_filename("Sales and Paymend 2026.xlsm", q) == FilenameMatchKind.EXACT
    assert match_filename("sales and paymend 2026.csv", q) == FilenameMatchKind.EXACT
    assert match_filename("Copy of sales and paymend 2026.xlsx", q) == FilenameMatchKind.PARTIAL
    assert match_filename("sales_and_paymend_2026.xlsx", q) == FilenameMatchKind.PARTIAL

    # CRITICAL: 'paymend' must NEVER be autocorrected to 'payment'
    assert match_filename("sales and payment 2026.xlsx", q) == FilenameMatchKind.NONE
    assert match_filename("sales and payment 2026.xls", q) == FilenameMatchKind.NONE


def test_deep_excel_validation_and_preview_all_four_formats() -> None:
    # 1. XLSX with formulas
    xlsx_data = make_sales_xlsx_with_formulas(core_title="sales and paymend 2026")
    val_xlsx = validate_document_bytes(xlsx_data, "xlsx")
    assert val_xlsx.status == RecoveryStatus.FULLY_RECOVERED
    assert val_xlsx.detected_extension == "xlsx"
    assert val_xlsx.sheet_names == ("Sales 2026",)
    assert val_xlsx.formula_count >= 4
    assert val_xlsx.cell_count >= 12
    assert match_internal_metadata(val_xlsx.internal_metadata_text, "sales and paymend 2026")[0] is True

    # 2. XLSM (macro-enabled)
    xlsm_data = make_sales_xlsm()
    val_xlsm = validate_document_bytes(xlsm_data, "xlsm")
    assert val_xlsm.status == RecoveryStatus.FULLY_RECOVERED
    assert val_xlsm.detected_extension == "xlsm"
    assert val_xlsm.detected_category == FileCategory.EXCEL

    # 3. XLS (real BIFF8 parsed by xlrd)
    xls_data = make_real_biff8_xls()
    val_xls = validate_document_bytes(xls_data, "xls")
    assert val_xls.status == RecoveryStatus.FULLY_RECOVERED
    assert val_xls.detected_extension == "xls"
    assert val_xls.sheet_names == ("Sales2026",)
    assert val_xls.cell_count == 2

    xls_cand = RecoveredFile(
        candidate_id="xls1",
        filename="sales and paymend 2026.xls",
        category=FileCategory.EXCEL,
        extension="xls",
        size_bytes=len(xls_data),
        status=val_xls.status,
        integrity_score=val_xls.integrity_score,
        integrity_summary_key=val_xls.summary_key,
        source=DataSource(kind="memory", data=xls_data, real_size=len(xls_data)),
    )
    prev_xls = generate_preview(xls_cand)
    assert prev_xls.kind == "table"
    assert prev_xls.sheets[0][0] == "Sales2026"
    assert prev_xls.sheets[0][1][0] == ["Sales", "2026"]

    # 4. CSV
    csv_data = make_sales_csv()
    val_csv = validate_document_bytes(csv_data, "csv")
    assert val_csv.status == RecoveryStatus.FULLY_RECOVERED
    assert val_csv.detected_extension == "csv"

    csv_cand = RecoveredFile(
        candidate_id="csv1",
        filename="sales and paymend 2026.csv",
        category=FileCategory.EXCEL,
        extension="csv",
        size_bytes=len(csv_data),
        status=val_csv.status,
        integrity_score=val_csv.integrity_score,
        integrity_summary_key=val_csv.summary_key,
        source=DataSource(kind="memory", data=csv_data, real_size=len(csv_data)),
    )
    prev_csv = generate_preview(csv_cand)
    assert prev_csv.kind == "table"
    assert prev_csv.sheets[0][1][1][1] == "Ahmed"


def _build_sales_ntfs_image(path: Path, include_intact_exact: bool = True) -> Path:
    """Build synthetic NTFS image exercising all 5 match classifications for 'sales and paymend 2026'."""
    cluster_size = 4096
    num_clusters = 80
    img = bytearray(cluster_size * num_clusters)

    img[3:11] = b"NTFS    "
    struct.pack_into("<H", img, 0x0B, 512)
    img[0x0D] = 8
    struct.pack_into("<Q", img, 0x28, (cluster_size * num_clusters) // 512)
    struct.pack_into("<Q", img, 0x30, 4)
    struct.pack_into("<b", img, 0x40, -10)

    xlsx_intact = make_sales_xlsx_with_formulas()
    xlsx_partial = xlsx_intact[: max(180, len(xlsx_intact) // 2)]
    xlsx_carved_meta = make_sales_xlsx_with_formulas(core_title="sales and paymend 2026")
    xlsx_carved_random = make_sales_xlsx_with_formulas(core_title="Unrelated HR Roster")
    xlsx_wrong_spelling = make_sales_xlsx_with_formulas()

    def write_clusters(lcn: int, payload: bytes) -> int:
        n = max(1, (len(payload) + cluster_size - 1) // cluster_size)
        start = lcn * cluster_size
        img[start : start + len(payload)] = payload
        return n

    c_intact = write_clusters(10, xlsx_intact)
    c_partial = write_clusters(18, xlsx_partial)
    c_wrong = write_clusters(24, xlsx_wrong_spelling)
    # Unallocated / orphaned carved workbooks (NO MFT record pointing to them!)
    write_clusters(40, xlsx_carved_meta)
    write_clusters(52, xlsx_carved_random)

    mft_base = 4 * cluster_size

    def put_mft(idx: int, rec: bytes) -> None:
        img[mft_base + idx * 1024 : mft_base + (idx + 1) * 1024] = rec

    put_mft(0, _build_mft_record(flags=1, name="$MFT", parent_ref=5, is_resident=False, data_lcn=4, data_clusters=4, real_size=16 * 1024))
    put_mft(5, _build_mft_record(flags=3, name=".", parent_ref=5))
    put_mft(6, _build_mft_record(flags=3, name="Finance", parent_ref=5))

    if include_intact_exact:
        # 1. Exact filename AND intact content
        put_mft(
            8,
            _build_mft_record(
                flags=0,
                name="sales and paymend 2026.xlsx",
                parent_ref=6,
                is_resident=False,
                data_lcn=10,
                data_clusters=c_intact,
                real_size=len(xlsx_intact),
            ),
        )

    # 2. Matching filename found, but content unavailable (no $DATA runs!)
    put_mft(
        9,
        _build_mft_record(
            flags=0,
            name="sales and paymend 2026.xls",
            parent_ref=6,
            is_resident=True,
            resident_data=b"",
            real_size=0,
        ),
    )

    # 3. Partial recovery (truncated backup matching filename)
    put_mft(
        10,
        _build_mft_record(
            flags=0,
            name="sales and paymend 2026 backup.xlsx",
            parent_ref=6,
            is_resident=False,
            data_lcn=18,
            data_clusters=c_partial,
            real_size=len(xlsx_partial),
        ),
    )

    # 4. Different spelling 'payment' — must NOT falsely match 'paymend'
    put_mft(
        11,
        _build_mft_record(
            flags=0,
            name="sales and payment 2026.xlsx",
            parent_ref=6,
            is_resident=False,
            data_lcn=24,
            data_clusters=c_wrong,
            real_size=len(xlsx_wrong_spelling),
        ),
    )

    path.write_bytes(bytes(img))
    return path


def test_ntfs_exact_filename_recovery_and_fallback_deep_carving(tmp_path: Path) -> None:
    # Scenario A: Exact filename + content exists alongside metadata-only and partial matches
    img_a = _build_sales_ntfs_image(tmp_path / "sales_exact.img", include_intact_exact=True)
    drv_a = drive_info_from_image(str(img_a))
    summary_a = run_scan(
        ScanConfig(
            drive=drv_a,
            categories=(FileCategory.EXCEL,),
            filename_query="sales and paymend 2026",
            deep_scan=False,
        )
    )
    names_a = [f.filename for f in summary_a.files]
    assert "sales and paymend 2026.xlsx" in names_a
    assert "sales and paymend 2026.xls" in names_a
    assert "sales and paymend 2026 backup.xlsx" in names_a
    # 'payment' MUST NOT appear!
    assert "sales and payment 2026.xlsx" not in names_a

    by_name = {f.filename: f for f in summary_a.files}
    exact = by_name["sales and paymend 2026.xlsx"]
    assert exact.match_classification == MatchClassification.EXACT_NAME_AND_CONTENT
    assert exact.confidence == ConfidenceLevel.HIGH
    assert exact.preview_available is True
    assert "Finance" in exact.original_location

    no_content = by_name["sales and paymend 2026.xls"]
    assert no_content.match_classification == MatchClassification.MATCHING_NAME_NO_CONTENT
    assert no_content.confidence == ConfidenceLevel.METADATA_ONLY
    assert no_content.has_content is False
    assert no_content.preview_available is False

    partial = by_name["sales and paymend 2026 backup.xlsx"]
    assert partial.match_classification == MatchClassification.PARTIAL_RECOVERY

    # Scenario B: Original filename record for intact workbook is MISSING -> automatic deep Excel carving engages!
    img_b = _build_sales_ntfs_image(tmp_path / "sales_missing_mft.img", include_intact_exact=False)
    drv_b = drive_info_from_image(str(img_b))
    summary_b = run_scan(
        ScanConfig(
            drive=drv_b,
            categories=(FileCategory.EXCEL,),
            filename_query="sales and paymend 2026",
            deep_scan=False,  # Automatically triggered because no intact exact match was found!
        )
    )
    assert summary_b.deep_scan_ran is True
    carved = [f for f in summary_b.files if f.discovery_method == "carved"]
    assert len(carved) >= 2
    for c in carved:
        # Must NEVER falsely rename a carved file to "sales and paymend 2026.xlsx"
        assert c.filename.startswith("Recovered_Excel_")
        assert c.match_classification == MatchClassification.CONTENT_UNKNOWN_NAME
    # The carved workbook with genuine docProps/core.xml title gets MEDIUM confidence + evidence note
    evidenced = [c for c in carved if c.match_kind == FilenameMatchKind.METADATA_EVIDENCE]
    assert len(evidenced) == 1
    assert evidenced[0].confidence == ConfidenceLevel.MEDIUM
    assert "paymend" in evidenced[0].evidence_note.lower()


def test_gui_exact_filename_workflow_trim_warning_and_strict_same_drive_block(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    img_path = _build_sales_ntfs_image(tmp_path / "gui_sales.img", include_intact_exact=True)
    img_drive = drive_info_from_image(str(img_path))

    win = MainWindow(
        settings=AppSettings(language="en", theme="light"),
        load_drives_sync=True,
        enable_startup_update_check=False,
    )
    try:
        # 1. Verify SSD TRIM warning appears on SSD/NVMe drives and hides on HDD
        ssd_drv = DriveInfo(
            drive_letter="X:",
            root_path="X:\\",
            volume_name="FastNVMe",
            total_bytes=512 * 1024**3,
            available_bytes=200 * 1024**3,
            media_type=DriveMediaType.NVME_SSD,
            physical_disk_numbers=(77,),
        )
        hdd_drv = DriveInfo(
            drive_letter="Y:",
            root_path="Y:\\",
            volume_name="ArchiveHDD",
            total_bytes=1024 * 1024**3,
            available_bytes=500 * 1024**3,
            media_type=DriveMediaType.HDD,
            physical_disk_numbers=(78,),
        )
        win.home_view.set_drives([ssd_drv, hdd_drv, img_drive], preserve_selection=False)
        win.home_view._on_drive_selected(ssd_drv)
        app.processEvents()
        assert not win.home_view._trim_banner.isHidden()

        win.home_view._on_drive_selected(hdd_drv)
        app.processEvents()
        assert win.home_view._trim_banner.isHidden()

        # 2. Enter exact target filename "sales and paymend 2026" (preserving 'paymend'!)
        win.home_view.set_filename_query("sales and paymend 2026")
        assert win.home_view.filename_query() == "sales and paymend 2026"
        assert win.home_view._start_btn.text() == "Search"

        # 3. Select synthetic NTFS image & click Search
        win.home_view._on_drive_selected(img_drive)
        win.home_view._start_btn.click()

        import time
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline and win.stack.currentIndex() != PAGE_RESULTS:
            app.processEvents()
            time.sleep(0.02)
        assert win.stack.currentIndex() == PAGE_RESULTS

        # 4. Verify Results table displays matching candidates & exact spelling
        all_found = win.results_view.all_files()
        exact = next(f for f in all_found if f.filename == "sales and paymend 2026.xlsx")
        assert exact.match_classification == MatchClassification.EXACT_NAME_AND_CONTENT

        # 5. Preview recovered Excel file and verify cells
        dlg = PreviewDialog(exact, False, win._tr, win._palette, win)
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and dlg._preview is None:
            app.processEvents()
            time.sleep(0.02)
        assert dlg._preview is not None
        assert dlg._preview.kind == "table"
        assert dlg._excel_tabs.tabText(0) == "Sales 2026"
        dlg.close()

        # 6. Select exact file and move to Step 5 Recover
        win.results_view.set_file_selected(exact.candidate_id, True)
        win.results_view._recover_btn.click()
        app.processEvents()
        assert win.stack.currentIndex() == PAGE_RECOVER

        # 7. Verify SAME physical drive is STRICTLY BLOCKED (Start Recovery disabled!)
        win.recover_view.set_destination_folder(str(tmp_path / "blocked_same_drive"))
        app.processEvents()
        assert not win.recover_view._same_drive_banner.isHidden()
        assert not win.recover_view._start_recover_btn.isEnabled()

        # 8. Recover to a different physical drive and verify original filename + formulas intact!
        safe_src = DriveInfo(
            drive_letter="Z:",
            root_path="Z:\\",
            volume_name="SourceUSB",
            total_bytes=64 * 1024**3,
            available_bytes=20 * 1024**3,
            physical_disk_numbers=(99,),
        )
        win.recover_view.prepare_recovery(safe_src, [exact], win._drives)
        dest_safe = tmp_path / "recovered_safe"
        win.recover_view.set_destination_folder(str(dest_safe))
        app.processEvents()
        assert win.recover_view._start_recover_btn.isEnabled()

        win.recover_view._start_recover_btn.click()
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline and win.recover_view._stack.currentIndex() != 2:
            app.processEvents()
            time.sleep(0.02)
        assert win.recover_view._stack.currentIndex() == 2

        saved_file = dest_safe / "sales and paymend 2026.xlsx"
        assert saved_file.exists()
        # Open recovered workbook with openpyxl and verify genuine original contents & formulas!
        wb_check = openpyxl.load_workbook(saved_file, data_only=False)
        try:
            assert wb_check.sheetnames == ["Sales 2026"]
            ws = wb_check["Sales 2026"]
            assert ws["A2"].value == "Acme Corp"
            assert ws["B2"].value == 15000
            assert ws["D2"].value == "=B2-C2"
            assert ws["B4"].value == "=SUM(B2:B3)"
        finally:
            wb_check.close()

        # Verify conflict detection never silently overwrites
        assert find_existing_conflicts([exact], str(dest_safe)) == ["sales and paymend 2026.xlsx"]
        rep_keep = recover_files([exact], str(dest_safe), overwrite_existing=False)
        assert rep_keep.succeeded_count == 1
        assert "(1)" in rep_keep.outcomes[0].saved_path

        # Verify Arabic RTL switches cleanly with new widgets
        win.set_language("ar")
        app.processEvents()
        assert win.layoutDirection() == Qt.LayoutDirection.RightToLeft
    finally:
        win.close()
