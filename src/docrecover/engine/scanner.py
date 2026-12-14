"""Multi-stage document scan orchestrator with exact filename recovery, real progress, and safe cancellation."""

from __future__ import annotations

import os
import time
import uuid
from pathlib import Path
from typing import Callable, Optional

from docrecover.engine.carver import carve_raw_volume
from docrecover.engine.fat_scanner import (
    is_exfat_boot_sector,
    is_fat32_boot_sector,
    scan_exfat_deleted,
    scan_fat32_deleted,
)
from docrecover.engine.filename_matcher import classify_candidate, match_filename, normalize_query
from docrecover.engine.ntfs_scanner import is_ntfs_boot_sector, scan_ntfs_deleted
from docrecover.engine.raw_volume import RawVolumeError, RawVolumeReader
from docrecover.engine.recycle_bin import scan_recycle_bin
from docrecover.engine.validator import validate_document_bytes
from docrecover.models import (
    ConfidenceLevel,
    DataSource,
    FileCategory,
    FilenameMatchKind,
    MatchClassification,
    RecoveredFile,
    RecoveryStatus,
    ScanConfig,
    ScanProgress,
    ScanSummary,
)

_SKIP_SYSTEM_DIRS = {
    "windows",
    "$recycle.bin",
    "system volume information",
    "program files",
    "program files (x86)",
    "programdata",
    "winsxs",
    "node_modules",
    ".git",
}


def _scan_accessible_active_files(
    drive_root: str,
    filename_query: str,
    categories: set[FileCategory],
    cancel_check: Optional[Callable[[], bool]] = None,
    on_found: Optional[Callable[[RecoveredFile], None]] = None,
) -> list[RecoveredFile]:
    """Read-only search of accessible active folders & Excel AutoRecover paths when running without raw disk access."""
    if not normalize_query(filename_query) or not drive_root or not os.path.isdir(drive_root):
        return []

    root_path = Path(drive_root)
    results: list[RecoveredFile] = []

    for cur_root, dirs, files in os.walk(root_path, topdown=True):
        if cancel_check and cancel_check():
            break

        # Prune OS/noisy directories while keeping Users, AppData\Roaming\Microsoft\Excel, Desktop, Documents, etc.
        cur_low = cur_root.lower()
        pruned: list[str] = []
        for d in dirs:
            dl = d.lower()
            if dl in _SKIP_SYSTEM_DIRS:
                continue
            if dl == "appdata" and "users" not in cur_low:
                continue
            pruned.append(d)
        dirs[:] = pruned

        for fname in files:
            if cancel_check and cancel_check():
                break
            mk = match_filename(fname, filename_query)
            if mk == FilenameMatchKind.NONE:
                continue

            ext = Path(fname).suffix.lower().lstrip(".")
            cat = FileCategory.from_extension(ext)
            if cat is None or cat not in categories:
                continue

            fpath = Path(cur_root) / fname
            try:
                fsize = fpath.stat().st_size
                with open(fpath, "rb") as fh:
                    sample = fh.read(64 * 1024 * 1024)
            except OSError:
                continue

            val = validate_document_bytes(sample, expected_ext=ext, expected_category=cat)
            cand = RecoveredFile(
                candidate_id=f"act_{uuid.uuid4().hex[:12]}",
                filename=fname,
                category=val.detected_category or cat,
                extension=val.detected_extension or ext,
                size_bytes=fsize,
                status=val.status,
                integrity_score=val.integrity_score,
                integrity_summary_key=val.summary_key,
                integrity_summary_params=val.summary_params,
                original_location=cur_root,
                discovery_method="active_fs",
                source=DataSource(kind="file", path=str(fpath), real_size=fsize),
                dedup_key=f"file:{str(fpath.resolve()).lower()}",
                match_kind=mk,
                has_content=bool(sample),
                sheet_names=val.sheet_names,
            )
            mc, conf, prev_ok = classify_candidate(cand, filename_query)
            cand.match_classification = mc
            cand.confidence = conf
            cand.preview_available = prev_ok
            results.append(cand)
            if on_found:
                on_found(cand)

    return results


def run_scan(
    config: ScanConfig,
    cancel_check: Optional[Callable[[], bool]] = None,
    progress_cb: Optional[Callable[[ScanProgress], None]] = None,
    on_found: Optional[Callable[[RecoveredFile], None]] = None,
) -> ScanSummary:
    """Execute a strictly read-only multi-stage scan for deleted (and filename-matched active) documents.

    NEVER displays fake progress: every percentage comes directly from actual items,
    MFT records, directories, or bytes processed.
    """
    start_time = time.monotonic()
    wanted = set(config.categories)
    query = config.filename_query.strip()
    has_query = bool(normalize_query(query))

    found_files: list[RecoveredFile] = []
    seen_keys: set[str] = set()
    known_raw_offsets: set[int] = set()
    known_raw_ranges: list[tuple[int, int]] = []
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
            for r_off, r_len in item.source.runs:
                if r_off >= 0 and r_len > 0:
                    known_raw_ranges.append((r_off, r_off + r_len))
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
    total_stages = (1 if is_image else 2) + (1 if (config.deep_scan or has_query) else 0)
    current_stage = 1

    # --- Stage 1: Windows Recycle Bin (for live drives) ---
    if not is_image:
        emit("stage_recycle_bin", current_stage, total_stages, None)
        if not is_cancelled():
            def rb_prog(done: int, total: int) -> None:
                if total == 0:
                    pct = 50.0 if (config.recycle_bin_only and has_query) else (100.0 if config.recycle_bin_only else 15.0)
                else:
                    stage_ratio = done / total
                    cap = 50.0 if (config.recycle_bin_only and has_query) else (100.0 if config.recycle_bin_only else 15.0)
                    pct = stage_ratio * cap
                emit("stage_recycle_bin", current_stage, total_stages, pct, items_done=done, items_total=total)

            scan_recycle_bin(
                drive_root=config.drive.root_path,
                categories=wanted,
                include_invalid=config.include_invalid,
                filename_query=query,
                cancel_check=is_cancelled,
                progress_cb=rb_prog,
                on_found=record_candidate,
            )
        current_stage += 1

    if is_cancelled():
        return _finalize_summary(found_files, start_time, True, used_raw, limited_notice, deep_ran, query)

    # If running without Admin (quick scan), also search accessible live directories when looking for a specific filename
    if config.recycle_bin_only and not is_image:
        limited_notice = True
        if has_query and not is_cancelled():
            emit("stage_active_search", current_stage, total_stages, None)
            _scan_accessible_active_files(
                drive_root=config.drive.root_path,
                filename_query=query,
                categories=wanted,
                cancel_check=is_cancelled,
                on_found=record_candidate,
            )
        emit("stage_finishing", total_stages, total_stages, 100.0)
        return _finalize_summary(found_files, start_time, is_cancelled(), False, limited_notice, False, query)

    # --- Stage 2: Raw Filesystem Scan (NTFS MFT+$I30 / FAT32 / exFAT) ---
    emit("stage_preparing", current_stage, total_stages, 15.0 if not is_image else 0.0)
    reader: Optional[RawVolumeReader] = None
    try:
        reader = RawVolumeReader(config.drive.device_path).open()
        used_raw = True
    except RawVolumeError as exc:
        if exc.access_denied:
            limited_notice = True
            if has_query and not is_image and not is_cancelled():
                emit("stage_active_search", current_stage, total_stages, None)
                _scan_accessible_active_files(
                    drive_root=config.drive.root_path,
                    filename_query=query,
                    categories=wanted,
                    cancel_check=is_cancelled,
                    on_found=record_candidate,
                )
            emit("stage_finishing", total_stages, total_stages, 100.0)
            return _finalize_summary(found_files, start_time, is_cancelled(), False, limited_notice, False, query)
        error_key = "err_drive_disconnected"
        error_detail = str(exc)
        return ScanSummary(
            files=_sort_candidates(found_files),
            elapsed_seconds=time.monotonic() - start_time,
            cancelled=False,
            used_admin_raw_access=False,
            limited_permissions_notice=False,
            deep_scan_ran=False,
            filename_query=query,
            error_key=error_key,
            error_detail=error_detail,
        )

    try:
        boot = reader.read_at(0, 512)
        base_pct = 0.0 if is_image else 15.0
        expect_deep = config.deep_scan or has_query
        fs_span = (50.0 if expect_deep else (100.0 - base_pct))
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
                filename_query=query,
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
                filename_query=query,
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
                filename_query=query,
                cancel_check=is_cancelled,
                progress_cb=fat32_prog,
                on_found=record_candidate,
            )

        # --- Stage 3: Deep Signature Carving ---
        # Triggered when:
        #   a) User enabled Deep Scan, OR
        #   b) Unrecognized/raw formatted volume, OR
        #   c) Filename-targeted search did NOT already find an intact exact filename + content match!
        has_intact_exact_match = any(
            f.match_classification == MatchClassification.EXACT_NAME_AND_CONTENT
            and f.match_kind == FilenameMatchKind.EXACT
            and f.status == RecoveryStatus.FULLY_RECOVERED
            for f in found_files
        )
        should_carve = (
            config.deep_scan
            or (not recognized_fs and reader.length > 0)
            or (has_query and not has_intact_exact_match and reader.length > 0)
        )

        if should_carve and not is_cancelled():
            deep_ran = True
            carve_stage = current_stage + 1 if recognized_fs else current_stage
            carve_start_pct = (base_pct + fs_span) if recognized_fs else base_pct
            carve_span = max(1.0, 100.0 - carve_start_pct)

            # In filename-fallback deep mode, prioritize Excel if selected (or all requested categories)
            carve_cats = wanted
            if has_query and not config.deep_scan and FileCategory.EXCEL in wanted:
                # If user didn't restrict away from Excel, still search wanted categories cleanly
                carve_cats = wanted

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
                categories=carve_cats,
                max_file_size_mb=config.max_carve_size_mb,
                include_invalid=config.include_invalid,
                filename_query=query,
                known_offsets=known_raw_offsets,
                known_ranges=known_raw_ranges,
                cancel_check=is_cancelled,
                progress_cb=carve_prog,
                on_found=record_candidate,
            )

    finally:
        reader.close()

    cancelled = is_cancelled()
    if not cancelled:
        emit("stage_finishing", total_stages, total_stages, 100.0)

    return _finalize_summary(found_files, start_time, cancelled, used_raw, limited_notice, deep_ran, query)


def _sort_candidates(files: list[RecoveredFile]) -> list[RecoveredFile]:
    class_rank = {
        MatchClassification.EXACT_NAME_AND_CONTENT: 0,
        MatchClassification.PARTIAL_RECOVERY: 1,
        MatchClassification.CONTENT_UNKNOWN_NAME: 2,
        MatchClassification.MATCHING_NAME_NO_CONTENT: 3,
        MatchClassification.INVALID_OR_CORRUPTED: 4,
    }
    conf_rank = {
        ConfidenceLevel.HIGH: 0,
        ConfidenceLevel.MEDIUM: 1,
        ConfidenceLevel.LOW: 2,
        ConfidenceLevel.METADATA_ONLY: 3,
        ConfidenceLevel.NONE: 4,
    }
    match_rank = {
        FilenameMatchKind.EXACT: 0,
        FilenameMatchKind.PARTIAL: 1,
        FilenameMatchKind.METADATA_EVIDENCE: 2,
        FilenameMatchKind.NONE: 3,
    }
    return sorted(
        files,
        key=lambda f: (
            class_rank.get(f.match_classification, 5),
            match_rank.get(f.match_kind, 4),
            conf_rank.get(f.confidence, 5),
            -f.integrity_score,
            f.filename.lower(),
        ),
    )


def _finalize_summary(
    found_files: list[RecoveredFile],
    start_time: float,
    cancelled: bool,
    used_raw: bool,
    limited_notice: bool,
    deep_ran: bool,
    filename_query: str = "",
) -> ScanSummary:
    return ScanSummary(
        files=_sort_candidates(found_files),
        elapsed_seconds=time.monotonic() - start_time,
        cancelled=cancelled,
        used_admin_raw_access=used_raw,
        limited_permissions_notice=limited_notice,
        deep_scan_ran=deep_ran,
        filename_query=filename_query,
    )
