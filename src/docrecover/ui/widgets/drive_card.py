"""Visual Drive Card widget displaying drive name, letter, capacity, free space, and type."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QProgressBar, QSizePolicy, QVBoxLayout

from docrecover.i18n import Translator, ltr_isolate
from docrecover.models import DriveInfo
from docrecover.ui.icons import drive_pixmap
from docrecover.ui.theme import ThemePalette


class DriveCard(QFrame):
    """Clickable visual card for selecting a Windows drive."""

    clicked = Signal(object)  # DriveInfo

    def __init__(self, drive: DriveInfo, translator: Translator, palette: ThemePalette, parent=None) -> None:
        super().__init__(parent)
        self.drive = drive
        self._tr = translator
        self._palette = palette
        self._selected = False

        self.setObjectName("DriveCard")
        self.setProperty("selected", False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumWidth(250)
        self.setMinimumHeight(112)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 11, 14, 11)
        root.setSpacing(7)

        # Top row: Icon + Drive Name & Type + Drive Letter Badge
        top = QHBoxLayout()
        top.setSpacing(12)

        self._icon_label = QLabel()
        self._icon_label.setFixedSize(42, 42)
        top.addWidget(self._icon_label, 0, Qt.AlignmentFlag.AlignTop)

        info_col = QVBoxLayout()
        info_col.setSpacing(3)

        self._name_label = QLabel()
        self._name_label.setStyleSheet("font-size: 14px; font-weight: 700;")
        info_col.addWidget(self._name_label)

        badges_row = QHBoxLayout()
        badges_row.setSpacing(6)
        self._type_pill = QLabel()
        badges_row.addWidget(self._type_pill)

        self._sys_pill = QLabel()
        self._sys_pill.setVisible(drive.is_system_drive)
        badges_row.addWidget(self._sys_pill)
        badges_row.addStretch(1)
        info_col.addLayout(badges_row)

        top.addLayout(info_col, 1)

        # Prominent Drive Letter badge (e.g. C:, D:)
        self._letter_badge = QLabel()
        self._letter_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._letter_badge.setFixedSize(44, 34)
        top.addWidget(self._letter_badge, 0, Qt.AlignmentFlag.AlignTop)

        root.addLayout(top)

        # Usage bar
        self._usage_bar = QProgressBar()
        self._usage_bar.setObjectName("DriveUsageBar")
        self._usage_bar.setTextVisible(False)
        self._usage_bar.setRange(0, 100)
        self._usage_bar.setValue(int(round(drive.used_ratio * 100)))
        root.addWidget(self._usage_bar)

        # Bottom row: Total capacity & Available space
        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self._total_label = QLabel()
        self._free_label = QLabel()
        bottom.addWidget(self._total_label)
        bottom.addStretch(1)
        bottom.addWidget(self._free_label)
        root.addLayout(bottom)

        self.retranslate()
        self.apply_theme(palette)

    @property
    def selected(self) -> bool:
        return self._selected

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self.setProperty("selected", selected)
        self.style().unpolish(self)
        self.style().polish(self)
        self._update_inline_styles()

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._icon_label.setPixmap(drive_pixmap(self.drive.media_type, accent=palette.accent, dark=palette.is_dark, size=42))
        self._update_inline_styles()

    def retranslate(self) -> None:
        if self.drive.is_image_file:
            display_name = self.drive.volume_name or self._tr.t("drive_image_name")
        elif self.drive.volume_name:
            display_name = self.drive.volume_name
        elif self.drive.is_removable:
            display_name = self._tr.t("drive_removable_name")
        else:
            display_name = self._tr.t("drive_default_name")

        self._name_label.setText(display_name)
        self._letter_badge.setText(ltr_isolate(self.drive.drive_letter))
        self._type_pill.setText(self._tr.t(f"media_{self.drive.media_type.value}"))
        self._sys_pill.setText(self._tr.t("drive_system_badge"))

        total_str = self._tr.format_bytes(self.drive.total_bytes)
        free_str = self._tr.format_bytes(self.drive.available_bytes)
        self._total_label.setText(self._tr.t("drive_capacity_label", total=total_str))
        if self.drive.is_image_file:
            self._free_label.setText("")
        else:
            self._free_label.setText(self._tr.t("drive_available_label", free=free_str))

    def _update_inline_styles(self) -> None:
        p = self._palette
        self._type_pill.setStyleSheet(
            f"background-color: {p.bg_surface_alt}; color: {p.text_secondary}; "
            f"border: 1px solid {p.border}; border-radius: 5px; padding: 2px 7px; font-size: 11px; font-weight: 600;"
        )
        self._sys_pill.setStyleSheet(
            f"background-color: {p.info_bg}; color: {p.info_fg}; "
            f"border: 1px solid {p.info_border}; border-radius: 5px; padding: 2px 7px; font-size: 11px; font-weight: 600;"
        )
        if self._selected:
            self._letter_badge.setStyleSheet(
                f"background-color: {p.accent}; color: {p.accent_text}; "
                f"border-radius: 8px; font-size: 15px; font-weight: 800;"
            )
        else:
            self._letter_badge.setStyleSheet(
                f"background-color: {p.bg_surface_alt}; color: {p.text_primary}; "
                f"border: 1px solid {p.border}; border-radius: 8px; font-size: 15px; font-weight: 800;"
            )
        self._total_label.setStyleSheet(f"color: {p.text_secondary}; font-size: 12px;")
        self._free_label.setStyleSheet(f"color: {p.text_primary}; font-size: 12px; font-weight: 600;")

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.drive)
        super().mousePressEvent(event)
