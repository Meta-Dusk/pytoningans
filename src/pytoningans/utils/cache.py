"""App cache storage measurement and safe cleanup utilities."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .paths import get_settings_path

_METADATA_CACHE_FILES: tuple[str, ...] = (
    "catalog_cache.json",
    "collections_cache.json",
    "creator_roles_cache.json",
)


@dataclass(frozen=True, slots=True, kw_only=True)
class CacheStorageStats:
    """Aggregated file count and byte size for clearable app caches."""

    media_count: int = 0
    media_bytes: int = 0
    updates_count: int = 0
    updates_bytes: int = 0
    metadata_count: int = 0
    metadata_bytes: int = 0

    @property
    def total_count(self) -> int:
        return self.media_count + self.updates_count + self.metadata_count

    @property
    def total_bytes(self) -> int:
        return self.media_bytes + self.updates_bytes + self.metadata_bytes


def _resolve_active_avatar_path(preserve_avatar_path: Optional[str]) -> Optional[Path]:
    raw: str = (preserve_avatar_path or "").strip()
    if not raw:
        try:
            from pytoningans.core.settings import SettingsManager

            raw = SettingsManager.get().settings.creator_avatar_path.strip()
        except Exception:
            raw = ""
    if not raw:
        return None
    try:
        return Path(raw).resolve()
    except OSError:
        return None


def _collect_dir_files(directory: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    files: list[Path] = []
    try:
        for entry in directory.rglob("*"):
            if entry.is_file():
                files.append(entry)
    except OSError:
        pass
    return files


def _collect_avatar_cache_files(
    avatars_dir: Path, preserve_path: Optional[Path]
) -> list[Path]:
    if not avatars_dir.is_dir():
        return []
    files: list[Path] = []
    try:
        for entry in avatars_dir.iterdir():
            if not entry.is_file():
                continue
            if entry.name.startswith("custom_"):
                continue
            if preserve_path is not None:
                try:
                    if entry.resolve() == preserve_path:
                        continue
                except OSError:
                    continue
            files.append(entry)
    except OSError:
        pass
    return files


def _sum_file_sizes(files: list[Path]) -> tuple[int, int]:
    count: int = 0
    total_bytes: int = 0
    for f in files:
        try:
            total_bytes += f.stat().st_size
            count += 1
        except OSError:
            continue
    return count, total_bytes


def _gather_cache_groups(
    *,
    app_data_dir: Optional[Path] = None,
    preserve_avatar_path: Optional[str] = None,
) -> tuple[list[Path], list[Path], list[Path]]:
    root: Path = app_data_dir if app_data_dir is not None else get_settings_path().parent
    preserve_path: Optional[Path] = _resolve_active_avatar_path(preserve_avatar_path)

    thumbnails: list[Path] = _collect_dir_files(root / "cache" / "thumbnails")
    mod_previews: list[Path] = _collect_dir_files(root / "cache" / "mod_previews")
    avatars: list[Path] = _collect_avatar_cache_files(root / "avatars", preserve_path)
    media_files: list[Path] = thumbnails + mod_previews + avatars

    updates_files: list[Path] = _collect_dir_files(root / "cache" / "updates")

    metadata_files: list[Path] = []
    for name in _METADATA_CACHE_FILES:
        candidate: Path = root / name
        if candidate.is_file():
            metadata_files.append(candidate)
    meta_disk_cache: Path = root / "cache" / "mod_meta_cache.json"
    if meta_disk_cache.is_file():
        metadata_files.append(meta_disk_cache)
    theme_qss_cache: Path = root / "cache" / "theme_qss_cache.json"
    if theme_qss_cache.is_file():
        metadata_files.append(theme_qss_cache)
    startup_catalog_cache: Path = root / "cache" / "startup_catalog_cache.json"
    if startup_catalog_cache.is_file():
        metadata_files.append(startup_catalog_cache)

    return media_files, updates_files, metadata_files


def get_cache_storage_stats(
    *,
    app_data_dir: Optional[Path] = None,
    preserve_avatar_path: Optional[str] = None,
) -> CacheStorageStats:
    """Computes file counts and byte sizes across clearable app caches."""
    media_files, updates_files, metadata_files = _gather_cache_groups(
        app_data_dir=app_data_dir,
        preserve_avatar_path=preserve_avatar_path,
    )
    media_count, media_bytes = _sum_file_sizes(media_files)
    updates_count, updates_bytes = _sum_file_sizes(updates_files)
    metadata_count, metadata_bytes = _sum_file_sizes(metadata_files)
    return CacheStorageStats(
        media_count=media_count,
        media_bytes=media_bytes,
        updates_count=updates_count,
        updates_bytes=updates_bytes,
        metadata_count=metadata_count,
        metadata_bytes=metadata_bytes,
    )


def clear_app_caches(
    *,
    app_data_dir: Optional[Path] = None,
    preserve_avatar_path: Optional[str] = None,
) -> tuple[int, int]:
    """
    Deletes cached thumbnails, downloaded avatars, update installers, and
    catalog metadata files. Preserves settings, collections, auth sessions,
    logs, mods, and custom user avatars.

    Returns `(removed_count, freed_bytes)`.
    """
    media_files, updates_files, metadata_files = _gather_cache_groups(
        app_data_dir=app_data_dir,
        preserve_avatar_path=preserve_avatar_path,
    )
    removed: int = 0
    freed: int = 0
    for f in media_files + updates_files + metadata_files:
        try:
            size: int = f.stat().st_size
            f.unlink()
            removed += 1
            freed += size
        except OSError:
            continue

    if app_data_dir is None:
        try:
            from pytoningans.ui.mod_browser.thumbnails import clear_thumbnail_caches

            clear_thumbnail_caches()
        except Exception:
            pass
        try:
            from pytoningans.ui.mod_browser.auth import AuthManager

            auth = AuthManager.get()
            auth._public_profile_cache.clear()
            auth._uuid_name_cache.clear()
        except Exception:
            pass
        try:
            from pytoningans.core.mod_manager.discovery import (
                clear_mod_meta_disk_cache,
            )

            clear_mod_meta_disk_cache()
        except Exception:
            pass
        try:
            from pytoningans.ui.mod_catalog.previews import (
                clear_mod_preview_cache,
            )

            clear_mod_preview_cache()
        except Exception:
            pass
        try:
            from pytoningans.ui.theme.loader import clear_theme_qss_cache

            clear_theme_qss_cache()
        except Exception:
            pass
        try:
            from pytoningans.core.mod_manager.dependencies import (
                clear_startup_catalog_cache,
            )

            clear_startup_catalog_cache()
        except Exception:
            pass

    return removed, freed
