"""Pure-Python, strictly read-only NTFS $MFT deleted-document scanner."""

from __future__ import annotations

import struct
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from docrecover.engine.raw_volume import RawVolumeReader, read_data_source
from docrecover.engine.validator import validate_document_bytes
from docrecover.models import DataSource, FileCategory, RecoveredFile

_FILETIME_EPOCH_DIFF = 116444736000000000
_MAX_VALIDATE_BYTES = 64 * 1024 * 1024
_MAX_DOC_BYTES = 256 * 1024 * 1024


@dataclass(slots=True)
class _PendingDeletedFile:
    mft_index: int
    parent_index: int
    filename: str
    category: FileCategory
    ext: str
    real_size: int
    resident_bytes: Optional[bytes]
    cluster_runs: tuple[tuple[int, int], ...]  # (byte_offset, byte_len)
    modified_dt: Optional[datetime]


def is_ntfs_boot_sector(boot: bytes) -> bool:
    return len(boot) >= 512 and boot[3:11] == b"NTFS    "


def _apply_usa_fixup(rec: bytearray, bytes_per_sector: int = 512) -> bool:
    if len(rec) < 48 or rec[0:4] != b"FILE":
        return False
    usa_offset, usa_count = struct.unpack_from("<HH", rec, 4)
    if usa_count < 2 or usa_offset + usa_count * 2 > len(rec):
        return False
    usn = bytes(rec[usa_offset : usa_offset + 2])
    stride = max(512, bytes_per_sector)
    for i in range(1, usa_count):
        sec_end = i * stride
        if sec_end > len(rec):
            break
        if bytes(rec[sec_end - 2 : sec_end]) == usn:
            fix = rec[usa_offset + i * 2 : usa_offset + i * 2 + 2]
            rec[sec_end - 2 : sec_end] = fix
    return True


def _decode_data_runs(run_bytes: bytes, cluster_size: int) -> list[tuple[int, int]]:
    """Decode NTFS non-resident data runs into [(byte_offset, byte_length), ...]."""
    runs: list[tuple[int, int]] = []
    pos = 0
    current_lcn = 0
    total_len = len(run_bytes)

    while pos < total_len:
        header = run_bytes[pos]
        if header == 0:
            break
        len_size = header & 0x0F
        off_size = (header >> 4) & 0x0F
        pos += 1
        if len_size == 0 or pos + len_size + off_size > total_len:
            break

        cluster_count = int.from_bytes(run_bytes[pos : pos + len_size], "little", signed=False)
        pos += len_size
        if off_size == 0:
            # Sparse run (zeros)
            runs.append((-1, cluster_count * cluster_size))
        else:
            delta_lcn = int.from_bytes(run_bytes[pos : pos + off_size], "little", signed=True)
            pos += off_size
            current_lcn += delta_lcn
            if current_lcn >= 0 and cluster_count > 0:
                runs.append((current_lcn * cluster_size, cluster_count * cluster_size))

    return runs


def _filetime_to_dt(ft: int) -> Optional[datetime]:
    if ft <= _FILETIME_EPOCH_DIFF:
        return None
    try:
        return datetime.fromtimestamp((ft - _FILETIME_EPOCH_DIFF) / 10_000_000.0, tz=timezone.utc).astimezone()
    except (OSError, OverflowError, ValueError):
        return None


def _parse_mft_record(
    raw_rec: bytes,
    mft_index: int,
    cluster_size: int,
    bytes_per_sector: int,
) -> tuple[bool, bool, str, int, Optional[bytes], tuple[tuple[int, int], ...], int, Optional[datetime]]:
    """Parse one MFT record.

    Returns:
        (valid, is_dir, best_name, parent_ref, resident_data, runs, real_size, modified_dt)
    """
    if len(raw_rec) < 48 or raw_rec[0:4] != b"FILE":
        return False, False, "", 0, None, (), 0, None

    rec = bytearray(raw_rec)
    if not _apply_usa_fixup(rec, bytes_per_sector):
        return False, False, "", 0, None, (), 0, None

    first_attr_off, flags = struct.unpack_from("<HH", rec, 20)
    is_in_use = bool(flags & 0x0001)
    is_dir = bool(flags & 0x0002)

    # We want directories (in-use or deleted) for path reconstruction, and deleted non-dir files
    if is_in_use and not is_dir:
        return False, False, "", 0, None, (), 0, None

    pos = first_attr_off
    rec_len = len(rec)

    best_name = ""
    best_ns_rank = -1
    best_parent = 0
    modified_dt: Optional[datetime] = None

    resident_data: Optional[bytes] = None
    runs: tuple[tuple[int, int], ...] = ()
    real_size = 0

    while pos + 16 <= rec_len:
        attr_type, attr_len = struct.unpack_from("<II", rec, pos)
        if attr_type == 0xFFFFFFFF or attr_len < 16 or pos + attr_len > rec_len:
            break

        non_resident = rec[pos + 8]
        name_len = rec[pos + 9]

        if attr_type == 0x30 and non_resident == 0:
            # $FILE_NAME attribute
            content_size, content_off = struct.unpack_from("<IH", rec, pos + 16)
            cpos = pos + content_off
            if content_size >= 66 and cpos + 66 <= pos + attr_len:
                parent_ref = struct.unpack_from("<Q", rec, cpos)[0] & 0x0000FFFFFFFFFFFF
                fn_mod_ft = struct.unpack_from("<Q", rec, cpos + 16)[0]
                fn_len = rec[cpos + 64]
                fn_ns = rec[cpos + 65]
                fn_bytes_end = cpos + 66 + fn_len * 2
                if fn_len > 0 and fn_bytes_end <= pos + attr_len:
                    fname = bytes(rec[cpos + 66 : fn_bytes_end]).decode("utf-16-le", errors="ignore")
                    # Namespace rank: prefer Win32 (1) and Win32+DOS (3) over POSIX (0) and DOS 8.3 (2)
                    rank = {3: 4, 1: 3, 0: 2, 2: 1}.get(fn_ns, 0)
                    if rank > best_ns_rank:
                        best_ns_rank = rank
                        best_name = fname
                        best_parent = int(parent_ref)
                        if modified_dt is None:
                            modified_dt = _filetime_to_dt(fn_mod_ft)

        elif attr_type == 0x80 and name_len == 0 and not is_dir:
            # Default unnamed $DATA attribute
            if non_resident == 0:
                content_size, content_off = struct.unpack_from("<IH", rec, pos + 16)
                cpos = pos + content_off
                if content_size >= 0 and cpos + content_size <= pos + attr_len:
                    resident_data = bytes(rec[cpos : cpos + content_size])
                    real_size = content_size
            else:
                if pos + 56 <= pos + attr_len:
                    run_off = struct.unpack_from("<H", rec, pos + 32)[0]
                    real_size = int(struct.unpack_from("<Q", rec, pos + 48)[0])
                    if run_off > 0 and pos + run_off < pos + attr_len:
                        raw_runs = bytes(rec[pos + run_off : pos + attr_len])
                        decoded = _decode_data_runs(raw_runs, cluster_size)
                        if decoded:
                            runs = tuple(decoded)

        pos += attr_len

    if not best_name:
        return False, is_dir, "", best_parent, None, (), 0, modified_dt

    return True, is_dir, best_name, best_parent, resident_data, runs, real_size, modified_dt


def _parse_mft0_runs(mft0_raw: bytes, cluster_size: int, bytes_per_sector: int) -> tuple[list[tuple[int, int]], int]:
    """Extract all data runs and byte size of $MFT itself from record 0."""
    rec = bytearray(mft0_raw)
    if not _apply_usa_fixup(rec, bytes_per_sector):
        return [], 0
    first_attr_off = struct.unpack_from("<H", rec, 20)[0]
    pos = first_attr_off
    while pos + 16 <= len(rec):
        attr_type, attr_len = struct.unpack_from("<II", rec, pos)
        if attr_type == 0xFFFFFFFF or attr_len < 16 or pos + attr_len > len(rec):
            break
        non_resident = rec[pos + 8]
        name_len = rec[pos + 9]
        if attr_type == 0x80 and name_len == 0 and non_resident == 1 and pos + 56 <= pos + attr_len:
            run_off = struct.unpack_from("<H", rec, pos + 32)[0]
            real_size = int(struct.unpack_from("<Q", rec, pos + 48)[0])
            raw_runs = bytes(rec[pos + run_off : pos + attr_len])
            return _decode_data_runs(raw_runs, cluster_size), real_size
        pos += attr_len
    return [], 0


def _reconstruct_path(
    drive_root: str,
    parent_index: int,
    dir_map: dict[int, tuple[int, str]],
) -> str:
    """Reconstruct original folder path from NTFS directory map with cycle protection."""
    parts: list[str] = []
    curr = parent_index
    visited: set[int] = set()
    # Record 5 is always NTFS root directory '.'
    while curr not in (5, 0) and curr not in visited and len(parts) < 64:
        visited.add(curr)
        entry = dir_map.get(curr)
        if entry is None:
            break
        p_idx, name = entry
        if name and name != ".":
            parts.append(name)
        if p_idx == curr:
            break
        curr = p_idx

    if not parts:
        return drive_root.rstrip("\\") + "\\" if curr == 5 else ""

    parts.reverse()
    base = drive_root.rstrip("\\")
    return base + "\\" + "\\".join(parts) if base else "\\".join(parts)


def scan_ntfs_deleted(
    reader: RawVolumeReader,
    drive_root: str,
    categories: set[FileCategory],
    include_invalid: bool = True,
    cancel_check: Optional[Callable[[], bool]] = None,
    scan_progress_cb: Optional[Callable[[int, int], None]] = None,
    validate_progress_cb: Optional[Callable[[int, int], None]] = None,
    on_found: Optional[Callable[[RecoveredFile], None]] = None,
) -> list[RecoveredFile]:
    """Scan an NTFS volume's $MFT for deleted documents and validate each candidate."""
    boot = reader.read_at(0, 512)
    if not is_ntfs_boot_sector(boot):
        return []

    bytes_per_sector = struct.unpack_from("<H", boot, 0x0B)[0] or 512
    sectors_per_cluster = boot[0x0D] or 8
    cluster_size = bytes_per_sector * sectors_per_cluster
    mft_lcn = struct.unpack_from("<Q", boot, 0x30)[0]
    raw_rec_size = struct.unpack_from("<b", boot, 0x40)[0]
    mft_record_size = (1 << (-raw_rec_size)) if raw_rec_size < 0 else (raw_rec_size * cluster_size)
    if mft_record_size not in (512, 1024, 2048, 4096):
        mft_record_size = 1024

    reader.sector_size = bytes_per_sector
    mft0_offset = mft_lcn * cluster_size
    mft0_raw = reader.read_at(mft0_offset, mft_record_size)
    mft_runs, mft_real_size = _parse_mft0_runs(mft0_raw, cluster_size, bytes_per_sector)
    if not mft_runs:
        return []

    total_mft_bytes = mft_real_size if mft_real_size > 0 else sum(ln for _, ln in mft_runs)
    total_records = max(1, total_mft_bytes // mft_record_size)

    if scan_progress_cb:
        scan_progress_cb(0, total_records)

    dir_map: dict[int, tuple[int, str]] = {}
    pending: list[_PendingDeletedFile] = []

    record_idx = 0
    remaining_bytes = total_mft_bytes
    chunk_records = max(1, (4 * 1024 * 1024) // mft_record_size)
    chunk_bytes = chunk_records * mft_record_size
    last_reported = 0

    for run_offset, run_len in mft_runs:
        if cancel_check and cancel_check():
            break
        if remaining_bytes <= 0:
            break
        usable_len = min(run_len, remaining_bytes)
        if run_offset < 0:
            skipped = usable_len // mft_record_size
            record_idx += skipped
            remaining_bytes -= usable_len
            continue

        pos = 0
        while pos < usable_len:
            if cancel_check and cancel_check():
                break
            to_read = min(chunk_bytes, usable_len - pos)
            buf = reader.read_at(run_offset + pos, to_read)
            if not buf:
                break

            buf_len = len(buf)
            off = 0
            while off + mft_record_size <= buf_len:
                raw_rec = buf[off : off + mft_record_size]
                if raw_rec[0:4] == b"FILE":
                    flags = struct.unpack_from("<H", raw_rec, 22)[0]
                    is_in_use = bool(flags & 0x0001)
                    is_dir = bool(flags & 0x0002)

                    if is_dir or (not is_in_use):
                        ok, parsed_dir, fname, parent_ref, res_data, data_runs, real_size, mod_dt = _parse_mft_record(
                            raw_rec, record_idx, cluster_size, bytes_per_sector
                        )
                        if ok:
                            if parsed_dir:
                                dir_map[record_idx] = (parent_ref, fname)
                            elif not is_in_use:
                                # Skip NTFS system metafiles and Recycle Bin $I/$R duplicates
                                if not fname.startswith("$"):
                                    ext = Path(fname).suffix.lower().lstrip(".")
                                    cat = FileCategory.from_extension(ext)
                                    if cat is not None and cat in categories:
                                        if real_size <= _MAX_DOC_BYTES and (res_data is not None or data_runs):
                                            pending.append(
                                                _PendingDeletedFile(
                                                    mft_index=record_idx,
                                                    parent_index=parent_ref,
                                                    filename=fname,
                                                    category=cat,
                                                    ext=ext,
                                                    real_size=real_size,
                                                    resident_bytes=res_data,
                                                    cluster_runs=data_runs,
                                                    modified_dt=mod_dt,
                                                )
                                            )

                record_idx += 1
                off += mft_record_size

            pos += buf_len
            remaining_bytes -= buf_len
            if scan_progress_cb and (record_idx - last_reported >= 2048 or remaining_bytes <= 0):
                last_reported = record_idx
                scan_progress_cb(min(record_idx, total_records), total_records)
            if buf_len < to_read:
                break

    if scan_progress_cb and not (cancel_check and cancel_check()):
        scan_progress_cb(total_records, total_records)

    # Phase B: Validate every discovered deleted document candidate against real disk bytes
    results: list[RecoveredFile] = []
    total_pending = len(pending)
    if validate_progress_cb:
        validate_progress_cb(0, total_pending)

    for idx, item in enumerate(pending, start=1):
        if cancel_check and cancel_check():
            break

        orig_loc = _reconstruct_path(drive_root, item.parent_index, dir_map)
        # Skip items still inside $Recycle.Bin (already captured cleanly by Recycle Bin scanner)
        if "$recycle.bin" in orig_loc.lower():
            if validate_progress_cb:
                validate_progress_cb(idx, total_pending)
            continue

        if item.resident_bytes is not None:
            source = DataSource(kind="memory", data=item.resident_bytes, real_size=len(item.resident_bytes))
            sample_bytes = item.resident_bytes
        else:
            source = DataSource(
                kind="runs",
                path=reader.path,
                runs=item.cluster_runs,
                real_size=item.real_size,
            )
            sample_bytes = read_data_source(source, max_bytes=_MAX_VALIDATE_BYTES, reader=reader)

        val = validate_document_bytes(sample_bytes, expected_ext=item.ext, expected_category=item.category)
        if not include_invalid and val.status.value == "invalid":
            if validate_progress_cb:
                validate_progress_cb(idx, total_pending)
            continue

        first_off = item.cluster_runs[0][0] if item.cluster_runs else -1
        dedup = f"ntfs:{first_off}:{item.real_size}" if first_off >= 0 else f"ntfs_mft:{item.mft_index}"

        candidate = RecoveredFile(
            candidate_id=f"ntfs_{uuid.uuid4().hex[:12]}",
            filename=item.filename,
            category=val.detected_category or item.category,
            extension=val.detected_extension or item.ext,
            size_bytes=item.real_size,
            status=val.status,
            integrity_score=val.integrity_score,
            integrity_summary_key=val.summary_key,
            integrity_summary_params=val.summary_params,
            original_location=orig_loc,
            deleted_time=item.modified_dt,
            discovery_method="ntfs",
            source=source,
            dedup_key=dedup,
        )
        results.append(candidate)
        if on_found:
            on_found(candidate)
        if validate_progress_cb:
            validate_progress_cb(idx, total_pending)

    return results
