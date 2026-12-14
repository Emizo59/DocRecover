"""Background QThread workers for responsive, non-blocking GUI operations."""

from __future__ import annotations

import threading
import time
from typing import Optional

from PySide6.QtCore import QThread, Signal

from docrecover.config import APP_VERSION, DEFAULT_GITHUB_REPO
from docrecover.engine.drives import list_drives
from docrecover.engine.previewer import DocumentPreview, generate_preview
from docrecover.engine.recovery import recover_files
from docrecover.engine.scanner import run_scan
from docrecover.engine.updater import UpdateInfo, check_for_updates, download_update
from docrecover.models import DriveInfo, RecoveredFile, RecoveryReport, ScanConfig, ScanProgress, ScanSummary


class DriveListWorker(QThread):
    """Enumerate Windows drives without blocking the UI thread."""

    drives_loaded = Signal(object)  # list[DriveInfo]

    def run(self) -> None:
        try:
            drives = list_drives()
        except Exception:
            drives = []
        self.drives_loaded.emit(drives)


class ScanWorker(QThread):
    """Run multi-stage document scan in background with real progress & safe cancel."""

    progress_updated = Signal(object)  # ScanProgress
    file_found = Signal(object)  # RecoveredFile
    scan_finished = Signal(object)  # ScanSummary

    def __init__(self, config: ScanConfig, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self._cancel_event = threading.Event()
        self._last_emit = 0.0

    def cancel(self) -> None:
        self._cancel_event.set()

    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def run(self) -> None:
        def on_progress(prog: ScanProgress) -> None:
            now = time.monotonic()
            # Throttle frequent signals while always emitting stage boundaries & completion
            if (
                prog.percent is None
                or prog.percent >= 100.0
                or (now - self._last_emit) >= 0.08
            ):
                self._last_emit = now
                self.progress_updated.emit(prog)

        def on_found(item: RecoveredFile) -> None:
            self.file_found.emit(item)

        summary = run_scan(
            config=self.config,
            cancel_check=self._cancel_event.is_set,
            progress_cb=on_progress,
            on_found=on_found,
        )
        self.scan_finished.emit(summary)


class PreviewWorker(QThread):
    """Generate an in-memory document preview asynchronously."""

    preview_ready = Signal(object)  # DocumentPreview

    def __init__(self, candidate: RecoveredFile, slide_label_template: str, parent=None) -> None:
        super().__init__(parent)
        self.candidate = candidate
        self.slide_label_template = slide_label_template

    def run(self) -> None:
        result = generate_preview(self.candidate, slide_label_template=self.slide_label_template)
        self.preview_ready.emit(result)


class RecoveryWorker(QThread):
    """Copy/recover selected files safely to destination folder in background."""

    progress_updated = Signal(int, int, str)  # current, total, filename
    recovery_finished = Signal(object)  # RecoveryReport

    def __init__(
        self,
        candidates: list[RecoveredFile],
        destination_dir: str,
        overwrite_existing: bool = False,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.candidates = candidates
        self.destination_dir = destination_dir
        self.overwrite_existing = overwrite_existing
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        def on_prog(curr: int, total: int, fname: str) -> None:
            self.progress_updated.emit(curr, total, fname)

        report = recover_files(
            candidates=self.candidates,
            destination_dir=self.destination_dir,
            cancel_check=self._cancel_event.is_set,
            progress_cb=on_prog,
            overwrite_existing=self.overwrite_existing,
        )
        self.recovery_finished.emit(report)


class UpdateCheckWorker(QThread):
    """Check GitHub Releases in the background without freezing the GUI."""

    check_finished = Signal(object, bool)  # (UpdateInfo, is_manual)

    def __init__(
        self,
        is_manual: bool = False,
        current_version: str = APP_VERSION,
        repo: str = DEFAULT_GITHUB_REPO,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.is_manual = is_manual
        self.current_version = current_version
        self.repo = repo

    def run(self) -> None:
        info = check_for_updates(current_version=self.current_version, repo=self.repo)
        self.check_finished.emit(info, self.is_manual)


class UpdateDownloadWorker(QThread):
    """Download and SHA-256 verify a GitHub Release package in the background."""

    progress_updated = Signal(object, object)  # (downloaded_bytes, total_bytes)
    download_succeeded = Signal(str)  # saved file path
    download_failed = Signal(str)  # error message

    def __init__(self, info: UpdateInfo, parent=None) -> None:
        super().__init__(parent)
        self.info = info
        self._cancel_event = threading.Event()
        self._last_emit = 0.0

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        def on_prog(done: int, total: int) -> None:
            now = time.monotonic()
            if done == 0 or (total > 0 and done >= total) or (now - self._last_emit) >= 0.08:
                self._last_emit = now
                self.progress_updated.emit(done, total)

        try:
            saved = download_update(
                self.info,
                progress_cb=on_prog,
                cancel_check=self._cancel_event.is_set,
            )
            self.download_succeeded.emit(str(saved))
        except InterruptedError:
            self.download_failed.emit("__cancelled__")
        except Exception as exc:
            self.download_failed.emit(str(exc))
