"""Automatic update engine powered by GitHub Releases with SHA-256 verification and silent Windows self-update."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from docrecover.config import (
    APP_NAME,
    APP_VERSION,
    DEFAULT_GITHUB_REPO,
    GITHUB_API_BASE,
    UPDATE_CHECK_TIMEOUT_SEC,
    UPDATE_DOWNLOAD_TIMEOUT_SEC,
)

_SEMVER_RE = re.compile(r"^\s*v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:-([0-9A-Za-z.-]+))?")


@dataclass(slots=True)
class UpdateInfo:
    """Metadata describing the latest GitHub Release compared to the running version."""

    current_version: str
    latest_version: str
    has_update: bool
    release_name: str = ""
    release_notes: str = ""
    html_url: str = ""
    download_url: str = ""
    asset_name: str = ""
    asset_size: int = 0
    sha256_url: str = ""
    error_key: str = ""
    error_detail: str = ""


def parse_version(version_str: str) -> tuple[int, int, int, int, str]:
    """Parse a semantic version string into a sortable tuple.

    Stable releases sort strictly higher than prereleases of the same numeric version
    (e.g. 1.1.0 > 1.1.0-beta.1 > 1.0.0).
    """
    m = _SEMVER_RE.match(version_str or "")
    if not m:
        return (0, 0, 0, 0, "")
    major = int(m.group(1) or 0)
    minor = int(m.group(2) or 0)
    patch = int(m.group(3) or 0)
    prerelease = m.group(4) or ""
    is_stable = 0 if prerelease else 1
    return (major, minor, patch, is_stable, prerelease)


def is_newer_version(latest: str, current: str) -> bool:
    """Return True if `latest` is strictly newer than `current`."""
    return parse_version(latest) > parse_version(current)


def get_updates_dir() -> Path:
    """Return local staging directory for downloaded updates (never on a scanned target drive)."""
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(Path.home())
    d = Path(base) / APP_NAME / "Updates"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _http_headers() -> dict[str, str]:
    return {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{APP_NAME}/{APP_VERSION}",
    }


def _select_windows_assets(assets: list[dict]) -> tuple[Optional[dict], Optional[dict]]:
    """Pick the best Windows release asset (.zip or .exe) and optional SHA256SUMS file."""
    best_pkg: Optional[dict] = None
    best_score = -1
    sha_asset: Optional[dict] = None

    for asset in assets:
        name = str(asset.get("name", ""))
        low = name.lower()
        if not name or not asset.get("browser_download_url"):
            continue

        if "sha256" in low or low.endswith(".sha256"):
            sha_asset = asset
            continue

        score = -1
        if low.endswith(".zip") and ("win" in low or "docrecover" in low):
            score = 100
        elif low.endswith(".zip"):
            score = 80
        elif low.endswith(".exe") and "setup" in low:
            score = 70
        elif low.endswith(".exe"):
            score = 60

        if score > best_score:
            best_score = score
            best_pkg = asset

    return best_pkg, sha_asset


def parse_github_release_payload(
    payload: dict,
    current_version: str = APP_VERSION,
) -> UpdateInfo:
    """Parse a GitHub `/releases/latest` JSON payload into an UpdateInfo object."""
    tag = str(payload.get("tag_name") or "").strip()
    latest_clean = tag.lstrip("vV") or current_version
    release_name = str(payload.get("name") or tag or f"v{latest_clean}").strip()
    release_notes = str(payload.get("body") or "").strip()
    html_url = str(payload.get("html_url") or "").strip()

    assets = payload.get("assets") or []
    pkg_asset, sha_asset = _select_windows_assets(assets if isinstance(assets, list) else [])

    return UpdateInfo(
        current_version=current_version.lstrip("vV"),
        latest_version=latest_clean,
        has_update=is_newer_version(latest_clean, current_version),
        release_name=release_name,
        release_notes=release_notes,
        html_url=html_url,
        download_url=str(pkg_asset.get("browser_download_url", "")) if pkg_asset else "",
        asset_name=str(pkg_asset.get("name", "")) if pkg_asset else "",
        asset_size=int(pkg_asset.get("size", 0) or 0) if pkg_asset else 0,
        sha256_url=str(sha_asset.get("browser_download_url", "")) if sha_asset else "",
    )


def check_for_updates(
    current_version: str = APP_VERSION,
    repo: str = DEFAULT_GITHUB_REPO,
    api_base: str = GITHUB_API_BASE,
    timeout: int = UPDATE_CHECK_TIMEOUT_SEC,
) -> UpdateInfo:
    """Query GitHub Releases API for the latest published release."""
    repo_clean = repo.strip().strip("/")
    if "/" not in repo_clean:
        return UpdateInfo(
            current_version=current_version,
            latest_version=current_version,
            has_update=False,
            error_key="update_err_config",
        )

    url = f"{api_base.rstrip('/')}/repos/{repo_clean}/releases/latest"
    req = urllib.request.Request(url, headers=_http_headers())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return parse_github_release_payload(data, current_version=current_version)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            # Repository exists but has no published release yet
            return UpdateInfo(
                current_version=current_version,
                latest_version=current_version,
                has_update=False,
            )
        return UpdateInfo(
            current_version=current_version,
            latest_version=current_version,
            has_update=False,
            error_key="update_err_network",
            error_detail=f"HTTP {exc.code}",
        )
    except Exception as exc:
        return UpdateInfo(
            current_version=current_version,
            latest_version=current_version,
            has_update=False,
            error_key="update_err_network",
            error_detail=str(exc),
        )


def parse_sha256_text(text: str, target_filename: str) -> Optional[str]:
    """Extract the expected lowercase SHA-256 hex digest for `target_filename` from SHA256SUMS text."""
    target_low = target_filename.lower()
    fallback_hash: Optional[str] = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m = re.match(r"^([0-9a-fA-F]{64})(?:\s+\*?(.+))?$", line)
        if not m:
            continue
        digest = m.group(1).lower()
        fname = (m.group(2) or "").strip().lower()
        if fname and (fname == target_low or Path(fname).name == target_low):
            return digest
        if fallback_hash is None:
            fallback_hash = digest
    return fallback_hash


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(256 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def download_update(
    info: UpdateInfo,
    dest_dir: Optional[Path] = None,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
    timeout: int = UPDATE_DOWNLOAD_TIMEOUT_SEC,
) -> Path:
    """Download the release package with real byte progress and verify SHA-256 if published."""
    if not info.download_url:
        raise ValueError("No downloadable package found in this release.")

    target_dir = dest_dir or get_updates_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    filename = info.asset_name or f"{APP_NAME}-{info.latest_version}.zip"
    out_path = target_dir / filename
    part_path = target_dir / (filename + ".part")

    req = urllib.request.Request(info.download_url, headers=_http_headers())
    downloaded = 0
    total = info.asset_size

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if total <= 0:
                cl = resp.headers.get("Content-Length")
                if cl and cl.isdigit():
                    total = int(cl)
            if progress_cb:
                progress_cb(0, total)

            with open(part_path, "wb") as fh:
                while True:
                    if cancel_check and cancel_check():
                        raise InterruptedError("Update download cancelled")
                    chunk = resp.read(128 * 1024)
                    if not chunk:
                        break
                    fh.write(chunk)
                    downloaded += len(chunk)
                    if progress_cb:
                        progress_cb(downloaded, total)

        # Verify SHA-256 checksum if the release provides SHA256SUMS
        if info.sha256_url:
            sha_req = urllib.request.Request(info.sha256_url, headers=_http_headers())
            with urllib.request.urlopen(sha_req, timeout=UPDATE_CHECK_TIMEOUT_SEC) as sresp:
                sha_text = sresp.read().decode("utf-8", errors="ignore")
            expected = parse_sha256_text(sha_text, filename)
            if expected:
                actual = compute_file_sha256(part_path)
                if actual != expected:
                    raise ValueError("Downloaded update file failed integrity (SHA-256) verification.")

        if out_path.exists():
            out_path.unlink()
        part_path.replace(out_path)
        return out_path
    except Exception:
        part_path.unlink(missing_ok=True)
        raise


def stage_update_archive(zip_path: Path, staging_root: Optional[Path] = None) -> Path:
    """Extract a downloaded Windows release ZIP safely (with Zip-Slip protection) and return payload root."""
    base = staging_root or (get_updates_dir() / "staged")
    if base.exists():
        shutil.rmtree(base, ignore_errors=True)
    base.mkdir(parents=True, exist_ok=True)

    resolved_base = base.resolve()
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            dest = (resolved_base / member.filename).resolve()
            if resolved_base != dest and resolved_base not in dest.parents:
                raise ValueError("Unsafe path detected inside update archive.")
            zf.extract(member, resolved_base)

    # Locate folder containing DocRecover.exe (handles both flat ZIP and single top-level folder ZIP)
    if (resolved_base / f"{APP_NAME}.exe").exists():
        return resolved_base
    for child in resolved_base.iterdir():
        if child.is_dir() and (child / f"{APP_NAME}.exe").exists():
            return child
    raise ValueError(f"Update archive does not contain {APP_NAME}.exe.")


def _needs_elevation_for_dir(target_dir: Path) -> bool:
    try:
        probe = target_dir / f".update_perm_test_{os.getpid()}.tmp"
        probe.write_bytes(b"1")
        probe.unlink(missing_ok=True)
        return False
    except OSError:
        return True


def launch_self_updater_and_exit_signal(
    downloaded_file: Path,
    install_dir: Optional[Path] = None,
    current_pid: Optional[int] = None,
) -> bool:
    """Stage the downloaded update and spawn a hidden Windows updater helper that swaps files & relaunches.

    Returns True if the updater helper launched successfully (caller should now close the app).
    """
    if os.name != "nt":
        return False

    pid = current_pid if current_pid is not None else os.getpid()
    low = downloaded_file.name.lower()

    # Case 1: Standalone installer .exe downloaded
    if low.endswith(".exe"):
        os.startfile(str(downloaded_file))  # type: ignore[attr-defined]
        return True

    # Case 2: Portable/onedir ZIP archive
    staged_payload = stage_update_archive(downloaded_file)

    if install_dir is None:
        if getattr(sys, "frozen", False):
            install_dir = Path(sys.executable).resolve().parent
        else:
            # Source checkout fallback: place/update compiled bundle in <repo>/dist/DocRecover
            install_dir = Path(__file__).resolve().parents[3] / "dist" / APP_NAME
            install_dir.mkdir(parents=True, exist_ok=True)

    exe_path = install_dir / f"{APP_NAME}.exe"
    script_path = get_updates_dir() / "apply_update.ps1"

    # Escape single quotes for PowerShell literal strings
    def ps_str(p: Path) -> str:
        return str(p).replace("'", "''")

    ps_script = f"""
$ErrorActionPreference = 'SilentlyContinue'
$targetPid = {pid}
for ($i = 0; $i -lt 60; $i++) {{
    if (-not (Get-Process -Id $targetPid -ErrorAction SilentlyContinue)) {{ break }}
    Start-Sleep -Milliseconds 300
}}
Start-Sleep -Milliseconds 400
$src = '{ps_str(staged_payload)}'
$dst = '{ps_str(install_dir)}'
New-Item -ItemType Directory -Force -Path $dst | Out-Null
Copy-Item -Path (Join-Path $src '*') -Destination $dst -Recurse -Force
$exe = '{ps_str(exe_path)}'
if (Test-Path $exe) {{
    Start-Process -FilePath $exe -WorkingDirectory $dst
}}
Start-Sleep -Seconds 2
Remove-Item -Path '{ps_str(staged_payload.parent if staged_payload.name != "staged" else staged_payload)}' -Recurse -Force -ErrorAction SilentlyContinue
""".strip()

    script_path.write_text(ps_script, encoding="utf-8")

    if _needs_elevation_for_dir(install_dir):
        import ctypes

        params = f'-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{script_path}"'
        res = ctypes.windll.shell32.ShellExecuteW(None, "runas", "powershell.exe", params, None, 0)
        return int(res) > 32

    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) | getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
    subprocess.Popen(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-WindowStyle",
            "Hidden",
            "-File",
            str(script_path),
        ],
        creationflags=creation_flags,
        close_fds=True,
    )
    return True
