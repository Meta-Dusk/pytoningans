"""Immutable data models for application update checks and installer downloads."""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum, unique
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from pathlib import Path


@unique
class UpdateCheckStatus(StrEnum):
    """Outcome category returned by the GitHub Releases update checker."""

    UP_TO_DATE = "up_to_date"
    UPDATE_AVAILABLE = "update_available"
    NO_RELEASE = "no_release"
    ERROR = "error"


@dataclass(frozen=True, slots=True, kw_only=True)
class ReleaseAssetInfo:
    """Metadata for a single downloadable Windows installer release asset."""

    name: str
    download_url: str
    size_bytes: int = 0
    sha256_digest: str = ""
    is_console_variant: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class UpdateCheckResult:
    """Normalized result of checking GitHub Releases for a newer stable build."""

    status: UpdateCheckStatus
    current_version: str
    latest_version: str = ""
    release_name: str = ""
    release_url: str = ""
    release_notes: str = ""
    published_at: str = ""
    installer_asset: Optional[ReleaseAssetInfo] = None
    all_installer_assets: tuple[ReleaseAssetInfo, ...] = ()
    message: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class UpdateDownloadResult:
    """Outcome of downloading and verifying a release installer executable."""

    success: bool
    message: str
    installer_path: Optional[Path] = None
    sha256: str = ""
    size_bytes: int = 0
