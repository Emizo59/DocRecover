"""Build standalone Windows DocRecover.exe + optional release ZIP archive & SHA256SUMS.txt."""

from __future__ import annotations

import argparse
import hashlib
import io
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
ASSETS = ROOT / "assets"
ICON_PATH = ASSETS / "app_icon.ico"


def generate_ico() -> Path:
    """Render our crisp vector brand icon into a multi-size Windows .ico file."""
    if str(SRC) not in sys.path:
        sys.path.insert(0, str(SRC))
    from PIL import Image
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtWidgets import QApplication

    from docrecover.ui.icons import app_logo_pixmap

    _app = QApplication.instance() or QApplication([])
    ASSETS.mkdir(parents=True, exist_ok=True)

    pm = app_logo_pixmap(256)
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    pm.save(buf, "PNG")
    img = Image.open(io.BytesIO(bytes(buf.data())))
    img.save(
        ICON_PATH,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"Generated Windows icon: {ICON_PATH}")
    return ICON_PATH


def package_release_zip() -> tuple[Path, Path]:
    """Package dist/DocRecover into DocRecover-vX.Y.Z-win64.zip + SHA256SUMS.txt for auto-updates."""
    if str(SRC) not in sys.path:
        sys.path.insert(0, str(SRC))
    from docrecover.config import APP_NAME, APP_VERSION

    bundle_dir = ROOT / "dist" / APP_NAME
    if not (bundle_dir / f"{APP_NAME}.exe").exists():
        raise FileNotFoundError(f"Built executable not found in {bundle_dir}")

    zip_name = f"{APP_NAME}-v{APP_VERSION}-win64.zip"
    zip_path = ROOT / "dist" / zip_name
    if zip_path.exists():
        zip_path.unlink()

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for item in sorted(bundle_dir.rglob("*")):
            if item.is_file():
                rel = item.relative_to(bundle_dir.parent)
                zf.write(item, arcname=str(rel))

    h = hashlib.sha256()
    with open(zip_path, "rb") as fh:
        while chunk := fh.read(256 * 1024):
            h.update(chunk)
    digest = h.hexdigest().lower()

    sha_path = ROOT / "dist" / "SHA256SUMS.txt"
    sha_path.write_text(f"{digest}  {zip_name}\n", encoding="utf-8")
    print(f"Packaged release archive: {zip_path} (SHA-256: {digest})")
    return zip_path, sha_path


def build_exe(package: bool = False) -> int:
    icon = generate_ico()
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--onedir",
        "--name",
        "DocRecover",
        "--icon",
        str(icon),
        "--paths",
        str(SRC),
        "--collect-binaries",
        "pypdfium2_raw",
        "--hidden-import",
        "win32api",
        "--hidden-import",
        "win32file",
        "--hidden-import",
        "pywintypes",
        "--hidden-import",
        "xlrd",
        str(ROOT / "run.py"),
    ]
    print("Running:", " ".join(cmd))
    proc = subprocess.run(cmd, cwd=str(ROOT))
    if proc.returncode == 0:
        exe = ROOT / "dist" / "DocRecover" / "DocRecover.exe"
        print(f"SUCCESS: Standalone Windows app built at: {exe}")
        if package:
            package_release_zip()
    return proc.returncode


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--package", action="store_true", help="Also build release ZIP + SHA256SUMS.txt")
    args = parser.parse_args()
    raise SystemExit(build_exe(package=args.package))
