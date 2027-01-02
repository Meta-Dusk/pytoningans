"""In-memory and persistent disk caching for startup mod dependency discovery."""
from __future__ import annotations

import hashlib, json, os
from pathlib import Path
from typing import Any, Optional

from ....utils.paths import get_startup_catalog_cache_path
from .models import (
    _SCRIPT_HELPER_FOLDERS,
    DependencyResolutionSnapshot,
    _DiskItem,
)

type _DepCacheKey = tuple[
    Path, frozenset[str], tuple[str, ...], tuple[str, ...]
]
_DEP_CACHE: dict[_DepCacheKey, DependencyResolutionSnapshot] = {}
_STARTUP_CATALOG_SCHEMA_VERSION: int = 1
_DISK_CATALOG_CACHE: dict[str, Any] = {}
_DISK_CATALOG_LOADED: bool = False


def _ensure_startup_catalog_loaded(cache_path: Optional[Path] = None) -> None:
    global _DISK_CATALOG_LOADED, _DISK_CATALOG_CACHE
    if _DISK_CATALOG_LOADED and cache_path is None:
        return
    path: Path = (
        cache_path if cache_path is not None else get_startup_catalog_cache_path()
    )
    if cache_path is None:
        _DISK_CATALOG_LOADED = True
    if not path.is_file():
        if cache_path is None:
            _DISK_CATALOG_CACHE = {}
        return
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if (
            isinstance(raw, dict) and
            raw.get("version") == _STARTUP_CATALOG_SCHEMA_VERSION and
            isinstance(raw.get("roots"), dict)
        ):
            if cache_path is None:
                _DISK_CATALOG_CACHE = raw["roots"]
            else:
                _DISK_CATALOG_CACHE.update(raw["roots"])
    except Exception:
        if cache_path is None:
            _DISK_CATALOG_CACHE = {}


def _save_startup_catalog_cache(cache_path: Optional[Path] = None) -> None:
    path: Path = (
        cache_path if cache_path is not None else get_startup_catalog_cache_path()
    )
    tmp_path: Path = path.with_suffix(".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {
            "version": _STARTUP_CATALOG_SCHEMA_VERSION,
            "roots": _DISK_CATALOG_CACHE,
        }
        tmp_path.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp_path, path)
    except OSError:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


def reset_startup_catalog_memory_cache() -> None:
    """Clears only the in-memory startup catalog cache (preserves disk cache)."""
    global _DISK_CATALOG_LOADED
    _DISK_CATALOG_CACHE.clear()
    _DISK_CATALOG_LOADED = False


def clear_startup_catalog_cache(cache_path: Optional[Path] = None) -> None:
    """Clears the persistent startup catalog dependency cache from memory and disk."""
    reset_startup_catalog_memory_cache()
    try:
        path: Path = (
            cache_path if cache_path is not None else get_startup_catalog_cache_path()
        )
        if path.is_file():
            path.unlink(missing_ok=True)
    except OSError:
        pass


def invalidate_dependency_cache(mods_dir: Optional[Path] = None) -> None:
    """Clears cached dependency resolution snapshots for `mods_dir` (or all)."""
    if mods_dir is None:
        _DEP_CACHE.clear()
        return
    resolved: Path = mods_dir.resolve()
    for key in [k for k in _DEP_CACHE if k[0] == resolved]:
        _DEP_CACHE.pop(key, None)


def _stat_sig(path: Path) -> str:
    try:
        st = path.stat()
        return f"{st.st_mtime_ns}:{st.st_size}"
    except OSError:
        return "-"


def _iter_pack_subdirs(pack_dir: Path) -> list[tuple[Path, str]]:
    discovered: list[tuple[Path, str]] = []
    found_dirs: set[Path] = set()
    for cat_name in ("entities", "items", "structures"):
        cat_dir: Path = pack_dir / cat_name
        if not cat_dir.is_dir():
            continue
        for sub_dir in sorted(cat_dir.iterdir(), key=lambda p: p.name.lower()):
            if (
                not sub_dir.is_dir() or
                sub_dir.name.startswith(("_", ".")) or
                sub_dir.name == "__pycache__"
            ):
                continue
            if (
                not (sub_dir / "sprite_sheet.png").exists() and
                not (sub_dir / "config.json").exists()
            ):
                continue
            found_dirs.add(sub_dir.resolve())
            discovered.append((sub_dir, f"{cat_name}/{sub_dir.name}"))

    excluded_direct: frozenset[str] = _SCRIPT_HELPER_FOLDERS | frozenset(
        {"entities", "items", "structures", "__pycache__", "assets"}
    )
    for sub_dir in sorted(pack_dir.iterdir(), key=lambda p: p.name.lower()):
        if (
            not sub_dir.is_dir() or
            sub_dir.name.startswith(("_", ".")) or
            sub_dir.name in excluded_direct or
            sub_dir.resolve() in found_dirs
        ):
            continue
        if (
            not (sub_dir / "sprite_sheet.png").exists() and
            not (sub_dir / "config.json").exists()
        ):
            continue
        discovered.append((sub_dir, sub_dir.name))
    return discovered


def _compute_mods_dir_fingerprint(
    mods_dir: Path, ignored_folders: frozenset[str]
) -> str:
    """Computes a fast directory fingerprint from mod/pack manifest stats."""
    parts: list[str] = [f"v{_STARTUP_CATALOG_SCHEMA_VERSION}"]
    if not mods_dir.exists():
        return "missing"
    try:
        entries: list[Path] = sorted(mods_dir.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return "unreadable"
    for entry in entries:
        if (
            not entry.is_dir() or
            entry.name.startswith(("_", ".")) or
            entry.name.lower() in ignored_folders
        ):
            continue
        pack_json: Path = entry / "pack.json"
        if pack_json.is_file():
            parts.append(f"P:{entry.name}:{_stat_sig(pack_json)}")
            for sub_dir, rel_name in _iter_pack_subdirs(entry):
                parts.append(
                    f"S:{entry.name}/{rel_name}:"
                    f"{_stat_sig(sub_dir / 'config.json')}:"
                    f"{int((sub_dir / 'sprite_sheet.png').exists())}"
                )
            continue
        cfg_json: Path = entry / "config.json"
        has_sheet: bool = (entry / "sprite_sheet.png").exists()
        if has_sheet or cfg_json.is_file():
            parts.append(
                f"M:{entry.name}:{_stat_sig(cfg_json)}:{int(has_sheet)}"
            )
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def _serialize_disk_item(item: _DiskItem) -> dict[str, Any]:
    return {
        "item_id": item.item_id,
        "version": item.version,
        "display_name": item.display_name,
        "is_pack": item.is_pack,
        "parent_pack_id": item.parent_pack_id,
        "required": list(item.required),
        "optional": list(item.optional),
    }


def _deserialize_disk_item(raw: Any) -> Optional[_DiskItem]:
    if not isinstance(raw, dict):
        return None
    item_id = raw.get("item_id")
    if not isinstance(item_id, str) or not item_id:
        return None
    parent_id = raw.get("parent_pack_id")
    return _DiskItem(
        item_id=item_id,
        version=str(raw.get("version", "1.0.0")),
        display_name=str(raw.get("display_name", item_id)),
        is_pack=bool(raw.get("is_pack", False)),
        parent_pack_id=str(parent_id) if isinstance(parent_id, str) else None,
        required=tuple(str(x) for x in raw.get("required", []) if isinstance(x, str)),
        optional=tuple(str(x) for x in raw.get("optional", []) if isinstance(x, str)),
    )


def get_cached_disk_items(
    root_key: str,
    fingerprint: str,
    *,
    cache_path: Optional[Path] = None,
) -> Optional[dict[str, _DiskItem]]:
    """Returns deserialized disk items when the cached fingerprint matches."""
    _ensure_startup_catalog_loaded(cache_path)
    cached_root = _DISK_CATALOG_CACHE.get(root_key)
    if (
        not isinstance(cached_root, dict) or
        cached_root.get("fingerprint") != fingerprint or
        not isinstance(cached_root.get("items"), dict)
    ):
        return None
    restored: dict[str, _DiskItem] = {}
    for k, v in cached_root["items"].items():
        deser = _deserialize_disk_item(v)
        if deser is None:
            return None
        restored[str(k)] = deser
    return restored


def store_cached_disk_items(
    root_key: str,
    fingerprint: str,
    items: dict[str, _DiskItem],
    *,
    cache_path: Optional[Path] = None,
) -> None:
    """Stores scanned disk items in memory and atomically flushes to disk."""
    _ensure_startup_catalog_loaded(cache_path)
    _DISK_CATALOG_CACHE[root_key] = {
        "fingerprint": fingerprint,
        "items": {k: _serialize_disk_item(v) for k, v in items.items()},
    }
    _save_startup_catalog_cache(cache_path)
