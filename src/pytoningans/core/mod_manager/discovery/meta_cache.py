"""Stateless disk metadata cache I/O and config.json parsing helpers."""
from __future__ import annotations

import json, os
from dataclasses import asdict
from typing import TYPE_CHECKING, Any, Optional

from ...constants import EntityType
from ..dependencies import normalize_dependency_list
from .models import DISK_META_SCHEMA_VERSION, _ParsedModMeta

if TYPE_CHECKING:
    from pathlib import Path

__all__ = [
    "read_disk_meta_file",
    "write_disk_meta_file",
    "decode_cached_mod_meta",
    "encode_cached_mod_meta",
    "parse_mod_config_uncached",
]


def read_disk_meta_file(path: Path) -> dict[str, dict[str, Any]]:
    """Loads persisted mod metadata entries from `path`, returning `{}` on error."""
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if (
            isinstance(raw, dict) and
            raw.get("version") == DISK_META_SCHEMA_VERSION and
            isinstance(raw.get("entries"), dict)
        ):
            return raw["entries"]
    except Exception:
        pass
    return {}


def write_disk_meta_file(path: Path, entries: dict[str, dict[str, Any]]) -> bool:
    """Atomically writes disk metadata cache entries to `path`."""
    tmp_path: Path = path.with_suffix(".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {
            "version": DISK_META_SCHEMA_VERSION,
            "entries": entries,
        }
        tmp_path.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp_path, path)
        return True
    except OSError:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        return False


def decode_cached_mod_meta(
    cached_entry: Any,
    cfg_mtime_ns: int,
    cfg_size: int,
    mod_dir_name: str,
    default_type: str,
) -> Optional[_ParsedModMeta]:
    """Validates and decodes a cached metadata entry if mtime and size match."""
    if not (
        isinstance(cached_entry, dict) and
        cached_entry.get("mtime_ns") == cfg_mtime_ns and
        cached_entry.get("size") == cfg_size and
        isinstance(cached_entry.get("meta"), dict)
    ):
        return None
    m: dict[str, Any] = cached_entry["meta"]
    return _ParsedModMeta(
        display_name=str(m.get("display_name", mod_dir_name)),
        entity_type=str(m.get("entity_type", default_type)),
        tags=list(m.get("tags", [])),
        dependencies=list(m.get("dependencies", [])),
        optional_dependencies=list(m.get("optional_dependencies", [])),
        is_static=bool(m.get("is_static", False)),
        app_version=str(m.get("app_version", "")),
        config_version=int(m.get("config_version", 1)),
    )


def encode_cached_mod_meta(
    meta: _ParsedModMeta, cfg_mtime_ns: int, cfg_size: int
) -> dict[str, Any]:
    """Wraps `_ParsedModMeta` with file signature fields for disk caching."""
    return {
        "mtime_ns": cfg_mtime_ns,
        "size": cfg_size,
        "meta": asdict(meta),
    }


def _parse_config_version(raw_ver: Any) -> int:
    try:
        return int(raw_ver)
    except (TypeError, ValueError):
        return 1


def parse_mod_config_uncached(
    mod_dir: Path, default_type: str = EntityType.ENTITY
) -> _ParsedModMeta:
    """Reads and normalizes metadata directly from `mod_dir / 'config.json'`."""
    display_name: str = mod_dir.name
    entity_type: str = default_type
    tags: list[str] = []
    dependencies: list[str] = []
    optional_dependencies: list[str] = []
    is_static: bool = False
    app_version: str = ""
    config_version: int = 1

    config_path: Path = mod_dir / "config.json"
    if config_path.exists():
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                data: dict[str, Any] = json.load(f)
            display_name = data.get("name", mod_dir.name)
            entity_type = data.get("entity_type", default_type)
            behavior_data: dict[str, Any] = data.get("behavior", {})
            raw_tags: list[str] = data.get("tags", behavior_data.get("tags", []))
            tags = [
                t.lower().strip()
                for t in raw_tags
                if isinstance(t, str) and t.strip()
            ]
            dependencies = normalize_dependency_list(data.get("dependencies"))
            optional_dependencies = normalize_dependency_list(
                data.get("optional_dependencies")
            )
            is_static = bool(data.get("is_static", False))
            if (
                not is_static and
                entity_type in (EntityType.ITEM, EntityType.STRUCTURE) and
                data.get("columns", 1) == 1 and
                data.get("rows", 1) == 1
            ):
                is_static = True
            app_version = str(data.get("app_version") or "").strip()
            config_version = _parse_config_version(data.get("version", 1))
        except Exception:
            pass

    return _ParsedModMeta(
        display_name=display_name,
        entity_type=entity_type,
        tags=tags,
        dependencies=dependencies,
        optional_dependencies=optional_dependencies,
        is_static=is_static,
        app_version=app_version,
        config_version=config_version,
    )
