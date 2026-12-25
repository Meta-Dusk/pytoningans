"""GitHub Releases update checker for stable PyToNingans builds."""
from __future__ import annotations

import ctypes, json, re, sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Optional

from ...utils.paths import get_app_version, is_compiled
from ..mod_manager.versioning import parse_semver
from .models import ReleaseAssetInfo, UpdateCheckResult, UpdateCheckStatus

GITHUB_REPO_OWNER: str = "Meta-Dusk"
GITHUB_REPO_NAME: str = "pytoningans"
LATEST_RELEASE_API_URL: str = (
    f"https://api.github.com/repos/{GITHUB_REPO_OWNER}/"
    f"{GITHUB_REPO_NAME}/releases/latest"
)
RELEASES_PAGE_URL: str = (
    f"https://github.com/{GITHUB_REPO_OWNER}/{GITHUB_REPO_NAME}/releases"
)
ALLOWED_RELEASE_DOWNLOAD_HOSTS: frozenset[str] = frozenset(
    {
        "github.com",
        "objects.githubusercontent.com",
        "release-assets.githubusercontent.com",
    }
)

_SHA256_HEX_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def is_console_build() -> bool:
    """Returns True when running a compiled Windows build with an attached console."""
    if sys.platform != "win32" or not is_compiled():
        return False
    try:
        return bool(ctypes.windll.kernel32.GetConsoleWindow())
    except Exception:
        return False


def is_allowed_release_url(url: str) -> bool:
    """Checks that `url` uses HTTPS and points to an allowlisted GitHub download host."""
    try:
        parsed = urllib.parse.urlparse(url.strip())
    except ValueError:
        return False
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        return False
    return parsed.hostname.lower() in ALLOWED_RELEASE_DOWNLOAD_HOSTS


def parse_sha256_digest(raw_digest: Any) -> str:
    """Extracts a lowercase 64-char SHA-256 hex digest from GitHub asset metadata."""
    if not isinstance(raw_digest, str):
        return ""
    text: str = raw_digest.strip()
    if text.lower().startswith("sha256:"):
        text = text[7:].strip()
    return text.lower() if _SHA256_HEX_RE.match(text) else ""


def _normalize_version_label(raw: str) -> str:
    cleaned: str = raw.strip()
    if cleaned.startswith(("v", "V")):
        cleaned = cleaned[1:].strip()
    return cleaned


def select_installer_asset(
    raw_assets: list[dict[str, Any]],
    *,
    prefer_console: bool,
) -> tuple[Optional[ReleaseAssetInfo], tuple[ReleaseAssetInfo, ...]]:
    """Filters Windows installer `.exe` assets and selects the best matching variant."""
    installers: list[ReleaseAssetInfo] = []
    for raw in raw_assets:
        if not isinstance(raw, dict):
            continue
        name: str = str(raw.get("name") or "").strip()
        download_url: str = str(raw.get("browser_download_url") or "").strip()
        lower_name: str = name.lower()
        is_installer: bool = lower_name.endswith("-win64-installer.exe") or (
            lower_name.endswith(".exe") and "installer" in lower_name
        )
        if not is_installer or not is_allowed_release_url(download_url):
            continue
        raw_size: Any = raw.get("size", 0)
        size_bytes: int = int(raw_size) if isinstance(raw_size, int) and raw_size >= 0 else 0
        installers.append(
            ReleaseAssetInfo(
                name=name,
                download_url=download_url,
                size_bytes=size_bytes,
                sha256_digest=parse_sha256_digest(raw.get("digest")),
                is_console_variant="-with-console-" in lower_name,
            )
        )

    if not installers:
        return None, ()

    matched: Optional[ReleaseAssetInfo] = next(
        (asset for asset in installers if asset.is_console_variant == prefer_console),
        installers[0],
    )
    return matched, tuple(installers)


def _fetch_latest_release_json(
    current_version: str, timeout_sec: float
) -> dict[str, Any]:
    req = urllib.request.Request(
        LATEST_RELEASE_API_URL,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"PyToNingans/{current_version}",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        payload: bytes = resp.read()
    data: Any = json.loads(payload.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Unexpected GitHub Releases response format.")
    return data


def _build_check_error(
    status: UpdateCheckStatus,
    current_version: str,
    message: str,
) -> UpdateCheckResult:
    return UpdateCheckResult(
        status=status,
        current_version=current_version,
        release_url=RELEASES_PAGE_URL,
        message=message,
    )


def check_for_updates(
    current_version: Optional[str] = None,
    *,
    timeout_sec: float = 10.0,
    prefer_console: Optional[bool] = None,
) -> UpdateCheckResult:
    """Checks GitHub Releases for a newer stable release (skips drafts/pre-releases)."""
    cur_ver: str = _normalize_version_label(current_version or get_app_version())
    want_console: bool = (
        is_console_build() if prefer_console is None else prefer_console
    )

    try:
        data: dict[str, Any] = _fetch_latest_release_json(cur_ver, timeout_sec)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return _build_check_error(
                UpdateCheckStatus.NO_RELEASE,
                cur_ver,
                "No published stable releases found on GitHub yet.",
            )
        if exc.code == 403:
            return _build_check_error(
                UpdateCheckStatus.ERROR,
                cur_ver,
                "GitHub API rate limit reached. Try again later or open Releases.",
            )
        return _build_check_error(
            UpdateCheckStatus.ERROR,
            cur_ver,
            f"GitHub returned HTTP {exc.code} while checking for updates.",
        )
    except (urllib.error.URLError, TimeoutError, OSError):
        return _build_check_error(
            UpdateCheckStatus.ERROR,
            cur_ver,
            "Could not reach GitHub. Check your internet connection and try again.",
        )
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
        return _build_check_error(
            UpdateCheckStatus.ERROR,
            cur_ver,
            f"Invalid response from GitHub Releases: {exc}",
        )

    if data.get("draft") or data.get("prerelease"):
        return _build_check_error(
            UpdateCheckStatus.NO_RELEASE,
            cur_ver,
            "Latest GitHub release is not a stable release.",
        )

    tag_name: str = str(data.get("tag_name") or "").strip()
    latest_ver: str = _normalize_version_label(tag_name)
    parsed_latest: Optional[tuple[int, ...]] = parse_semver(latest_ver)
    parsed_current: Optional[tuple[int, ...]] = parse_semver(cur_ver)
    if parsed_latest is None or parsed_current is None:
        return _build_check_error(
            UpdateCheckStatus.ERROR,
            cur_ver,
            f"Could not compare versions ('{cur_ver}' vs '{tag_name}').",
        )

    release_url: str = str(data.get("html_url") or RELEASES_PAGE_URL).strip()
    release_name: str = str(data.get("name") or tag_name or f"v{latest_ver}").strip()
    release_notes: str = str(data.get("body") or "").strip()
    published_at: str = str(data.get("published_at") or "").strip()
    raw_assets: Any = data.get("assets")
    asset_list: list[dict[str, Any]] = raw_assets if isinstance(raw_assets, list) else []
    matched_asset, all_assets = select_installer_asset(
        asset_list, prefer_console=want_console
    )

    if parsed_latest > parsed_current:
        return UpdateCheckResult(
            status=UpdateCheckStatus.UPDATE_AVAILABLE,
            current_version=cur_ver,
            latest_version=latest_ver,
            release_name=release_name,
            release_url=release_url,
            release_notes=release_notes,
            published_at=published_at,
            installer_asset=matched_asset,
            all_installer_assets=all_assets,
            message=f"PyToNingans v{latest_ver} is available (current: v{cur_ver}).",
        )

    return UpdateCheckResult(
        status=UpdateCheckStatus.UP_TO_DATE,
        current_version=cur_ver,
        latest_version=latest_ver,
        release_name=release_name,
        release_url=release_url,
        release_notes=release_notes,
        published_at=published_at,
        installer_asset=matched_asset,
        all_installer_assets=all_assets,
        message=f"You are up to date (v{cur_ver}).",
    )
