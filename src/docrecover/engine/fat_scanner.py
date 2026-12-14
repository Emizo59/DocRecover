"""Pure-Python, strictly read-only FAT32 and exFAT scanners (deleted + active filename search)."""

from __future__ import annotations

import struct
import uuid
from collections import deque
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

_MAX_VALIDATE_BYTES = 64 * 1024 * 1024
_MAX_DOC_BYTES = 256 * 1024 * 1024


def is_exfat_boot_sector(boot: bytes) -> bool:
    return len(boot) >= 512 and boot[3:11] == b"EXFAT   "


def is_fat32_boot_sector(boot: bytes) -> bool:
    if len(boot) < 512:
        return False
    if boot[82:90] == b"FAT32   ":
        return True
    bytes_per_sec = struct.unpack_from("<H", boot, 11)[0]
    fat_sz_16 = struct.unpack_from("<H", boot, 22)[0]
    fat_sz_32 = struct.unpack_from("<I", boot, 36)[0]
    return bytes_per_sec in (512, 1024, 2048, 4096) and fat_sz_16 == 0 and fat_sz_32 > 0


def _decode_sfn(entry: bytes) -> str:
    base = entry[0:8].decode("ascii", errors="ignore").rstrip(" ")
    ext = entry[8:11].decode("ascii", errors="ignore").rstrip(" ")
    if entry[0] == 0xE5:
        base = "_" + base[1:]
    return f"{base}.{ext}" if ext else base


def _extract_lfn_piece(entry: bytes) -> str:
    raw = entry[1:11] + entry[14:26] + entry[28:32]
    chars: list[str] = []
    for i in range(0, len(raw), 2):
        code = struct.unpack_from("<H", raw, i)[0]
        if code in (0x0000, 0xFFFF):
            break
        chars.append(chr(code))
    return "".join(chars)


def scan_fat32_deleted(
    reader: RawVolumeReader,
    drive_root: str,
    categories: set[FileCategory],
    include_invalid: bool = True,
    filename_query: str = "",
    cancel_check: Optional[Callable[[], bool]] = None,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    on_found: Optional[Callable[[RecoveredFile], None]] = None,
) -> list[RecoveredFile]:
    """Scan FAT32 directory tree for deleted documents (and active matching files when filename_query is set)."""
    boot = reader.read_at(0, 512)
    if not is_fat32_boot_sector(boot):
        return []

    bytes_per_sector = struct.unpack_from("<H", boot, 11)[0] or 512
    sectors_per_cluster = boot[13] or 8
    reserved_sectors = struct.unpack_from("<H", boot, 14)[0]
    num_fats = boot[16]
    fat_size_sectors = struct.unpack_from("<I", boot, 36)[0]
    root_cluster = struct.unpack_from("<I", boot, 44)[0]

    cluster_size = bytes_per_sector * sectors_per_cluster
    fat_offset = reserved_sectors * bytes_per_sector
    data_start_offset = (reserved_sectors + num_fats * fat_size_sectors) * bytes_per_sector
    reader.sector_size = bytes_per_sector
    has_query = bool(normalize_query(filename_query))

    def cluster_offset(c: int) -> int:
        return data_start_offset + (c - 2) * cluster_size

    def next_cluster(c: int) -> int:
        entry_off = fat_offset + c * 4
        raw = reader.read_at(entry_off, 4)
        if len(raw) < 4:
            return 0x0FFFFFF8
        return struct.unpack_from("<I", raw, 0)[0] & 0x0FFFFFFF

    def build_active_runs(start_c: int, size_bytes: int) -> tuple[tuple[int, int], ...]:
        runs: list[tuple[int, int]] = []
        curr = start_c
        visited: set[int] = set()
        remaining = size_bytes
        while 2 <= curr < 0x0FFFFFF8 and curr not in visited and remaining > 0:
            visited.add(curr)
            take = min(cluster_size, remaining)
            runs.append((cluster_offset(curr), take))
            remaining -= take
            curr = next_cluster(curr)
        return tuple(runs) if runs else ((cluster_offset(start_c), size_bytes),)

    def read_cluster_chain(start_c: int, max_clusters: int = 256) -> bytes:
        chunks: list[bytes] = []
        curr = start_c
        visited: set[int] = set()
        while 2 <= curr < 0x0FFFFFF8 and curr not in visited and len(visited) < max_clusters:
            visited.add(curr)
            chunks.append(reader.read_at(cluster_offset(curr), cluster_size))
            curr = next_cluster(curr)
        return b"".join(chunks)

    results: list[RecoveredFile] = []
    queue: deque[tuple[int, str]] = deque([(root_cluster, drive_root.rstrip("\\") + "\\")])
    visited_dirs: set[int] = set()
    dirs_scanned = 0

    while queue:
        if cancel_check and cancel_check():
            break

        dir_cluster, dir_path = queue.popleft()
        if dir_cluster in visited_dirs or dir_cluster < 2:
            continue
        visited_dirs.add(dir_cluster)
        dirs_scanned += 1
        if progress_cb:
            progress_cb(dirs_scanned, dirs_scanned + len(queue))

        dir_bytes = read_cluster_chain(dir_cluster)
        lfn_parts: list[str] = []

        for off in range(0, len(dir_bytes) - 31, 32):
            entry = dir_bytes[off : off + 32]
            first = entry[0]
            if first == 0x00:
                break
            attr = entry[11]
            if attr == 0x0F:
                lfn_parts.insert(0, _extract_lfn_piece(entry))
                continue

            if attr & 0x08:
                lfn_parts.clear()
                continue

            is_deleted = first == 0xE5
            is_dir = bool(attr & 0x10)
            name = "".join(lfn_parts).strip() if lfn_parts else _decode_sfn(entry)
            lfn_parts.clear()

            if name in (".", "..") or not name:
                continue

            clus_hi = struct.unpack_from("<H", entry, 20)[0]
            clus_lo = struct.unpack_from("<H", entry, 26)[0]
            start_clus = (clus_hi << 16) | clus_lo
            file_size = struct.unpack_from("<I", entry, 28)[0]

            if is_dir:
                if start_clus >= 2 and not is_deleted:
                    sub_path = dir_path.rstrip("\\") + "\\" + name
                    queue.append((start_clus, sub_path))
                continue

            if not is_deleted and not has_query:
                continue

            mk = match_filename(name, filename_query) if has_query else FilenameMatchKind.NONE
            if has_query and mk == FilenameMatchKind.NONE:
                continue

            ext = Path(name).suffix.lower().lstrip(".")
            cat = FileCategory.from_extension(ext)
            if cat is None:
                if not has_query:
                    continue
                cat = FileCategory.EXCEL
            if cat not in categories:
                continue

            if start_clus < 2 or file_size == 0 or file_size > _MAX_DOC_BYTES:
                if has_query and mk != FilenameMatchKind.NONE:
                    cand = RecoveredFile(
                        candidate_id=f"fat32_meta_{uuid.uuid4().hex[:12]}",
                        filename=name,
                        category=cat,
                        extension=ext,
                        size_bytes=min(file_size, _MAX_DOC_BYTES),
                        status=RecoveryStatus.INVALID,
                        integrity_score=0,
                        integrity_summary_key="val_no_content",
                        original_location=dir_path.rstrip("\\") or drive_root,
                        discovery_method="fat32" if is_deleted else "active_fs",
                        source=DataSource(kind="none", real_size=0),
                        dedup_key=f"fat32_meta:{dir_path.lower()}\\{name.lower()}",
                        match_kind=mk,
                        has_content=False,
                    )
                    mc, conf, prev_ok = classify_candidate(cand, filename_query)
                    cand.match_classification = mc
                    cand.confidence = conf
                    cand.preview_available = prev_ok
                    results.append(cand)
                    if on_found:
                        on_found(cand)
                continue

            byte_off = cluster_offset(start_clus)
            runs = ((byte_off, file_size),) if is_deleted else build_active_runs(start_clus, file_size)
            source = DataSource(kind="runs", path=reader.path, runs=runs, real_size=file_size)
            sample = read_data_source(source, max_bytes=_MAX_VALIDATE_BYTES, reader=reader)
            val = validate_document_bytes(sample, expected_ext=ext, expected_category=cat)
            if not include_invalid and val.status == RecoveryStatus.INVALID and mk == FilenameMatchKind.NONE:
                continue

            cand = RecoveredFile(
                candidate_id=f"fat32_{uuid.uuid4().hex[:12]}",
                filename=name,
                category=val.detected_category or cat,
                extension=val.detected_extension or ext,
                size_bytes=file_size,
                status=val.status,
                integrity_score=val.integrity_score,
                integrity_summary_key=val.summary_key,
                integrity_summary_params=val.summary_params,
                original_location=dir_path.rstrip("\\") or drive_root,
                discovery_method="fat32" if is_deleted else "active_fs",
                source=source,
                dedup_key=f"fat32:{byte_off}:{file_size}",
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


def scan_exfat_deleted(
    reader: RawVolumeReader,
    drive_root: str,
    categories: set[FileCategory],
    include_invalid: bool = True,
    filename_query: str = "",
    cancel_check: Optional[Callable[[], bool]] = None,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    on_found: Optional[Callable[[RecoveredFile], None]] = None,
) -> list[RecoveredFile]:
    """Scan exFAT directory tree for deleted documents (and active matching files when filename_query is set)."""
    boot = reader.read_at(0, 512)
    if not is_exfat_boot_sector(boot):
        return []

    fat_offset_sec = struct.unpack_from("<I", boot, 80)[0]
    cluster_heap_sec = struct.unpack_from("<I", boot, 88)[0]
    root_cluster = struct.unpack_from("<I", boot, 96)[0]
    sec_shift = boot[108]
    clus_shift = boot[109]
    if sec_shift < 9 or sec_shift > 12 or clus_shift > 25:
        return []

    bytes_per_sector = 1 << sec_shift
    cluster_size = bytes_per_sector << clus_shift
    fat_offset = fat_offset_sec * bytes_per_sector
    heap_offset = cluster_heap_sec * bytes_per_sector
    reader.sector_size = bytes_per_sector
    has_query = bool(normalize_query(filename_query))

    def cluster_offset(c: int) -> int:
        return heap_offset + (c - 2) * cluster_size

    def next_cluster(c: int) -> int:
        raw = reader.read_at(fat_offset + c * 4, 4)
        if len(raw) < 4:
            return 0xFFFFFFFF
        return struct.unpack_from("<I", raw, 0)[0]

    def read_dir_clusters(start_c: int, contiguous: bool, data_len: int = 0) -> bytes:
        if contiguous and data_len > 0:
            return reader.read_at(cluster_offset(start_c), min(data_len, 16 * 1024 * 1024))
        chunks: list[bytes] = []
        curr = start_c
        visited: set[int] = set()
        while 2 <= curr < 0xFFFFFFF8 and curr not in visited and len(visited) < 256:
            visited.add(curr)
            chunks.append(reader.read_at(cluster_offset(curr), cluster_size))
            curr = next_cluster(curr)
        return b"".join(chunks)

    results: list[RecoveredFile] = []
    queue: deque[tuple[int, bool, int, str]] = deque([(root_cluster, False, 0, drive_root.rstrip("\\") + "\\")])
    visited_dirs: set[int] = set()
    dirs_scanned = 0

    while queue:
        if cancel_check and cancel_check():
            break
        dir_c, is_contig, dir_len, dir_path = queue.popleft()
        if dir_c in visited_dirs or dir_c < 2:
            continue
        visited_dirs.add(dir_c)
        dirs_scanned += 1
        if progress_cb:
            progress_cb(dirs_scanned, dirs_scanned + len(queue))

        buf = read_dir_clusters(dir_c, is_contig, dir_len)
        total_entries = len(buf) // 32
        i = 0
        while i < total_entries:
            entry = buf[i * 32 : (i + 1) * 32]
            etype = entry[0]
            if etype == 0x00:
                break

            if etype in (0x85, 0x05):
                is_deleted = etype == 0x05
                sec_count = entry[1]
                file_attrs = struct.unpack_from("<H", entry, 4)[0]
                is_dir = bool(file_attrs & 0x0010)
                stream_type = 0x40 if is_deleted else 0xC0
                name_type = 0x41 if is_deleted else 0xC1

                first_clus = 0
                data_length = 0
                no_fat_chain = False
                name_chunks: list[str] = []

                for j in range(1, sec_count + 1):
                    if i + j >= total_entries:
                        break
                    sub = buf[(i + j) * 32 : (i + j + 1) * 32]
                    if sub[0] == stream_type:
                        no_fat_chain = bool(sub[1] & 0x02)
                        first_clus = struct.unpack_from("<I", sub, 20)[0]
                        data_length = struct.unpack_from("<Q", sub, 24)[0]
                    elif sub[0] == name_type:
                        raw_nm = sub[2:32]
                        chunk = raw_nm.decode("utf-16-le", errors="ignore").split("\x00", 1)[0]
                        name_chunks.append(chunk)

                full_name = "".join(name_chunks).strip()
                i += sec_count + 1

                if not full_name:
                    continue

                if is_dir and not is_deleted and first_clus >= 2:
                    queue.append((first_clus, no_fat_chain, data_length, dir_path.rstrip("\\") + "\\" + full_name))
                    continue

                if is_dir or (not is_deleted and not has_query):
                    continue

                mk = match_filename(full_name, filename_query) if has_query else FilenameMatchKind.NONE
                if has_query and mk == FilenameMatchKind.NONE:
                    continue

                ext = Path(full_name).suffix.lower().lstrip(".")
                cat = FileCategory.from_extension(ext)
                if cat is None:
                    if not has_query:
                        continue
                    cat = FileCategory.EXCEL
                if cat not in categories:
                    continue

                if first_clus < 2 or data_length == 0 or data_length > _MAX_DOC_BYTES:
                    if has_query and mk != FilenameMatchKind.NONE:
                        cand = RecoveredFile(
                            candidate_id=f"exfat_meta_{uuid.uuid4().hex[:12]}",
                            filename=full_name,
                            category=cat,
                            extension=ext,
                            size_bytes=min(int(data_length), _MAX_DOC_BYTES),
                            status=RecoveryStatus.INVALID,
                            integrity_score=0,
                            integrity_summary_key="val_no_content",
                            original_location=dir_path.rstrip("\\") or drive_root,
                            discovery_method="exfat" if is_deleted else "active_fs",
                            source=DataSource(kind="none", real_size=0),
                            dedup_key=f"exfat_meta:{dir_path.lower()}\\{full_name.lower()}",
                            match_kind=mk,
                            has_content=False,
                        )
                        mc, conf, prev_ok = classify_candidate(cand, filename_query)
                        cand.match_classification = mc
                        cand.confidence = conf
                        cand.preview_available = prev_ok
                        results.append(cand)
                        if on_found:
                            on_found(cand)
                    continue

                byte_off = cluster_offset(first_clus)
                source = DataSource(
                    kind="runs",
                    path=reader.path,
                    runs=((byte_off, int(data_length)),),
                    real_size=int(data_length),
                )
                sample = read_data_source(source, max_bytes=_MAX_VALIDATE_BYTES, reader=reader)
                val = validate_document_bytes(sample, expected_ext=ext, expected_category=cat)
                if not include_invalid and val.status == RecoveryStatus.INVALID and mk == FilenameMatchKind.NONE:
                    continue

                cand = RecoveredFile(
                    candidate_id=f"exfat_{uuid.uuid4().hex[:12]}",
                    filename=full_name,
                    category=val.detected_category or cat,
                    extension=val.detected_extension or ext,
                    size_bytes=int(data_length),
                    status=val.status,
                    integrity_score=val.integrity_score,
                    integrity_summary_key=val.summary_key,
                    integrity_summary_params=val.summary_params,
                    original_location=dir_path.rstrip("\\") or drive_root,
                    discovery_method="exfat" if is_deleted else "active_fs",
                    source=source,
                    dedup_key=f"exfat:{byte_off}:{data_length}",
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
                continue

            i += 1

    return results
