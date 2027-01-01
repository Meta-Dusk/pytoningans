"""Offline-first documentation management, safe archive extraction, and download utilities."""
from __future__ import annotations

import json, shutil, socket, stat
import tempfile, zipfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Optional

from ..utils import (
    get_base_path, get_offline_docs_directory, get_settings_path, is_compiled
)

if TYPE_CHECKING:
    from http.client import HTTPMessage
    import threading
    from typing import IO

DOCS_SITE_URL: str = "https://meta-dusk.github.io/pytoningans/docs/"
DOCS_ARCHIVE_URLS: tuple[str, ...] = (
    "https://codeload.github.com/Meta-Dusk/pytoningans/zip/refs/heads/stable",
    "https://github.com/Meta-Dusk/pytoningans/archive/refs/heads/stable.zip",
)
ALLOWED_DOCS_DOWNLOAD_HOSTS: frozenset[str] = frozenset(
    {"github.com", "codeload.github.com"}
)
MAX_DOCS_ZIP_BYTES: int = 25 * 1024 * 1024
MAX_DOCS_EXTRACTED_BYTES: int = 50 * 1024 * 1024
MAX_DOCS_FILE_COUNT: int = 500
ALLOWED_DOCS_EXTENSIONS: frozenset[str] = frozenset(
    {".md", ".png", ".jpg", ".jpeg", ".webp", ".gif"}
)
DOCS_META_FILENAME: str = ".docs_meta.json"
_SKIPPED_DOC_PREFIXES: tuple[str, ...] = ("stylesheets/",)
_SKIPPED_DOC_FILES: frozenset[str] = frozenset(
    {"assets/favicon.ico", "assets/logo.png"}
)
_CHUNK_SIZE: int = 65536


@dataclass(frozen=True, slots=True, kw_only=True)
class OfflineDocsStatus:
    """Describes whether offline documentation is available and where it lives."""

    is_installed: bool
    source: str  # "user" | "workspace" | "bundled" | "none"
    docs_dir: Optional[Path]
    can_delete: bool
    file_count: int = 0
    total_bytes: int = 0
    downloaded_at: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class DocsDownloadResult:
    """Outcome of downloading or extracting the offline documentation bundle."""

    success: bool
    message: str
    docs_dir: Optional[Path] = None
    file_count: int = 0
    total_bytes: int = 0


def is_allowed_docs_url(url: str) -> bool:
    """Returns True only for HTTPS URLs hosted on allowlisted GitHub domains."""
    parsed = urllib.parse.urlparse(url.strip())
    if parsed.scheme.lower() != "https":
        return False
    host: str = (parsed.hostname or "").lower()
    return host in ALLOWED_DOCS_DOWNLOAD_HOSTS


def check_internet_connection(timeout_sec: float = 3.0) -> bool:
    """Performs a lightweight TCP reachability check to GitHub over HTTPS (443)."""
    try:
        with socket.create_connection(("github.com", 443), timeout=timeout_sec):
            return True
    except OSError:
        return False


def doc_rel_path_to_online_url(rel_path: str) -> str:
    """Maps a relative `docs/` Markdown path to its GitHub Pages URL."""
    cleaned: str = rel_path.replace("\\", "/").lstrip("/")
    if not cleaned or cleaned == "index.md":
        return DOCS_SITE_URL
    if cleaned.endswith("/index.md"):
        return f"{DOCS_SITE_URL}{cleaned[:-len('index.md')]}"
    if cleaned.endswith(".md"):
        return f"{DOCS_SITE_URL}{cleaned[:-3]}/"
    return f"{DOCS_SITE_URL}{cleaned}"


def _scan_docs_dir(directory: Path) -> tuple[int, int, int, str]:
    """Returns `(md_count, total_files, total_bytes, downloaded_at)` for `directory`."""
    if not directory.is_dir():
        return 0, 0, 0, ""
    md_count: int = 0
    total_files: int = 0
    total_bytes: int = 0
    downloaded_at: str = ""
    try:
        for entry in directory.rglob("*"):
            if not entry.is_file():
                continue
            if entry.name == DOCS_META_FILENAME:
                try:
                    meta = json.loads(entry.read_text(encoding="utf-8"))
                    downloaded_at = str(meta.get("downloaded_at", "") or "")
                except (OSError, ValueError):
                    pass
                continue
            try:
                total_bytes += entry.stat().st_size
                total_files += 1
                if entry.suffix.lower() == ".md":
                    md_count += 1
            except OSError:
                continue
    except OSError:
        return 0, 0, 0, ""
    return md_count, total_files, total_bytes, downloaded_at


def resolve_offline_docs_status(
    *,
    user_docs_dir: Optional[Path] = None,
    workspace_docs_dir: Optional[Path] = None,
) -> OfflineDocsStatus:
    """Resolves the active offline documentation directory and metadata."""
    user_dir: Path = (
        user_docs_dir
        if user_docs_dir is not None
        else get_offline_docs_directory(create=False)
    )
    md_count, total_files, total_bytes, downloaded_at = _scan_docs_dir(user_dir)
    if md_count > 0:
        return OfflineDocsStatus(
            is_installed=True,
            source="user",
            docs_dir=user_dir,
            can_delete=True,
            file_count=total_files,
            total_bytes=total_bytes,
            downloaded_at=downloaded_at,
        )

    if workspace_docs_dir is not None or not is_compiled():
        ws_dir: Path = (
            workspace_docs_dir
            if workspace_docs_dir is not None
            else (get_base_path() / "docs")
        )
        md_count, total_files, total_bytes, downloaded_at = _scan_docs_dir(ws_dir)
        if md_count > 0:
            return OfflineDocsStatus(
                is_installed=True,
                source="workspace",
                docs_dir=ws_dir,
                can_delete=False,
                file_count=total_files,
                total_bytes=total_bytes,
                downloaded_at=downloaded_at,
            )

    if is_compiled():
        bundled_dir: Path = get_base_path() / "docs"
        md_count, total_files, total_bytes, downloaded_at = _scan_docs_dir(bundled_dir)
        if md_count > 0:
            return OfflineDocsStatus(
                is_installed=True,
                source="bundled",
                docs_dir=bundled_dir,
                can_delete=False,
                file_count=total_files,
                total_bytes=total_bytes,
                downloaded_at=downloaded_at,
            )

    return OfflineDocsStatus(
        is_installed=False,
        source="none",
        docs_dir=None,
        can_delete=False,
    )


def _extract_relative_doc_path(raw_name: str) -> Optional[Path]:
    """Extracts a validated relative path inside `docs/` from a zip member name."""
    normalized: str = raw_name.replace("\\", "/")
    if not normalized or normalized.endswith("/"):
        return None
    if normalized.startswith("/") or ":" in normalized.split("/", 1)[0]:
        raise ValueError(f"Unsafe absolute path in docs archive: {raw_name}")

    parts: list[str] = [part for part in normalized.split("/") if part not in ("", ".")]
    if any(part == ".." for part in parts):
        raise ValueError(f"Unsafe traversal path in docs archive: {raw_name}")

    if len(parts) >= 2 and parts[0].lower() == "docs":
        rel_parts = parts[1:]
    elif len(parts) >= 3 and parts[1].lower() == "docs":
        rel_parts = parts[2:]
    else:
        return None

    rel_str: str = "/".join(rel_parts)
    if any(rel_str.lower().startswith(prefix) for prefix in _SKIPPED_DOC_PREFIXES):
        return None
    if rel_str.lower() in _SKIPPED_DOC_FILES:
        return None
    return Path(*rel_parts)


def extract_docs_from_archive(zip_path: Path, target_dir: Path) -> DocsDownloadResult:
    """Safely extracts Markdown and image docs from a repo zip into `target_dir`."""
    resolved_target: Path = target_dir.resolve()
    resolved_target.parent.mkdir(parents=True, exist_ok=True)
    staging_dir = Path(
        tempfile.mkdtemp(prefix=".docs_stage_", dir=str(resolved_target.parent))
    )
    backup_dir: Optional[Path] = None
    file_count: int = 0
    total_bytes: int = 0

    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            for info in zf.infolist():
                unix_mode: int = info.external_attr >> 16
                if stat.S_ISLNK(unix_mode):
                    raise ValueError(f"Symlink rejected in docs archive: {info.filename}")

                rel_path: Optional[Path] = _extract_relative_doc_path(info.filename)
                if rel_path is None:
                    continue

                if rel_path.suffix.lower() not in ALLOWED_DOCS_EXTENSIONS:
                    raise ValueError(
                        f"Disallowed file type in docs archive: {info.filename}"
                    )

                file_count += 1
                if file_count > MAX_DOCS_FILE_COUNT:
                    raise ValueError(
                        f"Docs archive exceeded {MAX_DOCS_FILE_COUNT} file safety limit."
                    )

                dest_file: Path = (staging_dir / rel_path).resolve()
                if not dest_file.is_relative_to(staging_dir.resolve()):
                    raise ValueError(
                        f"Extracted path escaped staging dir: {info.filename}"
                    )
                dest_file.parent.mkdir(parents=True, exist_ok=True)

                with zf.open(info, "r") as src, open(dest_file, "wb") as dst:
                    while True:
                        chunk: bytes = src.read(_CHUNK_SIZE)
                        if not chunk:
                            break
                        total_bytes += len(chunk)
                        if total_bytes > MAX_DOCS_EXTRACTED_BYTES:
                            raise ValueError(
                                "Docs archive exceeded the 50 MB extracted safety limit."
                            )
                        dst.write(chunk)

        if file_count == 0 or not any(staging_dir.rglob("*.md")):
            raise ValueError("Archive did not contain any Markdown documentation files.")

        meta_payload = {
            "downloaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "file_count": file_count,
            "total_bytes": total_bytes,
            "source_url": DOCS_SITE_URL,
        }
        (staging_dir / DOCS_META_FILENAME).write_text(
            json.dumps(meta_payload, indent=2), encoding="utf-8"
        )

        if resolved_target.exists():
            backup_dir = resolved_target.parent / f".docs_backup_{staging_dir.name}"
            resolved_target.rename(backup_dir)
        staging_dir.rename(resolved_target)
        if backup_dir is not None and backup_dir.exists():
            shutil.rmtree(backup_dir, ignore_errors=True)

        return DocsDownloadResult(
            success=True,
            message=f"Offline documentation installed ({file_count} files).",
            docs_dir=resolved_target,
            file_count=file_count,
            total_bytes=total_bytes,
        )
    except Exception as exc:
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)
        if (
            backup_dir is not None and
            backup_dir.exists() and
            not resolved_target.exists()
        ):
            try:
                backup_dir.rename(resolved_target)
            except OSError:
                pass
        return DocsDownloadResult(
            success=False,
            message=f"Failed to extract offline docs: {exc}",
        )


class _SafeDocsRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Restricts redirects strictly to allowlisted HTTPS GitHub hosts."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> Optional[urllib.request.Request]:
        if not is_allowed_docs_url(newurl):
            raise urllib.error.URLError(
                f"Blocked redirect to untrusted host: {newurl}"
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download_offline_docs(
    *,
    dest_dir: Optional[Path] = None,
    on_progress: Optional[Callable[[int, int], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    timeout_sec: float = 25.0,
) -> DocsDownloadResult:
    """Downloads and extracts the latest stable offline documentation bundle."""
    if not check_internet_connection(timeout_sec=3.0):
        return DocsDownloadResult(
            success=False,
            message=(
                "No internet connection detected. Connect to Wi-Fi or the internet "
                "to download offline documentation."
            ),
        )

    target_dir: Path = (
        dest_dir if dest_dir is not None else get_offline_docs_directory(create=False)
    )
    opener = urllib.request.build_opener(_SafeDocsRedirectHandler())
    last_error: str = "Unable to reach documentation download mirror."

    with tempfile.TemporaryDirectory(prefix="pyto_docs_dl_") as tmp_dir:
        zip_path: Path = Path(tmp_dir) / "docs.zip"
        for url in DOCS_ARCHIVE_URLS:
            if not is_allowed_docs_url(url):
                continue
            if cancel_event is not None and cancel_event.is_set():
                return DocsDownloadResult(success=False, message="Download cancelled.")
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "PyToNingans-DocsDownloader"},
            )
            downloaded: int = 0
            expected_total: int = 0
            try:
                with opener.open(req, timeout=timeout_sec) as resp:
                    header_len = resp.headers.get("Content-Length")
                    if header_len and header_len.isdigit():
                        expected_total = int(header_len)
                    with open(zip_path, "wb") as out:
                        while True:
                            if cancel_event is not None and cancel_event.is_set():
                                return DocsDownloadResult(
                                    success=False, message="Download cancelled."
                                )
                            chunk: bytes = resp.read(_CHUNK_SIZE)
                            if not chunk:
                                break
                            downloaded += len(chunk)
                            if downloaded > MAX_DOCS_ZIP_BYTES:
                                raise ValueError(
                                    "Documentation archive exceeded the 25 MB safety limit."
                                )
                            out.write(chunk)
                            if on_progress is not None:
                                on_progress(downloaded, expected_total)
                return extract_docs_from_archive(zip_path, target_dir)
            except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
                last_error = str(exc)
                if zip_path.exists():
                    try:
                        zip_path.unlink()
                    except OSError:
                        pass

    return DocsDownloadResult(
        success=False,
        message=f"Download failed: {last_error}",
    )


def delete_offline_docs(*, dest_dir: Optional[Path] = None) -> tuple[bool, str, int]:
    """
    Removes user-installed offline documentation from `Documents/PyToNingans/docs`.
    Returns `(success, message, freed_bytes)`.
    """
    if dest_dir is None:
        target: Path = get_offline_docs_directory(create=False).resolve()
        app_root: Path = get_settings_path().parent.resolve()
        if target.parent != app_root or target.name.lower() != "docs":
            return False, "Refused to delete unexpected documentation directory.", 0
    else:
        target = dest_dir.resolve()

    if not target.exists():
        return True, "No offline documentation folder found.", 0

    _, _, freed_bytes, _ = _scan_docs_dir(target)
    try:
        shutil.rmtree(target)
    except OSError as exc:
        return False, f"Failed to remove offline documentation: {exc}", 0

    return True, "Offline documentation removed.", freed_bytes
