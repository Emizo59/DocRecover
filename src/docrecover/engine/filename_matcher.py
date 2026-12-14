"""Strict case-insensitive filename matching & candidate classification (zero autocorrect)."""

from __future__ import annotations

import re
from pathlib import Path

from docrecover.models import (
    ConfidenceLevel,
    FilenameMatchKind,
    MatchClassification,
    RecoveredFile,
    RecoveryStatus,
)

_WHITESPACE_RE = re.compile(r"\s+")
_SEP_RE = re.compile(r"[\s_\-.]+")


def normalize_query(query: str) -> str:
    """Normalize whitespace and case ONLY. Never autocorrects spelling (e.g. preserves 'paymend')."""
    return _WHITESPACE_RE.sub(" ", (query or "").strip()).lower()


def _split_tokens(text: str) -> list[str]:
    return [tok for tok in _SEP_RE.split(text.lower().strip()) if tok]


def match_filename(filename: str, query: str) -> FilenameMatchKind:
    """Match a filename against `query` case-insensitively with verbatim spelling preservation.

    IMPORTANT:
    - Never performs fuzzy spell-correction (e.g. 'paymend' will NEVER match 'payment').
    - Returns EXACT when full name or stem matches verbatim (ignoring case and extra spaces).
    - Returns PARTIAL when the literal query is a substring of the filename/stem, or when every
      literal token from the query appears verbatim in the filename (handling separators like `_` or `-`).
    """
    q_norm = normalize_query(query)
    if not q_norm:
        return FilenameMatchKind.NONE

    fname = (filename or "").strip()
    if not fname:
        return FilenameMatchKind.NONE

    fname_norm = normalize_query(fname)
    p = Path(fname)
    stem_norm = normalize_query(p.stem)
    q_path = Path(q_norm)
    q_has_ext = bool(q_path.suffix and len(q_path.suffix) <= 6 and " " not in q_path.suffix)
    q_stem_norm = normalize_query(q_path.stem) if q_has_ext else q_norm

    # 1. Exact match (full filename or exact stem)
    if fname_norm == q_norm:
        return FilenameMatchKind.EXACT
    if not q_has_ext and stem_norm == q_norm:
        return FilenameMatchKind.EXACT

    # 2. Literal substring partial match (e.g. "Copy of sales and paymend 2026.xlsx", "~$sales and paymend 2026.xlsx")
    if q_norm in fname_norm or q_norm in stem_norm:
        return FilenameMatchKind.PARTIAL
    if q_has_ext and q_stem_norm and q_stem_norm in stem_norm:
        return FilenameMatchKind.PARTIAL

    # 3. Verbatim multi-token match (e.g. "sales_and_paymend_2026.xlsx" for query "sales and paymend 2026")
    # Every literal token must appear verbatim — 'paymend' NEVER matches 'payment'.
    q_tokens = _split_tokens(q_stem_norm)
    if len(q_tokens) >= 2:
        f_tokens = set(_split_tokens(stem_norm))
        if all(tok in f_tokens for tok in q_tokens):
            return FilenameMatchKind.PARTIAL

    return FilenameMatchKind.NONE


def match_internal_metadata(metadata_text: str, query: str) -> tuple[bool, str]:
    """Check if internal workbook metadata (title/subject/sheet names) provides reliable literal evidence.

    Never relies on file size or fuzzy spelling changes. Returns (matched, evidence_excerpt).
    """
    q_norm = normalize_query(query)
    if not q_norm or not metadata_text:
        return False, ""

    meta_norm = normalize_query(metadata_text)
    if q_norm in meta_norm:
        idx = meta_norm.find(q_norm)
        excerpt = metadata_text[max(0, idx - 20) : idx + len(q_norm) + 40].strip()
        return True, excerpt

    q_path = Path(q_norm)
    q_stem = normalize_query(q_path.stem) if (q_path.suffix and len(q_path.suffix) <= 6) else q_norm
    q_tokens = _split_tokens(q_stem)
    if len(q_tokens) >= 2:
        meta_tokens = set(_split_tokens(meta_norm))
        if all(tok in meta_tokens for tok in q_tokens):
            return True, metadata_text[:100].strip()

    return False, ""


def classify_candidate(
    candidate: RecoveredFile,
    query: str = "",
) -> tuple[MatchClassification, ConfidenceLevel, bool]:
    """Compute exact (MatchClassification, ConfidenceLevel, preview_available) for a candidate."""
    is_carved = candidate.discovery_method == "carved" or not candidate.filename or candidate.filename.startswith("Recovered_")
    has_query = bool(normalize_query(query))

    # Case 1: Metadata-only filename hit (no surviving content / empty / zeroed / unallocated)
    if not candidate.has_content or candidate.source.kind == "none":
        if candidate.match_kind in (FilenameMatchKind.EXACT, FilenameMatchKind.PARTIAL):
            return (
                MatchClassification.MATCHING_NAME_NO_CONTENT,
                ConfidenceLevel.METADATA_ONLY,
                False,
            )
        return (
            MatchClassification.INVALID_OR_CORRUPTED,
            ConfidenceLevel.NONE,
            False,
        )

    # Case 2: Invalid / corrupted bytes (overwritten clusters)
    if candidate.status == RecoveryStatus.INVALID:
        if has_query and candidate.match_kind in (FilenameMatchKind.EXACT, FilenameMatchKind.PARTIAL):
            # Matching filename was found, but its data blocks were overwritten/zeroed!
            return (
                MatchClassification.MATCHING_NAME_NO_CONTENT,
                ConfidenceLevel.METADATA_ONLY,
                False,
            )
        return (
            MatchClassification.INVALID_OR_CORRUPTED,
            ConfidenceLevel.NONE,
            False,
        )

    # Case 3: Carved / unknown original filename
    if is_carved:
        if candidate.status == RecoveryStatus.PARTIALLY_RECOVERED:
            conf = ConfidenceLevel.MEDIUM if candidate.match_kind == FilenameMatchKind.METADATA_EVIDENCE else ConfidenceLevel.LOW
            return MatchClassification.PARTIAL_RECOVERY, conf, True
        conf = ConfidenceLevel.MEDIUM if candidate.match_kind == FilenameMatchKind.METADATA_EVIDENCE else ConfidenceLevel.LOW
        return MatchClassification.CONTENT_UNKNOWN_NAME, conf, True

    # Case 4: Partial recovery with known filename
    if candidate.status == RecoveryStatus.PARTIALLY_RECOVERED:
        conf = ConfidenceLevel.MEDIUM if candidate.match_kind == FilenameMatchKind.EXACT else ConfidenceLevel.LOW
        return MatchClassification.PARTIAL_RECOVERY, conf, True

    # Case 5: Intact content with known original filename
    if has_query:
        if candidate.match_kind == FilenameMatchKind.EXACT:
            return MatchClassification.EXACT_NAME_AND_CONTENT, ConfidenceLevel.HIGH, True
        if candidate.match_kind == FilenameMatchKind.PARTIAL:
            return MatchClassification.EXACT_NAME_AND_CONTENT, ConfidenceLevel.MEDIUM, True
        return MatchClassification.CONTENT_UNKNOWN_NAME, ConfidenceLevel.LOW, True

    return MatchClassification.EXACT_NAME_AND_CONTENT, ConfidenceLevel.HIGH, True
