"""Optional Advanced Settings Dialog — never required for normal recovery workflow."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from docrecover.config import APP_VERSION
from docrecover.elevation import is_admin
from docrecover.i18n import Translator
from docrecover.settings import AppSettings
from docrecover.ui.theme import ThemePalette, build_stylesheet


class AdvancedDialog(QDialog):
    """Clean, optional technical settings kept out of the beginner workflow."""

    image_selected = Signal(str)
    elevate_requested = Signal()
    check_updates_requested = Signal()

    def __init__(
        self,
        settings: AppSettings,
        translator: Translator,
        palette: ThemePalette,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._tr = translator
        self._palette = palette

        self.setWindowTitle(translator.t("adv_title"))
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if translator.is_rtl else Qt.LayoutDirection.LeftToRight)
        self.setMinimumWidth(520)
        self.setStyleSheet(build_stylesheet(palette))

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(16)

        title = QLabel(translator.t("adv_title"))
        title.setObjectName("SectionTitle")
        sub = QLabel(translator.t("adv_subtitle"))
        sub.setObjectName("Subtitle")
        sub.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(sub)

        # Group 1: Scan behavior
        scan_card = QFrame()
        scan_card.setObjectName("Card")
        sl = QVBoxLayout(scan_card)
        sl.setContentsMargins(16, 14, 16, 14)
        sl.setSpacing(10)

        g1 = QLabel(translator.t("adv_scan_mode_group"))
        g1.setStyleSheet("font-weight: 700; font-size: 14px;")
        sl.addWidget(g1)

        self._deep_cb = QCheckBox(translator.t("adv_deep_scan_cb"))
        self._deep_cb.setChecked(settings.deep_scan_default)
        sl.addWidget(self._deep_cb)

        self._invalid_cb = QCheckBox(translator.t("adv_include_invalid_cb"))
        self._invalid_cb.setChecked(settings.include_invalid)
        sl.addWidget(self._invalid_cb)

        size_row = QHBoxLayout()
        size_lbl = QLabel(translator.t("adv_max_size_label"))
        self._max_size_spin = QSpinBox()
        self._max_size_spin.setRange(5, 500)
        self._max_size_spin.setValue(settings.max_carve_size_mb)
        self._max_size_spin.setSuffix(" MB")
        size_row.addWidget(size_lbl, 1)
        size_row.addWidget(self._max_size_spin)
        sl.addLayout(size_row)
        root.addWidget(scan_card)

        # Group 2: Optional Disk Image Source
        img_card = QFrame()
        img_card.setObjectName("Card")
        il = QVBoxLayout(img_card)
        il.setContentsMargins(16, 14, 16, 14)
        il.setSpacing(8)
        g2 = QLabel(translator.t("adv_image_group"))
        g2.setStyleSheet("font-weight: 700; font-size: 14px;")
        g2_desc = QLabel(translator.t("adv_image_desc"))
        g2_desc.setObjectName("Subtitle")
        g2_desc.setWordWrap(True)
        img_btn = QPushButton(translator.t("adv_btn_open_image"))
        img_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        img_btn.clicked.connect(self._on_pick_image)
        il.addWidget(g2)
        il.addWidget(g2_desc)
        il.addWidget(img_btn, 0, Qt.AlignmentFlag.AlignLeft)
        root.addWidget(img_card)

        # Group 3: Admin Permission Status
        adm_card = QFrame()
        adm_card.setObjectName("Card")
        al = QVBoxLayout(adm_card)
        al.setContentsMargins(16, 14, 16, 14)
        al.setSpacing(8)
        g3 = QLabel(translator.t("adv_admin_group"))
        g3.setStyleSheet("font-weight: 700; font-size: 14px;")
        al.addWidget(g3)

        elevated = is_admin()
        adm_lbl = QLabel(translator.t("adv_admin_yes" if elevated else "adv_admin_no"))
        adm_lbl.setWordWrap(True)
        adm_lbl.setStyleSheet(f"color: {palette.success_fg if elevated else palette.warning_fg}; font-weight: 600;")
        al.addWidget(adm_lbl)

        if not elevated:
            elev_btn = QPushButton(translator.t("adv_btn_elevate"))
            elev_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            elev_btn.clicked.connect(self._on_elevate)
            al.addWidget(elev_btn, 0, Qt.AlignmentFlag.AlignLeft)
        root.addWidget(adm_card)

        # Group 4: Automatic Updates
        upd_card = QFrame()
        upd_card.setObjectName("Card")
        ul = QVBoxLayout(upd_card)
        ul.setContentsMargins(16, 14, 16, 14)
        ul.setSpacing(8)
        g4 = QLabel(translator.t("adv_updates_group"))
        g4.setStyleSheet("font-weight: 700; font-size: 14px;")
        ul.addWidget(g4)

        self._auto_upd_cb = QCheckBox(translator.t("adv_auto_updates_cb"))
        self._auto_upd_cb.setChecked(settings.auto_check_updates)
        ul.addWidget(self._auto_upd_cb)

        upd_row = QHBoxLayout()
        ver_lbl = QLabel(translator.t("adv_current_version", version=APP_VERSION))
        ver_lbl.setObjectName("MutedLabel")
        chk_btn = QPushButton(translator.t("adv_btn_check_updates"))
        chk_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        chk_btn.clicked.connect(self._on_check_updates)
        upd_row.addWidget(ver_lbl, 1)
        upd_row.addWidget(chk_btn)
        ul.addLayout(upd_row)
        root.addWidget(upd_card)

        # Footer buttons
        footer = QHBoxLayout()
        footer.addStretch(1)
        close_btn = QPushButton(translator.t("btn_close"))
        close_btn.clicked.connect(self.reject)
        save_btn = QPushButton(translator.t("btn_save"))
        save_btn.setObjectName("PrimaryButton")
        save_btn.setMinimumWidth(110)
        save_btn.clicked.connect(self._on_save)
        footer.addWidget(close_btn)
        footer.addWidget(save_btn)
        root.addLayout(footer)

    def _on_pick_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            self._tr.t("adv_btn_open_image"),
            "",
            "Disk Images (*.img *.raw *.dd *.vhd *.bin);;All Files (*.*)",
        )
        if path:
            self.image_selected.emit(path)
            self.accept()

    def _on_elevate(self) -> None:
        self.elevate_requested.emit()
        self.accept()

    def _on_check_updates(self) -> None:
        self._settings.auto_check_updates = self._auto_upd_cb.isChecked()
        self.check_updates_requested.emit()
        self.accept()

    def _on_save(self) -> None:
        self._settings.deep_scan_default = self._deep_cb.isChecked()
        self._settings.include_invalid = self._invalid_cb.isChecked()
        self._settings.max_carve_size_mb = int(self._max_size_spin.value())
        self._settings.auto_check_updates = self._auto_upd_cb.isChecked()
        self.accept()
