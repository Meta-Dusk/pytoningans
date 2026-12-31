"""Cached sprite thumbnail loaders for mod entries and modpack folders."""
from __future__ import annotations

import hashlib, json
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap

from ...utils import get_mod_preview_cache_directory

if TYPE_CHECKING:
    from ...core.mod_manager.discovery import ModEntryInfo
    from .models import CatalogFolderInfo


_PREVIEW_CACHE: dict[tuple[str, int, int, int], QPixmap] = {}


def clear_mod_preview_cache() -> None:
    """Clears cached mod sprite thumbnails from memory."""
    _PREVIEW_CACHE.clear()


def _prune_stale_preview_files(
    cache_dir: Path, digest: str, size: int, keep_name: str
) -> None:
    try:
        for old in cache_dir.glob(f"{digest}_{size}_*.png"):
            if old.name != keep_name:
                old.unlink(missing_ok=True)
    except OSError:
        pass


def load_mod_preview_pixmap(
    entry: ModEntryInfo,
    size: int = 96,
    *,
    cache_dir: Optional[Path] = None,
) -> QPixmap:
    """
    Loads frame 0 of a mod's sprite_sheet.png without mutating ModManager state,
    scaled cleanly with nearest-neighbor/aspect-ratio preservation and cached in
    both memory and disk (`cache/mod_previews/`).
    """
    sheet_path: Path = entry.folder_path / "sprite_sheet.png"
    if not sheet_path.is_file():
        return QPixmap()

    try:
        sheet_mtime_ns: int = sheet_path.stat().st_mtime_ns
    except OSError:
        sheet_mtime_ns = 0

    cfg_path: Path = entry.folder_path / "config.json"
    try:
        cfg_mtime_ns: int = cfg_path.stat().st_mtime_ns if cfg_path.is_file() else 0
    except OSError:
        cfg_mtime_ns = 0

    cache_key: tuple[str, int, int, int] = (
        str(sheet_path),
        size,
        sheet_mtime_ns,
        cfg_mtime_ns,
    )
    cached: Optional[QPixmap] = _PREVIEW_CACHE.get(cache_key)
    if cached is not None:
        return cached

    target_cache_dir: Optional[Path] = cache_dir
    if target_cache_dir is None:
        try:
            target_cache_dir = get_mod_preview_cache_directory()
        except OSError:
            target_cache_dir = None

    disk_path: Optional[Path] = None
    digest: str = ""
    if target_cache_dir is not None:
        try:
            target_cache_dir.mkdir(parents=True, exist_ok=True)
            resolved_str: str = str(sheet_path.resolve())
            digest = hashlib.sha256(resolved_str.encode("utf-8")).hexdigest()[:20]
            disk_path = (
                target_cache_dir
                / f"{digest}_{size}_{sheet_mtime_ns}_{cfg_mtime_ns}.png"
            )
            if disk_path.is_file():
                disk_pix = QPixmap(str(disk_path))
                if not disk_pix.isNull():
                    _PREVIEW_CACHE[cache_key] = disk_pix
                    return disk_pix
        except OSError:
            disk_path = None

    sheet = QPixmap(str(sheet_path))
    if sheet.isNull():
        return QPixmap()

    rows, cols = 1, 1
    if cfg_path.is_file():
        try:
            data: dict[str, Any] = json.loads(cfg_path.read_text(encoding="utf-8"))
            rows = max(1, int(data.get("rows", 1) or 1))
            cols = max(1, int(data.get("columns", 1) or 1))
        except Exception:
            rows, cols = 1, 1

    frame_w: int = max(1, sheet.width() // cols)
    frame_h: int = max(1, sheet.height() // rows)
    frame: QPixmap = sheet.copy(0, 0, frame_w, frame_h)
    scaled: QPixmap = frame.scaled(
        size, size,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.FastTransformation,
    )
    _PREVIEW_CACHE[cache_key] = scaled

    if disk_path is not None and target_cache_dir is not None and not scaled.isNull():
        try:
            scaled.toImage().save(str(disk_path))
            _prune_stale_preview_files(target_cache_dir, digest, size, disk_path.name)
        except OSError:
            pass

    return scaled


def load_folder_preview_pixmap(folder: CatalogFolderInfo, size: int = 96) -> QPixmap:
    """Returns the first available sub-mod preview pixmap for a folder/modpack."""
    for entry in folder.entries:
        pix: QPixmap = load_mod_preview_pixmap(entry, size=size)
        if not pix.isNull():
            return pix
    return QPixmap()
