"""
PyToNingans Mod and Modpack Archive Utilities
===========================================
Safe export and extraction of .zip packages for mods and modpacks,
including directory normalization, zip-slip security guards, and manifest detection.
"""
from __future__ import annotations

import json, os, re, shutil, stat
import tempfile, zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from ..validation import (
    MAX_ARCHIVE_COMPRESSED_BYTES,
    MAX_ARCHIVE_EXTRACTED_BYTES,
    MAX_ARCHIVE_FILE_COUNT,
    MAX_ARCHIVE_SINGLE_FILE_BYTES,
    MAX_MANIFEST_JSON_BYTES,
)

_EXTRACT_CHUNK_SIZE: int = 65536
_MANIFEST_CANDIDATES: tuple[str, ...] = (
    "pack.json",
    "modpack.json",
    "mod.json",
    "config.json",
)

IGNORED_ARCHIVE_PATTERNS: set[str] = {
    "__pycache__",
    ".git",
    ".vscode",
    ".idea",
    ".DS_Store",
    "Thumbs.db",
}

IGNORED_REPO_METADATA: set[str] = {
    ".github",
    ".gitignore",
    ".gitattributes",
    ".venv",
    ".python-version",
    "pyproject.toml",
    "uv.lock",
}


@dataclass(frozen=True, slots=True, kw_only=True)
class ArchiveResult:
    """
    Lightweight DTO describing the outcome of exporting or extracting a .zip archive.
    """

    success: bool
    message: str
    path: Optional[Path] = None


def is_ignored_file(path: Path) -> bool:
    """
    Returns True if the file or any parent directory matches ignored archive patterns.
    """
    for part in path.parts:
        if part in IGNORED_ARCHIVE_PATTERNS or part.endswith((".pyc", ".pyo")):
            return True
    return False


def _is_ignored_extract_path(rel_path: Path) -> bool:
    """Skips IDE/cache files and GitHub repo housekeeping files during extraction."""
    if is_ignored_file(rel_path):
        return True
    return any(part in IGNORED_REPO_METADATA for part in rel_path.parts)


def export_mod_or_pack_to_zip(
    source_dir: Path, output_zip_path: Path
) -> ArchiveResult:
    """
    Compresses a standalone mod folder or modpack directory into a clean .zip package.
    Excludes cached files, bytecode, and IDE folders.
    """
    try:
        source_dir = source_dir.resolve()
        output_zip_path = output_zip_path.resolve()
        if not source_dir.exists():
            return ArchiveResult(
                success=False,
                message=f"Source directory does not exist: {source_dir}",
            )

        output_zip_path.parent.mkdir(parents=True, exist_ok=True)

        with zipfile.ZipFile(
            output_zip_path, "w", compression=zipfile.ZIP_DEFLATED
        ) as zf:
            for root, dirs, files in os.walk(source_dir):
                root_path = Path(root)
                dirs[:] = [d for d in dirs if d not in IGNORED_ARCHIVE_PATTERNS]

                for file in files:
                    file_path: Path = root_path / file
                    rel_path: Path = file_path.relative_to(source_dir)
                    if not is_ignored_file(rel_path):
                        zf.write(file_path, arcname=str(rel_path).replace("\\", "/"))

        return ArchiveResult(
            success=True,
            message=f"Successfully exported to {output_zip_path.name}",
            path=output_zip_path,
        )
    except Exception as e:
        return ArchiveResult(
            success=False,
            message=f"Failed to export archive: {str(e)}",
        )


def _validate_archive_members(
    infolist: list[zipfile.ZipInfo], target_mods_dir: Path
) -> Optional[str]:
    """
    Validates archive entries against symlinks, drive letters, and zip-slip traversal.
    """
    target_mods_dir = target_mods_dir.resolve()
    for member in infolist:
        name: str = member.filename
        if stat.S_ISLNK(member.external_attr >> 16):
            return f"Security violation: symbolic link detected in '{name}'."
        normalized: str = name.replace("\\", "/")
        parts: list[str] = [p for p in normalized.split("/") if p]
        has_drive: bool = len(normalized) >= 2 and normalized[1] == ":"
        if normalized.startswith("/") or has_drive or ".." in parts:
            return f"Security violation: path traversal detected in '{name}'."
        dest: Path = (target_mods_dir / name).resolve()
        if not dest.is_relative_to(target_mods_dir):
            return f"Security violation: path traversal detected in '{name}'."
    return None


def _detect_single_wrapper(namelist: list[str]) -> tuple[bool, set[str]]:
    """Returns `(has_single_wrapper, root_items)` for top-level archive folder detection."""
    root_items: set[str] = {
        name.strip("/").split("/")[0] for name in namelist if name.strip("/")
    }
    has_single_wrapper: bool = (
        len(root_items) == 1 and any("/" in name.strip("/") for name in namelist)
    )
    return has_single_wrapper, root_items


def _read_manifest_id(
    zf: zipfile.ZipFile,
    namelist: list[str],
    *,
    has_single_wrapper: bool,
    root_items: set[str],
) -> Optional[str]:
    """Reads the `id` field from the first recognized manifest inside the archive."""
    target_manifest: Optional[str] = next(
        (c for c in _MANIFEST_CANDIDATES if c in namelist), None
    )
    if target_manifest is None and has_single_wrapper:
        prefix: str = next(iter(root_items))
        target_manifest = next(
            (f"{prefix}/{c}" for c in _MANIFEST_CANDIDATES if f"{prefix}/{c}" in namelist),
            None,
        )
    if target_manifest is None:
        return None
    try:
        info: zipfile.ZipInfo = zf.getinfo(target_manifest)
        if info.file_size > MAX_MANIFEST_JSON_BYTES:
            return None
        with zf.open(info) as mf:
            raw: bytes = mf.read(MAX_MANIFEST_JSON_BYTES + 1)
        if len(raw) > MAX_MANIFEST_JSON_BYTES:
            return None
        data: dict[str, Any] = json.loads(raw.decode("utf-8"))
        raw_id = data.get("id")
        return str(raw_id) if raw_id else None
    except Exception:
        return None


def _resolve_dest_folder_name(
    zf: zipfile.ZipFile,
    namelist: list[str],
    zip_path: Path,
    *,
    has_single_wrapper: bool,
    root_items: set[str],
    dest_folder_name: Optional[str],
) -> str:
    """Determines a filesystem-safe destination folder name for extraction."""
    resolved: Optional[str] = dest_folder_name
    if not resolved:
        resolved = _read_manifest_id(
            zf,
            namelist,
            has_single_wrapper=has_single_wrapper,
            root_items=root_items,
        )
    if resolved is None and has_single_wrapper:
        resolved = next(iter(root_items))
    if resolved is None:
        resolved = re.sub(r"_v\d+(\.\d+)*$", "", zip_path.stem)

    return (
        "".join(
            c if c.isalnum() or c in ("-", "_") else "_"
            for c in (resolved or "imported_mod")
        ).strip()
        or "imported_mod"
    )


def _resolve_dest_dir(
    target_mods_dir: Path, safe_folder_name: str, *, overwrite: bool
) -> Path:
    dest_dir: Path = target_mods_dir / safe_folder_name
    if dest_dir.exists() and not overwrite:
        counter: int = 1
        while (target_mods_dir / f"{safe_folder_name}_{counter}").exists():
            counter += 1
        dest_dir = target_mods_dir / f"{safe_folder_name}_{counter}"
    return dest_dir


def _extract_members_to_stage(
    zf: zipfile.ZipFile,
    infolist: list[zipfile.ZipInfo],
    stage_dir: Path,
    *,
    has_single_wrapper: bool,
) -> Optional[str]:
    """Extracts archive entries into `stage_dir`, returning an error message on limit breach."""
    stage_dir = stage_dir.resolve()
    total_extracted_bytes: int = 0
    for member in infolist:
        if has_single_wrapper:
            relative_parts: list[str] = member.filename.strip("/").split("/")[1:]
            if not relative_parts:
                continue
            rel_path = Path("/".join(relative_parts))
        else:
            rel_path = Path(member.filename)

        if _is_ignored_extract_path(rel_path):
            continue

        target_path: Path = (stage_dir / rel_path).resolve()
        if not target_path.is_relative_to(stage_dir):
            continue

        if member.is_dir():
            target_path.mkdir(parents=True, exist_ok=True)
            continue

        target_path.parent.mkdir(parents=True, exist_ok=True)
        file_bytes: int = 0
        with zf.open(member) as src_file, open(target_path, "wb") as dst_file:
            while chunk := src_file.read(_EXTRACT_CHUNK_SIZE):
                file_bytes += len(chunk)
                total_extracted_bytes += len(chunk)
                if file_bytes > MAX_ARCHIVE_SINGLE_FILE_BYTES:
                    return (
                        f"Security violation: file '{member.filename}' "
                        "exceeds single-file size limit."
                    )
                if total_extracted_bytes > MAX_ARCHIVE_EXTRACTED_BYTES:
                    return (
                        "Security violation: extracted archive exceeds maximum allowed "
                        f"size ({MAX_ARCHIVE_EXTRACTED_BYTES // (1024 * 1024)} MB)."
                    )
                dst_file.write(chunk)
    return None


def _deploy_staged_dir(
    stage_dir: Path, dest_dir: Path, *, overwrite: bool
) -> None:
    if not (dest_dir.exists() and overwrite):
        dest_dir.mkdir(parents=True, exist_ok=True)
        shutil.copytree(stage_dir, dest_dir, dirs_exist_ok=True)
        return

    def _handle_remove_readonly(
        func: Callable[..., Any], path: str, _: BaseException
    ) -> None:
        try:
            os.chmod(path, stat.S_IWRITE)
            func(path)
        except Exception:
            pass

    try:
        shutil.rmtree(dest_dir, onexc=_handle_remove_readonly)
        shutil.copytree(stage_dir, dest_dir)
    except Exception:
        shutil.copytree(stage_dir, dest_dir, dirs_exist_ok=True)


def extract_mod_or_pack_from_zip(
    zip_path: Path,
    target_mods_dir: Path,
    *,
    overwrite: bool = False,
    dest_folder_name: Optional[str] = None,
) -> ArchiveResult:
    """
    Safely extracts a mod or modpack .zip archive into target_mods_dir.
    Performs zip-slip path validation, manifest ID detection, and duplicate avoidance.
    Supports atomic extraction and overwriting existing installations in-place.
    """
    zip_path = zip_path.resolve()
    target_mods_dir = target_mods_dir.resolve()

    if not zip_path.exists():
        return ArchiveResult(success=False, message=f"File not found: {zip_path}")
    if not zipfile.is_zipfile(zip_path):
        return ArchiveResult(
            success=False, message="Selected file is not a valid ZIP archive."
        )
    if zip_path.stat().st_size > MAX_ARCHIVE_COMPRESSED_BYTES:
        return ArchiveResult(
            success=False,
            message=(
                "Security violation: archive exceeds maximum allowed compressed size "
                f"({MAX_ARCHIVE_COMPRESSED_BYTES // (1024 * 1024)} MB)."
            ),
        )

    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            infolist: list[zipfile.ZipInfo] = zf.infolist()
            if not infolist:
                return ArchiveResult(success=False, message="Archive is empty.")
            if len(infolist) > MAX_ARCHIVE_FILE_COUNT:
                return ArchiveResult(
                    success=False,
                    message=(
                        f"Security violation: archive contains {len(infolist)} entries "
                        f"(limit: {MAX_ARCHIVE_FILE_COUNT})."
                    ),
                )

            validation_err = _validate_archive_members(infolist, target_mods_dir)
            if validation_err is not None:
                return ArchiveResult(success=False, message=validation_err)

            namelist: list[str] = [info.filename for info in infolist]
            has_single_wrapper, root_items = _detect_single_wrapper(namelist)
            safe_folder_name = _resolve_dest_folder_name(
                zf,
                namelist,
                zip_path,
                has_single_wrapper=has_single_wrapper,
                root_items=root_items,
                dest_folder_name=dest_folder_name,
            )
            dest_dir = _resolve_dest_dir(
                target_mods_dir, safe_folder_name, overwrite=overwrite
            )

            with tempfile.TemporaryDirectory() as stage_temp_dir:
                stage_dir = (Path(stage_temp_dir) / safe_folder_name).resolve()
                stage_dir.mkdir(parents=True, exist_ok=True)
                extract_err = _extract_members_to_stage(
                    zf, infolist, stage_dir, has_single_wrapper=has_single_wrapper
                )
                if extract_err is not None:
                    return ArchiveResult(success=False, message=extract_err)
                _deploy_staged_dir(stage_dir, dest_dir, overwrite=overwrite)

            return ArchiveResult(
                success=True,
                message=f"Successfully imported into '{dest_dir.name}'.",
                path=dest_dir,
            )
    except Exception as e:
        return ArchiveResult(success=False, message=f"Failed to extract archive: {e}")
