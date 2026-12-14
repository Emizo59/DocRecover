"""Step 4 — Results View showing filename, ext, original path, size, method, integrity, 5-state status, confidence & preview."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from docrecover.i18n import Translator, ltr_isolate
from docrecover.models import (
    ALL_CATEGORIES,
    ConfidenceLevel,
    DriveInfo,
    FileCategory,
    MatchClassification,
    RecoveredFile,
    RecoveryStatus,
)
from docrecover.ui.icons import category_badge_pixmap, status_icon_pixmap, ui_glyph_icon
from docrecover.ui.theme import ThemePalette

COL_CHECK = 0
COL_NAME = 1
COL_EXT = 2
COL_LOCATION = 3
COL_SIZE = 4
COL_METHOD = 5
COL_INTEGRITY = 6
COL_STATUS = 7
COL_CONFIDENCE = 8
COL_PREVIEW = 9


class ResultsView(QWidget):
    """Displays discovered candidates with search, filters, 5-state classification, confidence, and preview."""

    preview_requested = Signal(object)  # RecoveredFile
    recover_requested = Signal(object)  # list[RecoveredFile]
    new_scan_requested = Signal()
    deep_scan_requested = Signal()
    elevate_requested = Signal()

    def __init__(self, translator: Translator, palette: ThemePalette, parent=None) -> None:
        super().__init__(parent)
        self._tr = translator
        self._palette = palette
        self._drive: Optional[DriveInfo] = None
        self._query: str = ""
        self._all_files: list[RecoveredFile] = []
        self._filtered_files: list[RecoveredFile] = []
        self._selected_ids: set[str] = set()
        self._limited_notice: bool = False
        self._deep_scan_ran: bool = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        body = QVBoxLayout()
        body.setContentsMargins(20, 16, 20, 14)
        body.setSpacing(12)

        # Header Row
        header = QHBoxLayout()
        header.setSpacing(12)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self._title_label = QLabel()
        self._title_label.setObjectName("PageTitle")
        self._subtitle_label = QLabel()
        self._subtitle_label.setObjectName("Subtitle")
        title_col.addWidget(self._title_label)
        title_col.addWidget(self._subtitle_label)
        header.addLayout(title_col, 1)

        self._deep_scan_btn = QPushButton()
        self._deep_scan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._deep_scan_btn.clicked.connect(self.deep_scan_requested.emit)
        header.addWidget(self._deep_scan_btn)

        self._new_scan_btn = QPushButton()
        self._new_scan_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._new_scan_btn.clicked.connect(self.new_scan_requested.emit)
        header.addWidget(self._new_scan_btn)
        body.addLayout(header)

        # Limited permissions notice banner
        self._limited_banner = QFrame()
        self._limited_banner.setObjectName("BannerInfo")
        lb_row = QHBoxLayout(self._limited_banner)
        lb_row.setContentsMargins(14, 10, 14, 10)
        lb_row.setSpacing(12)
        self._limited_label = QLabel()
        self._limited_label.setWordWrap(True)
        self._limited_elevate_btn = QPushButton()
        self._limited_elevate_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._limited_elevate_btn.clicked.connect(self.elevate_requested.emit)
        lb_row.addWidget(self._limited_label, 1)
        lb_row.addWidget(self._limited_elevate_btn)
        self._limited_banner.setVisible(False)
        body.addWidget(self._limited_banner)

        # Summary Stats Strip
        stats_row = QHBoxLayout()
        stats_row.setSpacing(10)
        self._stat_total = self._make_stat_chip()
        self._stat_fully = self._make_stat_chip()
        self._stat_partial = self._make_stat_chip()
        self._stat_invalid = self._make_stat_chip()
        for chip in (self._stat_total, self._stat_fully, self._stat_partial, self._stat_invalid):
            stats_row.addWidget(chip[0], 1)
        body.addLayout(stats_row)

        # Filter & Selection Toolbar
        toolbar = QFrame()
        toolbar.setObjectName("Card")
        tb = QHBoxLayout(toolbar)
        tb.setContentsMargins(12, 10, 12, 10)
        tb.setSpacing(10)

        self._search_input = QLineEdit()
        self._search_input.setClearButtonEnabled(True)
        self._search_input.setMinimumWidth(200)
        self._search_input.textChanged.connect(self._apply_filters)
        tb.addWidget(self._search_input, 2)

        self._type_filter = QComboBox()
        self._type_filter.setMinimumWidth(135)
        self._type_filter.currentIndexChanged.connect(self._apply_filters)
        tb.addWidget(self._type_filter, 1)

        self._status_filter = QComboBox()
        self._status_filter.setMinimumWidth(175)
        self._status_filter.currentIndexChanged.connect(self._apply_filters)
        tb.addWidget(self._status_filter, 1)

        self._select_valid_btn = QPushButton()
        self._select_valid_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._select_valid_btn.clicked.connect(self.select_all_valid)
        tb.addWidget(self._select_valid_btn)

        self._clear_sel_btn = QPushButton()
        self._clear_sel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_sel_btn.clicked.connect(self.clear_selection)
        tb.addWidget(self._clear_sel_btn)

        body.addWidget(toolbar)

        # Results Table (10 columns covering all required attributes)
        self._table = QTableWidget(0, 10)
        self._table.setAlternatingRowColors(True)
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(56)
        self._table.setShowGrid(False)
        self._table.cellDoubleClicked.connect(self._on_row_double_clicked)
        self._table.itemSelectionChanged.connect(self._update_bottom_bar)

        hh = self._table.horizontalHeader()
        hh.setSectionResizeMode(COL_CHECK, QHeaderView.ResizeMode.Fixed)
        hh.setSectionResizeMode(COL_NAME, QHeaderView.ResizeMode.Interactive)
        hh.setSectionResizeMode(COL_EXT, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(COL_LOCATION, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(COL_SIZE, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(COL_METHOD, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(COL_INTEGRITY, QHeaderView.ResizeMode.Fixed)
        hh.setSectionResizeMode(COL_STATUS, QHeaderView.ResizeMode.Fixed)
        hh.setSectionResizeMode(COL_CONFIDENCE, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(COL_PREVIEW, QHeaderView.ResizeMode.Fixed)

        self._table.setColumnWidth(COL_CHECK, 42)
        self._table.setColumnWidth(COL_NAME, 235)
        self._table.setColumnWidth(COL_INTEGRITY, 122)
        self._table.setColumnWidth(COL_STATUS, 212)
        self._table.setColumnWidth(COL_PREVIEW, 104)

        body.addWidget(self._table, 1)

        # Empty State Widget
        self._empty_card = QFrame()
        self._empty_card.setObjectName("Card")
        ec = QVBoxLayout(self._empty_card)
        ec.setContentsMargins(32, 42, 32, 42)
        ec.setSpacing(10)
        ec.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_title = QLabel()
        self._empty_title.setObjectName("SectionTitle")
        self._empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_desc = QLabel()
        self._empty_desc.setObjectName("Subtitle")
        self._empty_desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_desc.setWordWrap(True)
        self._empty_desc.setMaximumWidth(520)
        ec.addWidget(self._empty_title)
        ec.addWidget(self._empty_desc)
        self._empty_card.setVisible(False)
        body.addWidget(self._empty_card, 1)

        outer.addLayout(body, 1)

        # Sticky Bottom Action Bar
        bottom = QFrame()
        bottom.setObjectName("BottomActionBar")
        bl = QHBoxLayout(bottom)
        bl.setContentsMargins(24, 14, 24, 14)
        bl.setSpacing(12)

        self._selection_label = QLabel()
        self._selection_label.setStyleSheet("font-size: 13px; font-weight: 600;")
        bl.addWidget(self._selection_label, 1)

        self._preview_selected_btn = QPushButton()
        self._preview_selected_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._preview_selected_btn.clicked.connect(self._on_preview_toolbar_clicked)
        bl.addWidget(self._preview_selected_btn)

        self._recover_btn = QPushButton()
        self._recover_btn.setObjectName("PrimaryButton")
        self._recover_btn.setMinimumWidth(220)
        self._recover_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._recover_btn.clicked.connect(self._on_recover_clicked)
        bl.addWidget(self._recover_btn)

        outer.addWidget(bottom)

        self.retranslate()
        self.apply_theme(palette)

    def _make_stat_chip(self) -> tuple[QFrame, QLabel, QLabel]:
        frame = QFrame()
        frame.setObjectName("Card")
        row = QHBoxLayout(frame)
        row.setContentsMargins(14, 10, 14, 10)
        row.setSpacing(8)
        cap = QLabel()
        cap.setObjectName("MetricLabel")
        val = QLabel("0")
        val.setStyleSheet("font-size: 18px; font-weight: 800;")
        row.addWidget(cap)
        row.addStretch(1)
        row.addWidget(val)
        return frame, cap, val

    def set_results(
        self,
        drive: DriveInfo,
        files: list[RecoveredFile],
        limited_notice: bool = False,
        deep_scan_ran: bool = False,
        filename_query: str = "",
    ) -> None:
        self._drive = drive
        self._query = filename_query.strip()
        self._all_files = list(files)
        self._selected_ids.clear()
        self._limited_notice = limited_notice
        self._deep_scan_ran = deep_scan_ran

        self._search_input.blockSignals(True)
        self._search_input.clear()
        self._search_input.blockSignals(False)
        self._type_filter.blockSignals(True)
        self._type_filter.setCurrentIndex(0)
        self._type_filter.blockSignals(False)
        self._status_filter.blockSignals(True)
        self._status_filter.setCurrentIndex(0)
        self._status_filter.blockSignals(False)

        self._limited_banner.setVisible(limited_notice)
        self._deep_scan_btn.setVisible(not deep_scan_ran and not limited_notice)

        self._update_stats()
        self.retranslate()
        self._apply_filters()

    def set_file_selected(self, candidate_id: str, selected: bool) -> None:
        target = next((f for f in self._all_files if f.candidate_id == candidate_id), None)
        if selected and target and not target.has_content:
            return
        if selected:
            self._selected_ids.add(candidate_id)
        else:
            self._selected_ids.discard(candidate_id)
        for row_idx, item in enumerate(self._filtered_files):
            if item.candidate_id == candidate_id:
                cell = self._table.cellWidget(row_idx, COL_CHECK)
                if cell:
                    cb = cell.findChild(QCheckBox)
                    if cb:
                        cb.blockSignals(True)
                        cb.setChecked(selected)
                        cb.blockSignals(False)
                break
        self._update_bottom_bar()

    def is_file_selected(self, candidate_id: str) -> bool:
        return candidate_id in self._selected_ids

    def selected_files(self) -> list[RecoveredFile]:
        return [f for f in self._all_files if f.candidate_id in self._selected_ids]

    def all_files(self) -> list[RecoveredFile]:
        return list(self._all_files)

    def select_all_valid(self) -> None:
        for f in self._filtered_files:
            if f.has_content and f.status == RecoveryStatus.FULLY_RECOVERED:
                self._selected_ids.add(f.candidate_id)
        self._sync_table_checkboxes()
        self._update_bottom_bar()

    def clear_selection(self) -> None:
        self._selected_ids.clear()
        self._sync_table_checkboxes()
        self._update_bottom_bar()

    def _sync_table_checkboxes(self) -> None:
        for row_idx, f in enumerate(self._filtered_files):
            cell = self._table.cellWidget(row_idx, COL_CHECK)
            if cell:
                cb = cell.findChild(QCheckBox)
                if cb:
                    cb.blockSignals(True)
                    cb.setChecked(f.candidate_id in self._selected_ids)
                    cb.blockSignals(False)

    def _update_stats(self) -> None:
        total = len(self._all_files)
        fully = sum(1 for f in self._all_files if f.has_content and f.status == RecoveryStatus.FULLY_RECOVERED)
        partial = sum(1 for f in self._all_files if f.has_content and f.status == RecoveryStatus.PARTIALLY_RECOVERED)
        invalid = sum(1 for f in self._all_files if (not f.has_content) or f.status == RecoveryStatus.INVALID)

        self._stat_total[2].setText(str(total))
        self._stat_fully[2].setText(str(fully))
        self._stat_partial[2].setText(str(partial))
        self._stat_invalid[2].setText(str(invalid))

    def _apply_filters(self) -> None:
        query = self._search_input.text().strip().lower()
        selected_cat = self._type_filter.currentData()
        selected_status = self._status_filter.currentData()

        filtered: list[RecoveredFile] = []
        for f in self._all_files:
            if selected_cat:
                if f.category.value != str(selected_cat):
                    continue
            if selected_status:
                tag = str(selected_status)
                if tag.startswith("status:") and f.status.value != tag[7:]:
                    continue
                if tag.startswith("match:") and f.match_classification.value != tag[6:]:
                    continue
            if query:
                hay = f"{f.filename} {f.original_location} {f.extension} {' '.join(f.sheet_names)}".lower()
                if query not in hay:
                    continue
            filtered.append(f)

        self._filtered_files = filtered
        self._populate_table()
        self._update_bottom_bar()

    def _status_badge_style(self, item: RecoveredFile) -> tuple[str, str, str, str, RecoveryStatus]:
        p = self._palette
        mc = item.match_classification
        if self._query:
            label = self._tr.t(f"match_{mc.value}")
        else:
            if mc == MatchClassification.CONTENT_UNKNOWN_NAME:
                label = self._tr.t("match_content_unknown_name")
            elif mc == MatchClassification.MATCHING_NAME_NO_CONTENT:
                label = self._tr.t("match_matching_name_no_content")
            else:
                label = self._tr.t(f"status_{item.status.value}")

        if mc == MatchClassification.EXACT_NAME_AND_CONTENT:
            return label, p.success_bg, p.success_fg, p.success_border, RecoveryStatus.FULLY_RECOVERED
        if mc == MatchClassification.CONTENT_UNKNOWN_NAME:
            return label, p.info_bg, p.info_fg, p.info_border, RecoveryStatus.FULLY_RECOVERED
        if mc == MatchClassification.PARTIAL_RECOVERY:
            return label, p.warning_bg, p.warning_fg, p.warning_border, RecoveryStatus.PARTIALLY_RECOVERED
        if mc == MatchClassification.MATCHING_NAME_NO_CONTENT:
            return label, p.warning_bg, p.warning_fg, p.warning_border, RecoveryStatus.INVALID
        return label, p.danger_bg, p.danger_fg, p.danger_border, RecoveryStatus.INVALID

    def _populate_table(self) -> None:
        self._table.setRowCount(0)

        if not self._filtered_files:
            self._table.setVisible(False)
            self._empty_card.setVisible(True)
            if not self._all_files:
                drv_label = self._format_drive_short()
                self._empty_title.setText(self._tr.t("results_empty_title"))
                self._empty_desc.setText(self._tr.t("results_empty_subtitle", drive=drv_label))
            else:
                self._empty_title.setText(self._tr.t("results_filter_empty"))
                self._empty_desc.setText("")
            return

        self._table.setVisible(True)
        self._empty_card.setVisible(False)
        self._table.setRowCount(len(self._filtered_files))
        p = self._palette

        for row_idx, item in enumerate(self._filtered_files):
            # 0. Checkbox (disabled when no recoverable content exists)
            cb_wrap = QWidget()
            cb_layout = QHBoxLayout(cb_wrap)
            cb_layout.setContentsMargins(0, 0, 0, 0)
            cb_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cb = QCheckBox()
            cb.setEnabled(item.has_content)
            cb.setChecked(item.candidate_id in self._selected_ids and item.has_content)
            cb.toggled.connect(lambda checked, cid=item.candidate_id: self._on_checkbox_toggled(cid, checked))
            cb_layout.addWidget(cb)
            self._table.setCellWidget(row_idx, COL_CHECK, cb_wrap)

            # 1. Filename with document badge + optional unknown-name/evidence subtitle
            name_wrap = QWidget()
            nl = QHBoxLayout(name_wrap)
            nl.setContentsMargins(6, 2, 6, 2)
            nl.setSpacing(8)
            ic = QLabel()
            ic.setPixmap(category_badge_pixmap(item.category, size=24))
            ic.setFixedSize(24, 24)

            txt_col = QVBoxLayout()
            txt_col.setSpacing(1)
            txt_col.setContentsMargins(0, 0, 0, 0)
            name_lbl = QLabel(ltr_isolate(item.filename) if self._tr.is_rtl else item.filename)
            name_lbl.setStyleSheet("font-weight: 600;")
            name_lbl.setToolTip(item.filename)
            txt_col.addWidget(name_lbl)

            if item.discovery_method == "carved":
                sub_hint = item.evidence_note or self._tr.t("filename_unknown_hint")
                sub_lbl = QLabel(sub_hint)
                sub_lbl.setStyleSheet(f"color: {p.text_muted}; font-size: 11px;")
                txt_col.addWidget(sub_lbl)

            nl.addWidget(ic)
            nl.addLayout(txt_col, 1)
            self._table.setCellWidget(row_idx, COL_NAME, name_wrap)

            # 2. File Extension
            ext_str = f".{item.extension}" if item.extension else "—"
            ext_item = QTableWidgetItem(ltr_isolate(ext_str) if self._tr.is_rtl else ext_str)
            ext_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._table.setItem(row_idx, COL_EXT, ext_item)

            # 3. Original Path
            if item.original_location:
                loc_text = ltr_isolate(item.original_location) if self._tr.is_rtl else item.original_location
                loc_item = QTableWidgetItem(loc_text)
                loc_item.setToolTip(item.original_location)
            else:
                loc_item = QTableWidgetItem(self._tr.t("location_unknown"))
            self._table.setItem(row_idx, COL_LOCATION, loc_item)

            # 4. Size
            size_item = QTableWidgetItem(self._tr.format_bytes(item.size_bytes))
            size_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._table.setItem(row_idx, COL_SIZE, size_item)

            # 5. Recovery Method
            method_key = f"method_{item.discovery_method}" if item.discovery_method else "method_unknown"
            method_item = QTableWidgetItem(self._tr.t(method_key))
            method_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._table.setItem(row_idx, COL_METHOD, method_item)

            # 6. Integrity
            int_wrap = QWidget()
            il = QVBoxLayout(int_wrap)
            il.setContentsMargins(8, 4, 8, 6)
            il.setSpacing(3)
            if item.has_content and item.status == RecoveryStatus.FULLY_RECOVERED:
                int_text = self._tr.t("integrity_intact", score=item.integrity_score)
                bar_color = p.success_fg
            elif item.has_content and item.status == RecoveryStatus.PARTIALLY_RECOVERED:
                int_text = self._tr.t("integrity_partial", score=item.integrity_score)
                bar_color = p.warning_fg
            else:
                int_text = self._tr.t("integrity_damaged", score=item.integrity_score)
                bar_color = p.danger_fg

            int_lbl = QLabel(int_text)
            int_lbl.setMinimumHeight(18)
            int_lbl.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {p.text_secondary};")
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(item.integrity_score)
            bar.setTextVisible(False)
            bar.setFixedHeight(6)
            bar.setStyleSheet(
                f"QProgressBar {{ background: {p.border}; border: none; border-radius: 3px; }}"
                f"QProgressBar::chunk {{ background: {bar_color}; border-radius: 3px; }}"
            )
            il.addWidget(int_lbl)
            il.addWidget(bar)
            self._table.setCellWidget(row_idx, COL_INTEGRITY, int_wrap)

            # 7. Recovery Status (5-state pill)
            label_txt, bg, fg, bd, icon_state = self._status_badge_style(item)
            status_wrap = QWidget()
            sl = QHBoxLayout(status_wrap)
            sl.setContentsMargins(4, 4, 4, 4)
            sl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pill = QFrame()
            pl = QHBoxLayout(pill)
            pl.setContentsMargins(9, 4, 9, 4)
            pl.setSpacing(5)
            st_ic = QLabel()
            st_ic.setPixmap(status_icon_pixmap(icon_state, size=13))
            st_lbl = QLabel(label_txt)
            pill.setStyleSheet(f"background-color: {bg}; border: 1px solid {bd}; border-radius: 11px;")
            st_lbl.setStyleSheet(f"color: {fg}; font-size: 11px; font-weight: 700; border: none; background: transparent;")
            st_ic.setStyleSheet("border: none; background: transparent;")
            pl.addWidget(st_ic)
            pl.addWidget(st_lbl)
            sl.addWidget(pill)
            self._table.setCellWidget(row_idx, COL_STATUS, status_wrap)

            # 8. Confidence Level
            conf_item = QTableWidgetItem(self._tr.t(f"conf_{item.confidence.value}"))
            conf_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._table.setItem(row_idx, COL_CONFIDENCE, conf_item)

            # 9. Preview Availability / Button
            btn_wrap = QWidget()
            bl = QHBoxLayout(btn_wrap)
            bl.setContentsMargins(4, 4, 4, 4)
            bl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            if item.preview_available:
                pbtn = QPushButton(self._tr.t("btn_preview"))
                pbtn.setObjectName("TableActionBtn")
                pbtn.setCursor(Qt.CursorShape.PointingHandCursor)
                pbtn.clicked.connect(lambda _chk=False, cand=item: self.preview_requested.emit(cand))
                bl.addWidget(pbtn)
            else:
                na_lbl = QLabel(self._tr.t("preview_unavailable_btn"))
                na_lbl.setStyleSheet(f"color: {p.text_muted}; font-size: 11px; font-weight: 600;")
                bl.addWidget(na_lbl)
            self._table.setCellWidget(row_idx, COL_PREVIEW, btn_wrap)

    def _on_checkbox_toggled(self, cid: str, checked: bool) -> None:
        if checked:
            self._selected_ids.add(cid)
        else:
            self._selected_ids.discard(cid)
        self._update_bottom_bar()

    def _on_row_double_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._filtered_files):
            self.preview_requested.emit(self._filtered_files[row])

    def _on_preview_toolbar_clicked(self) -> None:
        row = self._table.currentRow()
        if 0 <= row < len(self._filtered_files):
            self.preview_requested.emit(self._filtered_files[row])
            return
        sel = self.selected_files()
        if sel:
            self.preview_requested.emit(sel[0])

    def _on_recover_clicked(self) -> None:
        sel = self.selected_files()
        if sel:
            self.recover_requested.emit(sel)

    def _update_bottom_bar(self) -> None:
        sel = self.selected_files()
        count = len(sel)
        total_size = sum(f.size_bytes for f in sel)
        if count > 0:
            self._selection_label.setText(
                self._tr.t("selection_summary", count=count, size=self._tr.format_bytes(total_size))
            )
        else:
            self._selection_label.setText(self._tr.t("selection_summary_none"))

        self._recover_btn.setEnabled(count > 0)
        has_preview_target = self._table.currentRow() >= 0 or count > 0
        self._preview_selected_btn.setEnabled(has_preview_target)
        self._clear_sel_btn.setEnabled(count > 0)

        has_valid = any(f.has_content and f.status == RecoveryStatus.FULLY_RECOVERED for f in self._filtered_files)
        self._select_valid_btn.setEnabled(has_valid)

    def _format_drive_short(self) -> str:
        if not self._drive:
            return ""
        if self._drive.is_image_file:
            return ltr_isolate(self._drive.volume_name) if self._tr.is_rtl else self._drive.volume_name
        name = self._drive.volume_name or self._tr.t("drive_default_name")
        letter = ltr_isolate(f"({self._drive.drive_letter})") if self._tr.is_rtl else f"({self._drive.drive_letter})"
        return f"{name} {letter}"

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._stat_fully[2].setStyleSheet(f"font-size: 18px; font-weight: 800; color: {palette.success_fg};")
        self._stat_partial[2].setStyleSheet(f"font-size: 18px; font-weight: 800; color: {palette.warning_fg};")
        self._stat_invalid[2].setStyleSheet(f"font-size: 18px; font-weight: 800; color: {palette.danger_fg};")
        self._limited_label.setStyleSheet(f"color: {palette.info_fg}; font-weight: 600;")
        self._preview_selected_btn.setIcon(ui_glyph_icon("eye", palette.text_primary, 16))
        self._populate_table()

    def retranslate(self) -> None:
        self._title_label.setText(self._tr.t("results_title"))
        if self._query:
            q_disp = ltr_isolate(self._query) if self._tr.is_rtl else self._query
            self._subtitle_label.setText(
                self._tr.t(
                    "results_subtitle_query",
                    count=len(self._all_files),
                    drive=self._format_drive_short(),
                    query=q_disp,
                )
            )
        else:
            self._subtitle_label.setText(
                self._tr.t("results_subtitle", count=len(self._all_files), drive=self._format_drive_short())
            )

        self._deep_scan_btn.setText(self._tr.t("btn_deep_scan"))
        self._deep_scan_btn.setToolTip(self._tr.t("btn_deep_scan_tooltip"))
        self._new_scan_btn.setText(self._tr.t("btn_new_scan"))

        self._limited_label.setText(self._tr.t("scan_limited_banner"))
        self._limited_elevate_btn.setText(self._tr.t("admin_badge_limited"))

        self._stat_total[1].setText(self._tr.t("stat_total"))
        self._stat_fully[1].setText(self._tr.t("stat_fully"))
        self._stat_partial[1].setText(self._tr.t("stat_partial"))
        self._stat_invalid[1].setText(self._tr.t("stat_invalid"))

        self._search_input.setPlaceholderText(self._tr.t("search_placeholder"))
        self._select_valid_btn.setText(self._tr.t("btn_select_all_valid"))
        self._clear_sel_btn.setText(self._tr.t("btn_clear_selection"))
        self._preview_selected_btn.setText(self._tr.t("btn_preview"))
        self._recover_btn.setText(self._tr.t("btn_recover_selected"))

        prev_cat = self._type_filter.currentData()
        self._type_filter.blockSignals(True)
        self._type_filter.clear()
        self._type_filter.addItem(self._tr.t("filter_type_all"), "")
        for cat in ALL_CATEGORIES:
            self._type_filter.addItem(self._tr.t(f"type_{cat.value}"), cat.value)
        for i in range(self._type_filter.count()):
            if self._type_filter.itemData(i) == prev_cat:
                self._type_filter.setCurrentIndex(i)
                break
        self._type_filter.blockSignals(False)

        prev_status = self._status_filter.currentData()
        self._status_filter.blockSignals(True)
        self._status_filter.clear()
        self._status_filter.addItem(self._tr.t("filter_status_all"), "")
        for st in (
            RecoveryStatus.FULLY_RECOVERED,
            RecoveryStatus.PARTIALLY_RECOVERED,
            RecoveryStatus.INVALID,
        ):
            self._status_filter.addItem(self._tr.t(f"status_{st.value}"), f"status:{st.value}")
        for mc in (
            MatchClassification.EXACT_NAME_AND_CONTENT,
            MatchClassification.MATCHING_NAME_NO_CONTENT,
            MatchClassification.CONTENT_UNKNOWN_NAME,
        ):
            self._status_filter.addItem(self._tr.t(f"match_{mc.value}"), f"match:{mc.value}")
        for i in range(self._status_filter.count()):
            if self._status_filter.itemData(i) == prev_status:
                self._status_filter.setCurrentIndex(i)
                break
        self._status_filter.blockSignals(False)

        self._table.setHorizontalHeaderLabels(
            [
                self._tr.t("col_select"),
                self._tr.t("col_filename"),
                self._tr.t("col_ext"),
                self._tr.t("col_location"),
                self._tr.t("col_size"),
                self._tr.t("col_method"),
                self._tr.t("col_integrity"),
                self._tr.t("col_status"),
                self._tr.t("col_confidence"),
                self._tr.t("col_actions"),
            ]
        )

        self._populate_table()
        self._update_bottom_bar()
