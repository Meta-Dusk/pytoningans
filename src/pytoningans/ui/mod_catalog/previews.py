"""Cached sprite thumbnail loaders for mod entries and modpack folders."""
from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Optional, Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap

if TYPE_CHECKING:
    from ...core.mod_manager.discovery import ModEntryInfo
    from .models import CatalogFolderInfo


_PREVIEW_CACHE: dict[tuple[str, int, int], QPixmap] = {}


def clear_mod_preview_cache() -> None:
    """Clears cached mod sprite thumbnails."""
    _PREVIEW_CACHE.clear()


def load_mod_preview_pixmap(entry: ModEntryInfo, size: int = 96) -> QPixmap:
    """
    Loads frame 0 of a mod's sprite_sheet.png without mutating ModManager state,
    scaled cleanly with nearest-neighbor/aspect-ratio preservation and cached in memory.
    """
    sheet_path: Path = entry.folder_path / "sprite_sheet.png"
    if not sheet_path.is_file():
        return QPixmap()

    try:
        mtime_ns: int = sheet_path.stat().st_mtime_ns
    except OSError:
        mtime_ns = 0

    cache_key: tuple[str, int, int] = (str(sheet_path), size, mtime_ns)
    cached: Optional[QPixmap] = _PREVIEW_CACHE.get(cache_key)
    if cached is not None:
        return cached

    sheet = QPixmap(str(sheet_path))
    if sheet.isNull():
        return QPixmap()

    rows, cols = 1, 1
    cfg_path: Path = entry.folder_path / "config.json"
    if cfg_path.is_file():
        try:
            data: dict[str, Any] = json.loads(cfg_path.read_text(encoding="utf-8"))
            rows: int = max(1, int(data.get("rows", 1) or 1))
            cols: int = max(1, int(data.get("columns", 1) or 1))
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
    return scaled


def load_folder_preview_pixmap(folder: CatalogFolderInfo, size: int = 96) -> QPixmap:
    """Returns the first available sub-mod preview pixmap for a folder/modpack."""
    for entry in folder.entries:
        pix: QPixmap = load_mod_preview_pixmap(entry, size=size)
        if not pix.isNull():
            return pix
    return QPixmap()
