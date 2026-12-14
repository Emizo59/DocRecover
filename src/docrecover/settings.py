"""Lightweight user preferences stored in %APPDATA%\\DocRecover (never on scanned target drives)."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class AppSettings:
    language: str = "en"  # "en" | "ar"
    theme: str = "light"  # "light" | "dark"
    deep_scan_default: bool = False
    include_invalid: bool = True
    max_carve_size_mb: int = 50
    auto_check_updates: bool = True
    skipped_version: str = ""


def get_settings_path() -> Path:
    base = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "DocRecover" / "settings.json"


def load_settings() -> AppSettings:
    path = get_settings_path()
    if not path.exists():
        return AppSettings()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return AppSettings(
            language=raw.get("language", "en") if raw.get("language") in ("en", "ar") else "en",
            theme=raw.get("theme", "light") if raw.get("theme") in ("light", "dark") else "light",
            deep_scan_default=bool(raw.get("deep_scan_default", False)),
            include_invalid=bool(raw.get("include_invalid", True)),
            max_carve_size_mb=max(5, min(500, int(raw.get("max_carve_size_mb", 50)))),
            auto_check_updates=bool(raw.get("auto_check_updates", True)),
            skipped_version=str(raw.get("skipped_version", "") or ""),
        )
    except Exception:
        return AppSettings()


def save_settings(settings: AppSettings) -> None:
    try:
        path = get_settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(settings), indent=2), encoding="utf-8")
    except Exception:
        # Never block app usability if settings cannot be saved.
        pass
