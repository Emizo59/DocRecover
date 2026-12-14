"""Bilingual EN/AR RTL Automatic Update Dialog with real download progress & self-install."""

from __future__ import annotations

import webbrowser
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
)

from docrecover.engine.updater import UpdateInfo, launch_self_updater_and_exit_signal
from docrecover.i18n import Translator, ltr_isolate
from docrecover.ui.icons import app_logo_pixmap
from docrecover.ui.theme import ThemePalette, build_stylesheet
from docrecover.ui.workers import UpdateDownloadWorker


class UpdateDialog(QDialog):
    """Guides ordinary users through one-click downloading, verifying, and installing an update."""

    skip_version_requested = Signal(str)
    restart_to_apply_requested = Signal()

    def __init__(
        self,
        info: UpdateInfo,
        translator: Translator,
        palette: ThemePalette,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.info = info
        self._tr = translator
        self._palette = palette
        self._dl_worker: Optional[UpdateDownloadWorker] = None

        self.setWindowTitle(translator.t("update_dialog_title"))
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if translator.is_rtl else Qt.LayoutDirection.LeftToRight)
        self.setMinimumWidth(540)
        self.setStyleSheet(build_stylesheet(palette))

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        # Header row
        header = QHBoxLayout()
        header.setSpacing(12)
        icon_lbl = QLabel()
        icon_lbl.setPixmap(app_logo_pixmap(42))
        icon_lbl.setFixedSize(42, 42)
        header.addWidget(icon_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        heading = QLabel(translator.t("update_new_version_heading", latest=info.latest_version))
        heading.setObjectName("SectionTitle")
        compare = QLabel(
            translator.t(
                "update_version_compare",
                current=info.current_version,
                latest=info.latest_version,
            )
        )
        compare.setObjectName("Subtitle")
        title_col.addWidget(heading)
        title_col.addWidget(compare)
        header.addLayout(title_col, 1)
        root.addLayout(header)

        # Release notes box
        notes_lbl = QLabel(translator.t("update_notes_label"))
        notes_lbl.setStyleSheet("font-weight: 700; font-size: 13px;")
        root.addWidget(notes_lbl)

        self._notes_view = QTextBrowser()
        self._notes_view.setMinimumHeight(140)
        self._notes_view.setMaximumHeight(220)
        self._notes_view.setMarkdown(info.release_notes or translator.t("update_notes_empty"))
        root.addWidget(self._notes_view)

        if info.asset_size > 0:
            size_lbl = QLabel(
                translator.t("update_size_label", size=translator.format_bytes(info.asset_size))
            )
            size_lbl.setObjectName("MutedLabel")
            root.addWidget(size_lbl)

        # Download progress container (hidden until download starts)
        self._progress_card = QFrame()
        self._progress_card.setObjectName("Card")
        pl = QVBoxLayout(self._progress_card)
        pl.setContentsMargins(14, 12, 14, 12)
        pl.setSpacing(8)
        self._status_lbl = QLabel()
        self._status_lbl.setWordWrap(True)
        self._status_lbl.setStyleSheet("font-weight: 600;")
        self._progress_bar = QProgressBar()
        self._progress_bar.setMinimumHeight(14)
        self._progress_bar.setTextVisible(False)
        pl.addWidget(self._status_lbl)
        pl.addWidget(self._progress_bar)
        self._progress_card.setVisible(False)
        root.addWidget(self._progress_card)

        # Error banner (hidden unless download fails)
        self._error_lbl = QLabel()
        self._error_lbl.setWordWrap(True)
        self._error_lbl.setStyleSheet(
            f"background: {palette.danger_bg}; color: {palette.danger_fg}; "
            f"border: 1px solid {palette.danger_border}; border-radius: 8px; padding: 10px 12px; font-weight: 600;"
        )
        self._error_lbl.setVisible(False)
        root.addWidget(self._error_lbl)

        # Action buttons
        footer = QHBoxLayout()
        footer.setSpacing(10)

        self._skip_btn = QPushButton(translator.t("update_btn_skip"))
        self._skip_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._skip_btn.clicked.connect(self._on_skip)
        footer.addWidget(self._skip_btn)

        footer.addStretch(1)

        self._later_btn = QPushButton(translator.t("update_btn_later"))
        self._later_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._later_btn.clicked.connect(self._on_later_or_cancel)
        footer.addWidget(self._later_btn)

        if info.download_url:
            self._install_btn = QPushButton(translator.t("update_btn_install"))
            self._install_btn.setObjectName("PrimaryButton")
            self._install_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self._install_btn.clicked.connect(self._on_start_download)
            footer.addWidget(self._install_btn)
        elif info.html_url:
            self._install_btn = QPushButton(translator.t("update_btn_open_release"))
            self._install_btn.setObjectName("PrimaryButton")
            self._install_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self._install_btn.clicked.connect(self._on_open_release_page)
            footer.addWidget(self._install_btn)
        else:
            self._install_btn = None

        root.addLayout(footer)

    def _on_skip(self) -> None:
        self.skip_version_requested.emit(self.info.latest_version)
        self.reject()

    def _on_later_or_cancel(self) -> None:
        if self._dl_worker and self._dl_worker.isRunning():
            self._dl_worker.cancel()
            return
        self.reject()

    def _on_open_release_page(self) -> None:
        if self.info.html_url:
            webbrowser.open(self.info.html_url)
        self.accept()

    def _on_start_download(self) -> None:
        self._error_lbl.setVisible(False)
        self._progress_card.setVisible(True)
        self._progress_bar.setRange(0, 0)
        self._status_lbl.setText(self._tr.t("update_downloading_unknown", done=self._tr.format_bytes(0)))
        if self._install_btn:
            self._install_btn.setEnabled(False)
        self._skip_btn.setEnabled(False)
        self._later_btn.setText(self._tr.t("btn_cancel_recovery"))

        self._dl_worker = UpdateDownloadWorker(self.info, self)
        self._dl_worker.progress_updated.connect(self._on_dl_progress)
        self._dl_worker.download_succeeded.connect(self._on_dl_succeeded)
        self._dl_worker.download_failed.connect(self._on_dl_failed)
        self._dl_worker.start()

    def _on_dl_progress(self, done: int, total: int) -> None:
        done_str = self._tr.format_bytes(int(done))
        if total and int(total) > 0:
            pct = min(100, int(round((int(done) / int(total)) * 100)))
            if self._progress_bar.maximum() == 0:
                self._progress_bar.setRange(0, 100)
            self._progress_bar.setValue(pct)
            if pct >= 100 and self.info.sha256_url:
                self._status_lbl.setText(self._tr.t("update_verifying"))
            else:
                self._status_lbl.setText(
                    self._tr.t(
                        "update_downloading",
                        done=done_str,
                        total=self._tr.format_bytes(int(total)),
                        pct=pct,
                    )
                )
        else:
            self._status_lbl.setText(self._tr.t("update_downloading_unknown", done=done_str))

    def _on_dl_succeeded(self, saved_path: str) -> None:
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(100)
        self._status_lbl.setText(self._tr.t("update_installing"))
        try:
            launched = launch_self_updater_and_exit_signal(Path(saved_path))
            if launched:
                self.restart_to_apply_requested.emit()
                self.accept()
                return
            self._on_dl_failed("Could not start updater helper.")
        except Exception as exc:
            self._on_dl_failed(str(exc))

    def _on_dl_failed(self, detail: str) -> None:
        self._progress_card.setVisible(False)
        if self._install_btn:
            self._install_btn.setEnabled(True)
        self._skip_btn.setEnabled(True)
        self._later_btn.setText(self._tr.t("update_btn_later"))
        if detail == "__cancelled__":
            return
        self._error_lbl.setText(self._tr.t("update_err_download", detail=ltr_isolate(detail) if self._tr.is_rtl else detail))
        self._error_lbl.setVisible(True)

    def closeEvent(self, event) -> None:
        if self._dl_worker and self._dl_worker.isRunning():
            self._dl_worker.cancel()
            self._dl_worker.wait(1500)
        super().closeEvent(event)
