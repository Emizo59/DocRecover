"""Selectable File Type card widget (Word, Excel, PDF, PowerPoint, All Supported Documents)."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QCheckBox, QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout

from docrecover.i18n import Translator, ltr_isolate
from docrecover.models import FileCategory
from docrecover.ui.icons import category_badge_pixmap
from docrecover.ui.theme import ThemePalette


class FileTypeCard(QFrame):
    """Large clickable card for toggling a document type or All Supported Documents."""

    toggled = Signal(bool)

    def __init__(
        self,
        category: Optional[FileCategory],
        title_key: str,
        desc_key: str,
        translator: Translator,
        palette: ThemePalette,
        checked: bool = True,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.category = category
        self._title_key = title_key
        self._desc_key = desc_key
        self._tr = translator
        self._palette = palette

        self.setObjectName("TypeCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(56)
        self.setMinimumWidth(160)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        row = QHBoxLayout(self)
        row.setContentsMargins(12, 9, 12, 9)
        row.setSpacing(10)

        self._icon_label = QLabel()
        self._icon_label.setFixedSize(32, 32)
        self._icon_label.setPixmap(category_badge_pixmap(category, size=32))
        row.addWidget(self._icon_label)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        self._title_label = QLabel()
        self._title_label.setStyleSheet("font-size: 14px; font-weight: 700;")
        self._desc_label = QLabel()
        text_col.addWidget(self._title_label)
        text_col.addWidget(self._desc_label)
        row.addLayout(text_col, 1)

        self._checkbox = QCheckBox()
        self._checkbox.setChecked(checked)
        self._checkbox.toggled.connect(self._on_checkbox_toggled)
        row.addWidget(self._checkbox)

        self.retranslate()
        self.apply_theme(palette)
        self._sync_selected_prop(checked)

    def is_checked(self) -> bool:
        return self._checkbox.isChecked()

    def set_checked(self, checked: bool, emit_signal: bool = False) -> None:
        if not emit_signal:
            self._checkbox.blockSignals(True)
        self._checkbox.setChecked(checked)
        if not emit_signal:
            self._checkbox.blockSignals(False)
        self._sync_selected_prop(checked)

    def _on_checkbox_toggled(self, state: bool) -> None:
        self._sync_selected_prop(state)
        self.toggled.emit(state)

    def _sync_selected_prop(self, selected: bool) -> None:
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._desc_label.setStyleSheet(f"color: {palette.text_secondary}; font-size: 11px;")

    def retranslate(self) -> None:
        self._title_label.setText(self._tr.t(self._title_key))
        desc = self._tr.t(self._desc_key)
        if self.category is not None and self._tr.is_rtl:
            desc = ltr_isolate(desc)
        self._desc_label.setText(desc)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._checkbox.toggle()
        super().mousePressEvent(event)
