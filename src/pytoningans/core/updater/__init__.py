"""UI-free GitHub Releases update checker and installer download utilities."""
from .checker import (
    ALLOWED_RELEASE_DOWNLOAD_HOSTS,
    GITHUB_REPO_NAME,
    GITHUB_REPO_OWNER,
    LATEST_RELEASE_API_URL,
    RELEASES_PAGE_URL,
    check_for_updates,
    is_allowed_release_url,
    is_console_build,
    parse_sha256_digest,
    select_installer_asset,
)
from .downloader import (
    MAX_INSTALLER_BYTES,
    OptionalProgressCallback,
    download_installer_asset,
    launch_installer,
)
from .models import (
    ReleaseAssetInfo,
    UpdateCheckResult,
    UpdateCheckStatus,
    UpdateDownloadResult,
)

__all__ = [
    "ALLOWED_RELEASE_DOWNLOAD_HOSTS",
    "GITHUB_REPO_NAME",
    "GITHUB_REPO_OWNER",
    "LATEST_RELEASE_API_URL",
    "MAX_INSTALLER_BYTES",
    "OptionalProgressCallback",
    "RELEASES_PAGE_URL",
    "ReleaseAssetInfo",
    "UpdateCheckResult",
    "UpdateCheckStatus",
    "UpdateDownloadResult",
    "check_for_updates",
    "download_installer_asset",
    "is_allowed_release_url",
    "is_console_build",
    "launch_installer",
    "parse_sha256_digest",
    "select_installer_asset",
]
