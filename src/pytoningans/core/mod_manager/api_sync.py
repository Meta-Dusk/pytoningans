"""
Modding API Synchronization Utilities
=====================================
Compares the bundled `core/api` package against the user's `Documents/PyToNingans/mods/api`
workspace copy and updates it safely with version tracking.
"""
from __future__ import annotations

import re, shutil
from pathlib import Path
from typing import Literal, Optional

from pytoningans.utils.paths import get_base_path, is_compiled

ApiSyncStatus = Literal[
    "up_to_date",
    "version_bumped",
    "needs_confirm",
    "installed",
    "updated",
]

_VERSION_LINE_RE = re.compile(
    r'^__version__(?:\s*:\s*str)?\s*=\s*["\']([^"\']*)["\']\s*$',
    re.MULTILINE,
)


def get_bundled_api_dir() -> Path:
    """
    Returns the path to the bundled `core/api` package.
    - Packaged (Nuitka / Inno Setup): `<app_base_path>/assets/api` (fallback `<app_base_path>/api`)
    - Source checkout: `<repo>/src/pytoningans/core/api`
    """
    if is_compiled():
        assets_bundled: Path = get_base_path() / "assets" / "api"
        if assets_bundled.is_dir():
            return assets_bundled
        bundled: Path = get_base_path() / "api"
        if bundled.is_dir():
            return bundled
        sibling: Path = Path(__file__).resolve().parents[1] / "api"
        if sibling.is_dir():
            return sibling
        return assets_bundled
    return Path(__file__).resolve().parents[1] / "api"


def _iter_api_files(root: Path) -> dict[Path, Path]:
    """Maps relative path -> absolute path for all non-cache files under root."""
    files: dict[Path, Path] = {}
    if not root.is_dir():
        return files
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        files[path.relative_to(root)] = path
    return files


def get_local_api_version(api_dir: Path) -> Optional[str]:
    """Reads `__version__` from `api_dir/__init__.py`, or returns None if absent."""
    init_file: Path = api_dir / "__init__.py"
    if not init_file.is_file():
        return None
    try:
        text: str = init_file.read_text(encoding="utf-8")
    except OSError:
        return None
    match = _VERSION_LINE_RE.search(text)
    return match.group(1) if match else None


def _normalize_init_text(text: str) -> str:
    """
    Strips the `__version__` assignment line so version-only bumps don't count as file edits.
    """
    return _VERSION_LINE_RE.sub("", text).strip()


def has_api_file_changes(source_dir: Path, target_dir: Path) -> bool:
    """
    Returns True if any non-cache file in target_dir differs from source_dir
    (excluding `__version__` in `__init__.py`).
    """
    src_files: dict[Path, Path] = _iter_api_files(source_dir)
    dst_files: dict[Path, Path] = _iter_api_files(target_dir)

    if set(src_files.keys()) != set(dst_files.keys()):
        return True

    init_rel = Path("__init__.py")
    for rel_path, src_path in src_files.items():
        dst_path: Path = dst_files[rel_path]
        if rel_path == init_rel:
            try:
                src_norm = _normalize_init_text(src_path.read_text(encoding="utf-8"))
                dst_norm = _normalize_init_text(dst_path.read_text(encoding="utf-8"))
                if src_norm != dst_norm:
                    return True
                continue
            except OSError:
                return True

        if src_path.read_bytes() != dst_path.read_bytes():
            return True

    return False


def update_local_api_version(api_dir: Path, version: str) -> None:
    """Sets `__version__: str = "<version>"` in `api_dir/__init__.py`."""
    init_file: Path = api_dir / "__init__.py"
    if not init_file.is_file():
        return
    text: str = init_file.read_text(encoding="utf-8")
    new_line: str = f'__version__: str = "{version}"'
    if _VERSION_LINE_RE.search(text):
        updated: str = _VERSION_LINE_RE.sub(new_line, text, count=1)
    else:
        anchor: str = "from __future__ import annotations"
        if anchor in text:
            updated = text.replace(anchor, f"{anchor}\n\n{new_line}", 1)
        else:
            updated = f"{new_line}\n\n{text}"
    init_file.write_text(updated, encoding="utf-8")


def _copy_api_tree(source_dir: Path, target_dir: Path, app_version: str) -> None:
    """Replaces target_dir with a clean copy of source_dir stamped with app_version."""
    if not source_dir.is_dir() or not _iter_api_files(source_dir):
        raise FileNotFoundError(
            f"Bundled modding API directory not found or empty at:\n{source_dir}"
        )
    if target_dir.exists():
        shutil.rmtree(target_dir)
    shutil.copytree(
        source_dir,
        target_dir,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    update_local_api_version(target_dir, app_version)


def sync_mods_api(
    mods_dir: Path,
    app_version: str,
    *,
    force_overwrite: bool = False,
) -> tuple[ApiSyncStatus, str]:
    """
    Synchronizes `mods_dir/api` with the bundled `core/api` package.
    If no files changed besides `__version__`, updates `__version__` without warning.
    If files differ and `force_overwrite` is False, returns `("needs_confirm", ...)`.
    """
    source_dir: Path = get_bundled_api_dir()
    if not source_dir.is_dir() or not _iter_api_files(source_dir):
        raise FileNotFoundError(
            f"Bundled modding API directory not found or empty at:\n{source_dir}"
        )
    target_dir: Path = mods_dir / "api"

    if not target_dir.exists():
        _copy_api_tree(source_dir, target_dir, app_version)
        return "installed", f"Modding API v{app_version} installed to:\n{target_dir}"

    if not has_api_file_changes(source_dir, target_dir):
        current_ver: Optional[str] = get_local_api_version(target_dir)
        if current_ver == app_version:
            return "up_to_date", f"Modding API is already up to date (v{app_version})."
        update_local_api_version(target_dir, app_version)
        return (
            "version_bumped",
            f"Updated local API version to v{app_version} (no file changes detected).",
        )

    if not force_overwrite:
        return (
            "needs_confirm",
            f"Updating the modding API in:\n{target_dir}\n\n"
            "This will overwrite all files in the local `api/` folder. "
            "Any manual changes you made to the API will be permanently lost.\n\n"
            "Do you want to continue?",
        )

    _copy_api_tree(source_dir, target_dir, app_version)
    return "updated", f"Modding API updated to v{app_version} in:\n{target_dir}"
