"""5-Step visual workflow stepper with live RTL & theme support."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy

from docrecover.i18n import Translator
from docrecover.ui.theme import ThemePalette

STEP_KEYS = ("step_1", "step_2", "step_3", "step_4", "step_5")


class WorkflowStepper(QFrame):
    """Displays the 5 essential recovery steps clearly at the top of the window."""

    step_clicked = Signal(int)  # 1..5

    def __init__(self, translator: Translator, palette: ThemePalette, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("StepperBar")
        self._tr = translator
        self._palette = palette
        self._current_step = 1
        self._max_reachable = 2  # Steps 1 & 2 are both visible on Home

        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 10, 20, 10)
        layout.setSpacing(6)
        layout.addStretch(1)

        self._buttons: list[QPushButton] = []
        self._connectors: list[QLabel] = []

        for idx, _key in enumerate(STEP_KEYS, start=1):
            btn = QPushButton()
            btn.setFlat(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
            btn.clicked.connect(lambda _checked=False, s=idx: self.step_clicked.emit(s))
            self._buttons.append(btn)
            layout.addWidget(btn)

            if idx < len(STEP_KEYS):
                conn = QLabel("›")
                conn.setAlignment(Qt.AlignmentFlag.AlignCenter)
                conn.setFixedWidth(18)
                self._connectors.append(conn)
                layout.addWidget(conn)

        layout.addStretch(1)
        self.retranslate()
        self._update_styles()

    def set_state(self, current_step: int, max_reachable: int) -> None:
        self._current_step = current_step
        self._max_reachable = max(current_step, max_reachable)
        self._update_styles()

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._update_styles()

    def retranslate(self) -> None:
        arrow = "‹" if self._tr.is_rtl else "›"
        for btn, key in zip(self._buttons, STEP_KEYS):
            btn.setText(self._tr.t(key))
        for conn in self._connectors:
            conn.setText(arrow)
        self._update_styles()

    def _update_styles(self) -> None:
        p = self._palette
        for idx, btn in enumerate(self._buttons, start=1):
            is_active = idx == self._current_step
            is_done = idx < self._current_step
            can_click = idx <= self._max_reachable and idx != 3  # Step 3 is active scan view
            btn.setEnabled(can_click or is_active)

            if is_active:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: {p.accent}; color: {p.accent_text}; "
                    f"border: none; border-radius: 15px; padding: 6px 14px; font-weight: 700; font-size: 12px; }}"
                )
            elif is_done:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: {p.success_bg}; color: {p.success_fg}; "
                    f"border: 1px solid {p.success_border}; border-radius: 15px; padding: 6px 14px; "
                    f"font-weight: 600; font-size: 12px; }}"
                    f"QPushButton:hover {{ border-color: {p.accent}; }}"
                )
            elif can_click:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: {p.bg_surface_alt}; color: {p.text_primary}; "
                    f"border: 1px solid {p.border}; border-radius: 15px; padding: 6px 14px; "
                    f"font-weight: 600; font-size: 12px; }}"
                    f"QPushButton:hover {{ border-color: {p.accent}; }}"
                )
            else:
                btn.setStyleSheet(
                    f"QPushButton {{ background-color: transparent; color: {p.text_muted}; "
                    f"border: 1px solid transparent; border-radius: 15px; padding: 6px 14px; "
                    f"font-weight: 500; font-size: 12px; }}"
                )

        for conn in self._connectors:
            conn.setStyleSheet(f"color: {p.text_muted}; font-size: 16px; font-weight: 700;")
