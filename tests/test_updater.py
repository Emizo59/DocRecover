"""Automated tests for the GitHub Releases auto-update engine, SHA-256 verification, Zip-Slip protection, and GUI banner/dialog."""

from __future__ import annotations

import hashlib
import http.server
import json
import threading
import zipfile
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from docrecover.engine.updater import (
    UpdateInfo,
    check_for_updates,
    download_update,
    is_newer_version,
    parse_github_release_payload,
    parse_sha256_text,
    parse_version,
    stage_update_archive,
)
from docrecover.settings import AppSettings
from docrecover.ui.main_window import MainWindow
from docrecover.ui.widgets.update_dialog import UpdateDialog


def test_semantic_version_comparison() -> None:
    assert is_newer_version("1.1.0", "1.0.0") is True
    assert is_newer_version("v2.0.0", "1.9.9") is True
    assert is_newer_version("1.0.1", "1.0.0") is True
    assert is_newer_version("1.0.0", "1.0.0") is False
    assert is_newer_version("0.9.9", "1.0.0") is False
    assert is_newer_version("1.1.0", "1.1.0-beta.1") is True
    assert parse_version("v1.2.3")[:3] == (1, 2, 3)


def test_parse_github_release_payload_selects_windows_zip_and_sha() -> None:
    payload = {
        "tag_name": "v1.2.0",
        "name": "DocRecover v1.2.0",
        "body": "- Faster NTFS scanning\n- Improved PDF preview",
        "html_url": "https://github.com/demo/DocRecover/releases/tag/v1.2.0",
        "assets": [
            {
                "name": "source-notes.txt",
                "size": 120,
                "browser_download_url": "https://example.invalid/source-notes.txt",
            },
            {
                "name": "DocRecover-v1.2.0-win64.zip",
                "size": 45_000_000,
                "browser_download_url": "https://example.invalid/DocRecover-v1.2.0-win64.zip",
            },
            {
                "name": "SHA256SUMS.txt",
                "size": 96,
                "browser_download_url": "https://example.invalid/SHA256SUMS.txt",
            },
        ],
    }
    info = parse_github_release_payload(payload, current_version="1.0.0")
    assert info.has_update is True
    assert info.latest_version == "1.2.0"
    assert info.asset_name == "DocRecover-v1.2.0-win64.zip"
    assert info.sha256_url.endswith("SHA256SUMS.txt")
    assert "Faster NTFS scanning" in info.release_notes


def test_parse_sha256_text() -> None:
    digest = "a" * 64
    text = f"{digest}  DocRecover-v1.2.0-win64.zip\n"
    assert parse_sha256_text(text, "DocRecover-v1.2.0-win64.zip") == digest


def test_end_to_end_check_download_verify_and_stage(tmp_path: Path) -> None:
    # Build a fake release ZIP containing DocRecover/DocRecover.exe
    zip_path = tmp_path / "server" / "DocRecover-v1.5.0-win64.zip"
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("DocRecover/DocRecover.exe", b"MZ_FAKE_NEW_VERSION_1_5_0")
        zf.writestr("DocRecover/readme.txt", b"Updated!")

    zip_bytes = zip_path.read_bytes()
    sha_hex = hashlib.sha256(zip_bytes).hexdigest()
    sha_bytes = f"{sha_hex}  DocRecover-v1.5.0-win64.zip\n".encode("utf-8")

    # Local mock HTTP server mimicking GitHub Releases API + assets
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_GET(self):
            base = f"http://127.0.0.1:{self.server.server_port}"
            if self.path == "/repos/demo/DocRecover/releases/latest":
                body = json.dumps(
                    {
                        "tag_name": "v1.5.0",
                        "name": "DocRecover v1.5.0",
                        "body": "Major speed boost!",
                        "html_url": f"{base}/release",
                        "assets": [
                            {
                                "name": "DocRecover-v1.5.0-win64.zip",
                                "size": len(zip_bytes),
                                "browser_download_url": f"{base}/dl/DocRecover-v1.5.0-win64.zip",
                            },
                            {
                                "name": "SHA256SUMS.txt",
                                "size": len(sha_bytes),
                                "browser_download_url": f"{base}/dl/SHA256SUMS.txt",
                            },
                        ],
                    }
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/dl/DocRecover-v1.5.0-win64.zip":
                self.send_response(200)
                self.send_header("Content-Length", str(len(zip_bytes)))
                self.end_headers()
                self.wfile.write(zip_bytes)
            elif self.path == "/dl/SHA256SUMS.txt":
                self.send_response(200)
                self.send_header("Content-Length", str(len(sha_bytes)))
                self.end_headers()
                self.wfile.write(sha_bytes)
            elif self.path == "/dl/BAD_SHA.txt":
                bad = (("0" * 64) + "  DocRecover-v1.5.0-win64.zip\n").encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Length", str(len(bad)))
                self.end_headers()
                self.wfile.write(bad)
            else:
                self.send_response(404)
                self.end_headers()

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_port
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        api = f"http://127.0.0.1:{port}"
        info = check_for_updates(current_version="1.0.0", repo="demo/DocRecover", api_base=api)
        assert info.has_update is True
        assert info.latest_version == "1.5.0"

        progress_calls: list[tuple[int, int]] = []
        dl_dir = tmp_path / "client_dl"
        saved = download_update(info, dest_dir=dl_dir, progress_cb=lambda d, tot: progress_calls.append((d, tot)))
        assert saved.exists()
        assert progress_calls[-1] == (len(zip_bytes), len(zip_bytes))

        # Stage archive and verify payload folder contains DocRecover.exe
        payload_dir = stage_update_archive(saved, staging_root=tmp_path / "staged")
        assert (payload_dir / "DocRecover.exe").read_bytes() == b"MZ_FAKE_NEW_VERSION_1_5_0"

        # Verify tampered SHA-256 checksum is REJECTED
        tampered = UpdateInfo(
            current_version="1.0.0",
            latest_version="1.5.0",
            has_update=True,
            download_url=f"{api}/dl/DocRecover-v1.5.0-win64.zip",
            asset_name="DocRecover-v1.5.0-win64.zip",
            asset_size=len(zip_bytes),
            sha256_url=f"{api}/dl/BAD_SHA.txt",
        )
        with pytest.raises(ValueError, match="SHA-256"):
            download_update(tampered, dest_dir=tmp_path / "client_bad")
    finally:
        srv.shutdown()
        srv.server_close()


def test_stage_update_blocks_zip_slip(tmp_path: Path) -> None:
    evil_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../../escaped.txt", b"malicious")
    with pytest.raises(ValueError, match="Unsafe path"):
        stage_update_archive(evil_zip, staging_root=tmp_path / "staged_evil")


def test_gui_update_banner_and_dialog_bilingual_rtl() -> None:
    app = QApplication.instance() or QApplication([])
    win = MainWindow(
        settings=AppSettings(language="en", theme="light"),
        load_drives_sync=True,
        enable_startup_update_check=False,
    )
    try:
        info = UpdateInfo(
            current_version="1.0.0",
            latest_version="1.2.0",
            has_update=True,
            release_name="DocRecover v1.2.0",
            release_notes="- Improved Arabic RTL\n- Faster scanning",
            download_url="https://example.invalid/DocRecover-v1.2.0-win64.zip",
            asset_name="DocRecover-v1.2.0-win64.zip",
            asset_size=25 * 1024 * 1024,
        )
        assert win._update_banner.isHidden()
        win.show_available_update(info, open_dialog=False)
        app.processEvents()
        assert not win._update_banner.isHidden()
        assert "v1.2.0" in win._update_banner_label.text()

        # Switch to Arabic RTL and verify update banner translates cleanly
        win.set_language("ar")
        app.processEvents()
        assert win.layoutDirection() == Qt.LayoutDirection.RightToLeft
        assert "إصدار جديد" in win._update_banner_label.text()

        dlg = UpdateDialog(info, win._tr, win._palette, win)
        assert dlg.layoutDirection() == Qt.LayoutDirection.RightToLeft
        assert "تحديث" in dlg.windowTitle()
        dlg.close()
    finally:
        win.close()
