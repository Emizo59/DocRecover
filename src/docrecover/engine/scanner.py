"""Multi-stage document scan orchestrator with strictly real progress and safe cancellation."""

from __future__ import annotations

import time
from typing import Callable, Optional

from docrecover.engine.carver import carve_raw_volume
from docrecover.engine.fat_scanner import (
    is_exfat_boot_sector,
    is_fat32_boot_sector,
    scan_exfat_deleted,
    scan_fat32_deleted,
)
from docrecover.engine.ntfs_scanner import is_ntfs_boot_sector, scan_ntfs_deleted
from docrecover.engine.raw_volume import RawVolumeError, RawVolumeReader
from docrecover.engine.recycle_bin import scan_recycle_bin
from docrecover.models import (
    FileCategory,
    RecoveredFile,
    RecoveryStatus,
    ScanConfig,
    ScanProgress,
    ScanSummary,
)


def run_scan(
    config: ScanConfig,
    cancel_check: Optional[Callable[[], bool]] = None,
    progress_cb: Optional[Callable[[ScanProgress], None]] = None,
    on_found: Optional[Callable[[RecoveredFile], None]] = None,
) -> ScanSummary:
    """Execute a strictly read-only multi-stage scan for deleted documents.

    NEVER displays fake progress: every percentage comes directly from actual items,
    MFT records, directories, or bytes processed.
    """
    start_time = time.monotonic()
    wanted = set(config.categories)
    found_files: list[RecoveredFile] = []
    seen_keys: set[str] = set()
    known_raw_offsets: set[int] = set()
    counts: dict[FileCategory, int] = {cat: 0 for cat in FileCategory}

    def is_cancelled() -> bool:
        return bool(cancel_check and cancel_check())

    def record_candidate(item: RecoveredFile) -> None:
        if item.dedup_key and item.dedup_key in seen_keys:
            return
        if item.dedup_key:
            seen_keys.add(item.dedup_key)
        if item.source.kind == "runs" and item.source.runs:
            first_off = item.source.runs[0][0]
            if first_off >= 0:
                known_raw_offsets.add(first_off)
        found_files.append(item)
        counts[item.category] = counts.get(item.category, 0) + 1
        if on_found:
            on_found(item)

    def emit(
        stage_key: str,
        stage_index: int,
        total_stages: int,
        percent: Optional[float],
        items_done: int = 0,
        items_total: int = 0,
        bytes_done: int = 0,
        bytes_total: int = 0,
    ) -> None:
        if progress_cb:
            progress_cb(
                ScanProgress(
                    stage_key=stage_key,
                    stage_index=stage_index,
                    total_stages=total_stages,
                    percent=percent,
                    elapsed_seconds=time.monotonic() - start_time,
                    files_found=len(found_files),
                    counts_by_category=dict(counts),
                    bytes_processed=bytes_done,
                    total_bytes=bytes_total,
                    items_processed=items_done,
                    total_items=items_total,
                )
            )

    used_raw = False
    limited_notice = False
    deep_ran = False
    error_key = ""
    error_detail = ""

    is_image = config.drive.is_image_file
    total_stages = (1 if is_image else 2) + (1 if config.deep_scan else 0)
    current_stage = 1

    # --- Stage 1: Windows Recycle Bin (for live drives) ---
    if not is_image:
        emit("stage_recycle_bin", current_stage, total_stages, None)
        if not is_cancelled():
            def rb_prog(done: int, total: int) -> None:
                if total == 0:
                    pct = 100.0 if config.recycle_bin_only else 15.0
                else:
                    stage_ratio = done / total
                    pct = (stage_ratio * 100.0) if config.recycle_bin_only else (stage_ratio * 15.0)
                emit("stage_recycle_bin", current_stage, total_stages, pct, items_done=done, items_total=total)

            scan_recycle_bin(
                drive_root=config.drive.root_path,
                categories=wanted,
                include_invalid=config.include_invalid,
                cancel_check=is_cancelled,
                progress_cb=rb_prog,
                on_found=record_candidate,
            )
        current_stage += 1

    if is_cancelled():
        return _finalize_summary(found_files, start_time, True, used_raw, limited_notice, deep_ran)

    # If user explicitly chose Recycle-Bin-only quick scan without elevation, finish cleanly
    if config.recycle_bin_only and not is_image:
        limited_notice = True
        emit("stage_finishing", total_stages, total_stages, 100.0)
        return _finalize_summary(found_files, start_time, False, False, limited_notice, False)

    # --- Stage 2: Raw Filesystem Deleted Records (NTFS / FAT32 / exFAT) ---
    emit("stage_preparing", current_stage, total_stages, 15.0 if not is_image else 0.0)
    reader: Optional[RawVolumeReader] = None
    try:
        reader = RawVolumeReader(config.drive.device_path).open()
        used_raw = True
    except RawVolumeError as exc:
        if exc.access_denied:
            limited_notice = True
            emit("stage_finishing", total_stages, total_stages, 100.0)
            return _finalize_summary(found_files, start_time, False, False, limited_notice, False)
        error_key = "err_drive_disconnected"
        error_detail = str(exc)
        return ScanSummary(
            files=_sort_candidates(found_files),
            elapsed_seconds=time.monotonic() - start_time,
            cancelled=False,
            used_admin_raw_access=False,
            limited_permissions_notice=False,
            deep_scan_ran=False,
            error_key=error_key,
            error_detail=error_detail,
        )

    try:
        boot = reader.read_at(0, 512)
        base_pct = 0.0 if is_image else 15.0
        fs_span = (50.0 if config.deep_scan else (100.0 - base_pct))

        recognized_fs = False

        if is_ntfs_boot_sector(boot):
            recognized_fs = True
            mft_span = fs_span * 0.70
            val_span = fs_span * 0.30

            def ntfs_scan_prog(done: int, total: int) -> None:
                ratio = (done / total) if total > 0 else 1.0
                emit(
                    "stage_deleted_records",
                    current_stage,
                    total_stages,
                    base_pct + ratio * mft_span,
                    items_done=done,
                    items_total=total,
                )

            def ntfs_val_prog(done: int, total: int) -> None:
                ratio = (done / total) if total > 0 else 1.0
                emit(
                    "stage_validating",
                    current_stage,
                    total_stages,
                    base_pct + mft_span + ratio * val_span,
                    items_done=done,
                    items_total=total,
                )

            scan_ntfs_deleted(
                reader=reader,
                drive_root=config.drive.root_path if not is_image else "",
                categories=wanted,
                include_invalid=config.include_invalid,
                cancel_check=is_cancelled,
                scan_progress_cb=ntfs_scan_prog,
                validate_progress_cb=ntfs_val_prog,
                on_found=record_candidate,
            )

        elif is_exfat_boot_sector(boot):
            recognized_fs = True

            def exfat_prog(done: int, total: int) -> None:
                ratio = (done / total) if total > 0 else 1.0
                emit(
                    "stage_deleted_records",
                    current_stage,
                    total_stages,
                    base_pct + ratio * fs_span,
                    items_done=done,
                    items_total=total,
                )

            scan_exfat_deleted(
                reader=reader,
                drive_root=config.drive.root_path if not is_image else "",
                categories=wanted,
                include_invalid=config.include_invalid,
                cancel_check=is_cancelled,
                progress_cb=exfat_prog,
                on_found=record_candidate,
            )

        elif is_fat32_boot_sector(boot):
            recognized_fs = True

            def fat32_prog(done: int, total: int) -> None:
                ratio = (done / total) if total > 0 else 1.0
                emit(
                    "stage_deleted_records",
                    current_stage,
                    total_stages,
                    base_pct + ratio * fs_span,
                    items_done=done,
                    items_total=total,
                )

            scan_fat32_deleted(
                reader=reader,
                drive_root=config.drive.root_path if not is_image else "",
                categories=wanted,
                include_invalid=config.include_invalid,
                cancel_check=is_cancelled,
                progress_cb=fat32_prog,
                on_found=record_candidate,
            )

        # --- Stage 3: Deep Signature Carving (when Deep Scan enabled OR raw/unrecognized volume) ---
        should_carve = config.deep_scan or (not recognized_fs and reader.length > 0)
        if should_carve and not is_cancelled():
            deep_ran = True
            carve_stage = current_stage + 1 if recognized_fs else current_stage
            carve_start_pct = (base_pct + fs_span) if recognized_fs else base_pct
            carve_span = max(1.0, 100.0 - carve_start_pct)

            def carve_prog(done_bytes: int, total_bytes: int) -> None:
                ratio = (done_bytes / total_bytes) if total_bytes > 0 else 1.0
                emit(
                    "stage_deep_carving",
                    carve_stage,
                    max(total_stages, carve_stage),
                    carve_start_pct + ratio * carve_span,
                    bytes_done=done_bytes,
                    bytes_total=total_bytes,
                )

            carve_raw_volume(
                reader=reader,
                categories=wanted,
                max_file_size_mb=config.max_carve_size_mb,
                include_invalid=config.include_invalid,
                known_offsets=known_raw_offsets,
                cancel_check=is_cancelled,
                progress_cb=carve_prog,
                on_found=record_candidate,
            )

    finally:
        reader.close()

    cancelled = is_cancelled()
    if not cancelled:
        emit("stage_finishing", total_stages, total_stages, 100.0)

    return _finalize_summary(found_files, start_time, cancelled, used_raw, limited_notice, deep_ran)


def _sort_candidates(files: list[RecoveredFile]) -> list[RecoveredFile]:
    rank = {
        RecoveryStatus.FULLY_RECOVERED: 0,
        RecoveryStatus.PARTIALLY_RECOVERED: 1,
        RecoveryStatus.INVALID: 2,
    }
    return sorted(
        files,
        key=lambda f: (rank.get(f.status, 3), -f.integrity_score, f.filename.lower()),
    )


def _finalize_summary(
    found_files: list[RecoveredFile],
    start_time: float,
    cancelled: bool,
    used_raw: bool,
    limited_notice: bool,
    deep_ran: bool,
) -> ScanSummary:
    return ScanSummary(
        files=_sort_candidates(found_files),
        elapsed_seconds=time.monotonic() - start_time,
        cancelled=cancelled,
        used_admin_raw_access=used_raw,
        limited_permissions_notice=limited_notice,
        deep_scan_ran=deep_ran,
    )
