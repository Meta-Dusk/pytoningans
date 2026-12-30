"""Build-time fetcher and safe extractor for optional offline installer sample modpacks."""
from __future__ import annotations

import io, json, re, shutil, zipfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from .logger import Log, PrintBadge

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_SAFE_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_SYMLINK_MODE = 0o120000

type ArchiveFetcher = Callable[[str], bytes]


@dataclass(frozen=True, slots=True, kw_only=True)
class SampleModSpec:
    """Declarative specification for a GitHub mod/modpack bundled into the installer."""

    id: str
    repo: str
    ref: str = "main"
    subdir: str = ""
    enabled: bool = True

    @property
    def archive_url(self) -> str:
        """Returns the GitHub codeload zipball URL for this sample spec."""
        return f"https://codeload.github.com/{self.repo}/zip/{self.ref}"


@dataclass(frozen=True, slots=True, kw_only=True)
class SampleStageResult:
    """Outcome summary returned after staging sample modpacks for Inno Setup."""

    staged: tuple[str, ...] = ()
    skipped: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()


def load_sample_manifest(manifest_path: Path) -> list[SampleModSpec]:
    """Reads and validates enabled sample modpack entries from `sample_mods.json`."""
    if not manifest_path.is_file():
        return []
    raw_data: Any = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(raw_data, dict):
        raise ValueError("Sample manifest root must be a JSON object.")
    raw_samples: Any = raw_data.get("samples", [])
    if not isinstance(raw_samples, list):
        raise ValueError("Sample manifest 'samples' field must be a list.")

    specs: list[SampleModSpec] = []
    seen_ids: set[str] = set()
    for entry in raw_samples:
        if not isinstance(entry, dict):
            continue
        if not bool(entry.get("enabled", True)):
            continue
        mod_id: str = str(entry.get("id", "")).strip()
        repo: str = str(entry.get("repo", "")).strip().removesuffix(".git")
        ref: str = str(entry.get("ref", "main")).strip() or "main"
        subdir: str = str(entry.get("subdir", "")).strip().replace("\\", "/").strip("/")

        if not _SAFE_ID_RE.match(mod_id):
            raise ValueError(f"Invalid sample mod id: {mod_id!r}")
        if not _SAFE_REPO_RE.match(repo):
            raise ValueError(f"Invalid GitHub owner/repo: {repo!r}")
        if ".." in ref or ref.startswith("/"):
            raise ValueError(f"Invalid git ref: {ref!r}")
        if subdir and (subdir.startswith("/") or ".." in subdir.split("/")):
            raise ValueError(f"Invalid subdir: {subdir!r}")
        if mod_id in seen_ids:
            raise ValueError(f"Duplicate sample mod id: {mod_id!r}")
        seen_ids.add(mod_id)
        specs.append(
            SampleModSpec(
                id=mod_id,
                repo=repo,
                ref=ref,
                subdir=subdir,
                enabled=True,
            )
        )
    return specs


def _is_zip_symlink(info: zipfile.ZipInfo) -> bool:
    return ((info.external_attr >> 16) & 0o170000) == _SYMLINK_MODE


def extract_sample_archive(
    zip_bytes: bytes,
    dest_dir: Path,
    *,
    subdir: str = "",
) -> Path:
    """Safely extracts a GitHub zipball into `dest_dir`, stripping its top-level folder."""
    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    resolved_dest: Path = dest_dir.resolve()
    clean_subdir: str = subdir.replace("\\", "/").strip("/")

    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        infos: list[zipfile.ZipInfo] = zf.infolist()
        if not infos:
            raise ValueError("Sample archive is empty.")

        # Detect single top-level directory typical of GitHub zipballs
        top_levels: set[str] = set()
        for info in infos:
            norm: str = info.filename.replace("\\", "/")
            if norm.startswith("/") or ".." in norm.split("/"):
                raise ValueError(f"Unsafe archive entry path: {info.filename!r}")
            if _is_zip_symlink(info):
                raise ValueError(
                    f"Archive contains disallowed symlink: {info.filename!r}"
                )
            head: str = norm.split("/", 1)[0]
            if head:
                top_levels.add(head)

        prefix: str = f"{next(iter(top_levels))}/" if len(top_levels) == 1 else ""
        if clean_subdir:
            prefix = f"{prefix}{clean_subdir}/"

        extracted_any: bool = False
        for info in infos:
            norm = info.filename.replace("\\", "/")
            if prefix:
                if not norm.startswith(prefix):
                    continue
                rel = norm[len(prefix):]
            else:
                rel = norm
            if not rel or rel.endswith("/"):
                continue
            target: Path = (resolved_dest / rel).resolve()
            if not target.is_relative_to(resolved_dest):
                raise ValueError(f"Zip-slip target rejected: {info.filename!r}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            extracted_any = True

    if not extracted_any:
        raise ValueError(
            f"No files extracted from archive (subdir={clean_subdir!r})."
        )
    return dest_dir


def _default_fetch(url: str) -> bytes:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "PyToNingans-Build-SampleFetcher/1.0"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
        return resp.read()


def stage_sample_mods(
    manifest_path: Path,
    output_dir: Path,
    *,
    fetcher: Optional[ArchiveFetcher] = None,
) -> SampleStageResult:
    """Fetches and extracts configured sample modpacks into `output_dir`."""
    if output_dir.exists():
        shutil.rmtree(output_dir)

    specs: list[SampleModSpec] = load_sample_manifest(manifest_path)
    if not specs:
        return SampleStageResult()

    output_dir.mkdir(parents=True, exist_ok=True)
    fetch_fn: ArchiveFetcher = fetcher or _default_fetch
    staged: list[str] = []
    errors: list[str] = []

    for spec in specs:
        target_dir: Path = output_dir / spec.id
        try:
            PrintBadge.info()
            print(f"Fetching sample modpack '{spec.id}' from {spec.repo}@{spec.ref}...")
            archive_bytes: bytes = fetch_fn(spec.archive_url)
            extract_sample_archive(archive_bytes, target_dir, subdir=spec.subdir)
            staged.append(spec.id)
        except (OSError, ValueError, zipfile.BadZipFile, urllib.error.URLError) as exc:
            msg: str = f"Failed to stage sample '{spec.id}': {exc}"
            Log.warn(msg)
            errors.append(msg)
            if target_dir.exists():
                shutil.rmtree(target_dir, ignore_errors=True)

    return SampleStageResult(
        staged=tuple(staged),
        errors=tuple(errors),
    )
