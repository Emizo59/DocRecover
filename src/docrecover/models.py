"""Core data models for DocRecover."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional


class FileCategory(str, Enum):
    """Supported user-facing document categories."""

    WORD = "word"
    EXCEL = "excel"
    PDF = "pdf"
    POWERPOINT = "powerpoint"

    @property
    def extensions(self) -> tuple[str, ...]:
        return CATEGORY_EXTENSIONS[self]

    @classmethod
    def from_extension(cls, ext: str) -> Optional["FileCategory"]:
        normalized = ext.lower().lstrip(".")
        for category, exts in CATEGORY_EXTENSIONS.items():
            if normalized in exts:
                return category
        return None


CATEGORY_EXTENSIONS: dict[FileCategory, tuple[str, ...]] = {
    FileCategory.WORD: ("docx", "doc"),
    FileCategory.EXCEL: ("xlsx", "xls", "xlsm", "csv"),
    FileCategory.PDF: ("pdf",),
    FileCategory.POWERPOINT: ("pptx", "ppt"),
}

ALL_CATEGORIES: tuple[FileCategory, ...] = (
    FileCategory.WORD,
    FileCategory.EXCEL,
    FileCategory.PDF,
    FileCategory.POWERPOINT,
)


class RecoveryStatus(str, Enum):
    """Recovery health classification after real structural validation."""

    FULLY_RECOVERED = "fully_recovered"
    PARTIALLY_RECOVERED = "partially_recovered"
    INVALID = "invalid"


class MatchClassification(str, Enum):
    """Explicit 5-way distinction required for filename-targeted and general recovery."""

    EXACT_NAME_AND_CONTENT = "exact_name_and_content"
    MATCHING_NAME_NO_CONTENT = "matching_name_no_content"
    CONTENT_UNKNOWN_NAME = "content_unknown_name"
    PARTIAL_RECOVERY = "partial_recovery"
    INVALID_OR_CORRUPTED = "invalid_or_corrupted"


class ConfidenceLevel(str, Enum):
    """Confidence indicator for candidate identity and recoverability."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    METADATA_ONLY = "metadata_only"
    NONE = "none"


class FilenameMatchKind(str, Enum):
    """How a candidate's filename relates to the user's requested search query."""

    NONE = "none"
    EXACT = "exact"
    PARTIAL = "partial"
    METADATA_EVIDENCE = "metadata_evidence"


class DriveMediaType(str, Enum):
    """Detectable drive type categories."""

    NVME_SSD = "nvme_ssd"
    SSD = "ssd"
    HDD = "hdd"
    USB_FLASH = "usb_flash"
    EXTERNAL_DRIVE = "external_drive"
    OPTICAL = "optical"
    NETWORK = "network"
    VIRTUAL = "virtual"
    UNKNOWN = "unknown"


@dataclass(slots=True)
class DriveInfo:
    """Represents a selectable Windows drive or disk image source."""

    drive_letter: str  # e.g. "C:" (or "IMG" for optional disk image)
    root_path: str  # e.g. "C:\\" or path to image
    volume_name: str  # e.g. "Data" or ""
    total_bytes: int
    available_bytes: int
    media_type: DriveMediaType = DriveMediaType.UNKNOWN
    filesystem: str = ""  # Internal use only (never required from user)
    physical_disk_numbers: tuple[int, ...] = ()
    is_removable: bool = False
    is_system_drive: bool = False
    is_image_file: bool = False
    is_ready: bool = True

    @property
    def used_bytes(self) -> int:
        return max(0, self.total_bytes - self.available_bytes)

    @property
    def used_ratio(self) -> float:
        if self.total_bytes <= 0:
            return 0.0
        return min(1.0, max(0.0, self.used_bytes / self.total_bytes))

    @property
    def is_ssd(self) -> bool:
        return self.media_type in (DriveMediaType.NVME_SSD, DriveMediaType.SSD)

    @property
    def device_path(self) -> str:
        if self.is_image_file:
            return self.root_path
        letter = self.drive_letter.rstrip(":\\")
        return f"\\\\.\\{letter}:"


@dataclass(slots=True)
class DataSource:
    """Describes how to read a candidate file's bytes strictly read-only."""

    kind: str  # "file" | "memory" | "runs" | "none"
    path: str = ""  # File path (for kind="file") or device/image path (for kind="runs")
    data: Optional[bytes] = None  # Resident bytes (for kind="memory")
    runs: tuple[tuple[int, int], ...] = ()  # (byte_offset, byte_length), offset=-1 means sparse zeros
    real_size: int = 0


@dataclass(slots=True)
class ValidationResult:
    """Real format/integrity validation output for a candidate file."""

    status: RecoveryStatus
    integrity_score: int  # 0..100
    summary_key: str  # i18n key explaining the validation finding in plain language
    summary_params: dict[str, object] = field(default_factory=dict)
    detected_category: Optional[FileCategory] = None
    detected_extension: str = ""
    sheet_names: tuple[str, ...] = ()
    cell_count: int = 0
    formula_count: int = 0
    internal_metadata_text: str = ""  # Extracted docProps/core.xml / workbook metadata for reliable evidence


@dataclass(slots=True)
class RecoveredFile:
    """A discovered document candidate (deleted, active matching, metadata-only, or carved)."""

    candidate_id: str
    filename: str
    category: FileCategory
    extension: str
    size_bytes: int
    status: RecoveryStatus
    integrity_score: int  # 0..100
    integrity_summary_key: str
    integrity_summary_params: dict[str, object] = field(default_factory=dict)
    original_location: str = ""  # Empty if unknown (e.g. deep carved)
    deleted_time: Optional[datetime] = None
    # "recycle_bin" | "active_fs" | "ntfs" | "ntfs_index" | "fat32" | "exfat" | "carved"
    discovery_method: str = ""
    source: DataSource = field(default_factory=lambda: DataSource(kind="memory", data=b""))
    dedup_key: str = ""
    match_kind: FilenameMatchKind = FilenameMatchKind.NONE
    match_classification: MatchClassification = MatchClassification.EXACT_NAME_AND_CONTENT
    confidence: ConfidenceLevel = ConfidenceLevel.HIGH
    preview_available: bool = True
    has_content: bool = True
    sheet_names: tuple[str, ...] = ()
    evidence_note: str = ""  # Internal metadata match snippet when reliable evidence exists


@dataclass(slots=True)
class ScanConfig:
    """Configuration for a scan session."""

    drive: DriveInfo
    categories: tuple[FileCategory, ...] = ALL_CATEGORIES
    filename_query: str = ""  # Case-insensitive exact/partial target filename (NEVER autocorrected)
    deep_scan: bool = False  # Optional deep raw carving pass
    include_invalid: bool = True
    max_carve_size_mb: int = 50
    recycle_bin_only: bool = False  # True when running without Admin and user chose quick scan


@dataclass(slots=True)
class ScanProgress:
    """Real-time progress snapshot emitted during scanning."""

    stage_key: str  # i18n key for plain-language stage description
    stage_index: int
    total_stages: int
    percent: Optional[float]  # 0.0..100.0, or None ONLY while genuinely counting initial entries
    elapsed_seconds: float
    files_found: int
    counts_by_category: dict[FileCategory, int] = field(default_factory=dict)
    bytes_processed: int = 0
    total_bytes: int = 0
    items_processed: int = 0
    total_items: int = 0
    detail_text: str = ""


@dataclass(slots=True)
class ScanSummary:
    """Final outcome of a scan run."""

    files: list[RecoveredFile]
    elapsed_seconds: float
    cancelled: bool = False
    used_admin_raw_access: bool = False
    limited_permissions_notice: bool = False
    deep_scan_ran: bool = False
    filename_query: str = ""
    error_key: str = ""
    error_detail: str = ""


@dataclass(slots=True)
class DestinationSafety:
    """Safety evaluation for a recovery destination folder."""

    dest_path: str
    exists_or_creatable: bool
    is_writable: bool
    is_same_physical_drive: bool
    is_same_drive_letter: bool
    source_disks: tuple[int, ...] = ()
    dest_disks: tuple[int, ...] = ()
    available_bytes: int = 0
    required_bytes: int = 0

    @property
    def has_enough_space(self) -> bool:
        return self.available_bytes >= self.required_bytes


@dataclass(slots=True)
class FileRecoveryOutcome:
    """Result for a single recovered file."""

    candidate: RecoveredFile
    success: bool
    saved_path: str = ""
    bytes_written: int = 0
    error_key: str = ""
    error_detail: str = ""


@dataclass(slots=True)
class RecoveryReport:
    """Summary of a completed recovery job."""

    destination_dir: str
    outcomes: list[FileRecoveryOutcome]
    cancelled: bool = False

    @property
    def succeeded_count(self) -> int:
        return sum(1 for o in self.outcomes if o.success)

    @property
    def failed_count(self) -> int:
        return sum(1 for o in self.outcomes if not o.success)

    @property
    def fully_recovered_count(self) -> int:
        return sum(
            1
            for o in self.outcomes
            if o.success and o.candidate.status == RecoveryStatus.FULLY_RECOVERED
        )

    @property
    def partially_recovered_count(self) -> int:
        return sum(
            1
            for o in self.outcomes
            if o.success and o.candidate.status == RecoveryStatus.PARTIALLY_RECOVERED
        )
