"""Modular mod and modpack discovery package with persistent metadata caching."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional

from ....utils import get_mod_meta_cache_path
from ...constants import EntityType
from .meta_cache import (
    decode_cached_mod_meta,
    encode_cached_mod_meta,
    parse_mod_config_uncached,
    read_disk_meta_file,
    write_disk_meta_file,
)
from .models import (
    DISK_META_SCHEMA_VERSION,
    IGNORED_MOD_FOLDERS,
    SCRIPT_HELPER_FOLDERS,
    ModEntryInfo,
    ResolvedModPath,
    StartupProgressCallback,
    _ParsedModMeta,
    get_mod_type_display,
    is_mod_static,
)
from .pack_ordering import order_pack_dirs_by_dependencies
from .path_resolver import resolve_mod_path
from .scanner import (
    _iter_pack_sub_mod_dirs,
    get_available_mods_with_type,
    get_available_packs,
    get_detailed_mod_list,
    invalidate_mod_list_cache,
    scan_pack_sub_mods,
)

__all__ = [
    "IGNORED_MOD_FOLDERS",
    "SCRIPT_HELPER_FOLDERS",
    "StartupProgressCallback",
    "ModEntryInfo",
    "ResolvedModPath",
    "clear_mod_meta_disk_cache",
    "invalidate_mod_list_cache",
    "scan_pack_sub_mods",
    "order_pack_dirs_by_dependencies",
    "get_available_mods_with_type",
    "get_detailed_mod_list",
    "get_available_packs",
    "resolve_mod_path",
    "is_mod_static",
    "get_mod_type_display",
    "_iter_pack_sub_mod_dirs",
    "_parse_mod_meta",
]

# Module-level cache state kept here so tests can reset or monkeypatch `discovery.*`.
_DISK_META_SCHEMA_VERSION: int = DISK_META_SCHEMA_VERSION
_DISK_META_CACHE: dict[str, dict[str, Any]] = {}
_DISK_META_LOADED: bool = False
_DISK_META_DIRTY: bool = False


def _ensure_disk_meta_cache_loaded(cache_path: Optional[Path] = None) -> None:
    global _DISK_META_LOADED, _DISK_META_CACHE, _DISK_META_DIRTY
    if _DISK_META_LOADED:
        return
    _DISK_META_LOADED = True
    _DISK_META_DIRTY = False
    path: Path = cache_path if cache_path is not None else get_mod_meta_cache_path()
    _DISK_META_CACHE = read_disk_meta_file(path)


def _flush_disk_meta_cache(cache_path: Optional[Path] = None) -> None:
    global _DISK_META_DIRTY
    if not _DISK_META_DIRTY:
        return
    path: Path = cache_path if cache_path is not None else get_mod_meta_cache_path()
    if write_disk_meta_file(path, _DISK_META_CACHE):
        _DISK_META_DIRTY = False


def clear_mod_meta_disk_cache(cache_path: Optional[Path] = None) -> None:
    """Clears the persistent mod metadata disk cache from memory and disk."""
    global _DISK_META_LOADED, _DISK_META_DIRTY
    _DISK_META_CACHE.clear()
    _DISK_META_LOADED = False
    _DISK_META_DIRTY = False
    try:
        path: Path = cache_path if cache_path is not None else get_mod_meta_cache_path()
        if path.is_file():
            path.unlink(missing_ok=True)
    except OSError:
        pass


def _parse_mod_meta(
    mod_dir: Path, default_type: str = EntityType.ENTITY
) -> _ParsedModMeta:
    """Extracts mod metadata fields from a mod directory with persistent mtime caching."""
    global _DISK_META_DIRTY
    _ensure_disk_meta_cache_loaded()

    config_path: Path = mod_dir / "config.json"
    cache_key: str = ""
    cfg_mtime_ns: int = -1
    cfg_size: int = -1
    if config_path.is_file():
        try:
            st: os.stat_result = config_path.stat()
            cfg_mtime_ns = st.st_mtime_ns
            cfg_size = st.st_size
            cache_key = f"{mod_dir.resolve()}|{default_type}"
            cached_meta = decode_cached_mod_meta(
                _DISK_META_CACHE.get(cache_key),
                cfg_mtime_ns,
                cfg_size,
                mod_dir.name,
                default_type,
            )
            if cached_meta is not None:
                return cached_meta
        except Exception:
            cache_key = ""

    meta: _ParsedModMeta = parse_mod_config_uncached(mod_dir, default_type)
    if cache_key and cfg_mtime_ns >= 0:
        _DISK_META_CACHE[cache_key] = encode_cached_mod_meta(
            meta, cfg_mtime_ns, cfg_size
        )
        _DISK_META_DIRTY = True
    return meta
