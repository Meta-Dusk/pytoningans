"""
PyToNingans Mod and Modpack Archive Utilities
===========================================
Safe export and extraction of .zip packages for mods and modpacks,
including directory normalization, zip-slip security guards, and manifest detection.
"""
from __future__ import annotations

import json, os, shutil, zipfile, re, stat, tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Any, Callable

from ..validation import (
    MAX_ARCHIVE_COMPRESSED_BYTES,
    MAX_ARCHIVE_EXTRACTED_BYTES,
    MAX_ARCHIVE_FILE_COUNT,
    MAX_ARCHIVE_SINGLE_FILE_BYTES,
    MAX_MANIFEST_JSON_BYTES,
)

_EXTRACT_CHUNK_SIZE: int = 65536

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

        with zipfile.ZipFile(output_zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for root, dirs, files in os.walk(source_dir):
                root_path = Path(root)
                # Prune ignored directories in-place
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

# TODO: Refactor `extract_mod_or_pack_from_zip()` method to be more readable by having less indentations, or just convert it to a class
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

            namelist: list[str] = [info.filename for info in infolist]

            # Zip-slip, drive-letter, and symlink security validation
            for member in infolist:
                name: str = member.filename
                if stat.S_ISLNK(member.external_attr >> 16):
                    return ArchiveResult(
                        success=False,
                        message=(
                            f"Security violation: symbolic link detected in '{name}'."
                        ),
                    )
                normalized: str = name.replace("\\", "/")
                parts: list[str] = [p for p in normalized.split("/") if p]
                has_drive: bool = len(normalized) >= 2 and normalized[1] == ":"
                if normalized.startswith("/") or has_drive or ".." in parts:
                    return ArchiveResult(
                        success=False,
                        message=f"Security violation: path traversal detected in '{name}'.",
                    )
                dest: Path = (target_mods_dir / name).resolve()
                if dest.is_relative_to(target_mods_dir):
                    continue
                return ArchiveResult(
                    success=False,
                    message=f"Security violation: path traversal detected in '{name}'.",
                )

            # Check for single top-level directory wrapper.
            #? A true wrapper means ALL non-empty items in the archive reside
            #? inside the exact same root directory.
            root_items: set[str] = {
                name.strip("/").split("/")[0] for name
                in namelist if name.strip("/")
            }
            has_single_wrapper: bool = (
                len(root_items) == 1 and
                any("/" in name.strip("/") for name in namelist)
            )

            resolved_folder_name: Optional[str] = dest_folder_name

            if not resolved_folder_name:
                # Detect manifest file
                manifest_candidates: list[str] = [
                    "pack.json", "modpack.json", "mod.json", "config.json"
                ]
                target_manifest: Optional[str] = None

                # Check root level
                for candidate in manifest_candidates:
                    if candidate not in namelist: continue
                    target_manifest = candidate
                    break

                # Check inside single top-level wrapper
                if not target_manifest and has_single_wrapper:
                    wrapper_prefix: str = next(iter(root_items))
                    for candidate in manifest_candidates:
                        wrapper_candidate: str = f"{wrapper_prefix}/{candidate}"
                        if wrapper_candidate not in namelist: continue
                        target_manifest = wrapper_candidate
                        break

                # Primary: Extract 'id' from manifest file (bounded read)
                if target_manifest is not None:
                    try:
                        manifest_info: zipfile.ZipInfo = zf.getinfo(target_manifest)
                        if manifest_info.file_size <= MAX_MANIFEST_JSON_BYTES:
                            with zf.open(manifest_info) as mf:
                                manifest_bytes: bytes = mf.read(
                                    MAX_MANIFEST_JSON_BYTES + 1
                                )
                            if len(manifest_bytes) <= MAX_MANIFEST_JSON_BYTES:
                                manifest_data: dict[str, Any] = json.loads(
                                    manifest_bytes.decode("utf-8")
                                )
                                resolved_folder_name = manifest_data.get("id")
                    except Exception:
                        pass

                # Secondary: Fall back to top-level wrapper directory name
                if resolved_folder_name is None and has_single_wrapper:
                    resolved_folder_name = next(iter(root_items))

                # Fallback: Derive from zip stem (strip cloud version suffix like '_v1.0.0')
                if resolved_folder_name is None:
                    stem: str = zip_path.stem
                    resolved_folder_name = re.sub(r"_v\d+(\.\d+)*$", "", stem)

            # Clean destination folder name for filesystem safety
            safe_folder_name: str = "".join(
                c if c.isalnum() or c in ("-", "_") else "_" for
                c in (resolved_folder_name or "imported_mod")
            ).strip() or "imported_mod"

            dest_dir: Path = target_mods_dir / safe_folder_name
            if dest_dir.exists() and not overwrite:
                # Avoid accidental overwrite via numeric indexing
                counter: int = 1
                while (target_mods_dir / f"{safe_folder_name}_{counter}").exists():
                    counter += 1
                dest_dir = target_mods_dir / f"{safe_folder_name}_{counter}"

            # Stage extraction in a temporary directory for safety and atomicity
            with tempfile.TemporaryDirectory() as stage_temp_dir:
                stage_dir: Path = Path(stage_temp_dir) / safe_folder_name
                stage_dir.mkdir(parents=True, exist_ok=True)

                total_extracted_bytes: int = 0
                for member in infolist:
                    if has_single_wrapper:
                        # Strip wrapper prefix
                        relative_parts: list[str] = member.filename.strip(
                            "/"
                        ).split("/")[1:]
                        if not relative_parts:
                            continue
                        relative_name: str = "/".join(relative_parts)
                        rel_path = Path(relative_name)
                    else:
                        rel_path = Path(member.filename)

                    if _is_ignored_extract_path(rel_path):
                        continue

                    target_path: Path = (stage_dir / rel_path).resolve()
                    # Verify target_path remains inside stage_dir
                    if not target_path.is_relative_to(stage_dir):
                        continue

                    if member.is_dir():
                        target_path.mkdir(parents=True, exist_ok=True)
                    else:
                        target_path.parent.mkdir(parents=True, exist_ok=True)
                        file_bytes: int = 0
                        with zf.open(member) as src_file, open(target_path, "wb") as dst_file:
                            while chunk := src_file.read(_EXTRACT_CHUNK_SIZE):
                                file_bytes += len(chunk)
                                total_extracted_bytes += len(chunk)
                                if file_bytes > MAX_ARCHIVE_SINGLE_FILE_BYTES:
                                    return ArchiveResult(
                                        success=False,
                                        message=(
                                            "Security violation: file "
                                            f"'{member.filename}' exceeds single-file "
                                            "size limit."
                                        ),
                                    )
                                if total_extracted_bytes > MAX_ARCHIVE_EXTRACTED_BYTES:
                                    return ArchiveResult(
                                        success=False,
                                        message=(
                                            "Security violation: extracted archive "
                                            "exceeds maximum allowed size "
                                            f"({MAX_ARCHIVE_EXTRACTED_BYTES // (1024 * 1024)} MB)."
                                        ),
                                    )
                                dst_file.write(chunk)

                # Staging succeeded. Deploy to dest_dir.
                if dest_dir.exists() and overwrite:
                    def _handle_remove_readonly(
                        func: Callable[..., Any],
                        path: str,
                        _: BaseException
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
                        # Fallback in-place copy if directory deletion is restricted
                        shutil.copytree(stage_dir, dest_dir, dirs_exist_ok=True)
                else:
                    dest_dir.mkdir(parents=True, exist_ok=True)
                    shutil.copytree(stage_dir, dest_dir, dirs_exist_ok=True)

            return ArchiveResult(
                success=True,
                message=f"Successfully imported into '{dest_dir.name}'.",
                path=dest_dir,
            )

    except Exception as e:
        return ArchiveResult(
            success=False,
            message=f"Failed to extract archive: {e}",
        )
