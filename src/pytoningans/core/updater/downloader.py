"""Safe HTTPS downloader and Windows launcher for release installer executables."""
from __future__ import annotations

import hashlib, os, sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Optional

from .checker import is_allowed_release_url
from .models import ReleaseAssetInfo, UpdateDownloadResult

if TYPE_CHECKING:
    from http.client import HTTPMessage
    import threading
    from typing import IO

type OptionalProgressCallback = Optional[Callable[[int, int], None]]

MAX_INSTALLER_BYTES: int = 250 * 1024 * 1024
_CHUNK_SIZE: int = 65536


class _SafeReleaseRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Restricts redirects strictly to allowlisted HTTPS GitHub download hosts."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> Optional[urllib.request.Request]:
        if not is_allowed_release_url(newurl):
            raise urllib.error.URLError(
                f"Blocked redirect to untrusted host: {newurl}"
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _cleanup_part_file(part_path: Path) -> None:
    try:
        if part_path.exists():
            part_path.unlink()
    except OSError:
        pass


def download_installer_asset(
    asset: ReleaseAssetInfo,
    dest_dir: Path,
    *,
    on_progress: OptionalProgressCallback = None,
    cancel_event: Optional[threading.Event] = None,
    timeout_sec: float = 30.0,
) -> UpdateDownloadResult:
    """Streams an installer asset to `dest_dir` with optional SHA-256 verification."""
    if not is_allowed_release_url(asset.download_url):
        return UpdateDownloadResult(
            success=False,
            message="Download URL is not an allowed HTTPS GitHub release host.",
        )

    safe_name: str = Path(asset.name).name
    if not safe_name or not safe_name.lower().endswith(".exe"):
        return UpdateDownloadResult(
            success=False,
            message=f"Invalid installer filename: '{asset.name}'.",
        )

    resolved_dir: Path = dest_dir.resolve()
    resolved_dir.mkdir(parents=True, exist_ok=True)
    dest_path: Path = (resolved_dir / safe_name).resolve()
    if dest_path.parent != resolved_dir:
        return UpdateDownloadResult(
            success=False,
            message="Resolved installer path escaped destination directory.",
        )

    part_path: Path = dest_path.with_suffix(dest_path.suffix + ".part")
    _cleanup_part_file(part_path)

    opener = urllib.request.build_opener(_SafeReleaseRedirectHandler())
    req = urllib.request.Request(
        asset.download_url,
        headers={"User-Agent": "PyToNingans-Updater"},
    )
    hasher = hashlib.sha256()
    downloaded: int = 0
    expected_total: int = asset.size_bytes if asset.size_bytes > 0 else 0

    try:
        with opener.open(req, timeout=timeout_sec) as resp:
            if expected_total <= 0:
                header_len = resp.headers.get("Content-Length")
                if header_len and header_len.isdigit():
                    expected_total = int(header_len)

            with open(part_path, "wb") as out:
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        _cleanup_part_file(part_path)
                        return UpdateDownloadResult(
                            success=False,
                            message="Download cancelled.",
                        )
                    chunk: bytes = resp.read(_CHUNK_SIZE)
                    if not chunk:
                        break
                    downloaded += len(chunk)
                    if downloaded > MAX_INSTALLER_BYTES:
                        _cleanup_part_file(part_path)
                        return UpdateDownloadResult(
                            success=False,
                            message="Installer exceeded the 250 MB safety limit.",
                        )
                    out.write(chunk)
                    hasher.update(chunk)
                    if on_progress is not None:
                        on_progress(downloaded, expected_total)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        _cleanup_part_file(part_path)
        return UpdateDownloadResult(
            success=False,
            message=f"Download failed: {exc}",
        )

    actual_sha256: str = hasher.hexdigest().lower()
    if asset.sha256_digest and actual_sha256 != asset.sha256_digest.lower():
        _cleanup_part_file(part_path)
        return UpdateDownloadResult(
            success=False,
            message=(
                "Downloaded installer failed SHA-256 integrity verification. "
                "Please try again or download directly from GitHub."
            ),
            sha256=actual_sha256,
            size_bytes=downloaded,
        )

    try:
        part_path.replace(dest_path)
    except OSError as exc:
        _cleanup_part_file(part_path)
        return UpdateDownloadResult(
            success=False,
            message=f"Could not finalize downloaded installer: {exc}",
        )

    return UpdateDownloadResult(
        success=True,
        message=f"Downloaded {safe_name}.",
        installer_path=dest_path,
        sha256=actual_sha256,
        size_bytes=downloaded,
    )


def launch_installer(installer_path: Path) -> tuple[bool, str]:
    """Launches a verified Windows installer using ShellExecuteW for clean UAC."""
    if not installer_path.is_file() or installer_path.suffix.lower() != ".exe":
        return False, f"Installer executable not found: {installer_path}"
    if sys.platform != "win32":
        return False, "Windows installer cannot be executed on this platform."
    try:
        os.startfile(str(installer_path))
    except OSError as exc:
        return False, f"Failed to launch installer: {exc}"
    return True, "Installer launched."
