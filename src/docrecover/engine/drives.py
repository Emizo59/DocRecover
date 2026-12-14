"""Windows drive discovery, media type detection (NVMe/SSD/HDD/USB), and physical disk mapping."""

from __future__ import annotations

import os
import struct
from pathlib import Path
from typing import Optional

from docrecover.models import DriveInfo, DriveMediaType

# Win32 IOCTL constants
IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS = 0x00560000
IOCTL_STORAGE_QUERY_PROPERTY = 0x002D1400

# STORAGE_BUS_TYPE enum values (winioctl.h)
BUS_TYPE_USB = 7
BUS_TYPE_SD = 12
BUS_TYPE_MMC = 13
BUS_TYPE_VIRTUAL = 14
BUS_TYPE_FILE_BACKED_VIRTUAL = 15
BUS_TYPE_SPACES = 16
BUS_TYPE_NVME = 17

# GetDriveType constants
DRIVE_REMOVABLE = 2
DRIVE_FIXED = 3
DRIVE_REMOTE = 4
DRIVE_CDROM = 5
DRIVE_RAMDISK = 6


def _query_volume_metadata(drive_letter: str) -> tuple[tuple[int, ...], Optional[bool], Optional[int], Optional[bool]]:
    """Query physical disk extents, seek penalty (HDD vs SSD), bus type, and removable flag.

    Uses zero desired access (metadata-only handle) so this works WITHOUT Administrator privileges.
    Returns: (physical_disk_numbers, incurs_seek_penalty, bus_type, device_removable)
    """
    if os.name != "nt":
        return (), None, None, None

    try:
        import win32file  # type: ignore
    except ImportError:
        return (), None, None, None

    letter = drive_letter.rstrip(":\\").upper()
    device_path = f"\\\\.\\{letter}:"
    disks: tuple[int, ...] = ()
    incurs_seek: Optional[bool] = None
    bus_type: Optional[int] = None
    device_removable: Optional[bool] = None

    try:
        handle = win32file.CreateFile(
            device_path,
            0,  # Metadata-only query access
            win32file.FILE_SHARE_READ | win32file.FILE_SHARE_WRITE | win32file.FILE_SHARE_DELETE,
            None,
            win32file.OPEN_EXISTING,
            0,
            None,
        )
    except Exception:
        return disks, incurs_seek, bus_type, device_removable

    try:
        # 1. Physical disk numbers via IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS
        try:
            buf = win32file.DeviceIoControl(handle, IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS, None, 2048)
            if len(buf) >= 8:
                num_extents = struct.unpack_from("<I", buf, 0)[0]
                found: list[int] = []
                for idx in range(num_extents):
                    offset = 8 + idx * 24
                    if offset + 4 <= len(buf):
                        disk_no = struct.unpack_from("<I", buf, offset)[0]
                        if disk_no not in found:
                            found.append(disk_no)
                disks = tuple(found)
        except Exception:
            pass

        # 2. Seek penalty (StorageDeviceSeekPenaltyProperty = 7, PropertyStandardQuery = 0)
        try:
            query_seek = struct.pack("<II4s", 7, 0, b"\x00" * 4)
            sp_buf = win32file.DeviceIoControl(handle, IOCTL_STORAGE_QUERY_PROPERTY, query_seek, 64)
            if len(sp_buf) >= 9:
                incurs_seek = bool(sp_buf[8])
        except Exception:
            pass

        # 3. Bus type & removable media (StorageDeviceProperty = 0, PropertyStandardQuery = 0)
        try:
            query_dev = struct.pack("<II4s", 0, 0, b"\x00" * 4)
            dev_buf = win32file.DeviceIoControl(handle, IOCTL_STORAGE_QUERY_PROPERTY, query_dev, 1024)
            if len(dev_buf) >= 29:
                device_removable = bool(dev_buf[27])
                bus_type = int(dev_buf[28])
        except Exception:
            pass
    finally:
        try:
            win32file.CloseHandle(handle)
        except Exception:
            pass

    return disks, incurs_seek, bus_type, device_removable


def _classify_media_type(
    win_drive_type: int,
    incurs_seek: Optional[bool],
    bus_type: Optional[int],
    device_removable: Optional[bool],
) -> DriveMediaType:
    if win_drive_type == DRIVE_CDROM:
        return DriveMediaType.OPTICAL
    if win_drive_type == DRIVE_REMOTE:
        return DriveMediaType.NETWORK
    if win_drive_type == DRIVE_RAMDISK:
        return DriveMediaType.VIRTUAL

    if bus_type in (BUS_TYPE_VIRTUAL, BUS_TYPE_FILE_BACKED_VIRTUAL):
        return DriveMediaType.VIRTUAL
    if bus_type == BUS_TYPE_NVME:
        return DriveMediaType.NVME_SSD
    if bus_type in (BUS_TYPE_USB, BUS_TYPE_SD, BUS_TYPE_MMC):
        if win_drive_type == DRIVE_REMOVABLE or device_removable:
            return DriveMediaType.USB_FLASH
        return DriveMediaType.EXTERNAL_DRIVE
    if win_drive_type == DRIVE_REMOVABLE or device_removable:
        return DriveMediaType.USB_FLASH
    if incurs_seek is False:
        return DriveMediaType.SSD
    if incurs_seek is True:
        return DriveMediaType.HDD
    return DriveMediaType.UNKNOWN


def list_drives() -> list[DriveInfo]:
    """Enumerate all accessible Windows logical drives with capacity and media details."""
    if os.name != "nt":
        return []

    import win32api  # type: ignore
    import win32file  # type: ignore

    system_drive = os.environ.get("SystemDrive", "C:").upper().rstrip("\\")
    drives: list[DriveInfo] = []

    raw_strings = win32api.GetLogicalDriveStrings()
    root_paths = [p for p in raw_strings.split("\x00") if p]

    for root in root_paths:
        letter = root[:2].upper()
        win_dtype = win32file.GetDriveType(root)
        # Skip empty CD-ROM / unreadable drives gracefully
        try:
            free_avail, total_bytes, _total_free = win32api.GetDiskFreeSpaceEx(root)
        except Exception:
            continue

        if total_bytes <= 0:
            continue

        volume_name = ""
        filesystem = ""
        try:
            vol_info = win32api.GetVolumeInformation(root)
            volume_name = (vol_info[0] or "").strip()
            filesystem = (vol_info[4] or "").strip().upper()
        except Exception:
            pass

        disks, incurs_seek, bus_type, dev_removable = _query_volume_metadata(letter)
        media_type = _classify_media_type(win_dtype, incurs_seek, bus_type, dev_removable)

        drives.append(
            DriveInfo(
                drive_letter=letter,
                root_path=root,
                volume_name=volume_name,
                total_bytes=int(total_bytes),
                available_bytes=int(free_avail),
                media_type=media_type,
                filesystem=filesystem,
                physical_disk_numbers=disks,
                is_removable=(win_dtype == DRIVE_REMOVABLE) or bool(dev_removable),
                is_system_drive=(letter == system_drive),
                is_image_file=False,
                is_ready=True,
            )
        )

    return drives


def drive_info_from_image(image_path: str) -> DriveInfo:
    """Create a DriveInfo descriptor for an optional raw disk image file."""
    path = Path(image_path).resolve()
    size = path.stat().st_size if path.exists() else 0
    return DriveInfo(
        drive_letter="IMG",
        root_path=str(path),
        volume_name=path.name,
        total_bytes=size,
        available_bytes=0,
        media_type=DriveMediaType.VIRTUAL,
        filesystem="IMAGE",
        physical_disk_numbers=get_physical_disks_for_path(str(path)),
        is_removable=False,
        is_system_drive=False,
        is_image_file=True,
        is_ready=path.exists(),
    )


def get_drive_letter_for_path(path: str) -> str:
    """Return normalized Windows drive letter (e.g. 'C:') for a filesystem path, or ''."""
    if not path:
        return ""
    try:
        resolved = os.path.abspath(path)
        drive, _ = os.path.splitdrive(resolved)
        if len(drive) >= 2 and drive[1] == ":":
            return drive[:2].upper()
    except Exception:
        pass
    return ""


def get_physical_disks_for_path(path: str) -> tuple[int, ...]:
    """Resolve the Windows physical disk number(s) backing a given path or drive."""
    letter = get_drive_letter_for_path(path)
    if not letter:
        return ()
    disks, _, _, _ = _query_volume_metadata(letter)
    return disks


def is_same_physical_drive(source: DriveInfo, dest_path: str) -> tuple[bool, bool, tuple[int, ...]]:
    """Determine if dest_path resides on the same physical drive as source.

    Returns: (is_same_physical, is_same_drive_letter, dest_physical_disks)
    """
    dest_letter = get_drive_letter_for_path(dest_path)
    source_letter = source.drive_letter.upper() if not source.is_image_file else get_drive_letter_for_path(source.root_path)

    same_letter = bool(dest_letter and source_letter and dest_letter == source_letter)

    source_disks = source.physical_disk_numbers
    if not source_disks and source_letter:
        source_disks = get_physical_disks_for_path(source_letter + "\\")

    dest_disks = get_physical_disks_for_path(dest_path)

    if source_disks and dest_disks:
        same_physical = same_letter or bool(set(source_disks) & set(dest_disks))
        return same_physical, same_letter, dest_disks

    # Fallback when physical disk numbers aren't available (e.g., network/virtual mounts)
    return same_letter, same_letter, dest_disks
