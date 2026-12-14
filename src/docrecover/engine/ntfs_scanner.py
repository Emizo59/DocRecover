"""Pure-Python, strictly read-only NTFS $MFT + $I30 directory index scanner (deleted & active filename search)."""

from __future__ import annotations

import struct
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from docrecover.engine.filename_matcher import classify_candidate, match_filename, normalize_query
from docrecover.engine.raw_volume import RawVolumeReader, read_data_source
from docrecover.engine.validator import validate_document_bytes
from docrecover.models import (
    DataSource,
    FileCategory,
    FilenameMatchKind,
    RecoveredFile,
    RecoveryStatus,
)

_FILETIME_EPOCH_DIFF = 116444736000000000
_MAX_VALIDATE_BYTES = 64 * 1024 * 1024
_MAX_DOC_BYTES = 256 * 1024 * 1024


@dataclass(slots=True)
class _PendingMftFile:
    mft_index: int
    parent_index: int
    filename: str
    category: FileCategory
    ext: str
    real_size: int
    resident_bytes: Optional[bytes]
    cluster_runs: tuple[tuple[int, int], ...]  # (byte_offset, byte_len)
    modified_dt: Optional[datetime]
    is_active: bool
    match_kind: FilenameMatchKind
    discovery_method: str = "ntfs"  # "ntfs" | "active_fs" | "ntfs_index"


def is_ntfs_boot_sector(boot: bytes) -> bool:
    return len(boot) >= 512 and boot[3:11] == b"NTFS    "


def _apply_usa_fixup(rec: bytearray, bytes_per_sector: int = 512) -> bool:
    if len(rec) < 48 or rec[0:4] not in (b"FILE", b"INDX"):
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


def _extract_i30_index_hits(
    buf: bytes,
    parent_mft_index: int,
    filename_query: str,
    categories: set[FileCategory],
    seen_mft_indices: set[int],
) -> list[_PendingMftFile]:
    """Scan an NTFS $I30 index buffer ($INDEX_ROOT or INDX block) including slack space for matching filenames."""
    hits: list[_PendingMftFile] = []
    q_norm = normalize_query(filename_query)
    if not q_norm or len(buf) < 84:
        return hits

    # Walk structured entries first, then scan slack for surviving UTF-16LE $FILE_NAME structures
    # In NTFS $FILE_NAME inside index entries:
    # entry[0:8] = mft_ref, entry[8:10] = entry_len, entry[10:12] = stream_len, entry[12:16] = flags
    # stream starts at offset 16: stream[0:8]=parent_ref, stream[48:56]=real_size, stream[64]=name_len, stream[65]=ns, stream[66:]=utf16
    pos = 0
    end = len(buf)
    while pos + 84 <= end:
        mft_ref_raw, entry_len, stream_len = struct.unpack_from("<QHH", buf, pos)
        if 82 <= entry_len <= 640 and 66 <= stream_len <= entry_len - 16 and pos + entry_len <= end:
            spos = pos + 16
            fn_len = buf[spos + 64]
            fn_ns = buf[spos + 65]
            if 1 <= fn_len <= 255 and fn_ns in (0, 1, 2, 3) and spos + 66 + fn_len * 2 <= pos + entry_len:
                fname = buf[spos + 66 : spos + 66 + fn_len * 2].decode("utf-16-le", errors="ignore")
                if fname and not fname.startswith("$"):
                    mk = match_filename(fname, filename_query)
                    if mk != FilenameMatchKind.NONE:
                        mft_idx = int(mft_ref_raw & 0x0000FFFFFFFFFFFF)
                        if mft_idx not in seen_mft_indices:
                            ext = Path(fname).suffix.lower().lstrip(".")
                            cat = FileCategory.from_extension(ext) or FileCategory.EXCEL
                            if cat in categories:
                                real_size = int(struct.unpack_from("<Q", buf, spos + 48)[0])
                                mod_ft = int(struct.unpack_from("<Q", buf, spos + 16)[0])
                                hits.append(
                                    _PendingMftFile(
                                        mft_index=mft_idx,
                                        parent_index=parent_mft_index,
                                        filename=fname,
                                        category=cat,
                                        ext=ext,
                                        real_size=min(real_size, _MAX_DOC_BYTES),
                                        resident_bytes=None,
                                        cluster_runs=(),
                                        modified_dt=_filetime_to_dt(mod_ft),
                                        is_active=False,
                                        match_kind=mk,
                                        discovery_method="ntfs_index",
                                    )
                                )
            pos += entry_len
            continue
        pos += 8
    return hits


def _parse_mft_record(
    raw_rec: bytes,
    mft_index: int,
    cluster_size: int,
    bytes_per_sector: int,
    include_active_files: bool = False,
) -> tuple[
    bool,
    bool,
    bool,
    str,
    int,
    Optional[bytes],
    tuple[tuple[int, int], ...],
    int,
    Optional[datetime],
    list[bytes],
    list[tuple[int, int]],
]:
    """Parse one MFT record.

    Returns:
        (valid, is_in_use, is_dir, best_name, parent_ref, resident_data, runs, real_size,
         modified_dt, index_root_chunks, index_alloc_runs)
    """
    if len(raw_rec) < 48 or raw_rec[0:4] != b"FILE":
        return False, False, False, "", 0, None, (), 0, None, [], []

    rec = bytearray(raw_rec)
    if not _apply_usa_fixup(rec, bytes_per_sector):
        return False, False, False, "", 0, None, (), 0, None, [], []

    first_attr_off, flags = struct.unpack_from("<HH", rec, 20)
    is_in_use = bool(flags & 0x0001)
    is_dir = bool(flags & 0x0002)

    if is_in_use and not is_dir and not include_active_files:
        return False, True, False, "", 0, None, (), 0, None, [], []

    pos = first_attr_off
    rec_len = len(rec)

    best_name = ""
    best_ns_rank = -1
    best_parent = 0
    modified_dt: Optional[datetime] = None

    resident_data: Optional[bytes] = None
    runs: tuple[tuple[int, int], ...] = ()
    real_size = 0
    index_root_chunks: list[bytes] = []
    index_alloc_runs: list[tuple[int, int]] = []

    while pos + 16 <= rec_len:
        attr_type, attr_len = struct.unpack_from("<II", rec, pos)
        if attr_type == 0xFFFFFFFF or attr_len < 16 or pos + attr_len > rec_len:
            break

        non_resident = rec[pos + 8]
        name_len = rec[pos + 9]

        if attr_type == 0x30 and non_resident == 0:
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
                    rank = {3: 4, 1: 3, 0: 2, 2: 1}.get(fn_ns, 0)
                    if rank > best_ns_rank:
                        best_ns_rank = rank
                        best_name = fname
                        best_parent = int(parent_ref)
                        if modified_dt is None:
                            modified_dt = _filetime_to_dt(fn_mod_ft)

        elif attr_type == 0x80 and name_len == 0 and not is_dir:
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

        elif is_dir and include_active_files and attr_type == 0x90 and non_resident == 0:
            # $INDEX_ROOT (contains inline $I30 entries for small directories)
            content_size, content_off = struct.unpack_from("<IH", rec, pos + 16)
            cpos = pos + content_off
            if content_size > 32 and cpos + content_size <= pos + attr_len:
                index_root_chunks.append(bytes(rec[cpos + 16 : cpos + content_size]))

        elif is_dir and include_active_files and attr_type == 0xA0 and non_resident == 1:
            # $INDEX_ALLOCATION ($I30 INDX cluster runs for larger directories)
            if pos + 56 <= pos + attr_len:
                run_off = struct.unpack_from("<H", rec, pos + 32)[0]
                if run_off > 0 and pos + run_off < pos + attr_len:
                    raw_runs = bytes(rec[pos + run_off : pos + attr_len])
                    index_alloc_runs.extend(_decode_data_runs(raw_runs, cluster_size))

        pos += attr_len

    if not best_name:
        return False, is_in_use, is_dir, "", best_parent, None, (), 0, modified_dt, index_root_chunks, index_alloc_runs

    return (
        True,
        is_in_use,
        is_dir,
        best_name,
        best_parent,
        resident_data,
        runs,
        real_size,
        modified_dt,
        index_root_chunks,
        index_alloc_runs,
    )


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
    filename_query: str = "",
    cancel_check: Optional[Callable[[], bool]] = None,
    scan_progress_cb: Optional[Callable[[int, int], None]] = None,
    validate_progress_cb: Optional[Callable[[int, int], None]] = None,
    on_found: Optional[Callable[[RecoveredFile], None]] = None,
) -> list[RecoveredFile]:
    """Scan NTFS $MFT (deleted records, plus active records & $I30 directory index slack when filename_query is set)."""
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
    has_query = bool(normalize_query(filename_query))

    if scan_progress_cb:
        scan_progress_cb(0, total_records)

    dir_map: dict[int, tuple[int, str]] = {}
    pending: list[_PendingMftFile] = []
    seen_mft_indices: set[int] = set()
    dir_index_roots: list[tuple[int, bytes]] = []
    dir_index_allocs: list[tuple[int, tuple[int, int]]] = []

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

                    if is_dir or (not is_in_use) or has_query:
                        (
                            ok,
                            parsed_in_use,
                            parsed_dir,
                            fname,
                            parent_ref,
                            res_data,
                            data_runs,
                            real_size,
                            mod_dt,
                            idx_roots,
                            idx_allocs,
                        ) = _parse_mft_record(
                            raw_rec,
                            record_idx,
                            cluster_size,
                            bytes_per_sector,
                            include_active_files=has_query,
                        )
                        if ok:
                            if parsed_dir:
                                dir_map[record_idx] = (parent_ref, fname)
                                if has_query:
                                    for chunk in idx_roots:
                                        dir_index_roots.append((record_idx, chunk))
                                    for run_pair in idx_allocs[:16]:
                                        dir_index_allocs.append((record_idx, run_pair))
                            elif not fname.startswith("$"):
                                mk = match_filename(fname, filename_query) if has_query else FilenameMatchKind.NONE
                                ext = Path(fname).suffix.lower().lstrip(".")
                                cat = FileCategory.from_extension(ext)

                                if has_query:
                                    # When searching by filename: capture matching active AND deleted records,
                                    # INCLUDING deleted records with missing/zeroed data runs!
                                    if mk != FilenameMatchKind.NONE:
                                        effective_cat = cat if cat is not None else FileCategory.EXCEL
                                        if cat is None or effective_cat in categories:
                                            seen_mft_indices.add(record_idx)
                                            pending.append(
                                                _PendingMftFile(
                                                    mft_index=record_idx,
                                                    parent_index=parent_ref,
                                                    filename=fname,
                                                    category=effective_cat,
                                                    ext=ext,
                                                    real_size=min(real_size, _MAX_DOC_BYTES),
                                                    resident_bytes=res_data,
                                                    cluster_runs=data_runs,
                                                    modified_dt=mod_dt,
                                                    is_active=parsed_in_use,
                                                    match_kind=mk,
                                                    discovery_method="active_fs" if parsed_in_use else "ntfs",
                                                )
                                            )
                                else:
                                    # Standard document scan mode (deleted files with surviving data)
                                    if (not parsed_in_use) and cat is not None and cat in categories:
                                        if real_size <= _MAX_DOC_BYTES and (res_data is not None or data_runs):
                                            seen_mft_indices.add(record_idx)
                                            pending.append(
                                                _PendingMftFile(
                                                    mft_index=record_idx,
                                                    parent_index=parent_ref,
                                                    filename=fname,
                                                    category=cat,
                                                    ext=ext,
                                                    real_size=real_size,
                                                    resident_bytes=res_data,
                                                    cluster_runs=data_runs,
                                                    modified_dt=mod_dt,
                                                    is_active=False,
                                                    match_kind=FilenameMatchKind.NONE,
                                                    discovery_method="ntfs",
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

    # Optional $I30 directory index slack pass (when searching for a specific filename)
    if has_query and not (cancel_check and cancel_check()):
        for parent_id, root_chunk in dir_index_roots:
            for hit in _extract_i30_index_hits(root_chunk, parent_id, filename_query, categories, seen_mft_indices):
                seen_mft_indices.add(hit.mft_index)
                pending.append(hit)

        # Read up to 64 MB of INDX allocation buffers to catch slack filename traces
        indx_bytes_budget = 64 * 1024 * 1024
        for parent_id, (run_off, run_len) in dir_index_allocs:
            if indx_bytes_budget <= 0 or (cancel_check and cancel_check()):
                break
            if run_off < 0 or run_len <= 0:
                continue
            read_sz = min(run_len, 256 * 1024, indx_bytes_budget)
            indx_bytes_budget -= read_sz
            raw_indx = reader.read_at(run_off, read_sz)
            for block_off in range(0, len(raw_indx) - 4095, 4096):
                blk = bytearray(raw_indx[block_off : block_off + 4096])
                if blk[0:4] == b"INDX":
                    _apply_usa_fixup(blk, bytes_per_sector)
                    for hit in _extract_i30_index_hits(bytes(blk[24:]), parent_id, filename_query, categories, seen_mft_indices):
                        seen_mft_indices.add(hit.mft_index)
                        pending.append(hit)

    if scan_progress_cb and not (cancel_check and cancel_check()):
        scan_progress_cb(total_records, total_records)

    # Phase B: Validate every discovered candidate against actual disk bytes
    results: list[RecoveredFile] = []
    total_pending = len(pending)
    if validate_progress_cb:
        validate_progress_cb(0, total_pending)

    for idx, item in enumerate(pending, start=1):
        if cancel_check and cancel_check():
            break

        orig_loc = _reconstruct_path(drive_root, item.parent_index, dir_map)
        if "$recycle.bin" in orig_loc.lower() and not has_query:
            if validate_progress_cb:
                validate_progress_cb(idx, total_pending)
            continue

        has_surviving_data = item.resident_bytes is not None or bool(item.cluster_runs)
        if not has_surviving_data:
            # Honest metadata-only hit: filename found in MFT / $I30, but content blocks are missing
            cand = RecoveredFile(
                candidate_id=f"ntfs_meta_{uuid.uuid4().hex[:12]}",
                filename=item.filename,
                category=item.category,
                extension=item.ext,
                size_bytes=item.real_size,
                status=RecoveryStatus.INVALID,
                integrity_score=0,
                integrity_summary_key="val_no_content",
                original_location=orig_loc,
                deleted_time=item.modified_dt,
                discovery_method=item.discovery_method,
                source=DataSource(kind="none", real_size=0),
                dedup_key=f"ntfs_mft:{item.mft_index}",
                match_kind=item.match_kind,
                has_content=False,
            )
            mc, conf, prev_ok = classify_candidate(cand, filename_query)
            cand.match_classification = mc
            cand.confidence = conf
            cand.preview_available = prev_ok
            results.append(cand)
            if on_found:
                on_found(cand)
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
        if not include_invalid and val.status == RecoveryStatus.INVALID and item.match_kind == FilenameMatchKind.NONE:
            if validate_progress_cb:
                validate_progress_cb(idx, total_pending)
            continue

        first_off = item.cluster_runs[0][0] if item.cluster_runs else -1
        dedup = f"ntfs:{first_off}:{item.real_size}" if first_off >= 0 else f"ntfs_mft:{item.mft_index}"

        cand = RecoveredFile(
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
            discovery_method=item.discovery_method,
            source=source,
            dedup_key=dedup,
            match_kind=item.match_kind,
            has_content=bool(sample_bytes),
            sheet_names=val.sheet_names,
        )
        mc, conf, prev_ok = classify_candidate(cand, filename_query)
        cand.match_classification = mc
        cand.confidence = conf
        cand.preview_available = prev_ok
        results.append(cand)
        if on_found:
            on_found(cand)
        if validate_progress_cb:
            validate_progress_cb(idx, total_pending)

    return results
