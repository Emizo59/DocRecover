"""Windows $Recycle.Bin parser ($I metadata + $R payload) with real integrity validation."""

from __future__ import annotations

import os
import struct
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from docrecover.engine.validator import validate_document_bytes
from docrecover.models import DataSource, FileCategory, RecoveredFile

# Windows FILETIME epoch: Jan 1, 1601
_FILETIME_EPOCH_DIFF = 116444736000000000  # 100-ns ticks between 1601 and 1970


def parse_recycle_metadata_bytes(raw: bytes) -> Optional[tuple[str, int, Optional[datetime]]]:
    """Parse Windows $I binary file (v1 Vista/7 and v2 Win10/11).

    Returns (original_full_path, original_size_bytes, deleted_datetime) or None.
    """
    if len(raw) < 28:
        return None
    try:
        version, orig_size, filetime = struct.unpack_from("<qqq", raw, 0)
        deleted_dt: Optional[datetime] = None
        if filetime > _FILETIME_EPOCH_DIFF:
            unix_ts = (filetime - _FILETIME_EPOCH_DIFF) / 10_000_000.0
            try:
                deleted_dt = datetime.fromtimestamp(unix_ts, tz=timezone.utc).astimezone()
            except (OSError, OverflowError, ValueError):
                deleted_dt = None

        if version == 2 and len(raw) >= 28:
            path_chars = struct.unpack_from("<I", raw, 24)[0]
            byte_len = path_chars * 2
            raw_path = raw[28 : 28 + byte_len]
            orig_path = raw_path.decode("utf-16-le", errors="ignore").rstrip("\x00")
            return orig_path, max(0, int(orig_size)), deleted_dt

        if version == 1:
            raw_path = raw[24:]
            orig_path = raw_path.decode("utf-16-le", errors="ignore").split("\x00", 1)[0]
            return orig_path, max(0, int(orig_size)), deleted_dt
    except Exception:
        return None
    return None


def scan_recycle_bin(
    drive_root: str,
    categories: set[FileCategory],
    include_invalid: bool = True,
    cancel_check: Optional[Callable[[], bool]] = None,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    on_found: Optional[Callable[[RecoveredFile], None]] = None,
) -> list[RecoveredFile]:
    """Scan `<drive_root>\\$Recycle.Bin` for deleted documents matching `categories`.

    Strictly read-only. Works for current user SID without Admin, and all SIDs with Admin.
    """
    recycle_root = Path(drive_root) / "$Recycle.Bin"
    if not recycle_root.exists():
        return []

    # Collect $I entries first so progress is 100% real and exact
    i_files: list[Path] = []
    try:
        for sid_entry in os.scandir(recycle_root):
            if cancel_check and cancel_check():
                return []
            if not sid_entry.is_dir():
                continue
            try:
                for item in os.scandir(sid_entry.path):
                    if item.is_file() and item.name.upper().startswith("$I"):
                        i_files.append(Path(item.path))
            except PermissionError:
                continue
            except OSError:
                continue
    except (PermissionError, OSError):
        return []

    total = len(i_files)
    if progress_cb:
        progress_cb(0, total)

    results: list[RecoveredFile] = []

    for idx, i_path in enumerate(i_files, start=1):
        if cancel_check and cancel_check():
            break

        try:
            meta = parse_recycle_metadata_bytes(i_path.read_bytes())
        except OSError:
            meta = None

        if meta is not None:
            orig_full_path, _orig_size, deleted_dt = meta
            r_name = "$R" + i_path.name[2:]
            r_path = i_path.with_name(r_name)

            if r_path.is_file():
                candidate = _evaluate_recycled_file(
                    r_path=r_path,
                    orig_full_path=orig_full_path,
                    deleted_dt=deleted_dt,
                    categories=categories,
                    include_invalid=include_invalid,
                )
                if candidate is not None:
                    results.append(candidate)
                    if on_found:
                        on_found(candidate)

            elif r_path.is_dir():
                # Handle deleted folders inside Recycle Bin containing documents!
                for root_dir, _dirs, files in os.walk(r_path):
                    if cancel_check and cancel_check():
                        break
                    for fname in files:
                        sub_r = Path(root_dir) / fname
                        rel = sub_r.relative_to(r_path)
                        reconstructed_orig = str(Path(orig_full_path) / rel) if orig_full_path else fname
                        candidate = _evaluate_recycled_file(
                            r_path=sub_r,
                            orig_full_path=reconstructed_orig,
                            deleted_dt=deleted_dt,
                            categories=categories,
                            include_invalid=include_invalid,
                        )
                        if candidate is not None:
                            results.append(candidate)
                            if on_found:
                                on_found(candidate)

        if progress_cb:
            progress_cb(idx, total)

    return results


def _evaluate_recycled_file(
    r_path: Path,
    orig_full_path: str,
    deleted_dt: Optional[datetime],
    categories: set[FileCategory],
    include_invalid: bool,
) -> Optional[RecoveredFile]:
    orig_path_obj = Path(orig_full_path) if orig_full_path else r_path
    filename = orig_path_obj.name or r_path.name
    ext = orig_path_obj.suffix.lower().lstrip(".") or r_path.suffix.lower().lstrip(".")
    category = FileCategory.from_extension(ext)
    if category is None or category not in categories:
        return None

    try:
        file_size = r_path.stat().st_size
    except OSError:
        return None

    # Read up to 64 MB for real structural validation
    try:
        with open(r_path, "rb") as fh:
            data = fh.read(64 * 1024 * 1024)
    except OSError:
        data = b""

    val = validate_document_bytes(data, expected_ext=ext, expected_category=category)
    if not include_invalid and val.status.value == "invalid":
        return None

    orig_parent = str(orig_path_obj.parent) if orig_full_path and str(orig_path_obj.parent) != "." else ""
    source = DataSource(kind="file", path=str(r_path), real_size=file_size)

    return RecoveredFile(
        candidate_id=f"rb_{uuid.uuid4().hex[:12]}",
        filename=filename,
        category=val.detected_category or category,
        extension=val.detected_extension or ext,
        size_bytes=file_size,
        status=val.status,
        integrity_score=val.integrity_score,
        integrity_summary_key=val.summary_key,
        integrity_summary_params=val.summary_params,
        original_location=orig_parent,
        deleted_time=deleted_dt,
        discovery_method="recycle_bin",
        source=source,
        dedup_key=f"rb:{r_path.resolve()}".lower(),
    )
