"""Shared constants, type aliases, DTOs, and display helpers for mod discovery."""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from ...constants import EntityType

__all__ = [
    "DISK_META_SCHEMA_VERSION",
    "IGNORED_MOD_FOLDERS",
    "SCRIPT_HELPER_FOLDERS",
    "StartupProgressCallback",
    "ModListCacheKey",
    "ModEntryInfo",
    "ResolvedModPath",
    "is_mod_static",
    "get_mod_type_display",
]

type StartupProgressCallback = Callable[[int, int, str], None]
type ModListCacheKey = tuple[
    Path, frozenset[str], bool, tuple[tuple[str, ...], tuple[str, ...]]
]

IGNORED_MOD_FOLDERS: set[str] = {"api", "__pycache__"}
SCRIPT_HELPER_FOLDERS: frozenset[str] = frozenset(
    {"scripts", "helpers", "utils", "lib", "src"}
)
DISK_META_SCHEMA_VERSION: int = 1


@dataclass(frozen=True, slots=True, kw_only=True)
class _ParsedModMeta:
    display_name: str
    entity_type: str
    tags: list[str]
    dependencies: list[str]
    optional_dependencies: list[str]
    is_static: bool
    app_version: str
    config_version: int


@dataclass(slots=True, kw_only=True)
class ModEntryInfo:
    """Rich metadata for a discovered mod or pack-contained sub-entity."""

    mod_id: str
    display_name: str
    entity_type: str
    is_static: bool
    folder_path: Path
    pack_id: Optional[str] = None
    pack_name: Optional[str] = None
    tags: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    optional_dependencies: list[str] = field(default_factory=list)
    app_version: str = ""
    config_version: int = 1
    is_outdated: bool = False
    outdated_reason: str = ""
    is_disabled: bool = False
    disabled_by_pack: bool = False
    disabled_by_dependency: bool = False
    dependency_error: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class ResolvedModPath:
    """Lightweight DTO returned when resolving a mod or modpack ID on disk."""

    mod_dir: Optional[Path] = None
    pack_id: Optional[str] = None
    sub_id: Optional[str] = None


def is_mod_static(mod_path: Path) -> bool:
    """Checks whether the mod at mod_path is static (single-sprite / non-animated)."""
    config_path: Path = mod_path / "config.json"
    if not config_path.exists():
        return False
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            data: dict[str, Any] = json.load(f)
    except Exception:
        return False

    if data.get("is_static", False):
        return True
    if data.get("columns", 1) == 1 and data.get("rows", 1) == 1:
        entity_type: str = data.get("entity_type", EntityType.ENTITY)
        return entity_type in (EntityType.ITEM, EntityType.STRUCTURE)
    return False


def get_mod_type_display(entity_type: str, is_static: bool = False) -> str:
    """Returns a user-friendly label for the mod entity type and animated/static nature."""
    if entity_type == EntityType.ITEM:
        return "Static Item" if is_static else "Animated Item"
    if entity_type == EntityType.STRUCTURE:
        return "Static Structure" if is_static else "Animated Structure"
    if is_static:
        return "Static Entity"
    return "Living Entity"
