"""End-to-end PySide6 GUI acceptance tests covering Steps 1-5, Preview, RTL Arabic, and Light/Dark themes."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from docrecover.engine.drives import drive_info_from_image
from docrecover.models import ALL_CATEGORIES, DriveInfo, FileCategory, RecoveryStatus
from docrecover.settings import AppSettings
from docrecover.ui.main_window import PAGE_HOME, PAGE_RECOVER, PAGE_RESULTS, MainWindow
from docrecover.ui.widgets.preview_dialog import PreviewDialog


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def _pump_until(app: QApplication, predicate, timeout_ms: int = 10000) -> bool:
    import time

    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()


def test_full_gui_acceptance_workflow(qapp: QApplication, synthetic_ntfs_image: Path, tmp_path: Path) -> None:
    """Executes the full Section 16 GUI Acceptance Test without CMD/PowerShell/technical setup."""
    settings = AppSettings(language="en", theme="light", include_invalid=True)
    win = MainWindow(settings=settings, load_drives_sync=True, enable_startup_update_check=False)

    try:
        # Home screen starts at Step 1 with all document types selected by default
        assert win.stack.currentIndex() == PAGE_HOME
        assert win.home_view.selected_categories() == ALL_CATEGORIES
        assert len(win.home_view._drive_cards) >= 1

        # Load synthetic NTFS disk image (works without requiring Admin UAC in test runner)
        img_drive = drive_info_from_image(str(synthetic_ntfs_image))
        win.home_view.add_or_select_image_drive(img_drive)
        assert win.home_view.selected_drive() is not None
        assert win.home_view._start_btn.isEnabled()

        # Select Word, Excel, and PDF (as in Final GUI Acceptance Test)
        win.home_view.set_selected_categories((FileCategory.WORD, FileCategory.EXCEL, FileCategory.PDF))
        assert win.home_view.selected_categories() == (FileCategory.WORD, FileCategory.EXCEL, FileCategory.PDF)

        # Start Scan (Step 3)
        win.home_view._start_btn.click()
        assert _pump_until(qapp, lambda: win.stack.currentIndex() == PAGE_RESULTS, timeout_ms=10000)

        # Verify Step 4 Results table populated with Word, Excel, PDF
        all_found = win.results_view.all_files()
        found_names = {f.filename for f in all_found}
        assert "Proposal_2026.docx" in found_names
        assert "Invoice_March.pdf" in found_names
        assert "Budget_2026.xlsx" in found_names
        assert "Draft_Notes.docx" in found_names
        # PPTX was unselected so must NOT appear
        assert "Old_Slides.pptx" not in found_names

        # Test Search & Filters
        win.results_view._search_input.setText("Invoice")
        qapp.processEvents()
        assert win.results_view._table.rowCount() == 1
        win.results_view._search_input.clear()
        qapp.processEvents()
        assert win.results_view._table.rowCount() == 4

        # Filter by status = Fully Recovered
        win.results_view._status_filter.setCurrentIndex(1)
        qapp.processEvents()
        assert win.results_view._table.rowCount() == 3
        win.results_view._status_filter.setCurrentIndex(0)
        qapp.processEvents()

        # Test Preview Dialog on discovered Word file
        word_cand = next(f for f in all_found if f.filename == "Proposal_2026.docx")
        dlg = PreviewDialog(word_cand, False, win._tr, win._palette, win)
        assert _pump_until(qapp, lambda: dlg._preview is not None, timeout_ms=5000)
        assert dlg._preview.kind == "html"
        assert "Project Alpha Proposal" in dlg._preview.html_content
        dlg.close()

        # Test Preview Dialog on discovered Excel file (tabbed spreadsheet grid)
        xlsx_cand = next(f for f in all_found if f.filename == "Budget_2026.xlsx")
        dlg_x = PreviewDialog(xlsx_cand, False, win._tr, win._palette, win)
        assert _pump_until(qapp, lambda: dlg_x._preview is not None, timeout_ms=5000)
        assert dlg_x._preview.kind == "table"
        assert dlg_x._excel_tabs.count() == 1
        assert dlg_x._excel_tabs.tabText(0) == "Budget"
        dlg_x.close()

        # Test Preview Dialog on discovered PDF file (rendered page image + pagination)
        pdf_cand = next(f for f in all_found if f.filename == "Invoice_March.pdf")
        dlg_p = PreviewDialog(pdf_cand, False, win._tr, win._palette, win)
        assert _pump_until(qapp, lambda: dlg_p._preview is not None, timeout_ms=5000)
        assert dlg_p._preview.kind == "pdf"
        assert dlg_p._preview.pdf_page_count == 2
        assert dlg_p._next_btn.isEnabled()
        dlg_p._next_btn.click()
        qapp.processEvents()
        assert dlg_p._current_pdf_page == 1
        dlg_p.close()

        # Test Select All Valid Files
        win.results_view.select_all_valid()
        selected = win.results_view.selected_files()
        assert len(selected) == 3
        assert all(f.status == RecoveryStatus.FULLY_RECOVERED for f in selected)

        # Proceed to Step 5: Recover Files
        win.results_view._recover_btn.click()
        qapp.processEvents()
        assert win.stack.currentIndex() == PAGE_RECOVER

        # Test Same-Physical-Drive warning triggers when choosing destination on same drive as source!
        dest_same = tmp_path / "same_drive_out"
        win.recover_view.set_destination_folder(str(dest_same))
        qapp.processEvents()
        assert win.recover_view.destination_safety() is not None
        assert win.recover_view.destination_safety().is_same_physical_drive is True
        assert not win.recover_view._same_drive_banner.isHidden()

        # Simulate a source drive on a different physical disk (disk 99) -> warning clears!
        other_src = DriveInfo(
            drive_letter="Z:",
            root_path="Z:\\",
            volume_name="ExternalUSB",
            total_bytes=32 * 1024**3,
            available_bytes=16 * 1024**3,
            physical_disk_numbers=(99,),
        )
        win.recover_view.prepare_recovery(other_src, selected, win._drives)
        dest_safe = tmp_path / "safe_dest_out"
        win.recover_view.set_destination_folder(str(dest_safe))
        qapp.processEvents()
        assert win.recover_view.destination_safety().is_same_physical_drive is False
        assert win.recover_view._same_drive_banner.isHidden()
        assert not win.recover_view._safe_banner.isHidden()

        # Recover selected files!
        win.recover_view._start_recover_btn.click()
        assert _pump_until(qapp, lambda: win.recover_view._stack.currentIndex() == 2, timeout_ms=10000)

        assert (dest_safe / "Proposal_2026.docx").exists()
        assert (dest_safe / "Invoice_March.pdf").exists()
        assert (dest_safe / "Budget_2026.xlsx").exists()

        # Test Arabic RTL live switching & Dark Theme live switching
        win.set_language("ar")
        qapp.processEvents()
        assert win.layoutDirection() == Qt.LayoutDirection.RightToLeft
        assert qapp.layoutDirection() == Qt.LayoutDirection.RightToLeft
        assert "استعادة" in win.windowTitle()

        win.set_theme("dark")
        qapp.processEvents()
        assert win._palette.is_dark is True

        # Switch back cleanly to English LTR + Light
        win.set_language("en")
        win.set_theme("light")
        qapp.processEvents()
        assert win.layoutDirection() == Qt.LayoutDirection.LeftToRight
        assert win._palette.is_dark is False
    finally:
        win.close()
