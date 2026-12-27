"""
PyToNingans Mod Browser - GitHub Repository Hosting
===================================================
Parses, resolves, verifies, and safely downloads mod/modpack archives hosted
on public GitHub repositories. Downloads are pinned to immutable commit SHA
archive URLs (when resolved from a repo/branch/tag URL) and checked with
SHA-256 hashes.
"""
from __future__ import annotations

import hashlib, json, re, stat, tempfile, zipfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import QThread, Signal
from ...core.mod_manager.dependencies import normalize_dependency_list
from ...core.validation import (
    MAX_ARCHIVE_COMPRESSED_BYTES,
    MAX_ARCHIVE_FILE_COUNT,
    MAX_MANIFEST_JSON_BYTES,
)
from ...utils import formatted_size, get_app_version

if TYPE_CHECKING:
    from PySide6.QtCore import QObject

MAX_GITHUB_PACKAGE_BYTES: int = MAX_ARCHIVE_COMPRESSED_BYTES

ALLOWED_GITHUB_DOWNLOAD_HOSTS: frozenset[str] = frozenset(
    {
        "github.com",
        "codeload.github.com",
        "objects.githubusercontent.com",
        "release-assets.githubusercontent.com",
    }
)

_REPO_PARSE_HOSTS: frozenset[str] = frozenset(
    {"github.com", "www.github.com", "codeload.github.com"}
)
_GITHUB_OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_GITHUB_REPO_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
_COMMIT_SHA_RE = re.compile(r"^[0-9a-fA-F]{40}(?:[0-9a-fA-F]{24})?$")
_ICON_CANDIDATES: tuple[str, ...] = ("icon.png", "icon.webp", "icon.jpg", "icon.jpeg")
_BANNER_CANDIDATES: tuple[str, ...] = (
    "banner.png",
    "banner.webp",
    "banner.jpg",
    "banner.jpeg",
)
_CHUNK_SIZE: int = 65536


@dataclass(frozen=True, slots=True, kw_only=True)
class GitHubRepoRef:
    """Parsed reference to a public GitHub repository or direct zip archive."""

    owner: str
    repo: str
    ref: Optional[str] = None
    direct_zip_url: Optional[str] = None

    @property
    def canonical_repo_url(self) -> str:
        return f"https://github.com/{self.owner}/{self.repo}"


@dataclass(frozen=True, slots=True, kw_only=True)
class GitHubDownloadResult:
    """Outcome of downloading a GitHub-hosted package archive."""

    success: bool
    message: str
    sha256: str = ""
    size_bytes: int = 0


@dataclass(frozen=True, slots=True, kw_only=True)
class GitHubPackageVerification:
    """Outcome of resolving and validating a GitHub mod/modpack package."""

    valid: bool
    message: str
    repo_url: str = ""
    download_url: str = ""
    commit_sha: Optional[str] = None
    ref_label: str = ""
    package_hash: str = ""
    size_bytes: int = 0
    is_pack: bool = False
    detected_id: Optional[str] = None
    detected_icon_url: Optional[str] = None
    detected_banner_url: Optional[str] = None
    dependencies: tuple[str, ...] = ()
    optional_dependencies: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class _ArchiveManifestInspection:
    """Internal result of validating a downloaded archive manifest and root icon."""

    valid: bool
    message: str
    is_pack: bool = False
    detected_id: Optional[str] = None
    detected_icon_file: Optional[str] = None
    detected_banner_file: Optional[str] = None
    dependencies: tuple[str, ...] = ()
    optional_dependencies: tuple[str, ...] = ()


class _SafeGitHubRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Ensures every HTTP redirect stays on allowed HTTPS GitHub hosts."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> Optional[urllib.request.Request]:
        ok, reason = validate_github_download_url(newurl)
        if not ok:
            raise urllib.error.URLError(f"Blocked redirect target: {reason}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def validate_github_download_url(url: str) -> tuple[bool, str]:
    """Validates that `url` is a credential-free HTTPS URL on a GitHub host."""
    clean: str = (url or "").strip()
    if not clean:
        return False, "Download URL is empty."

    parsed = urllib.parse.urlparse(clean)
    if parsed.scheme.lower() != "https":
        return False, "Only HTTPS GitHub URLs are allowed."
    if parsed.username or parsed.password:
        return False, "URLs containing credentials are not allowed."

    host: str = (parsed.hostname or "").lower()
    if host not in ALLOWED_GITHUB_DOWNLOAD_HOSTS:
        return False, f"Host '{host or 'unknown'}' is not an allowed GitHub domain."
    return True, ""


def _validate_owner_repo(owner: str, raw_repo: str) -> tuple[Optional[str], str]:
    if not _GITHUB_OWNER_RE.match(owner):
        return None, f"Invalid GitHub owner name '{owner}'."
    repo: str = raw_repo[:-4] if raw_repo.endswith(".git") else raw_repo
    if repo in (".", "..") or not _GITHUB_REPO_RE.match(repo):
        return None, f"Invalid GitHub repository name '{raw_repo}'."
    return repo, ""


def parse_github_url(raw_url: str) -> tuple[Optional[GitHubRepoRef], str]:
    """Parses a public GitHub repository, tree, tag, or zip archive URL."""
    clean: str = (raw_url or "").strip()
    if not clean:
        return None, "Please enter a GitHub repository URL."

    parsed = urllib.parse.urlparse(clean)
    if parsed.scheme.lower() != "https":
        return None, "Repository URL must start with https://."
    if parsed.username or parsed.password:
        return None, "URLs containing credentials are not allowed."

    host: str = (parsed.hostname or "").lower()
    if host not in _REPO_PARSE_HOSTS:
        return None, "URL must point to github.com or codeload.github.com."

    parts: list[str] = [p for p in parsed.path.split("/") if p]
    if len(parts) < 2:
        return None, "Expected URL format: https://github.com/<owner>/<repo>."

    owner: str = parts[0]
    repo, err = _validate_owner_repo(owner, parts[1])
    if repo is None:
        return None, err
    rest: list[str] = parts[2:]

    if host == "codeload.github.com":
        if len(rest) >= 2 and rest[0] == "zip":
            ref_str: str = "/".join(rest[1:])
            return (
                GitHubRepoRef(
                    owner=owner,
                    repo=repo,
                    ref=ref_str or None,
                    direct_zip_url=clean,
                ),
                "",
            )
        return None, "Unsupported codeload.github.com URL path."

    if not rest:
        return GitHubRepoRef(owner=owner, repo=repo), ""

    if rest[0] == "tree" and len(rest) >= 2:
        return GitHubRepoRef(owner=owner, repo=repo, ref="/".join(rest[1:])), ""

    if rest[0] == "releases" and len(rest) >= 3 and rest[1] == "tag":
        return GitHubRepoRef(owner=owner, repo=repo, ref="/".join(rest[2:])), ""

    if (
        rest[0] == "releases" and
        len(rest) >= 4 and
        rest[1] == "download" and
        rest[-1].lower().endswith(".zip")
    ):
        return (
            GitHubRepoRef(
                owner=owner,
                repo=repo,
                ref=rest[2],
                direct_zip_url=clean,
            ),
            "",
        )

    if rest[0] == "archive" and rest[-1].lower().endswith(".zip"):
        return (
            GitHubRepoRef(owner=owner, repo=repo, direct_zip_url=clean),
            "",
        )

    return (
        None,
        "Unsupported GitHub URL path. Use the repo root, /tree/<ref>, "
        "/releases/tag/<tag>, or a direct .zip archive link.",
    )


def _github_json_get(api_url: str, *, timeout: int = 10) -> tuple[Optional[dict[str, Any]], str]:
    headers: dict[str, str] = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"PyToNingans/{get_app_version()}",
    }
    req = urllib.request.Request(api_url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw: str = resp.read().decode("utf-8", errors="replace")
            data: Any = json.loads(raw)
            if not isinstance(data, dict):
                return None, "Unexpected response format from GitHub API."
            return data, ""
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return (
                None,
                "Repository or ref not found (make sure the repo is public)."
            )
        if e.code == 403:
            return (
                None,
                "GitHub API rate limit reached or access denied. Try again later."
            )
        return None, f"GitHub API request failed (HTTP {e.code})."
    except Exception as e:
        return None, f"Failed to reach GitHub API: {e}"


def download_github_package(
    download_url: str,
    destination_path: Path,
    *,
    expected_sha256: Optional[str] = None,
    max_bytes: int = MAX_GITHUB_PACKAGE_BYTES,
) -> GitHubDownloadResult:
    """Downloads a GitHub archive zip safely without forwarding Supabase credentials."""
    ok, reason = validate_github_download_url(download_url)
    if not ok:
        return GitHubDownloadResult(success=False, message=reason)

    headers: dict[str, str] = {
        "User-Agent": f"PyToNingans/{get_app_version()}",
    }
    req = urllib.request.Request(download_url, headers=headers, method="GET")
    opener = urllib.request.build_opener(_SafeGitHubRedirectHandler())

    hasher = hashlib.sha256()
    total_bytes: int = 0
    try:
        destination_path.parent.mkdir(parents=True, exist_ok=True)
        with opener.open(req, timeout=30) as resp, open(destination_path, "wb") as out:
            while chunk := resp.read(_CHUNK_SIZE):
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise ValueError(
                        f"Archive exceeds maximum allowed size ({formatted_size(max_bytes)})."
                    )
                hasher.update(chunk)
                out.write(chunk)
    except Exception as e:
        if destination_path.exists():
            destination_path.unlink(missing_ok=True)
        return GitHubDownloadResult(
            success=False,
            message=f"Failed to download package: {e}",
        )

    actual_hash: str = hasher.hexdigest()
    expected_clean: str = (expected_sha256 or "").strip().lower()
    if expected_clean and actual_hash.lower() != expected_clean:
        if destination_path.exists():
            destination_path.unlink(missing_ok=True)
        return GitHubDownloadResult(
            success=False,
            message=(
                "Package integrity check failed (SHA-256 mismatch). "
                "Expected a different archive hash than downloaded."
            ),
            sha256=actual_hash,
            size_bytes=total_bytes,
        )

    return GitHubDownloadResult(
        success=True,
        message=f"Downloaded {formatted_size(total_bytes)} (sha256:{actual_hash[:12]}).",
        sha256=actual_hash,
        size_bytes=total_bytes,
    )


def _find_root_manifest(
    namelist: list[str],
    *,
    has_single_wrapper: bool,
    wrapper_prefix: str,
) -> tuple[Optional[str], bool]:
    candidates: tuple[tuple[str, bool], ...] = (
        ("pack.json", True),
        ("config.json", False),
    )
    for fname, is_pack in candidates:
        if fname in namelist:
            return fname, is_pack
        if has_single_wrapper:
            wrapped: str = f"{wrapper_prefix}/{fname}"
            if wrapped in namelist:
                return wrapped, is_pack
    return None, False


def _find_root_icon(
    namelist: list[str],
    *,
    has_single_wrapper: bool,
    wrapper_prefix: str,
) -> Optional[str]:
    for fname in _ICON_CANDIDATES:
        if fname in namelist:
            return fname
        if has_single_wrapper and f"{wrapper_prefix}/{fname}" in namelist:
            return fname
    return None


def _find_root_banner(
    namelist: list[str],
    *,
    has_single_wrapper: bool,
    wrapper_prefix: str,
) -> Optional[str]:
    for fname in _BANNER_CANDIDATES:
        if fname in namelist:
            return fname
        if has_single_wrapper and f"{wrapper_prefix}/{fname}" in namelist:
            return fname
    return None


def default_github_icon_url(repo_url: Optional[str]) -> Optional[str]:
    """Returns the default raw GitHub `icon.png` URL for a valid repository URL."""
    if not repo_url:
        return None
    parsed, _ = parse_github_url(repo_url)
    if parsed is None:
        return None
    return f"https://raw.githubusercontent.com/{parsed.owner}/{parsed.repo}/HEAD/icon.png"


def _inspect_archive_manifest(zip_path: Path) -> _ArchiveManifestInspection:
    """Validates zip safety, root manifest (`pack.json`/`config.json`), and root icon."""
    if not zipfile.is_zipfile(zip_path):
        return _ArchiveManifestInspection(
            valid=False, message="Downloaded file is not a valid ZIP archive."
        )

    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            infolist: list[zipfile.ZipInfo] = zf.infolist()
            if not infolist:
                return _ArchiveManifestInspection(
                    valid=False, message="Repository archive is empty."
                )
            if len(infolist) > MAX_ARCHIVE_FILE_COUNT:
                return _ArchiveManifestInspection(
                    valid=False,
                    message=(
                        f"Archive contains {len(infolist)} entries "
                        f"(limit: {MAX_ARCHIVE_FILE_COUNT})."
                    ),
                )

            namelist: list[str] = [info.filename for info in infolist]
            for info in infolist:
                entry: str = info.filename
                if stat.S_ISLNK(info.external_attr >> 16):
                    return _ArchiveManifestInspection(
                        valid=False,
                        message=f"Security violation: symbolic link '{entry}' in archive.",
                    )
                normalized: str = entry.replace("\\", "/")
                parts: list[str] = [p for p in normalized.split("/") if p]
                has_drive: bool = len(normalized) >= 2 and normalized[1] == ":"
                if normalized.startswith("/") or has_drive or ".." in parts:
                    return _ArchiveManifestInspection(
                        valid=False,
                        message=f"Security violation: unsafe path '{entry}' in archive.",
                    )

            root_items: set[str] = {
                n.strip("/").split("/")[0] for n in namelist if n.strip("/")
            }
            has_single_wrapper: bool = (
                len(root_items) == 1 and
                any("/" in n.strip("/") for n in namelist)
            )
            wrapper_prefix: str = next(iter(root_items)) if has_single_wrapper else ""

            manifest_name, is_pack = _find_root_manifest(
                namelist,
                has_single_wrapper=has_single_wrapper,
                wrapper_prefix=wrapper_prefix,
            )
            if manifest_name is None:
                return _ArchiveManifestInspection(
                    valid=False,
                    message=(
                        "No pack.json or config.json found at the repository root. "
                        "Place your mod or modpack files directly in the root folder."
                    ),
                )

            manifest_info: zipfile.ZipInfo = zf.getinfo(manifest_name)
            if manifest_info.file_size > MAX_MANIFEST_JSON_BYTES:
                return _ArchiveManifestInspection(
                    valid=False,
                    message=f"Manifest '{manifest_name}' exceeds maximum allowed size.",
                )
            with zf.open(manifest_info) as mf:
                raw_manifest: bytes = mf.read(MAX_MANIFEST_JSON_BYTES + 1)
            if len(raw_manifest) > MAX_MANIFEST_JSON_BYTES:
                return _ArchiveManifestInspection(
                    valid=False,
                    message=f"Manifest '{manifest_name}' exceeds maximum allowed size.",
                )
            manifest_data: Any = json.loads(raw_manifest.decode("utf-8"))
            if not isinstance(manifest_data, dict):
                return _ArchiveManifestInspection(
                    valid=False,
                    message=f"Manifest '{manifest_name}' must be a JSON object.",
                )
            raw_id = manifest_data.get("id")
            detected_id: Optional[str] = str(raw_id) if raw_id else None
            detected_icon: Optional[str] = _find_root_icon(
                namelist,
                has_single_wrapper=has_single_wrapper,
                wrapper_prefix=wrapper_prefix,
            )
            detected_banner: Optional[str] = _find_root_banner(
                namelist,
                has_single_wrapper=has_single_wrapper,
                wrapper_prefix=wrapper_prefix,
            )
            return _ArchiveManifestInspection(
                valid=True,
                message="",
                is_pack=is_pack,
                detected_id=detected_id,
                detected_icon_file=detected_icon,
                detected_banner_file=detected_banner,
                dependencies=tuple(
                    normalize_dependency_list(manifest_data.get("dependencies"))
                ),
                optional_dependencies=tuple(
                    normalize_dependency_list(
                        manifest_data.get("optional_dependencies")
                    )
                ),
            )
    except Exception as e:
        return _ArchiveManifestInspection(
            valid=False, message=f"Failed to inspect archive manifest: {e}"
        )


def _resolve_repo_archive(
    parsed: GitHubRepoRef,
) -> tuple[Optional[str], Optional[str], str, str]:
    """Resolves a repo/branch/tag URL to an immutable commit SHA zip URL."""
    if parsed.direct_zip_url:
        return parsed.direct_zip_url, None, parsed.ref or "archive", ""

    repo_api: str = f"https://api.github.com/repos/{parsed.owner}/{parsed.repo}"
    repo_data, repo_err = _github_json_get(repo_api)
    if repo_data is None:
        return None, None, "", repo_err
    if repo_data.get("private"):
        return None, None, "", "Repository must be public to share in the Mod Browser."

    target_ref: str = parsed.ref or str(repo_data.get("default_branch") or "main")
    quoted_ref: str = urllib.parse.quote(target_ref, safe="")
    commit_api: str = f"{repo_api}/commits/{quoted_ref}"
    commit_data, commit_err = _github_json_get(commit_api)
    if commit_data is None:
        return None, None, "", commit_err

    commit_sha: str = str(commit_data.get("sha") or "")
    if not _COMMIT_SHA_RE.match(commit_sha):
        return None, None, "", "Could not resolve a valid commit SHA for this ref."

    zip_url: str = (
        f"https://codeload.github.com/{parsed.owner}/{parsed.repo}/zip/{commit_sha}"
    )
    ref_label: str = f"{target_ref} @ {commit_sha[:7]}"
    return zip_url, commit_sha, ref_label, ""


def verify_github_package(
    raw_url: str,
    *,
    expected_is_pack: Optional[bool] = None,
) -> GitHubPackageVerification:
    """Resolves, downloads, and validates a public GitHub mod/modpack repository."""
    parsed, parse_err = parse_github_url(raw_url)
    if parsed is None:
        return GitHubPackageVerification(valid=False, message=parse_err)

    download_url, commit_sha, ref_label, resolve_err = _resolve_repo_archive(parsed)
    if download_url is None:
        return GitHubPackageVerification(
            valid=False,
            message=resolve_err,
            repo_url=parsed.canonical_repo_url,
        )

    with tempfile.TemporaryDirectory() as temp_dir:
        temp_zip: Path = Path(temp_dir) / f"{parsed.repo}.zip"
        dl_res = download_github_package(download_url, temp_zip)
        if not dl_res.success:
            return GitHubPackageVerification(
                valid=False,
                message=dl_res.message,
                repo_url=parsed.canonical_repo_url,
                download_url=download_url,
                commit_sha=commit_sha,
                ref_label=ref_label,
            )

        inspection = _inspect_archive_manifest(temp_zip)
        if not inspection.valid:
            return GitHubPackageVerification(
                valid=False,
                message=inspection.message,
                repo_url=parsed.canonical_repo_url,
                download_url=download_url,
                commit_sha=commit_sha,
                ref_label=ref_label,
                package_hash=dl_res.sha256,
                size_bytes=dl_res.size_bytes,
            )

    is_pack: bool = inspection.is_pack
    detected_id: Optional[str] = inspection.detected_id
    detected_icon_url: Optional[str] = None
    detected_banner_url: Optional[str] = None
    ref_seg: str = commit_sha or parsed.ref or "HEAD"
    if inspection.detected_icon_file:
        detected_icon_url = (
            f"https://raw.githubusercontent.com/{parsed.owner}/{parsed.repo}/"
            f"{ref_seg}/{inspection.detected_icon_file}"
        )
    if inspection.detected_banner_file:
        detected_banner_url = (
            f"https://raw.githubusercontent.com/{parsed.owner}/{parsed.repo}/"
            f"{ref_seg}/{inspection.detected_banner_file}"
        )

    if expected_is_pack is not None and is_pack != expected_is_pack:
        actual_kind: str = (
            "modpack (pack.json)" if is_pack
            else "standalone mod (config.json)"
        )
        want_kind: str = (
            "modpack (pack.json)" if expected_is_pack
            else "standalone mod (config.json)"
        )

        return GitHubPackageVerification(
            valid=False,
            message=f"Type mismatch: repo contains a {actual_kind}, expected a {want_kind}.",
            repo_url=parsed.canonical_repo_url,
            download_url=download_url,
            commit_sha=commit_sha,
            ref_label=ref_label,
            package_hash=dl_res.sha256,
            size_bytes=dl_res.size_bytes,
            is_pack=is_pack,
            detected_id=detected_id,
            detected_icon_url=detected_icon_url,
            detected_banner_url=detected_banner_url,
            dependencies=inspection.dependencies,
            optional_dependencies=inspection.optional_dependencies,
        )

    kind_text: str = "modpack" if is_pack else "mod"
    summary: str = (
        f"Verified {kind_text} ({ref_label}, {formatted_size(dl_res.size_bytes)}, "
        f"sha256:{dl_res.sha256[:10]})."
    )
    return GitHubPackageVerification(
        valid=True,
        message=summary,
        repo_url=parsed.canonical_repo_url,
        download_url=download_url,
        commit_sha=commit_sha,
        ref_label=ref_label,
        package_hash=dl_res.sha256,
        size_bytes=dl_res.size_bytes,
        is_pack=is_pack,
        detected_id=detected_id,
        detected_icon_url=detected_icon_url,
        detected_banner_url=detected_banner_url,
        dependencies=inspection.dependencies,
        optional_dependencies=inspection.optional_dependencies,
    )


class GitHubVerifyWorker(QThread):
    """Background worker that verifies a public GitHub mod repository."""

    verification_completed = Signal(object)
    """Emits a `GitHubPackageVerification` instance."""

    def __init__(
        self,
        repo_url: str,
        *,
        expected_is_pack: Optional[bool] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self.repo_url: str = repo_url
        self.expected_is_pack: Optional[bool] = expected_is_pack

    def run(self) -> None:
        try:
            result: GitHubPackageVerification = verify_github_package(
                self.repo_url, expected_is_pack=self.expected_is_pack
            )
        except Exception as e:
            result = GitHubPackageVerification(
                valid=False, message=f"Verification failed: {e}"
            )
        self.verification_completed.emit(result)
