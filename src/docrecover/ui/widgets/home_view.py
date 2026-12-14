"""Home View: Prominent Filename Search, Step 1 (Select Drive + SSD TRIM notice), Step 2 (File Types), Step 3 (Search/Start Scan)."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from docrecover.i18n import Translator, ltr_isolate
from docrecover.models import ALL_CATEGORIES, DriveInfo, FileCategory
from docrecover.ui.icons import ui_glyph_icon
from docrecover.ui.theme import ThemePalette
from docrecover.ui.widgets.drive_card import DriveCard
from docrecover.ui.widgets.type_card import FileTypeCard


class HomeView(QWidget):
    """Beginner-friendly home screen with optional exact filename search and essential recovery steps."""

    refresh_drives_requested = Signal()
    start_scan_requested = Signal(object, object, str)  # (DriveInfo, tuple[FileCategory, ...], filename_query)
    view_last_results_requested = Signal()
    selection_changed = Signal(bool, bool)  # (has_drive, has_types)

    def __init__(self, translator: Translator, palette: ThemePalette, parent=None) -> None:
        super().__init__(parent)
        self._tr = translator
        self._palette = palette
        self._drives: list[DriveInfo] = []
        self._drive_cards: list[DriveCard] = []
        self._selected_drive: Optional[DriveInfo] = None
        self._last_results_count: int = 0

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        content = QWidget()
        body = QVBoxLayout(content)
        body.setContentsMargins(24, 14, 24, 14)
        body.setSpacing(14)

        # Intro header
        intro_box = QVBoxLayout()
        intro_box.setSpacing(2)
        self._heading = QLabel()
        self._heading.setObjectName("PageTitle")
        self._subheading = QLabel()
        self._subheading.setObjectName("Subtitle")
        self._subheading.setWordWrap(True)
        intro_box.addWidget(self._heading)
        intro_box.addWidget(self._subheading)
        body.addLayout(intro_box)

        # --- Prominent Filename Search Card ---
        search_card = QFrame()
        search_card.setObjectName("Card")
        sc_layout = QVBoxLayout(search_card)
        sc_layout.setContentsMargins(18, 12, 18, 12)
        sc_layout.setSpacing(6)

        self._search_title = QLabel()
        self._search_title.setObjectName("SectionTitle")
        sc_layout.addWidget(self._search_title)

        self._filename_input = QLineEdit()
        self._filename_input.setClearButtonEnabled(True)
        self._filename_input.setMinimumHeight(40)
        self._filename_input.setStyleSheet("font-size: 14px; font-weight: 600;")
        self._filename_input.textChanged.connect(self._on_query_changed)
        self._filename_input.returnPressed.connect(self._on_start_clicked)
        sc_layout.addWidget(self._filename_input)

        self._search_hint = QLabel()
        self._search_hint.setObjectName("MutedLabel")
        self._search_hint.setWordWrap(True)
        sc_layout.addWidget(self._search_hint)
        body.addWidget(search_card)

        # --- Step 1: Select Drive ---
        s1_card = QFrame()
        s1_card.setObjectName("Card")
        s1_layout = QVBoxLayout(s1_card)
        s1_layout.setContentsMargins(18, 14, 18, 14)
        s1_layout.setSpacing(10)

        s1_header = QHBoxLayout()
        s1_titles = QVBoxLayout()
        s1_titles.setSpacing(2)
        self._step1_title = QLabel()
        self._step1_title.setObjectName("SectionTitle")
        self._step1_sub = QLabel()
        self._step1_sub.setObjectName("Subtitle")
        s1_titles.addWidget(self._step1_title)
        s1_titles.addWidget(self._step1_sub)
        s1_header.addLayout(s1_titles, 1)

        self._refresh_btn = QPushButton()
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.clicked.connect(self.refresh_drives_requested.emit)
        s1_header.addWidget(self._refresh_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        s1_layout.addLayout(s1_header)

        self._drives_container = QWidget()
        self._drives_grid = QGridLayout(self._drives_container)
        self._drives_grid.setContentsMargins(0, 0, 0, 0)
        self._drives_grid.setSpacing(12)
        s1_layout.addWidget(self._drives_container)

        self._empty_drives_label = QLabel()
        self._empty_drives_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_drives_label.setStyleSheet("padding: 24px;")
        self._empty_drives_label.setVisible(False)
        s1_layout.addWidget(self._empty_drives_label)

        # SSD TRIM Warning Banner (automatically shown whenever an SSD/NVMe drive is selected)
        self._trim_banner = QFrame()
        self._trim_banner.setObjectName("BannerWarning")
        tl = QVBoxLayout(self._trim_banner)
        tl.setContentsMargins(14, 10, 14, 10)
        tl.setSpacing(3)
        self._trim_title = QLabel()
        self._trim_title.setStyleSheet("font-size: 13px; font-weight: 700;")
        self._trim_body = QLabel()
        self._trim_body.setWordWrap(True)
        self._trim_body.setStyleSheet("font-size: 12px;")
        tl.addWidget(self._trim_title)
        tl.addWidget(self._trim_body)
        self._trim_banner.setVisible(False)
        s1_layout.addWidget(self._trim_banner)

        body.addWidget(s1_card)

        # --- Step 2: Choose File Types ---
        s2_card = QFrame()
        s2_card.setObjectName("Card")
        s2_layout = QVBoxLayout(s2_card)
        s2_layout.setContentsMargins(18, 14, 18, 14)
        s2_layout.setSpacing(10)

        s2_titles = QVBoxLayout()
        s2_titles.setSpacing(2)
        self._step2_title = QLabel()
        self._step2_title.setObjectName("SectionTitle")
        self._step2_sub = QLabel()
        self._step2_sub.setObjectName("Subtitle")
        s2_titles.addWidget(self._step2_title)
        s2_titles.addWidget(self._step2_sub)
        s2_layout.addLayout(s2_titles)

        self._all_card = FileTypeCard(
            category=None,
            title_key="type_all_docs",
            desc_key="type_all_docs_desc",
            translator=self._tr,
            palette=self._palette,
            checked=True,
        )
        self._all_card.toggled.connect(self._on_all_toggled)
        s2_layout.addWidget(self._all_card)

        self._type_grid = QGridLayout()
        self._type_grid.setSpacing(12)
        self._type_cards: dict[FileCategory, FileTypeCard] = {}

        specs = (
            (FileCategory.WORD, "type_word", "type_word_desc"),
            (FileCategory.EXCEL, "type_excel", "type_excel_desc"),
            (FileCategory.PDF, "type_pdf", "type_pdf_desc"),
            (FileCategory.POWERPOINT, "type_powerpoint", "type_powerpoint_desc"),
        )
        for idx, (cat, tkey, dkey) in enumerate(specs):
            card = FileTypeCard(
                category=cat,
                title_key=tkey,
                desc_key=dkey,
                translator=self._tr,
                palette=self._palette,
                checked=True,
            )
            card.toggled.connect(self._on_individual_toggled)
            self._type_cards[cat] = card
            self._type_grid.addWidget(card, idx // 4, idx % 4)
        s2_layout.addLayout(self._type_grid)

        body.addWidget(s2_card)
        body.addStretch(1)

        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        # --- Prominent Bottom Action Bar ---
        bottom_bar = QFrame()
        bottom_bar.setObjectName("BottomActionBar")
        bottom_layout = QHBoxLayout(bottom_bar)
        bottom_layout.setContentsMargins(28, 14, 28, 14)
        bottom_layout.setSpacing(14)

        self._hint_label = QLabel()
        self._hint_label.setObjectName("Subtitle")
        self._hint_label.setWordWrap(True)
        bottom_layout.addWidget(self._hint_label, 1)

        self._last_results_btn = QPushButton()
        self._last_results_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._last_results_btn.setVisible(False)
        self._last_results_btn.clicked.connect(self.view_last_results_requested.emit)
        bottom_layout.addWidget(self._last_results_btn)

        self._start_btn = QPushButton()
        self._start_btn.setObjectName("PrimaryButton")
        self._start_btn.setMinimumWidth(210)
        self._start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._start_btn.clicked.connect(self._on_start_clicked)
        bottom_layout.addWidget(self._start_btn)

        outer.addWidget(bottom_bar)

        self.retranslate()
        self.apply_theme(palette)
        self._update_cta_state()

    def filename_query(self) -> str:
        """Return exact user-entered query text without spelling alteration."""
        return self._filename_input.text().strip()

    def set_filename_query(self, query: str) -> None:
        self._filename_input.setText(query)

    def set_drives(self, drives: list[DriveInfo], preserve_selection: bool = True) -> None:
        prev_key = (self._selected_drive.drive_letter, self._selected_drive.root_path) if self._selected_drive else None
        self._drives = list(drives)
        self._selected_drive = None

        for card in self._drive_cards:
            card.setParent(None)
            card.deleteLater()
        self._drive_cards.clear()

        if not self._drives:
            self._empty_drives_label.setVisible(True)
            self._drives_container.setVisible(False)
            self._trim_banner.setVisible(False)
            self._update_cta_state()
            return

        self._empty_drives_label.setVisible(False)
        self._drives_container.setVisible(True)

        for drv in self._drives:
            card = DriveCard(drv, self._tr, self._palette)
            card.clicked.connect(self._on_drive_selected)
            self._drive_cards.append(card)
            if preserve_selection and prev_key and (drv.drive_letter, drv.root_path) == prev_key:
                self._selected_drive = drv
                card.set_selected(True)

        self._relayout_grids()
        self._update_trim_banner()
        self._update_cta_state()

    def add_or_select_image_drive(self, image_drive: DriveInfo) -> None:
        filtered = [d for d in self._drives if not d.is_image_file]
        filtered.append(image_drive)
        self.set_drives(filtered, preserve_selection=False)
        self.select_drive_by_path(image_drive.root_path)

    def select_drive_by_letter(self, letter: str) -> bool:
        norm = letter.upper().rstrip(":\\") + ":"
        for card in self._drive_cards:
            if card.drive.drive_letter.upper() == norm:
                self._on_drive_selected(card.drive)
                return True
        return False

    def select_drive_by_path(self, root_path: str) -> bool:
        for card in self._drive_cards:
            if card.drive.root_path == root_path:
                self._on_drive_selected(card.drive)
                return True
        return False

    def selected_drive(self) -> Optional[DriveInfo]:
        return self._selected_drive

    def selected_categories(self) -> tuple[FileCategory, ...]:
        return tuple(cat for cat in ALL_CATEGORIES if self._type_cards[cat].is_checked())

    def set_selected_categories(self, categories: tuple[FileCategory, ...]) -> None:
        wanted = set(categories)
        for cat, card in self._type_cards.items():
            card.set_checked(cat in wanted, emit_signal=False)
        self._all_card.set_checked(len(wanted) == len(ALL_CATEGORIES), emit_signal=False)
        self._update_cta_state()

    def set_last_results_count(self, count: int) -> None:
        self._last_results_count = count
        self._last_results_btn.setVisible(count > 0)
        self._last_results_btn.setText(self._tr.t("btn_view_last_results", count=count))

    def _on_drive_selected(self, drive: DriveInfo) -> None:
        self._selected_drive = drive
        for card in self._drive_cards:
            card.set_selected(card.drive.root_path == drive.root_path and card.drive.drive_letter == drive.drive_letter)
        self._update_trim_banner()
        self._update_cta_state()

    def _update_trim_banner(self) -> None:
        show_trim = bool(self._selected_drive and self._selected_drive.is_ssd)
        self._trim_banner.setVisible(show_trim)

    def _on_query_changed(self, _text: str) -> None:
        self._update_cta_state()

    def _on_all_toggled(self, checked: bool) -> None:
        for card in self._type_cards.values():
            card.set_checked(checked, emit_signal=False)
        self._update_cta_state()

    def _on_individual_toggled(self, _checked: bool) -> None:
        all_checked = all(card.is_checked() for card in self._type_cards.values())
        self._all_card.set_checked(all_checked, emit_signal=False)
        self._update_cta_state()

    def _update_cta_state(self) -> None:
        has_drive = self._selected_drive is not None
        cats = self.selected_categories()
        has_types = len(cats) > 0
        query = self.filename_query()
        self._start_btn.setEnabled(has_drive and has_types)
        self._start_btn.setText(self._tr.t("btn_start_search" if query else "btn_start_scan"))
        self.selection_changed.emit(has_drive, has_types)

        if not has_drive:
            self._hint_label.setText(self._tr.t("home_hint_select_drive"))
        elif not has_types:
            self._hint_label.setText(self._tr.t("home_hint_select_type"))
        else:
            assert self._selected_drive is not None
            drv_label = self._format_drive_short(self._selected_drive)
            if len(cats) == len(ALL_CATEGORIES):
                types_str = self._tr.t("type_all_docs")
            else:
                names = [self._tr.t(f"type_{c.value}") for c in cats]
                types_str = ", ".join(names)
            if query:
                q_disp = ltr_isolate(query) if self._tr.is_rtl else query
                self._hint_label.setText(
                    self._tr.t("home_hint_ready_query", drive=drv_label, query=q_disp, types=types_str)
                )
            else:
                self._hint_label.setText(self._tr.t("home_hint_ready", drive=drv_label, types=types_str))

    def _format_drive_short(self, drv: DriveInfo) -> str:
        if drv.is_image_file:
            return ltr_isolate(drv.volume_name) if self._tr.is_rtl else drv.volume_name
        name = drv.volume_name or self._tr.t("drive_default_name")
        letter = ltr_isolate(f"({drv.drive_letter})") if self._tr.is_rtl else f"({drv.drive_letter})"
        return f"{name} {letter}"

    def _on_start_clicked(self) -> None:
        if self._selected_drive and self.selected_categories():
            self.start_scan_requested.emit(self._selected_drive, self.selected_categories(), self.filename_query())

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._relayout_grids()

    def _relayout_grids(self) -> None:
        width = max(400, self.width() - 96)
        drive_cols = max(1, min(3, width // 280))
        while self._drives_grid.count():
            self._drives_grid.takeAt(0)
        for idx, card in enumerate(self._drive_cards):
            self._drives_grid.addWidget(card, idx // drive_cols, idx % drive_cols)
        for c in range(drive_cols):
            self._drives_grid.setColumnStretch(c, 1)

        type_cols = 4 if width >= 760 else 2
        while self._type_grid.count():
            self._type_grid.takeAt(0)
        for idx, cat in enumerate(ALL_CATEGORIES):
            self._type_grid.addWidget(self._type_cards[cat], idx // type_cols, idx % type_cols)
        for c in range(type_cols):
            self._type_grid.setColumnStretch(c, 1)

    def apply_theme(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._refresh_btn.setIcon(ui_glyph_icon("refresh", palette.text_primary, 16))
        self._trim_title.setStyleSheet(f"font-size: 13px; font-weight: 700; color: {palette.warning_fg};")
        self._trim_body.setStyleSheet(f"font-size: 12px; color: {palette.warning_fg};")
        for card in self._drive_cards:
            card.apply_theme(palette)
        self._all_card.apply_theme(palette)
        for card in self._type_cards.values():
            card.apply_theme(palette)

    def retranslate(self) -> None:
        self._heading.setText(self._tr.t("home_heading"))
        self._subheading.setText(self._tr.t("home_subheading"))
        self._search_title.setText(self._tr.t("filename_search_title"))
        self._filename_input.setPlaceholderText(self._tr.t("filename_search_placeholder"))
        self._search_hint.setText(self._tr.t("filename_search_hint"))
        self._step1_title.setText(self._tr.t("step1_title"))
        self._step1_sub.setText(self._tr.t("step1_subtitle"))
        self._refresh_btn.setText(self._tr.t("btn_refresh_drives"))
        self._empty_drives_label.setText(self._tr.t("no_drives_found"))
        self._trim_title.setText(self._tr.t("ssd_trim_warning_title"))
        self._trim_body.setText(self._tr.t("ssd_trim_warning_body"))
        self._step2_title.setText(self._tr.t("step2_title"))
        self._step2_sub.setText(self._tr.t("step2_subtitle"))
        if self._last_results_count > 0:
            self._last_results_btn.setText(self._tr.t("btn_view_last_results", count=self._last_results_count))
        for card in self._drive_cards:
            card.retranslate()
        self._all_card.retranslate()
        for card in self._type_cards.values():
            card.retranslate()
        self._update_cta_state()
