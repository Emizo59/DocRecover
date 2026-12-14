"""Strictly read-only, sector-aligned raw volume & disk image reader for Windows."""

from __future__ import annotations

import os
import struct
from pathlib import Path
from typing import Optional

from docrecover.models import DataSource

IOCTL_DISK_GET_LENGTH_INFO = 0x0007405C


class RawVolumeError(OSError):
    """Raised when opening or reading a raw volume fails."""

    def __init__(self, message: str, access_denied: bool = False) -> None:
        super().__init__(message)
        self.access_denied = access_denied


class RawVolumeReader:
    """Read-only, sector-aligned reader supporting both Win32 raw volumes (`\\\\.\\X:`) and image files."""

    def __init__(self, path: str, sector_size: int = 512) -> None:
        self.path = path
        self.sector_size = max(512, sector_size)
        self._is_device = path.startswith("\\\\.\\")
        self._handle = None
        self._file = None
        self._length: int = 0

    @property
    def length(self) -> int:
        return self._length

    def open(self) -> "RawVolumeReader":
        if self._is_device:
            self._open_win32_device()
        else:
            p = Path(self.path)
            if not p.exists():
                raise RawVolumeError(f"Image not found: {self.path}")
            self._file = open(p, "rb")
            self._length = p.stat().st_size
        return self

    def _open_win32_device(self) -> None:
        import pywintypes  # type: ignore
        import win32file  # type: ignore

        try:
            # STRICTLY GENERIC_READ — NEVER write to the source drive!
            self._handle = win32file.CreateFile(
                self.path,
                win32file.GENERIC_READ,
                win32file.FILE_SHARE_READ | win32file.FILE_SHARE_WRITE | win32file.FILE_SHARE_DELETE,
                None,
                win32file.OPEN_EXISTING,
                0,
                None,
            )
        except pywintypes.error as exc:
            denied = exc.winerror == 5  # ERROR_ACCESS_DENIED
            raise RawVolumeError(str(exc), access_denied=denied) from exc

        # Query exact volume byte length
        try:
            buf = win32file.DeviceIoControl(self._handle, IOCTL_DISK_GET_LENGTH_INFO, None, 16)
            if len(buf) >= 8:
                self._length = struct.unpack_from("<Q", buf, 0)[0]
        except Exception:
            self._length = 0

    def close(self) -> None:
        if self._handle is not None:
            try:
                import win32file  # type: ignore

                win32file.CloseHandle(self._handle)
            except Exception:
                pass
            self._handle = None
        if self._file is not None:
            try:
                self._file.close()
            except Exception:
                pass
            self._file = None

    def __enter__(self) -> "RawVolumeReader":
        return self.open()

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def read_at(self, offset: int, size: int) -> bytes:
        """Read `size` bytes starting at `offset` with automatic sector alignment for raw devices."""
        if offset < 0 or size <= 0:
            return b""
        if self._length > 0 and offset >= self._length:
            return b""
        if self._length > 0:
            size = min(size, self._length - offset)

        if not self._is_device:
            if self._file is None:
                raise RawVolumeError("Reader is not open")
            self._file.seek(offset)
            return self._file.read(size)

        if self._handle is None:
            raise RawVolumeError("Device handle is not open")

        import win32file  # type: ignore

        sec = self.sector_size
        aligned_start = (offset // sec) * sec
        prefix = offset - aligned_start
        total_needed = prefix + size
        aligned_size = ((total_needed + sec - 1) // sec) * sec

        try:
            win32file.SetFilePointer(self._handle, aligned_start, win32file.FILE_BEGIN)
            _err, raw = win32file.ReadFile(self._handle, aligned_size)
        except Exception as exc:
            raise RawVolumeError(f"Failed reading at offset {offset}: {exc}") from exc

        if not raw:
            return b""
        return bytes(raw[prefix : prefix + size])


def read_data_source(
    source: DataSource,
    max_bytes: Optional[int] = None,
    reader: Optional[RawVolumeReader] = None,
) -> bytes:
    """Read bytes from any DataSource (file, memory, or raw disk runs) strictly read-only."""
    limit = source.real_size if source.real_size > 0 else None
    if max_bytes is not None:
        limit = min(limit, max_bytes) if limit is not None else max_bytes

    if source.kind == "memory":
        raw = source.data or b""
        return raw[:limit] if limit is not None else raw

    if source.kind == "file":
        try:
            with open(source.path, "rb") as fh:
                return fh.read(limit) if limit is not None else fh.read()
        except OSError:
            return b""

    if source.kind == "runs":
        target_total = limit if limit is not None else sum(length for _, length in source.runs)
        if target_total <= 0:
            return b""

        chunks: list[bytes] = []
        remaining = target_total
        owns_reader = reader is None
        active_reader = reader

        try:
            if owns_reader:
                active_reader = RawVolumeReader(source.path).open()
            assert active_reader is not None

            for run_offset, run_len in source.runs:
                if remaining <= 0:
                    break
                to_read = min(run_len, remaining)
                if run_offset < 0:
                    chunks.append(b"\x00" * to_read)
                    remaining -= to_read
                    continue

                # Read in 4 MB chunks to keep memory peaks low
                pos = run_offset
                left = to_read
                while left > 0:
                    step = min(left, 4 * 1024 * 1024)
                    part = active_reader.read_at(pos, step)
                    if not part:
                        break
                    chunks.append(part)
                    pos += len(part)
                    left -= len(part)
                    remaining -= len(part)
                    if len(part) < step:
                        break
        except Exception:
            pass
        finally:
            if owns_reader and active_reader is not None:
                active_reader.close()

        return b"".join(chunks)[:target_total]

    return b""
