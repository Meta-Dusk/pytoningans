"""Centralized input validation, safety limits, and mod size classification."""
from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Literal, Optional

# ---------------------------------------------------------------------------
# Text & Metadata Limits
# ---------------------------------------------------------------------------
MAX_CREATOR_HANDLE_LEN: int = 32
MAX_CREATOR_BIO_LEN: int = 240
MAX_MOD_ID_LEN: int = 64
MAX_ITEM_NAME_LEN: int = 80
MAX_DESCRIPTION_LEN: int = 1000
MAX_CHANGELOG_LEN: int = 4000
MAX_TAG_LEN: int = 24
MAX_TAG_COUNT: int = 10
MAX_VERSION_LEN: int = 32

# ---------------------------------------------------------------------------
# Lenient Archive & File Safety Limits
# ---------------------------------------------------------------------------
MAX_ARCHIVE_COMPRESSED_BYTES: int = 250 * 1024 * 1024  # 250 MB
MAX_ARCHIVE_EXTRACTED_BYTES: int = 500 * 1024 * 1024  # 500 MB
MAX_ARCHIVE_SINGLE_FILE_BYTES: int = 100 * 1024 * 1024  # 100 MB
MAX_ARCHIVE_FILE_COUNT: int = 5000
MAX_MANIFEST_JSON_BYTES: int = 1 * 1024 * 1024  # 1 MB
MAX_COLLECTION_JSON_BYTES: int = 512 * 1024  # 512 KB

# ---------------------------------------------------------------------------
# Mod Browser Size Color-Coding Thresholds
# ---------------------------------------------------------------------------
MOD_SIZE_WARN_BYTES: int = 25 * 1024 * 1024  # 25 MB
MOD_SIZE_LARGE_BYTES: int = 100 * 1024 * 1024  # 100 MB

type ModSizeTier = Literal["normal", "warn", "large"]

SAFE_MOD_ID_RE: re.Pattern[str] = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
GITHUB_USERNAME_RE: re.Pattern[str] = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")


def classify_mod_size(size_bytes: int) -> ModSizeTier:
    """Classifies a mod/modpack byte size into a visual warning tier."""
    if size_bytes >= MOD_SIZE_LARGE_BYTES:
        return "large"
    if size_bytes >= MOD_SIZE_WARN_BYTES:
        return "warn"
    return "normal"


def _has_control_chars(value: str, *, allow_newlines: bool) -> bool:
    for ch in value:
        code: int = ord(ch)
        if allow_newlines and ch in ("\n", "\r", "\t"):
            continue
        if code < 32 or code == 127:
            return True
    return False


def validate_safe_mod_id(mod_id: str) -> tuple[bool, str]:
    """Validates that `mod_id` is a safe filesystem/catalog slug."""
    if not mod_id:
        return False, "Mod ID cannot be empty."
    if mod_id in (".", "..") or "/" in mod_id or "\\" in mod_id or ":" in mod_id:
        return False, f"Mod ID '{mod_id}' contains forbidden path characters."
    if _has_control_chars(mod_id, allow_newlines=False):
        return False, f"Mod ID '{mod_id}' contains control characters."
    if len(mod_id) > MAX_MOD_ID_LEN:
        return False, f"Mod ID must be {MAX_MOD_ID_LEN} characters or fewer."
    if not SAFE_MOD_ID_RE.match(mod_id):
        return (
            False,
            f"Mod ID '{mod_id}' may only contain letters, numbers, hyphens, and underscores.",
        )
    return True, ""


def resolve_safe_child_dir(parent_dir: Path, child_name: str) -> Optional[Path]:
    """Returns a resolved child path strictly inside `parent_dir`, or None if unsafe."""
    ok, _ = validate_safe_mod_id(child_name)
    if not ok:
        return None
    base: Path = parent_dir.resolve()
    candidate: Path = (base / child_name).resolve()
    if candidate == base or not candidate.is_relative_to(base):
        return None
    return candidate


def sanitize_github_username(username: Optional[str]) -> Optional[str]:
    """Returns a validated GitHub handle (without leading '@'), or None."""
    if not username:
        return None
    cleaned: str = username.strip().lstrip("@")
    if not cleaned or not GITHUB_USERNAME_RE.match(cleaned):
        return None
    return cleaned


def validate_creator_handle(handle: str) -> tuple[bool, str]:
    """Validates a creator display handle."""
    cleaned: str = handle.strip()
    if not cleaned:
        return False, "Creator handle cannot be empty."
    if len(cleaned) > MAX_CREATOR_HANDLE_LEN:
        return (
            False,
            f"Creator handle must be {MAX_CREATOR_HANDLE_LEN} characters or fewer.",
        )
    if _has_control_chars(cleaned, allow_newlines=False):
        return False, "Creator handle cannot contain newlines or control characters."
    return True, ""


def validate_creator_bio(bio: str) -> tuple[bool, str]:
    """Validates a creator bio string."""
    if len(bio) > MAX_CREATOR_BIO_LEN:
        return False, f"Bio must be {MAX_CREATOR_BIO_LEN} characters or fewer."
    if _has_control_chars(bio, allow_newlines=True):
        return False, "Bio contains invalid control characters."
    return True, ""


def validate_text_length(
    value: str,
    *,
    field_name: str,
    max_len: int,
    allow_empty: bool = True,
) -> tuple[bool, str]:
    """Validates non-emptiness (optional) and maximum length for a text field."""
    if not allow_empty and not value.strip():
        return False, f"{field_name} cannot be empty."
    if len(value) > max_len:
        return False, f"{field_name} must be {max_len} characters or fewer."
    return True, ""


def normalize_tags(raw_tags: Sequence[str] | str) -> list[str]:
    """Normalizes, deduplicates, truncates, and caps a list of tags."""
    if isinstance(raw_tags, str):
        items = raw_tags.split(",")
    else:
        items = [str(item) for item in raw_tags]
    seen: set[str] = set()
    result: list[str] = []
    for raw in items:
        cleaned: str = raw.strip().lower()[:MAX_TAG_LEN]
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        result.append(cleaned)
        if len(result) >= MAX_TAG_COUNT:
            break
    return result
