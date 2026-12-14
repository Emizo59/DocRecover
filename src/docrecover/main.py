"""Application bootstrap and entry point for DocRecover."""

from __future__ import annotations

import argparse
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from docrecover.models import ALL_CATEGORIES, FileCategory
from docrecover.ui.icons import app_logo_icon
from docrecover.ui.main_window import MainWindow


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--drive", default="")
    parser.add_argument("--types", default="")
    parser.add_argument("--query", default="")
    parser.add_argument("--autostart", action="store_true")
    parser.add_argument("--deep", action="store_true")
    args, _unknown = parser.parse_known_args(argv)
    return args


def _parse_categories(raw: str) -> tuple[FileCategory, ...] | None:
    if not raw:
        return None
    wanted: list[FileCategory] = []
    for part in raw.split(","):
        part = part.strip().lower()
        for cat in ALL_CATEGORIES:
            if cat.value == part and cat not in wanted:
                wanted.append(cat)
    return tuple(wanted) if wanted else None


def main(argv: list[str] | None = None) -> int:
    raw_args = sys.argv[1:] if argv is None else argv
    ns = _parse_args(raw_args)

    # Crisp HiDPI rendering on Windows
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName("DocRecover")
    app.setOrganizationName("DocRecover")
    app.setWindowIcon(app_logo_icon())

    window = MainWindow(
        auto_drive=ns.drive,
        auto_types=_parse_categories(ns.types),
        auto_query=ns.query,
        auto_start=ns.autostart,
        auto_deep=ns.deep,
    )
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
