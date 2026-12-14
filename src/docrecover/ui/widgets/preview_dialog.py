"""Rich in-memory Document Preview Dialog for PDF, Word, Excel, and PowerPoint."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from docrecover.engine.previewer import DocumentPreview, render_pdf_page_png
from docrecover.i18n import Translator, ltr_isolate
from docrecover.models import RecoveredFile, RecoveryStatus
from docrecover.ui.icons import category_badge_pixmap, status_icon_pixmap
from docrecover.ui.theme import ThemePalette, build_stylesheet
from docrecover.ui.workers import PreviewWorker


class PreviewDialog(QDialog):
    """Modal preview dialog rendering PDF pages, Word text/tables, Excel grids, or PowerPoint slides."""

    selection_toggled = Signal(str, bool)  # (candidate_id, selected)

    def __init__(
        self,
        candidate: RecoveredFile,
        is_selected: bool,
        translator: Translator,
        palette: ThemePalette,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.candidate = candidate
        self._tr = translator
        self._palette = palette
        self._preview: Optional[DocumentPreview] = None
        self._current_pdf_page: int = 0
        self._worker: Optional[PreviewWorker] = None

        self.setWindowTitle(f"{translator.t('preview_title')} — {candidate.filename}")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if translator.is_rtl else Qt.LayoutDirection.LeftToRight)
        self.resize(840, 660)
        self.setMinimumSize(620, 480)
        self.setStyleSheet(build_stylesheet(palette))

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(14)

        # File metadata header card
        meta_card = QFrame()
        meta_card.setObjectName("Card")
        ml = QVBoxLayout(meta_card)
        ml.setContentsMargins(16, 14, 16, 14)
        ml.setSpacing(8)

        top_row = QHBoxLayout()
        top_row.setSpacing(12)
        icon_lbl = QLabel()
        icon_lbl.setPixmap(category_badge_pixmap(candidate.category, size=38))
        icon_lbl.setFixedSize(38, 38)
        top_row.addWidget(icon_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        fname_lbl = QLabel(ltr_isolate(candidate.filename) if translator.is_rtl else candidate.filename)
        fname_lbl.setStyleSheet("font-size: 16px; font-weight: 700;")
        loc_str = candidate.original_location or translator.t("location_unknown")
        if candidate.original_location and translator.is_rtl:
            loc_str = ltr_isolate(loc_str)
        method_str = translator.t(
            f"method_{candidate.discovery_method}" if candidate.discovery_method else "method_unknown"
        )
        conf_str = translator.t(f"conf_{candidate.confidence.value}")
        sub_lbl = QLabel(
            f"{translator.t(f'type_{candidate.category.value}')} (.{candidate.extension})  •  "
            f"{translator.format_bytes(candidate.size_bytes)}  •  {method_str}  •  "
            f"{translator.t('col_confidence')}: {conf_str}  •  {loc_str}"
        )
        sub_lbl.setObjectName("Subtitle")
        title_col.addWidget(fname_lbl)
        title_col.addWidget(sub_lbl)
        top_row.addLayout(title_col, 1)

        # Status badge
        status_pill = QFrame()
        spl = QHBoxLayout(status_pill)
        spl.setContentsMargins(10, 5, 10, 5)
        spl.setSpacing(6)
        st_ic = QLabel()
        st_ic.setPixmap(status_icon_pixmap(candidate.status, size=14))
        st_txt = QLabel(translator.t(f"status_{candidate.status.value}"))
        if candidate.status == RecoveryStatus.FULLY_RECOVERED:
            bg, fg, bd = palette.success_bg, palette.success_fg, palette.success_border
        elif candidate.status == RecoveryStatus.PARTIALLY_RECOVERED:
            bg, fg, bd = palette.warning_bg, palette.warning_fg, palette.warning_border
        else:
            bg, fg, bd = palette.danger_bg, palette.danger_fg, palette.danger_border
        status_pill.setStyleSheet(f"background-color: {bg}; border: 1px solid {bd}; border-radius: 12px;")
        st_txt.setStyleSheet(f"color: {fg}; font-weight: 700; font-size: 12px; border: none; background: transparent;")
        st_ic.setStyleSheet("border: none; background: transparent;")
        spl.addWidget(st_ic)
        spl.addWidget(st_txt)
        top_row.addWidget(status_pill, 0, Qt.AlignmentFlag.AlignTop)
        ml.addLayout(top_row)

        # Plain-language integrity explanation
        summary_msg = translator.t(candidate.integrity_summary_key, **candidate.integrity_summary_params)
        health_lbl = QLabel(f"{translator.t('preview_meta_integrity')}: {candidate.integrity_score}% — {summary_msg}")
        health_lbl.setWordWrap(True)
        health_lbl.setStyleSheet(f"color: {palette.text_secondary}; font-size: 12px;")
        ml.addWidget(health_lbl)
        root.addWidget(meta_card)

        # Truncated notice (hidden unless preview is truncated)
        self._trunc_banner = QLabel(translator.t("preview_truncated_notice"))
        self._trunc_banner.setStyleSheet(
            f"background: {palette.info_bg}; color: {palette.info_fg}; border: 1px solid {palette.info_border}; "
            f"border-radius: 8px; padding: 8px 12px; font-size: 12px; font-weight: 600;"
        )
        self._trunc_banner.setVisible(False)
        root.addWidget(self._trunc_banner)

        # Content stack: 0=Loading, 1=PDF viewer, 2=HTML text, 3=Excel tabs, 4=Message/Unavailable
        self._stack = QStackedWidget()

        # Page 0: Loading
        loading_lbl = QLabel(translator.t("preview_loading"))
        loading_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        loading_lbl.setStyleSheet("font-size: 15px; font-weight: 600;")
        self._stack.addWidget(loading_lbl)

        # Page 1: PDF Image Viewer + page nav
        pdf_page = QWidget()
        pdf_l = QVBoxLayout(pdf_page)
        pdf_l.setContentsMargins(0, 0, 0, 0)
        pdf_l.setSpacing(8)
        pdf_nav = QHBoxLayout()
        self._prev_btn = QPushButton(translator.t("preview_prev_page"))
        self._prev_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._prev_btn.clicked.connect(lambda: self._show_pdf_page(self._current_pdf_page - 1))
        self._page_info_lbl = QLabel()
        self._page_info_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._page_info_lbl.setStyleSheet("font-weight: 700;")
        self._next_btn = QPushButton(translator.t("preview_next_page"))
        self._next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._next_btn.clicked.connect(lambda: self._show_pdf_page(self._current_pdf_page + 1))
        pdf_nav.addWidget(self._prev_btn)
        pdf_nav.addWidget(self._page_info_lbl, 1)
        pdf_nav.addWidget(self._next_btn)
        pdf_l.addLayout(pdf_nav)

        pdf_scroll = QScrollArea()
        pdf_scroll.setWidgetResizable(True)
        self._pdf_img_label = QLabel()
        self._pdf_img_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._pdf_img_label.setStyleSheet(f"background: {palette.bg_surface_alt}; padding: 14px;")
        pdf_scroll.setWidget(self._pdf_img_label)
        pdf_l.addWidget(pdf_scroll, 1)
        self._stack.addWidget(pdf_page)

        # Page 2: HTML Document Viewer (Word, PowerPoint, Legacy text)
        self._html_browser = QTextBrowser()
        self._html_browser.setOpenLinks(False)
        self._stack.addWidget(self._html_browser)

        # Page 3: Excel Tabbed Spreadsheet Grid
        self._excel_tabs = QTabWidget()
        self._stack.addWidget(self._excel_tabs)

        # Page 4: Unavailable / Encrypted Message
        msg_card = QFrame()
        msg_card.setObjectName("Card")
        msgl = QVBoxLayout(msg_card)
        msgl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        msgl.setContentsMargins(36, 36, 36, 36)
        self._msg_label = QLabel()
        self._msg_label.setWordWrap(True)
        self._msg_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._msg_label.setStyleSheet("font-size: 14px; font-weight: 600;")
        msgl.addWidget(self._msg_label)
        self._stack.addWidget(msg_card)

        root.addWidget(self._stack, 1)

        # Footer: Select for Recovery checkbox + Close
        footer = QHBoxLayout()
        self._select_cb = QCheckBox(translator.t("preview_select_checkbox"))
        self._select_cb.setEnabled(candidate.has_content)
        self._select_cb.setChecked(is_selected and candidate.has_content)
        self._select_cb.toggled.connect(lambda chk: self.selection_toggled.emit(candidate.candidate_id, chk))
        footer.addWidget(self._select_cb)
        footer.addStretch(1)

        close_btn = QPushButton(translator.t("preview_btn_close"))
        close_btn.setMinimumWidth(110)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        root.addLayout(footer)

        # Start async preview load
        self._worker = PreviewWorker(candidate, translator.t("preview_slide_title"), self)
        self._worker.preview_ready.connect(self._on_preview_ready)
        self._worker.start()

    def _on_preview_ready(self, preview: DocumentPreview) -> None:
        self._preview = preview
        self._trunc_banner.setVisible(preview.truncated)

        if preview.kind == "pdf":
            self._stack.setCurrentIndex(1)
            self._show_pdf_page(0)
        elif preview.kind == "html":
            self._html_browser.setHtml(preview.html_content)
            self._stack.setCurrentIndex(2)
        elif preview.kind == "table":
            self._excel_tabs.clear()
            for sheet_name, rows in preview.sheets:
                max_cols = max((len(r) for r in rows), default=0)
                tbl = QTableWidget(len(rows), max_cols)
                tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
                tbl.setAlternatingRowColors(True)
                for r_idx, row in enumerate(rows):
                    for c_idx, val in enumerate(row):
                        tbl.setItem(r_idx, c_idx, QTableWidgetItem(val))
                tbl.resizeColumnsToContents()
                self._excel_tabs.addTab(tbl, sheet_name)
            self._stack.setCurrentIndex(3)
        else:
            reason = self._tr.t(preview.reason_key or "preview_unavailable_generic")
            self._msg_label.setText(reason)
            self._stack.setCurrentIndex(4)

    def _show_pdf_page(self, index: int) -> None:
        if not self._preview or self._preview.kind != "pdf":
            return
        total = self._preview.pdf_page_count
        if total <= 0:
            return
        index = max(0, min(total - 1, index))
        self._current_pdf_page = index

        self._page_info_lbl.setText(self._tr.t("preview_page_of", current=index + 1, total=total))
        self._prev_btn.setEnabled(index > 0)
        self._next_btn.setEnabled(index < total - 1)

        png_bytes = render_pdf_page_png(self._preview.pdf_bytes, index, scale=1.5)
        if png_bytes:
            img = QImage.fromData(png_bytes, "PNG")
            pm = QPixmap.fromImage(img)
            max_w = max(540, self.width() - 90)
            if pm.width() > max_w:
                pm = pm.scaledToWidth(max_w, Qt.TransformationMode.SmoothTransformation)
            self._pdf_img_label.setPixmap(pm)
        elif self._preview.pdf_fallback_text:
            self._html_browser.setPlainText(self._preview.pdf_fallback_text)
            self._stack.setCurrentIndex(2)
        else:
            self._msg_label.setText(self._tr.t("preview_unavailable_generic"))
            self._stack.setCurrentIndex(4)

    def closeEvent(self, event) -> None:
        if self._worker and self._worker.isRunning():
            self._worker.wait(1500)
        super().closeEvent(event)
