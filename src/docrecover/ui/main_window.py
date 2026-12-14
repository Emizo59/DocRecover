"""Main desktop window coordinating the 5-step document recovery workflow, EN/AR RTL, and Light/Dark themes."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from docrecover.config import APP_VERSION
from docrecover.elevation import is_admin, relaunch_as_admin
from docrecover.engine.drives import drive_info_from_image, list_drives
from docrecover.engine.updater import UpdateInfo
from docrecover.i18n import Translator, ltr_isolate
from docrecover.models import (
    ALL_CATEGORIES,
    DriveInfo,
    FileCategory,
    RecoveredFile,
    RecoveryReport,
    ScanConfig,
    ScanProgress,
    ScanSummary,
)
from docrecover.settings import AppSettings, load_settings, save_settings
from docrecover.ui.icons import app_logo_icon, app_logo_pixmap, ui_glyph_icon
from docrecover.ui.theme import ThemePalette, build_stylesheet, get_palette
from docrecover.ui.widgets.advanced_dialog import AdvancedDialog
from docrecover.ui.widgets.home_view import HomeView
from docrecover.ui.widgets.preview_dialog import PreviewDialog
from docrecover.ui.widgets.recover_view import RecoverView
from docrecover.ui.widgets.results_view import ResultsView
from docrecover.ui.widgets.scan_view import ScanView
from docrecover.ui.widgets.stepper import WorkflowStepper
from docrecover.ui.widgets.update_dialog import UpdateDialog
from docrecover.ui.workers import DriveListWorker, RecoveryWorker, ScanWorker, UpdateCheckWorker

PAGE_HOME = 0
PAGE_SCAN = 1
PAGE_RESULTS = 2
PAGE_RECOVER = 3


class MainWindow(QMainWindow):
    """DocRecover main application window."""

    def __init__(
        self,
        settings: Optional[AppSettings] = None,
        auto_drive: str = "",
        auto_types: Optional[tuple[FileCategory, ...]] = None,
        auto_query: str = "",
        auto_start: bool = False,
        auto_deep: bool = False,
        load_drives_sync: bool = False,
        enable_startup_update_check: bool = True,
    ) -> None:
        super().__init__()
        self._settings = settings or load_settings()
        self._tr = Translator(self._settings.language)
        self._palette: ThemePalette = get_palette(self._settings.theme)
        self._elevated = is_admin()

        self._drives: list[DriveInfo] = []
        self._last_scan_drive: Optional[DriveInfo] = None
        self._last_scan_categories: tuple[FileCategory, ...] = ALL_CATEGORIES
        self._last_scan_query: str = ""
        self._last_scan_files: list[RecoveredFile] = []

        self._drive_worker: Optional[DriveListWorker] = None
        self._scan_worker: Optional[ScanWorker] = None
        self._recovery_worker: Optional[RecoveryWorker] = None
        self._update_worker: Optional[UpdateCheckWorker] = None
        self._available_update: Optional[UpdateInfo] = None

        self._live_found_total = 0
        self._live_found_by_cat: dict[FileCategory, int] = {c: 0 for c in ALL_CATEGORIES}

        self._auto_drive = auto_drive
        self._auto_types = auto_types
        self._auto_query = auto_query
        self._auto_start = auto_start
        self._auto_deep = auto_deep

        self.setWindowIcon(app_logo_icon())
        self.resize(1180, 820)
        self.setMinimumSize(920, 620)

        self._build_ui()
        self._apply_language_direction()
        self._apply_theme()
        self._retranslate_all()

        if load_drives_sync:
            self._on_drives_loaded(list_drives())
        else:
            QTimer.singleShot(0, self.refresh_drives)

        if enable_startup_update_check and self._settings.auto_check_updates:
            QTimer.singleShot(2000, lambda: self.check_for_updates(manual=False))

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # --- Top Header Bar ---
        header = QFrame()
        header.setObjectName("TopHeader")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(22, 12, 22, 12)
        hl.setSpacing(12)

        logo_lbl = QLabel()
        logo_lbl.setPixmap(app_logo_pixmap(34))
        logo_lbl.setFixedSize(34, 34)
        hl.addWidget(logo_lbl)

        brand_col = QVBoxLayout()
        brand_col.setSpacing(0)
        self._brand_name = QLabel()
        self._brand_name.setStyleSheet("font-size: 16px; font-weight: 800;")
        self._brand_sub = QLabel()
        self._brand_sub.setObjectName("MutedLabel")
        brand_col.addWidget(self._brand_name)
        brand_col.addWidget(self._brand_sub)
        hl.addLayout(brand_col)

        hl.addStretch(1)

        # Admin status / 1-click elevation pill
        self._admin_btn = QPushButton()
        self._admin_btn.setObjectName("AdminPillActive" if self._elevated else "AdminPillLimited")
        self._admin_btn.setCursor(
            Qt.CursorShape.ArrowCursor if self._elevated else Qt.CursorShape.PointingHandCursor
        )
        self._admin_btn.clicked.connect(self._on_admin_pill_clicked)
        hl.addWidget(self._admin_btn)

        # Language switcher (EN <-> AR)
        self._lang_btn = QPushButton()
        self._lang_btn.setObjectName("HeaderPill")
        self._lang_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._lang_btn.clicked.connect(self.toggle_language)
        hl.addWidget(self._lang_btn)

        # Theme switcher (Light <-> Dark)
        self._theme_btn = QPushButton()
        self._theme_btn.setObjectName("HeaderPill")
        self._theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._theme_btn.clicked.connect(self.toggle_theme)
        hl.addWidget(self._theme_btn)

        # Optional Advanced Settings button (discreet, never required)
        self._adv_btn = QPushButton()
        self._adv_btn.setObjectName("HeaderPill")
        self._adv_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._adv_btn.clicked.connect(self._open_advanced_dialog)
        hl.addWidget(self._adv_btn)

        root.addWidget(header)

        # --- 5-Step Guided Stepper ---
        self.stepper = WorkflowStepper(self._tr, self._palette)
        self.stepper.step_clicked.connect(self._on_step_clicked)
        root.addWidget(self.stepper)

        # --- Non-intrusive Automatic Update Banner (hidden unless a newer release exists) ---
        self._update_banner = QFrame()
        self._update_banner.setObjectName("BannerInfo")
        ub_layout = QHBoxLayout(self._update_banner)
        ub_layout.setContentsMargins(20, 8, 20, 8)
        ub_layout.setSpacing(12)
        self._update_banner_label = QLabel()
        self._update_banner_label.setWordWrap(True)
        self._update_banner_btn = QPushButton()
        self._update_banner_btn.setObjectName("PrimaryButton")
        self._update_banner_btn.setStyleSheet("padding: 6px 16px; font-size: 12px; min-height: 18px;")
        self._update_banner_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._update_banner_btn.clicked.connect(self._open_update_dialog)
        self._update_dismiss_btn = QPushButton()
        self._update_dismiss_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._update_dismiss_btn.clicked.connect(lambda: self._update_banner.setVisible(False))
        ub_layout.addWidget(self._update_banner_label, 1)
        ub_layout.addWidget(self._update_banner_btn)
        ub_layout.addWidget(self._update_dismiss_btn)
        self._update_banner.setVisible(False)
        root.addWidget(self._update_banner)

        # --- Stacked Views ---
        self.stack = QStackedWidget()

        self.home_view = HomeView(self._tr, self._palette)
        self.home_view.refresh_drives_requested.connect(self.refresh_drives)
        self.home_view.start_scan_requested.connect(self._on_start_scan_requested)
        self.home_view.view_last_results_requested.connect(self._go_to_results)
        self.home_view.selection_changed.connect(self._on_home_selection_changed)

        self.scan_view = ScanView(self._tr, self._palette)
        self.scan_view.cancel_requested.connect(self._on_cancel_scan)

        self.results_view = ResultsView(self._tr, self._palette)
        self.results_view.preview_requested.connect(self._open_preview_dialog)
        self.results_view.recover_requested.connect(self._go_to_recover)
        self.results_view.new_scan_requested.connect(self._go_to_home)
        self.results_view.deep_scan_requested.connect(self._run_deep_scan_from_results)
        self.results_view.elevate_requested.connect(self._prompt_or_elevate_now)

        self.recover_view = RecoverView(self._tr, self._palette)
        self.recover_view.start_recovery_requested.connect(self._start_recovery)
        self.recover_view.cancel_recovery_requested.connect(self._cancel_recovery)
        self.recover_view.back_to_results_requested.connect(self._go_to_results)
        self.recover_view.new_scan_requested.connect(self._go_to_home)

        self.stack.addWidget(self.home_view)
        self.stack.addWidget(self.scan_view)
        self.stack.addWidget(self.results_view)
        self.stack.addWidget(self.recover_view)

        root.addWidget(self.stack, 1)

    # ------------------------------------------------------------------ Language & Theme
    def toggle_language(self) -> None:
        new_lang = "ar" if self._tr.lang == "en" else "en"
        self.set_language(new_lang)

    def set_language(self, lang: str) -> None:
        if lang not in ("en", "ar"):
            return
        self._tr.set_lang(lang)
        self._settings.language = lang
        save_settings(self._settings)
        self._apply_language_direction()
        self._retranslate_all()

    def _apply_language_direction(self) -> None:
        direction = Qt.LayoutDirection.RightToLeft if self._tr.is_rtl else Qt.LayoutDirection.LeftToRight
        app = QApplication.instance()
        if app is not None:
            app.setLayoutDirection(direction)
        self.setLayoutDirection(direction)

    def toggle_theme(self) -> None:
        new_theme = "dark" if self._palette.is_dark else "light"
        self.set_theme(new_theme)

    def set_theme(self, theme_name: str) -> None:
        self._palette = get_palette(theme_name)
        self._settings.theme = self._palette.name
        save_settings(self._settings)
        self._apply_theme()
        self._retranslate_all()

    def _apply_theme(self) -> None:
        p = self._palette
        qss = build_stylesheet(p)
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(qss)
        self.setStyleSheet(qss)

        self._lang_btn.setIcon(ui_glyph_icon("globe", p.text_primary, 16))
        self._theme_btn.setIcon(ui_glyph_icon("sun" if p.is_dark else "moon", p.text_primary, 16))
        self._adv_btn.setIcon(ui_glyph_icon("gear", p.text_primary, 16))
        self._admin_btn.setIcon(
            ui_glyph_icon("shield", p.success_fg if self._elevated else p.warning_fg, 15)
        )
        self._update_banner_label.setStyleSheet(f"color: {p.info_fg}; font-weight: 700; font-size: 13px;")

        self.stepper.apply_theme(p)
        self.home_view.apply_theme(p)
        self.scan_view.apply_theme(p)
        self.results_view.apply_theme(p)
        self.recover_view.apply_theme(p)

    def _retranslate_all(self) -> None:
        self.setWindowTitle(self._tr.t("app_title"))
        self._brand_name.setText(self._tr.t("app_name"))
        self._brand_sub.setText(self._tr.t("app_subtitle"))

        if self._elevated:
            self._admin_btn.setText(self._tr.t("admin_badge_active"))
            self._admin_btn.setToolTip("")
        else:
            self._admin_btn.setText(self._tr.t("admin_badge_limited"))
            self._admin_btn.setToolTip(self._tr.t("admin_badge_limited_tooltip"))

        self._lang_btn.setText(self._tr.t("lang_switch_label"))
        self._lang_btn.setToolTip(self._tr.t("lang_tooltip"))

        if self._palette.is_dark:
            self._theme_btn.setText(self._tr.t("theme_light"))
            self._theme_btn.setToolTip(self._tr.t("theme_tooltip_to_light"))
        else:
            self._theme_btn.setText(self._tr.t("theme_dark"))
            self._theme_btn.setToolTip(self._tr.t("theme_tooltip_to_dark"))

        self._adv_btn.setText(self._tr.t("btn_advanced"))
        self._adv_btn.setToolTip(self._tr.t("btn_advanced_tooltip"))

        if self._available_update:
            self._update_banner_label.setText(
                self._tr.t("update_banner_text", version=self._available_update.latest_version)
            )
        self._update_banner_btn.setText(self._tr.t("update_btn_now"))
        self._update_dismiss_btn.setText(self._tr.t("update_btn_later"))

        self.stepper.retranslate()
        self.home_view.retranslate()
        self.scan_view.retranslate()
        self.results_view.retranslate()
        self.recover_view.retranslate()

    # ------------------------------------------------------------------ Drives
    def refresh_drives(self) -> None:
        if self._drive_worker and self._drive_worker.isRunning():
            return
        self._drive_worker = DriveListWorker(self)
        self._drive_worker.drives_loaded.connect(self._on_drives_loaded)
        self._drive_worker.start()

    def _on_drives_loaded(self, drives: list[DriveInfo]) -> None:
        # Keep any manually loaded disk image entry if present
        existing_images = [d for d in self._drives if d.is_image_file]
        self._drives = list(drives) + existing_images
        self.home_view.set_drives(self._drives, preserve_selection=True)

        # Handle UAC relaunch autostart arguments if provided
        if self._auto_query:
            self.home_view.set_filename_query(self._auto_query)
            self._auto_query = ""
        if self._auto_types:
            self.home_view.set_selected_categories(self._auto_types)
            self._auto_types = None
        if self._auto_drive:
            drv_arg = self._auto_drive
            self._auto_drive = ""
            selected = self.home_view.select_drive_by_letter(drv_arg) or self.home_view.select_drive_by_path(drv_arg)
            if selected and self._auto_start:
                self._auto_start = False
                drv = self.home_view.selected_drive()
                cats = self.home_view.selected_categories()
                if drv and cats:
                    self._begin_scan(
                        ScanConfig(
                            drive=drv,
                            categories=cats,
                            filename_query=self.home_view.filename_query(),
                            deep_scan=self._auto_deep or self._settings.deep_scan_default,
                            include_invalid=self._settings.include_invalid,
                            max_carve_size_mb=self._settings.max_carve_size_mb,
                        )
                    )

    # ------------------------------------------------------------------ Navigation & Stepper
    def _max_reachable_step(self) -> int:
        if self._last_scan_files:
            if self.results_view.selected_files():
                return 5
            return 4
        return 2

    def _on_home_selection_changed(self, has_drive: bool, _has_types: bool) -> None:
        if self.stack.currentIndex() == PAGE_HOME:
            self.stepper.set_state(2 if has_drive else 1, self._max_reachable_step())

    def _on_step_clicked(self, step: int) -> None:
        # Don't allow jumping away while actively scanning or writing files
        if self._scan_worker and self._scan_worker.isRunning():
            return
        if self._recovery_worker and self._recovery_worker.isRunning():
            return

        if step in (1, 2):
            self._go_to_home()
        elif step == 4 and self._last_scan_drive is not None:
            self._go_to_results()
        elif step == 5 and self.results_view.selected_files():
            self._go_to_recover(self.results_view.selected_files())

    def _go_to_home(self) -> None:
        self.stack.setCurrentIndex(PAGE_HOME)
        cur = 2 if self.home_view.selected_drive() else 1
        self.stepper.set_state(cur, self._max_reachable_step())

    def _go_to_results(self) -> None:
        self.stack.setCurrentIndex(PAGE_RESULTS)
        self.stepper.set_state(4, self._max_reachable_step())

    def _go_to_recover(self, selected: list[RecoveredFile]) -> None:
        if not selected or not self._last_scan_drive:
            return
        self.recover_view.prepare_recovery(self._last_scan_drive, selected, self._drives)
        self.stack.setCurrentIndex(PAGE_RECOVER)
        self.stepper.set_state(5, 5)

    # ------------------------------------------------------------------ Elevation
    def _on_admin_pill_clicked(self) -> None:
        if not self._elevated:
            self._prompt_or_elevate_now()

    def _prompt_or_elevate_now(self) -> None:
        args: list[str] = []
        drv = self.home_view.selected_drive() or self._last_scan_drive
        if drv and not drv.is_image_file:
            args.extend(["--drive", drv.drive_letter])
        cats = self.home_view.selected_categories()
        if cats:
            args.extend(["--types", ",".join(c.value for c in cats)])
        q = self.home_view.filename_query() or self._last_scan_query
        if q:
            args.extend(["--query", q])
        if relaunch_as_admin(args):
            self.close()
        else:
            QMessageBox.information(
                self,
                self._tr.t("err_title"),
                self._tr.t("admin_elevation_declined"),
            )

    # ------------------------------------------------------------------ Scanning (Step 3)
    def _on_start_scan_requested(
        self,
        drive: DriveInfo,
        categories: tuple[FileCategory, ...],
        filename_query: str = "",
    ) -> None:
        recycle_only = False
        if not drive.is_image_file and not self._elevated:
            drv_disp = f"{drive.volume_name or self._tr.t('drive_default_name')} ({drive.drive_letter})"
            if self._tr.is_rtl:
                drv_disp = f"{drive.volume_name or self._tr.t('drive_default_name')} {ltr_isolate('(' + drive.drive_letter + ')')}"

            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Information)
            box.setWindowTitle(self._tr.t("admin_prompt_title"))
            box.setText(self._tr.t("admin_prompt_body", drive=drv_disp))
            box.setLayoutDirection(Qt.LayoutDirection.RightToLeft if self._tr.is_rtl else Qt.LayoutDirection.LeftToRight)

            grant_btn = box.addButton(self._tr.t("admin_prompt_grant"), QMessageBox.ButtonRole.AcceptRole)
            quick_btn = box.addButton(self._tr.t("admin_prompt_quick"), QMessageBox.ButtonRole.ActionRole)
            cancel_btn = box.addButton(self._tr.t("admin_prompt_cancel"), QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(grant_btn)
            box.exec()

            clicked = box.clickedButton()
            if clicked == cancel_btn or clicked is None:
                return
            if clicked == grant_btn:
                args = [
                    "--drive",
                    drive.drive_letter,
                    "--types",
                    ",".join(c.value for c in categories),
                    "--autostart",
                ]
                if filename_query:
                    args.extend(["--query", filename_query])
                if self._settings.deep_scan_default:
                    args.append("--deep")
                if relaunch_as_admin(args):
                    self.close()
                    return
                QMessageBox.information(
                    self,
                    self._tr.t("err_title"),
                    self._tr.t("admin_elevation_declined"),
                )
                return
            if clicked == quick_btn:
                recycle_only = True

        config = ScanConfig(
            drive=drive,
            categories=categories,
            filename_query=filename_query,
            deep_scan=self._settings.deep_scan_default and not recycle_only,
            include_invalid=self._settings.include_invalid,
            max_carve_size_mb=self._settings.max_carve_size_mb,
            recycle_bin_only=recycle_only,
        )
        self._begin_scan(config)

    def _run_deep_scan_from_results(self) -> None:
        if not self._last_scan_drive:
            return
        if not self._last_scan_drive.is_image_file and not self._elevated:
            args = [
                "--drive",
                self._last_scan_drive.drive_letter,
                "--types",
                ",".join(c.value for c in self._last_scan_categories),
                "--autostart",
                "--deep",
            ]
            if self._last_scan_query:
                args.extend(["--query", self._last_scan_query])
            if relaunch_as_admin(args):
                self.close()
            return

        config = ScanConfig(
            drive=self._last_scan_drive,
            categories=self._last_scan_categories,
            filename_query=self._last_scan_query,
            deep_scan=True,
            include_invalid=self._settings.include_invalid,
            max_carve_size_mb=self._settings.max_carve_size_mb,
        )
        self._begin_scan(config)

    def _begin_scan(self, config: ScanConfig) -> None:
        self._last_scan_drive = config.drive
        self._last_scan_categories = config.categories
        self._last_scan_query = config.filename_query
        self._live_found_total = 0
        self._live_found_by_cat = {c: 0 for c in ALL_CATEGORIES}

        self.scan_view.start_session(config.drive)
        self.stack.setCurrentIndex(PAGE_SCAN)
        self.stepper.set_state(3, 3)

        self._scan_worker = ScanWorker(config, self)
        self._scan_worker.progress_updated.connect(self.scan_view.update_progress)
        self._scan_worker.file_found.connect(self._on_scan_file_found_live)
        self._scan_worker.scan_finished.connect(self._on_scan_finished)
        self._scan_worker.start()

    def _on_scan_file_found_live(self, item: RecoveredFile) -> None:
        self._live_found_total += 1
        self._live_found_by_cat[item.category] = self._live_found_by_cat.get(item.category, 0) + 1
        self.scan_view.increment_found_live(
            item.category,
            self._live_found_total,
            self._live_found_by_cat[item.category],
        )

    def _on_cancel_scan(self) -> None:
        if self._scan_worker and self._scan_worker.isRunning():
            self._scan_worker.cancel()

    def _on_scan_finished(self, summary: ScanSummary) -> None:
        self.scan_view.stop_timer()
        self._last_scan_files = list(summary.files)
        self.home_view.set_last_results_count(len(self._last_scan_files))

        if summary.error_key:
            drv_str = self._last_scan_drive.drive_letter if self._last_scan_drive else ""
            QMessageBox.warning(
                self,
                self._tr.t("err_title"),
                self._tr.t(summary.error_key, drive=drv_str, detail=summary.error_detail),
            )

        if summary.cancelled and not summary.files:
            QMessageBox.information(
                self,
                self._tr.t("scan_cancelled_title"),
                self._tr.t("scan_cancelled_no_files"),
            )
            self._go_to_home()
            return

        assert self._last_scan_drive is not None
        self.results_view.set_results(
            drive=self._last_scan_drive,
            files=self._last_scan_files,
            limited_notice=summary.limited_permissions_notice,
            deep_scan_ran=summary.deep_scan_ran,
            filename_query=summary.filename_query,
        )
        self._go_to_results()

        if summary.cancelled and summary.files:
            QMessageBox.information(
                self,
                self._tr.t("scan_cancelled_title"),
                self._tr.t("scan_cancelled_with_files", count=len(summary.files)),
            )

    # ------------------------------------------------------------------ Preview (Step 4)
    def _open_preview_dialog(self, candidate: RecoveredFile) -> None:
        dlg = PreviewDialog(
            candidate=candidate,
            is_selected=self.results_view.is_file_selected(candidate.candidate_id),
            translator=self._tr,
            palette=self._palette,
            parent=self,
        )
        dlg.selection_toggled.connect(self.results_view.set_file_selected)
        dlg.exec()

    # ------------------------------------------------------------------ Recovery (Step 5)
    def _start_recovery(self, selected: list[RecoveredFile], dest_dir: str, overwrite_existing: bool = False) -> None:
        self.recover_view.show_progress(len(selected))
        self._recovery_worker = RecoveryWorker(
            selected,
            dest_dir,
            overwrite_existing=overwrite_existing,
            parent=self,
        )
        self._recovery_worker.progress_updated.connect(self.recover_view.update_progress)
        self._recovery_worker.recovery_finished.connect(self._on_recovery_finished)
        self._recovery_worker.start()

    def _cancel_recovery(self) -> None:
        if self._recovery_worker and self._recovery_worker.isRunning():
            self._recovery_worker.cancel()

    def _on_recovery_finished(self, report: RecoveryReport) -> None:
        self.recover_view.show_report(report)

    # ------------------------------------------------------------------ Optional Advanced Settings & Auto-Updates
    def _open_advanced_dialog(self) -> None:
        dlg = AdvancedDialog(self._settings, self._tr, self._palette, self)
        dlg.image_selected.connect(self._on_disk_image_selected)
        dlg.elevate_requested.connect(self._prompt_or_elevate_now)
        dlg.check_updates_requested.connect(lambda: self.check_for_updates(manual=True))
        if dlg.exec():
            save_settings(self._settings)

    def check_for_updates(self, manual: bool = False) -> None:
        if self._update_worker and self._update_worker.isRunning():
            return
        self._update_worker = UpdateCheckWorker(is_manual=manual, parent=self)
        self._update_worker.check_finished.connect(self._on_update_check_finished)
        self._update_worker.start()

    def _on_update_check_finished(self, info: UpdateInfo, is_manual: bool) -> None:
        if info.error_key:
            if is_manual:
                QMessageBox.information(
                    self,
                    self._tr.t("update_dialog_title"),
                    self._tr.t(info.error_key),
                )
            return

        if info.has_update:
            if not is_manual and self._settings.skipped_version == info.latest_version:
                return
            self.show_available_update(info, open_dialog=is_manual)
        elif is_manual:
            QMessageBox.information(
                self,
                self._tr.t("update_up_to_date_title"),
                self._tr.t("update_up_to_date_body", version=APP_VERSION),
            )

    def show_available_update(self, info: UpdateInfo, open_dialog: bool = False) -> None:
        """Display the update banner and optionally open the Update Dialog immediately."""
        self._available_update = info
        self._update_banner_label.setText(
            self._tr.t("update_banner_text", version=info.latest_version)
        )
        self._update_banner.setVisible(True)
        if open_dialog:
            self._open_update_dialog()

    def _open_update_dialog(self) -> None:
        if not self._available_update:
            return
        if (self._scan_worker and self._scan_worker.isRunning()) or (
            self._recovery_worker and self._recovery_worker.isRunning()
        ):
            QMessageBox.information(
                self,
                self._tr.t("update_dialog_title"),
                self._tr.t("update_busy_warning"),
            )
            return

        dlg = UpdateDialog(self._available_update, self._tr, self._palette, self)
        dlg.skip_version_requested.connect(self._on_skip_update_version)
        dlg.restart_to_apply_requested.connect(self.close)
        dlg.exec()

    def _on_skip_update_version(self, version: str) -> None:
        self._settings.skipped_version = version
        save_settings(self._settings)
        self._update_banner.setVisible(False)

    def _on_disk_image_selected(self, image_path: str) -> None:
        img_drive = drive_info_from_image(image_path)
        self._drives = [d for d in self._drives if not d.is_image_file] + [img_drive]
        self.home_view.add_or_select_image_drive(img_drive)
        self._go_to_home()

    def closeEvent(self, event) -> None:
        if self._scan_worker and self._scan_worker.isRunning():
            self._scan_worker.cancel()
            self._scan_worker.wait(2500)
        if self._recovery_worker and self._recovery_worker.isRunning():
            self._recovery_worker.cancel()
            self._recovery_worker.wait(2500)
        if self._drive_worker and self._drive_worker.isRunning():
            self._drive_worker.wait(1500)
        if self._update_worker and self._update_worker.isRunning():
            self._update_worker.wait(1500)
        super().closeEvent(event)
