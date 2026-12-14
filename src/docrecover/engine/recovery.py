"""Safe file recovery writer and physical-drive destination safety verification."""

from __future__ import annotations

import errno
import os
import re
import shutil
from pathlib import Path
from typing import Callable, Optional

from docrecover.engine.drives import is_same_physical_drive
from docrecover.engine.raw_volume import RawVolumeReader, read_data_source
from docrecover.models import (
    DestinationSafety,
    DriveInfo,
    FileRecoveryOutcome,
    RecoveredFile,
    RecoveryReport,
)

_INVALID_WIN_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1F]')
_RESERVED_WIN_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def sanitize_filename(filename: str, fallback_ext: str = "") -> str:
    """Produce a safe Windows filename without illegal characters or reserved device names."""
    cleaned = _INVALID_WIN_CHARS.sub("_", filename).strip(" .")
    if not cleaned:
        cleaned = f"Recovered_Document.{fallback_ext}" if fallback_ext else "Recovered_Document"

    p = Path(cleaned)
    stem = p.stem.strip(" .") or "Recovered_Document"
    suffix = p.suffix
    if not suffix and fallback_ext:
        suffix = "." + fallback_ext.lstrip(".")

    if stem.upper() in _RESERVED_WIN_NAMES:
        stem = f"_{stem}"

    # Keep filename reasonable length for Windows MAX_PATH safety
    if len(stem) > 120:
        stem = stem[:120].rstrip(" .")

    return f"{stem}{suffix}"


def unique_destination_path(dest_dir: Path, filename: str) -> Path:
    """Return a non-colliding file path inside dest_dir (never overwriting existing files)."""
    candidate = dest_dir / filename
    if not candidate.exists():
        return candidate

    stem = candidate.stem
    suffix = candidate.suffix
    counter = 1
    while True:
        alt = dest_dir / f"{stem} ({counter}){suffix}"
        if not alt.exists():
            return alt
        counter += 1


def check_destination_safety(
    source_drive: DriveInfo,
    dest_dir: str,
    required_bytes: int,
) -> DestinationSafety:
    """Evaluate destination folder safety: same physical drive, free space, and write permission.

    NEVER writes test files to the source drive!
    """
    if not dest_dir:
        return DestinationSafety(
            dest_path="",
            exists_or_creatable=False,
            is_writable=False,
            is_same_physical_drive=False,
            is_same_drive_letter=False,
            source_disks=source_drive.physical_disk_numbers,
            required_bytes=required_bytes,
        )

    path = Path(dest_dir)
    same_physical, same_letter, dest_disks = is_same_physical_drive(source_drive, str(path))

    # Determine available space from nearest existing ancestor
    probe = path
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent

    available = 0
    exists_or_creatable = probe.exists() and probe.is_dir()
    if exists_or_creatable:
        try:
            usage = shutil.disk_usage(probe)
            available = int(usage.free)
        except OSError:
            exists_or_creatable = False

    # Check writability WITHOUT writing anything onto the source physical drive!
    is_writable = False
    if exists_or_creatable:
        if same_physical:
            # Use non-modifying os.access check so we never write a single byte to the source drive
            is_writable = os.access(probe, os.W_OK)
        else:
            try:
                path.mkdir(parents=True, exist_ok=True)
                test_file = path / f".docrecover_write_test_{os.getpid()}.tmp"
                test_file.write_bytes(b"ok")
                test_file.unlink(missing_ok=True)
                is_writable = True
            except OSError:
                is_writable = False

    return DestinationSafety(
        dest_path=str(path),
        exists_or_creatable=exists_or_creatable,
        is_writable=is_writable,
        is_same_physical_drive=same_physical,
        is_same_drive_letter=same_letter,
        source_disks=source_drive.physical_disk_numbers,
        dest_disks=dest_disks,
        available_bytes=available,
        required_bytes=required_bytes,
    )


def find_existing_conflicts(candidates: list[RecoveredFile], destination_dir: str) -> list[str]:
    """Return list of candidate filenames that would collide with existing files in `destination_dir`."""
    dest_path = Path(destination_dir)
    if not dest_path.exists():
        return []
    conflicts: list[str] = []
    for item in candidates:
        safe_name = sanitize_filename(item.filename, fallback_ext=item.extension)
        if (dest_path / safe_name).exists():
            conflicts.append(safe_name)
    return conflicts


def recover_files(
    candidates: list[RecoveredFile],
    destination_dir: str,
    cancel_check: Optional[Callable[[], bool]] = None,
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
    overwrite_existing: bool = False,
) -> RecoveryReport:
    """Recover selected documents safely to `destination_dir`.

    Never overwrites existing files unless `overwrite_existing=True` was explicitly approved by the user.
    Never fabricates replacement data for metadata-only records.
    """
    dest_path = Path(destination_dir)
    dest_path.mkdir(parents=True, exist_ok=True)

    outcomes: list[FileRecoveryOutcome] = []
    total = len(candidates)
    cancelled = False

    # Pool open read-only raw volume readers per device path for speed
    open_readers: dict[str, RawVolumeReader] = {}

    try:
        for idx, item in enumerate(candidates, start=1):
            if cancel_check and cancel_check():
                cancelled = True
                break

            if progress_cb:
                progress_cb(idx, total, item.filename)

            if not item.has_content or item.source.kind == "none":
                outcomes.append(
                    FileRecoveryOutcome(
                        candidate=item,
                        success=False,
                        error_key="err_no_content",
                    )
                )
                continue

            safe_name = sanitize_filename(item.filename, fallback_ext=item.extension)
            out_path = (dest_path / safe_name) if overwrite_existing else unique_destination_path(dest_path, safe_name)

            try:
                if item.source.kind == "file":
                    shutil.copy2(item.source.path, out_path)
                    written = out_path.stat().st_size
                else:
                    reader: Optional[RawVolumeReader] = None
                    if item.source.kind == "runs":
                        dev_key = item.source.path
                        if dev_key not in open_readers:
                            open_readers[dev_key] = RawVolumeReader(dev_key).open()
                        reader = open_readers[dev_key]

                    payload = read_data_source(item.source, reader=reader)
                    if not payload and item.size_bytes > 0:
                        outcomes.append(
                            FileRecoveryOutcome(
                                candidate=item,
                                success=False,
                                error_key="err_source_read",
                            )
                        )
                        continue

                    with open(out_path, "wb") as out_fh:
                        out_fh.write(payload)
                    written = len(payload)

                outcomes.append(
                    FileRecoveryOutcome(
                        candidate=item,
                        success=True,
                        saved_path=str(out_path),
                        bytes_written=written,
                    )
                )
            except OSError as exc:
                # Clean up any half-written file
                try:
                    out_path.unlink(missing_ok=True)
                except OSError:
                    pass
                err_key = "err_disk_full" if exc.errno == errno.ENOSPC else "err_dest_unwritable"
                outcomes.append(
                    FileRecoveryOutcome(
                        candidate=item,
                        success=False,
                        error_key=err_key,
                        error_detail=str(exc),
                    )
                )
            except Exception as exc:
                try:
                    out_path.unlink(missing_ok=True)
                except OSError:
                    pass
                outcomes.append(
                    FileRecoveryOutcome(
                        candidate=item,
                        success=False,
                        error_key="err_generic",
                        error_detail=str(exc),
                    )
                )
    finally:
        for rdr in open_readers.values():
            rdr.close()

    return RecoveryReport(
        destination_dir=str(dest_path),
        outcomes=outcomes,
        cancelled=cancelled,
    )
