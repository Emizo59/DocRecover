"""Step 3 — Active Scanning View showing real progress, elapsed time, files found, stage, and Cancel."""

from __future__ import annotations

import time
from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from docrecover.i18n import Translator, ltr_isolate
from docrecover.models import ALL_CATEGORIES, DriveInfo, FileCategory, ScanProgress
from docrecover.ui.icons import category_badge_pixmap
from docrecover.ui.theme import ThemePalette


class ScanView(QWidget):
    """Focused, reassuring scanning progress screen — never displays fake progress."""

    cancel_requested = Signal()

    def __init__(self, translator: Translator, palette: ThemePalette, parent=None) -> None:
        super().__init__(parent)
        self._tr = translator
        self._palette = palette
        self._drive: Optional[DriveInfo] = None
        self._start_monotonic: float = 0.0
        self._last_progress: Optional[ScanProgress] = None
        self._cancelling: bool = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(36, 30, 36, 30)
        outer.setSpacing(20)
        outer.addStretch(1)

        # Centered main scanning card
        card_wrap = QHBoxLayout()
        card_wrap.addStretch(1)

        card = QFrame()
        card.setObjectName("Card")
        card.setMinimumWidth(560)
        card.setMaximumWidth(780)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(30, 28, 30, 28)
        cl.setSpacing(20)

        # Header
        self._title_label = QLabel()
        self._title_label.setObjectName("PageTitle")
        self._subtitle_label = QLabel()
        self._subtitle_label.setObjectName("Subtitle")
        self._subtitle_label.setWordWrap(True)
        cl.addWidget(self._title_label)
        cl.addWidget(self._subtitle_label)

        # Current stage + exact percentage header
        stage_row = QHBoxLayout()
        stage_left = QVBoxLayout()
        stage_left.setSpacing(2)
        self._stage_caption = QLabel()
        self._stage_caption.setObjectName("MutedLabel")
        self._stage_value = QLabel()
        self._stage_value.setStyleSheet("font-size: 15px; font-weight: 700;")
        stage_left.addWidget(self._stage_caption)
        stage_left.addWidget(self._stage_value)
        stage_row.addLayout(stage_left, 1)

        self._percent_label = QLabel()
        self._percent_label.setStyleSheet("font-size: 16px; font-weight: 700;")
        stage_row.addWidget(self._percent_label, 0, Qt.AlignmentFlag.AlignBottom)
        cl.addLayout(stage_row)

        # Real progress bar (0..0 ONLY when genuinely counting initial items; otherwise real 0..1000)
        self._progress_bar = QProgressBar()
        self._progress_bar.setTextVisible(False)
        self._progress_bar.setMinimumHeight(16)
        self._progress_bar.setRange(0, 0)
        cl.addWidget(self._progress_bar)

        # Metrics row: Elapsed Time + Files Found
        metrics = QHBoxLayout()
        metrics.setSpacing(14)

        self._elapsed_box = self._make_metric_box()
        self._found_box = self._make_metric_box()
        metrics.addWidget(self._elapsed_box[0], 1)
        metrics.addWidget(self._found_box[0], 1)
        cl.addLayout(metrics)

        # Per-category live counters
        cat_row = QHBoxLayout()
        cat_row.setSpacing(10)
        self._cat_labels: dict[FileCategory, QLabel] = {}
        for cat in ALL_CATEGORIES:
            pill = QFrame()
            pill.setObjectName("Card")
            pl = QHBoxLayout(pill)
            pl.setContentsMargins(10, 6, 10, 6)
            pl.setSpacing(6)
            ic = QLabel()
            ic.setPixmap(category_badge_pixmap(cat, size=20))
            lbl = QLabel("0")
            lbl.setStyleSheet("font-weight: 700; font-size: 13px;")
            pl.addWidget(ic)
            pl.addWidget(lbl)
            self._cat_labels[cat] = lbl
            cat_row.addWidget(pill, 1)
        cl.addLayout(cat_row)

        # Cancel action row
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self._cancel_btn = QPushButton()
        self._cancel_btn.setObjectName("DangerButton")
        self._cancel_btn.setMinimumWidth(180)
        self._cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cancel_btn.clicked.connect(self._on_cancel_clicked)
        btn_row.addWidget(self._cancel_btn)
        btn_row.addStretch(1)
        cl.addLayout(btn_row)

        card_wrap.addWidget(card, 1)
        card_wrap.addStretch(1)
        outer.addLayout(card_wrap)
        outer.addStretch(1)

        # Real 1-second timer purely for Elapsed Time clock display (NEVER touches progress!)
        self._elapsed_timer = QTimer(self)
        self._elapsed_timer.setInterval(500)
        self._elapsed_timer.timeout.connect(self._tick_elapsed)

        self.retranslate()
        self.apply_theme(palette)

    def _make_metric_box(self) -> tuple[QFrame, QLabel, QLabel]:
        box = QFrame()
        box.setObjectName("Card")
        vl = QVBoxLayout(box)
        vl.setContentsMargins(16, 12, 16, 12)
        vl.setSpacing(4)
        cap = QLabel()
        cap.setObjectName("MetricLabel")
        val = QLabel("0")
        val.setObjectName("MetricValue")
        vl.addWidget(cap)
        vl.addWidget(val)
        return box, cap, val

    def start_session(self, drive: DriveInfo) -> None:
        self._drive = drive
        self._start_monotonic = time.monotonic()
        self._last_progress = None
        self._cancelling = False
        self._cancel_btn.setEnabled(True)
        self._progress_bar.setRange(0, 0)
        self._found_box[2].setText("0")
        self._elapsed_box[2].setText(self._tr.format_duration(0))
        for cat in ALL_CATEGORIES:
            self._cat_labels[cat].setText("0")
        self._stage_value.setText(self._tr.t("stage_preparing"))
        self._percent_label.setText(self._tr.t("scan_progress_preparing"))
        self.retranslate()
        self._elapsed_timer.start()

    def stop_timer(self) -> None:
        self._elapsed_timer.stop()

    def update_progress(self, prog: ScanProgress) -> None:
        self._last_progress = prog
        self._found_box[2].setText(str(prog.files_found))
        for cat in ALL_CATEGORIES:
            self._cat_labels[cat].setText(str(prog.counts_by_category.get(cat, 0)))

        if self._cancelling:
            self._stage_value.setText(self._tr.t("scan_cancelling"))
        else:
            self._stage_value.setText(self._tr.t(prog.stage_key))

        if prog.percent is None:
            self._progress_bar.setRange(0, 0)
            self._percent_label.setText(self._tr.t("scan_progress_preparing"))
        else:
            clamped = max(0.0, min(100.0, prog.percent))
            if self._progress_bar.maximum() == 0:
                self._progress_bar.setRange(0, 1000)
            self._progress_bar.setValue(int(round(clamped * 10)))
            pct_str = f"{int(round(clamped))}"
            self._percent_label.setText(self._tr.t("scan_progress_percent", pct=pct_str))

        self._elapsed_box[2].setText(self._tr.format_duration(prog.elapsed_seconds))

    def increment_found_live(self, category: FileCategory, total_found: int, cat_count: int) -> None:
        self._found_box[2].setText(str(total_found))
        if category in self._cat_labels:
            self._cat_labels[category].setText(str(cat_count))

    def _tick_elapsed(self) -> None:
        if self._start_monotonic > 0:
            self._elapsed_box[2].setText(self._tr.format_duration(time.monotonic() - self._start_monotonic))

    def _on_cancel_clicked(self) -> None:
        self._cancelling = True
        self._cancel_btn.setEnabled(False)
        self._stage_value.setText(self._tr.t("scan_cancelling"))
        self.cancel_requested.emit()

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._percent_label.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {palette.accent};")

    def retranslate(self) -> None:
        drv_str = ""
        if self._drive:
            if self._drive.is_image_file:
                drv_str = ltr_isolate(self._drive.volume_name) if self._tr.is_rtl else self._drive.volume_name
            else:
                name = self._drive.volume_name or self._tr.t("drive_default_name")
                letter = ltr_isolate(f"({self._drive.drive_letter})") if self._tr.is_rtl else f"({self._drive.drive_letter})"
                drv_str = f"{name} {letter}"
        self._title_label.setText(self._tr.t("scan_title", drive=drv_str))
        self._subtitle_label.setText(self._tr.t("scan_subtitle"))
        self._stage_caption.setText(self._tr.t("scan_stage_label"))
        self._elapsed_box[1].setText(self._tr.t("scan_elapsed"))
        self._found_box[1].setText(self._tr.t("scan_found"))
        self._cancel_btn.setText(self._tr.t("btn_cancel_scan"))

        if self._cancelling:
            self._stage_value.setText(self._tr.t("scan_cancelling"))
        elif self._last_progress:
            self.update_progress(self._last_progress)
        else:
            self._stage_value.setText(self._tr.t("stage_preparing"))
