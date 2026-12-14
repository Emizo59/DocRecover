"""Step 5 — Recover Selected Files View (Destination picker, same-physical-drive warning, progress & report)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from docrecover.engine.drives import is_same_physical_drive
from docrecover.engine.recovery import check_destination_safety, find_existing_conflicts
from docrecover.i18n import Translator, ltr_isolate
from docrecover.models import (
    DestinationSafety,
    DriveInfo,
    RecoveredFile,
    RecoveryReport,
    RecoveryStatus,
)
from docrecover.ui.icons import ui_glyph_icon
from docrecover.ui.theme import ThemePalette


class RecoverView(QWidget):
    """Handles Step 5: destination folder selection, safety warnings, recovery progress, and report."""

    start_recovery_requested = Signal(object, str, bool)  # (list[RecoveredFile], dest_dir, overwrite_existing)
    cancel_recovery_requested = Signal()
    back_to_results_requested = Signal()
    new_scan_requested = Signal()

    def __init__(self, translator: Translator, palette: ThemePalette, parent=None) -> None:
        super().__init__(parent)
        self._tr = translator
        self._palette = palette
        self._source_drive: Optional[DriveInfo] = None
        self._all_drives: list[DriveInfo] = []
        self._selected_files: list[RecoveredFile] = []
        self._safety: Optional[DestinationSafety] = None
        self._last_report: Optional[RecoveryReport] = None
        self._quick_drive_buttons: list[tuple[QPushButton, DriveInfo]] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._stack = QStackedWidget()
        outer.addWidget(self._stack, 1)

        self._build_setup_page()
        self._build_progress_page()
        self._build_report_page()

        self.retranslate()
        self.apply_theme(palette)

    # ------------------------------------------------------------------ Page 0: Destination Setup
    def _build_setup_page(self) -> None:
        page = QWidget()
        pl = QVBoxLayout(page)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        content = QWidget()
        body = QVBoxLayout(content)
        body.setContentsMargins(28, 22, 28, 24)
        body.setSpacing(18)

        # Heading
        self._title_label = QLabel()
        self._title_label.setObjectName("PageTitle")
        self._subtitle_label = QLabel()
        self._subtitle_label.setObjectName("Subtitle")
        self._subtitle_label.setWordWrap(True)
        body.addWidget(self._title_label)
        body.addWidget(self._subtitle_label)

        # Selected files summary card
        summary_card = QFrame()
        summary_card.setObjectName("Card")
        sl = QVBoxLayout(summary_card)
        sl.setContentsMargins(20, 16, 20, 16)
        sl.setSpacing(6)
        self._summary_label = QLabel()
        self._summary_label.setStyleSheet("font-size: 15px; font-weight: 700;")
        self._invalid_note_label = QLabel()
        self._invalid_note_label.setWordWrap(True)
        self._invalid_note_label.setVisible(False)
        sl.addWidget(self._summary_label)
        sl.addWidget(self._invalid_note_label)
        body.addWidget(summary_card)

        # Destination Folder Card
        dest_card = QFrame()
        dest_card.setObjectName("Card")
        dl = QVBoxLayout(dest_card)
        dl.setContentsMargins(20, 18, 20, 18)
        dl.setSpacing(14)

        self._dest_title = QLabel()
        self._dest_title.setObjectName("SectionTitle")
        dl.addWidget(self._dest_title)

        picker_row = QHBoxLayout()
        picker_row.setSpacing(10)
        self._dest_input = QLineEdit()
        self._dest_input.setReadOnly(True)
        self._dest_input.setMinimumHeight(42)
        self._browse_btn = QPushButton()
        self._browse_btn.setMinimumHeight(42)
        self._browse_btn.setMinimumWidth(160)
        self._browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._browse_btn.clicked.connect(self._on_browse_folder)
        picker_row.addWidget(self._dest_input, 1)
        picker_row.addWidget(self._browse_btn)
        dl.addLayout(picker_row)

        # Quick safe drive buttons (other physical drives)
        self._quick_drives_label = QLabel()
        self._quick_drives_label.setObjectName("MutedLabel")
        dl.addWidget(self._quick_drives_label)

        self._quick_drives_row = QHBoxLayout()
        self._quick_drives_row.setSpacing(8)
        self._quick_drives_wrap = QWidget()
        self._quick_drives_wrap.setLayout(self._quick_drives_row)
        dl.addWidget(self._quick_drives_wrap)

        # Safety Warning Banner: Same Physical Drive (HIGH VISIBILITY)
        self._same_drive_banner = QFrame()
        self._same_drive_banner.setObjectName("BannerDanger")
        sd_l = QVBoxLayout(self._same_drive_banner)
        sd_l.setContentsMargins(16, 14, 16, 14)
        sd_l.setSpacing(6)
        self._same_drive_title = QLabel()
        self._same_drive_title.setStyleSheet("font-size: 14px; font-weight: 800;")
        self._same_drive_body = QLabel()
        self._same_drive_body.setWordWrap(True)
        sd_l.addWidget(self._same_drive_title)
        sd_l.addWidget(self._same_drive_body)
        self._same_drive_banner.setVisible(False)
        dl.addWidget(self._same_drive_banner)

        # Low space / not writable warning banner
        self._space_banner = QFrame()
        self._space_banner.setObjectName("BannerWarning")
        sp_l = QVBoxLayout(self._space_banner)
        sp_l.setContentsMargins(16, 12, 16, 12)
        sp_l.setSpacing(4)
        self._space_title = QLabel()
        self._space_title.setStyleSheet("font-size: 14px; font-weight: 700;")
        self._space_body = QLabel()
        self._space_body.setWordWrap(True)
        sp_l.addWidget(self._space_title)
        sp_l.addWidget(self._space_body)
        self._space_banner.setVisible(False)
        dl.addWidget(self._space_banner)

        # Safe Destination Confirmation Banner
        self._safe_banner = QFrame()
        self._safe_banner.setObjectName("BannerSuccess")
        sf_l = QHBoxLayout(self._safe_banner)
        sf_l.setContentsMargins(16, 12, 16, 12)
        self._safe_label = QLabel()
        self._safe_label.setWordWrap(True)
        self._safe_label.setStyleSheet("font-weight: 600;")
        sf_l.addWidget(self._safe_label)
        self._safe_banner.setVisible(False)
        dl.addWidget(self._safe_banner)

        body.addWidget(dest_card)
        body.addStretch(1)

        scroll.setWidget(content)
        pl.addWidget(scroll, 1)

        # Bottom action bar
        bottom = QFrame()
        bottom.setObjectName("BottomActionBar")
        bl = QHBoxLayout(bottom)
        bl.setContentsMargins(28, 14, 28, 14)
        bl.setSpacing(12)

        self._back_btn = QPushButton()
        self._back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._back_btn.clicked.connect(self.back_to_results_requested.emit)
        bl.addWidget(self._back_btn)
        bl.addStretch(1)

        self._start_recover_btn = QPushButton()
        self._start_recover_btn.setObjectName("PrimaryButton")
        self._start_recover_btn.setMinimumWidth(220)
        self._start_recover_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._start_recover_btn.setEnabled(False)
        self._start_recover_btn.clicked.connect(self._on_start_recovery_clicked)
        bl.addWidget(self._start_recover_btn)

        pl.addWidget(bottom)
        self._stack.addWidget(page)

    # ------------------------------------------------------------------ Page 1: Recovery Progress
    def _build_progress_page(self) -> None:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(36, 30, 36, 30)
        outer.addStretch(1)

        row = QHBoxLayout()
        row.addStretch(1)
        card = QFrame()
        card.setObjectName("Card")
        card.setMinimumWidth(520)
        card.setMaximumWidth(720)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(30, 28, 30, 28)
        cl.setSpacing(18)

        self._prog_title = QLabel()
        self._prog_title.setObjectName("PageTitle")
        self._prog_item_lbl = QLabel()
        self._prog_item_lbl.setObjectName("Subtitle")
        self._prog_item_lbl.setWordWrap(True)

        self._prog_bar = QProgressBar()
        self._prog_bar.setMinimumHeight(18)
        self._prog_bar.setRange(0, 100)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self._cancel_rec_btn = QPushButton()
        self._cancel_rec_btn.setObjectName("DangerButton")
        self._cancel_rec_btn.setMinimumWidth(150)
        self._cancel_rec_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_rec_btn.clicked.connect(self.cancel_recovery_requested.emit)
        btn_row.addWidget(self._cancel_rec_btn)
        btn_row.addStretch(1)

        cl.addWidget(self._prog_title)
        cl.addWidget(self._prog_item_lbl)
        cl.addWidget(self._prog_bar)
        cl.addLayout(btn_row)

        row.addWidget(card, 1)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(1)
        self._stack.addWidget(page)

    # ------------------------------------------------------------------ Page 2: Recovery Report
    def _build_report_page(self) -> None:
        page = QWidget()
        pl = QVBoxLayout(page)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(0)

        body = QVBoxLayout()
        body.setContentsMargins(28, 22, 28, 16)
        body.setSpacing(16)

        self._report_title = QLabel()
        self._report_title.setObjectName("PageTitle")
        self._report_summary = QLabel()
        self._report_summary.setObjectName("Subtitle")
        self._report_summary.setWordWrap(True)
        body.addWidget(self._report_title)
        body.addWidget(self._report_summary)

        # Stats row
        srow = QHBoxLayout()
        srow.setSpacing(12)
        self._rep_saved_box = self._make_report_stat()
        self._rep_failed_box = self._make_report_stat()
        srow.addWidget(self._rep_saved_box[0], 1)
        srow.addWidget(self._rep_failed_box[0], 1)
        body.addLayout(srow)

        # Outcomes table
        self._report_table = QTableWidget(0, 3)
        self._report_table.setAlternatingRowColors(True)
        self._report_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._report_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._report_table.verticalHeader().setVisible(False)
        self._report_table.verticalHeader().setDefaultSectionSize(42)
        hh = self._report_table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        body.addWidget(self._report_table, 1)

        pl.addLayout(body, 1)

        # Bottom action bar
        bottom = QFrame()
        bottom.setObjectName("BottomActionBar")
        bl = QHBoxLayout(bottom)
        bl.setContentsMargins(28, 14, 28, 14)
        bl.setSpacing(12)

        self._rep_back_btn = QPushButton()
        self._rep_back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._rep_back_btn.clicked.connect(self.back_to_results_requested.emit)
        bl.addWidget(self._rep_back_btn)

        self._rep_new_scan_btn = QPushButton()
        self._rep_new_scan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._rep_new_scan_btn.clicked.connect(self.new_scan_requested.emit)
        bl.addWidget(self._rep_new_scan_btn)

        bl.addStretch(1)

        self._open_folder_btn = QPushButton()
        self._open_folder_btn.setObjectName("PrimaryButton")
        self._open_folder_btn.setMinimumWidth(220)
        self._open_folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._open_folder_btn.clicked.connect(self._on_open_folder)
        bl.addWidget(self._open_folder_btn)

        pl.addWidget(bottom)
        self._stack.addWidget(page)

    def _make_report_stat(self) -> tuple[QFrame, QLabel, QLabel]:
        frame = QFrame()
        frame.setObjectName("Card")
        row = QHBoxLayout(frame)
        row.setContentsMargins(16, 12, 16, 12)
        cap = QLabel()
        cap.setObjectName("MetricLabel")
        val = QLabel("0")
        val.setObjectName("MetricValue")
        row.addWidget(cap)
        row.addStretch(1)
        row.addWidget(val)
        return frame, cap, val

    # ------------------------------------------------------------------ Public API
    def prepare_recovery(
        self,
        source_drive: DriveInfo,
        selected_files: list[RecoveredFile],
        all_drives: list[DriveInfo],
    ) -> None:
        self._source_drive = source_drive
        self._selected_files = list(selected_files)
        self._all_drives = list(all_drives)
        self._last_report = None
        self._stack.setCurrentIndex(0)

        self._rebuild_quick_safe_drives()
        self.retranslate()
        # Re-evaluate current destination path if one was previously picked
        self.set_destination_folder(self._dest_input.text().strip())

    def set_destination_folder(self, folder_path: str) -> None:
        self._dest_input.setText(folder_path)
        self._evaluate_destination()

    def destination_folder(self) -> str:
        return self._dest_input.text().strip()

    def destination_safety(self) -> Optional[DestinationSafety]:
        return self._safety

    def show_progress(self, total: int) -> None:
        self._stack.setCurrentIndex(1)
        self._prog_bar.setRange(0, max(1, total))
        self._prog_bar.setValue(0)
        self._cancel_rec_btn.setEnabled(True)

    def update_progress(self, current: int, total: int, filename: str) -> None:
        self._prog_bar.setRange(0, max(1, total))
        self._prog_bar.setValue(current)
        fname = ltr_isolate(filename) if self._tr.is_rtl else filename
        self._prog_item_lbl.setText(self._tr.t("recover_progress_item", current=current, total=total, filename=fname))

    def show_report(self, report: RecoveryReport) -> None:
        self._last_report = report
        self._stack.setCurrentIndex(2)
        self._render_report()

    # ------------------------------------------------------------------ Internals
    def _rebuild_quick_safe_drives(self) -> None:
        while self._quick_drives_row.count():
            item = self._quick_drives_row.takeAt(0)
            w = item.widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        self._quick_drive_buttons.clear()

        if not self._source_drive:
            self._quick_drives_label.setVisible(False)
            self._quick_drives_wrap.setVisible(False)
            return

        safe_drives: list[DriveInfo] = []
        for drv in self._all_drives:
            if drv.is_image_file:
                continue
            same_phys, _same_ltr, _ = is_same_physical_drive(self._source_drive, drv.root_path)
            if not same_phys and drv.available_bytes > 0:
                safe_drives.append(drv)

        if not safe_drives:
            self._quick_drives_label.setVisible(False)
            self._quick_drives_wrap.setVisible(False)
            return

        self._quick_drives_label.setVisible(True)
        self._quick_drives_wrap.setVisible(True)
        for drv in safe_drives[:6]:
            btn = QPushButton()
            btn.setObjectName("QuickDriveChip")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _chk=False, d=drv: self._pick_quick_drive(d))
            self._quick_drive_buttons.append((btn, drv))
            self._quick_drives_row.addWidget(btn)
        self._quick_drives_row.addStretch(1)
        self._update_quick_drive_labels()

    def _update_quick_drive_labels(self) -> None:
        for btn, drv in self._quick_drive_buttons:
            name = drv.volume_name or self._tr.t("drive_default_name")
            free = self._tr.format_bytes(drv.available_bytes)
            ltr = ltr_isolate(drv.drive_letter) if self._tr.is_rtl else drv.drive_letter
            btn.setText(f"{ltr} {name} ({free})")

    def _pick_quick_drive(self, drv: DriveInfo) -> None:
        # Offer a clean folder directly on that safe drive
        suggested = str(Path(drv.root_path) / "Recovered_Documents")
        self.set_destination_folder(suggested)

    def _on_browse_folder(self) -> None:
        start_dir = self._dest_input.text().strip()
        if not start_dir or not os.path.isdir(start_dir):
            # Default to a safe different drive if available
            if self._quick_drive_buttons:
                start_dir = self._quick_drive_buttons[0][1].root_path
            else:
                start_dir = str(Path.home())

        chosen = QFileDialog.getExistingDirectory(
            self,
            self._tr.t("err_folder_dialog_title"),
            start_dir,
            QFileDialog.Option.ShowDirsOnly,
        )
        if chosen:
            self.set_destination_folder(chosen)

    def _evaluate_destination(self) -> None:
        dest = self._dest_input.text().strip()
        self._same_drive_banner.setVisible(False)
        self._space_banner.setVisible(False)
        self._safe_banner.setVisible(False)

        if not dest or not self._source_drive:
            self._safety = None
            self._start_recover_btn.setEnabled(False)
            return

        required = sum(f.size_bytes for f in self._selected_files)
        safety = check_destination_safety(self._source_drive, dest, required)
        self._safety = safety

        src_label = self._format_source_drive()

        if safety.is_same_physical_drive:
            self._same_drive_title.setText(self._tr.t("recover_same_drive_title"))
            self._same_drive_body.setText(self._tr.t("recover_same_drive_body", source=src_label))
            self._same_drive_banner.setVisible(True)

        can_recover = True
        if safety.is_same_physical_drive:
            # Strictly never allow saving recovered data onto the same physical drive as the source!
            can_recover = False
        elif not safety.exists_or_creatable or not safety.is_writable:
            self._space_title.setText(self._tr.t("recover_not_writable_title"))
            self._space_body.setText(self._tr.t("recover_not_writable_body"))
            self._space_banner.setVisible(True)
            can_recover = False
        elif not safety.has_enough_space:
            self._space_title.setText(self._tr.t("recover_low_space_title"))
            self._space_body.setText(
                self._tr.t(
                    "recover_low_space_body",
                    free=self._tr.format_bytes(safety.available_bytes),
                    needed=self._tr.format_bytes(safety.required_bytes),
                )
            )
            self._space_banner.setVisible(True)
            can_recover = False
        else:
            self._safe_label.setText(
                self._tr.t("recover_safe_banner", free=self._tr.format_bytes(safety.available_bytes))
            )
            self._safe_banner.setVisible(True)

        self._start_recover_btn.setEnabled(can_recover and len(self._selected_files) > 0)

    def _on_start_recovery_clicked(self) -> None:
        dest = self._dest_input.text().strip()
        if not dest or not self._selected_files or not self._safety:
            return

        # Hard safety guard: never write onto source physical drive
        if self._safety.is_same_physical_drive:
            return

        # Check for existing files in destination — never overwrite without explicit permission
        overwrite_existing = False
        conflicts = find_existing_conflicts(self._selected_files, dest)
        if conflicts:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Question)
            box.setWindowTitle(self._tr.t("recover_conflict_title"))
            box.setText(self._tr.t("recover_conflict_body", count=len(conflicts)))
            box.setLayoutDirection(Qt.LayoutDirection.RightToLeft if self._tr.is_rtl else Qt.LayoutDirection.LeftToRight)
            keep_btn = box.addButton(self._tr.t("btn_keep_both"), QMessageBox.ButtonRole.AcceptRole)
            overwrite_btn = box.addButton(self._tr.t("btn_overwrite_existing"), QMessageBox.ButtonRole.DestructiveRole)
            cancel_btn = box.addButton(self._tr.t("admin_prompt_cancel"), QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(keep_btn)
            box.exec()
            clicked = box.clickedButton()
            if clicked == cancel_btn or clicked is None:
                return
            overwrite_existing = clicked == overwrite_btn

        self.start_recovery_requested.emit(list(self._selected_files), dest, overwrite_existing)

    def _render_report(self) -> None:
        report = self._last_report
        if not report:
            return

        if report.cancelled:
            self._report_title.setText(self._tr.t("report_title_cancelled"))
        elif report.failed_count == 0:
            self._report_title.setText(self._tr.t("report_title_success"))
        else:
            self._report_title.setText(self._tr.t("report_title_partial"))

        dest_disp = ltr_isolate(report.destination_dir) if self._tr.is_rtl else report.destination_dir
        self._report_summary.setText(
            self._tr.t(
                "report_summary",
                succeeded=report.succeeded_count,
                total=len(report.outcomes),
                dest=dest_disp,
            )
        )
        self._rep_saved_box[2].setText(str(report.succeeded_count))
        self._rep_failed_box[2].setText(str(report.failed_count))

        self._report_table.setRowCount(len(report.outcomes))
        p = self._palette
        for row_idx, out in enumerate(report.outcomes):
            fname = ltr_isolate(out.candidate.filename) if self._tr.is_rtl else out.candidate.filename
            self._report_table.setItem(row_idx, 0, QTableWidgetItem(fname))

            res_text = self._tr.t("report_ok") if out.success else self._tr.t("report_failed")
            res_item = QTableWidgetItem(res_text)
            res_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._report_table.setItem(row_idx, 1, res_item)

            if out.success:
                path_disp = ltr_isolate(out.saved_path) if self._tr.is_rtl else out.saved_path
                path_item = QTableWidgetItem(path_disp)
                path_item.setToolTip(out.saved_path)
            else:
                err_msg = self._tr.t(out.error_key or "err_generic", detail=out.error_detail)
                path_item = QTableWidgetItem(err_msg)
            self._report_table.setItem(row_idx, 2, path_item)

    def _on_open_folder(self) -> None:
        if not self._last_report:
            return
        folder = self._last_report.destination_dir
        if os.path.isdir(folder):
            try:
                os.startfile(folder)  # type: ignore[attr-defined]
            except Exception:
                pass

    def _format_source_drive(self) -> str:
        if not self._source_drive:
            return ""
        if self._source_drive.is_image_file:
            return ltr_isolate(self._source_drive.volume_name) if self._tr.is_rtl else self._source_drive.volume_name
        name = self._source_drive.volume_name or self._tr.t("drive_default_name")
        letter = ltr_isolate(f"({self._source_drive.drive_letter})") if self._tr.is_rtl else f"({self._source_drive.drive_letter})"
        return f"{name} {letter}"

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._browse_btn.setIcon(ui_glyph_icon("folder", palette.text_primary, 16))
        self._open_folder_btn.setIcon(ui_glyph_icon("folder", palette.accent_text, 16))
        self._same_drive_title.setStyleSheet(f"font-size: 14px; font-weight: 800; color: {palette.danger_fg};")
        self._same_drive_body.setStyleSheet(f"color: {palette.danger_fg};")
        self._space_title.setStyleSheet(f"font-size: 14px; font-weight: 700; color: {palette.warning_fg};")
        self._space_body.setStyleSheet(f"color: {palette.warning_fg};")
        self._safe_label.setStyleSheet(f"font-weight: 600; color: {palette.success_fg};")
        self._invalid_note_label.setStyleSheet(f"color: {palette.warning_fg}; font-size: 12px; font-weight: 600;")
        self._rep_saved_box[2].setStyleSheet(f"font-size: 26px; font-weight: 800; color: {palette.success_fg};")
        self._rep_failed_box[2].setStyleSheet(f"font-size: 26px; font-weight: 800; color: {palette.danger_fg};")

    def retranslate(self) -> None:
        self._title_label.setText(self._tr.t("recover_title"))
        self._subtitle_label.setText(self._tr.t("recover_subtitle"))

        total_size = sum(f.size_bytes for f in self._selected_files)
        self._summary_label.setText(
            self._tr.t("recover_summary_card", count=len(self._selected_files), size=self._tr.format_bytes(total_size))
        )
        inv_count = sum(1 for f in self._selected_files if f.status == RecoveryStatus.INVALID)
        self._invalid_note_label.setVisible(inv_count > 0)
        if inv_count > 0:
            self._invalid_note_label.setText(self._tr.t("recover_invalid_selected_note", count=inv_count))

        self._dest_title.setText(self._tr.t("recover_dest_label"))
        self._dest_input.setPlaceholderText(self._tr.t("recover_dest_placeholder"))
        self._browse_btn.setText(self._tr.t("recover_btn_browse"))
        self._quick_drives_label.setText(self._tr.t("recover_quick_drives_label"))
        self._update_quick_drive_labels()

        self._back_btn.setText(self._tr.t("btn_back_to_results"))
        self._start_recover_btn.setText(self._tr.t("btn_start_recovery"))

        self._prog_title.setText(self._tr.t("recover_progress_title"))
        self._cancel_rec_btn.setText(self._tr.t("btn_cancel_recovery"))

        self._rep_saved_box[1].setText(self._tr.t("report_stat_saved"))
        self._rep_failed_box[1].setText(self._tr.t("report_stat_failed"))
        self._rep_back_btn.setText(self._tr.t("btn_back_to_results"))
        self._rep_new_scan_btn.setText(self._tr.t("btn_new_scan"))
        self._open_folder_btn.setText(self._tr.t("btn_open_folder"))
        self._report_table.setHorizontalHeaderLabels(
            [
                self._tr.t("report_col_file"),
                self._tr.t("report_col_result"),
                self._tr.t("report_col_saved_path"),
            ]
        )

        if self._dest_input.text().strip():
            self._evaluate_destination()
        if self._last_report:
            self._render_report()
