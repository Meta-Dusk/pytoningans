"""Curated mod & modpack collections (loadout profiles) with JSON import/export."""
from __future__ import annotations

import json, re
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum, unique
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from ...utils.paths import get_collections_path
from ..settings import SettingsManager
from ..validation import (
    MAX_COLLECTION_JSON_BYTES,
    MAX_CREATOR_HANDLE_LEN,
    MAX_DESCRIPTION_LEN,
    MAX_ITEM_NAME_LEN,
    normalize_tags,
)
from .dependencies import parse_dependency_spec
from .discovery import (
    IGNORED_MOD_FOLDERS,
    get_available_packs,
    get_detailed_mod_list,
    invalidate_mod_list_cache,
)
from .modpack import ModPackRegistry, has_pack_script
from .script_imports import resolve_behavior_script_path

COLLECTIONS_SCHEMA_VERSION: int = 1
_EXPORT_FORMAT_TAG: str = "pytoningans_mod_collection"

if TYPE_CHECKING:
    from .discovery import ModEntryInfo
    from .modpack import ModPack


@unique
class CollectionApplyMode(StrEnum):
    """Controls how activating a collection affects other installed mods/packs."""

    SWITCH = "switch"
    ADDITIVE = "additive"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _normalize_id_list(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    seen: set[str] = set()
    result: list[str] = []
    for item in raw:
        cleaned: str = str(item).strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


def _normalize_tag_list(raw: Any) -> list[str]:
    if isinstance(raw, str):
        return normalize_tags(raw)
    if isinstance(raw, list):
        return normalize_tags([str(x) for x in raw])
    return []


def _slugify(name: str) -> str:
    slug: str = re.sub(r"[^a-z0-9_-]+", "-", name.strip().lower()).strip("-_")
    return slug or "collection"


@dataclass(slots=True, kw_only=True)
class ModCollection:
    """User-curated collection of modpacks and mods representing a desktop experience."""

    id: str
    name: str
    description: str = ""
    author: str = ""
    tags: list[str] = field(default_factory=list)
    packs: list[str] = field(default_factory=list)
    mods: list[str] = field(default_factory=list)
    created_at: str = ""
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "author": self.author,
            "tags": list(self.tags),
            "packs": list(self.packs),
            "mods": list(self.mods),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ModCollection:
        name: str = (
            str(data.get("name") or "").strip()[:MAX_ITEM_NAME_LEN]
            or "Untitled Collection"
        )
        raw_id: str = str(data.get("id") or "").strip()
        return cls(
            id=raw_id or _slugify(name),
            name=name,
            description=str(data.get("description") or "").strip()[:MAX_DESCRIPTION_LEN],
            author=str(data.get("author") or "").strip()[:MAX_CREATOR_HANDLE_LEN],
            tags=_normalize_tag_list(data.get("tags")),
            packs=_normalize_id_list(data.get("packs")),
            mods=_normalize_id_list(data.get("mods")),
            created_at=str(data.get("created_at") or "").strip(),
            updated_at=str(data.get("updated_at") or "").strip(),
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class CollectionItemStatus:
    """Installation and enabled status for a single pack or mod in a collection."""

    item_id: str
    is_pack: bool
    display_name: str
    installed: bool
    enabled: bool
    missing_dependency_error: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class CollectionStatusReport:
    """Evaluated local status of a collection against installed mods and settings."""

    collection_id: str
    items: tuple[CollectionItemStatus, ...]
    installed_count: int
    missing_ids: tuple[str, ...]
    is_fully_installed: bool
    is_all_enabled: bool
    is_exact_active: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class CollectionApplyResult:
    """Outcome of applying a collection's enabled/disabled state."""

    success: bool
    message: str
    enabled_packs: tuple[str, ...] = ()
    disabled_packs: tuple[str, ...] = ()
    enabled_mods: tuple[str, ...] = ()
    disabled_mods: tuple[str, ...] = ()
    auto_included_deps: tuple[str, ...] = ()
    missing_ids: tuple[str, ...] = ()
    changed: bool = False
    needs_restart: bool = False


class ModCollectionManager:
    """Persists, evaluates, imports/exports, and applies curated ModCollections."""

    def __init__(self, storage_path: Optional[Path] = None) -> None:
        self.storage_path: Path = storage_path or get_collections_path()

    def load(self) -> list[ModCollection]:
        """Reads all saved collections from disk."""
        if not self.storage_path.is_file():
            return []
        try:
            raw: Any = json.loads(self.storage_path.read_text(encoding="utf-8"))
        except Exception as exc:
            print(f"Warning: Failed to load collections from {self.storage_path}: {exc}")
            return []

        raw_list: Any
        if isinstance(raw, dict):
            raw_list = raw.get("collections", [])
        elif isinstance(raw, list):
            raw_list = raw
        else:
            return []

        if not isinstance(raw_list, list):
            return []

        collections: list[ModCollection] = []
        seen_ids: set[str] = set()
        for entry in raw_list:
            if not isinstance(entry, dict):
                continue
            col = ModCollection.from_dict(entry)
            if col.id in seen_ids:
                continue
            seen_ids.add(col.id)
            collections.append(col)
        return collections

    def save_all(self, collections: Sequence[ModCollection]) -> None:
        """Persists the full list of collections to disk."""
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {
            "schema_version": COLLECTIONS_SCHEMA_VERSION,
            "collections": [c.to_dict() for c in collections],
        }
        self.storage_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def list_collections(self) -> list[ModCollection]:
        """Returns all saved collections sorted case-insensitively by name."""
        return sorted(self.load(), key=lambda c: c.name.lower())

    def get_collection(self, collection_id: str) -> Optional[ModCollection]:
        """Returns the collection with `collection_id`, or None if not found."""
        for col in self.load():
            if col.id == collection_id:
                return col
        return None

    def make_unique_id(
        self, name: str, *, exclude_id: Optional[str] = None
    ) -> str:
        """Generates a unique slug ID for a collection name."""
        base: str = _slugify(name)
        existing: set[str] = {
            c.id for c in self.load() if exclude_id is None or c.id != exclude_id
        }
        if base not in existing:
            return base
        idx: int = 2
        while f"{base}-{idx}" in existing:
            idx += 1
        return f"{base}-{idx}"

    def save_collection(self, collection: ModCollection) -> ModCollection:
        """Inserts or updates a collection, normalizing fields and timestamps."""
        now: str = _utc_now_iso()
        collections: list[ModCollection] = self.load()
        cleaned_name: str = (
            collection.name.strip()[:MAX_ITEM_NAME_LEN] or "Untitled Collection"
        )
        cleaned_id: str = collection.id.strip() or self.make_unique_id(cleaned_name)

        normalized = ModCollection(
            id=cleaned_id,
            name=cleaned_name,
            description=collection.description.strip()[:MAX_DESCRIPTION_LEN],
            author=collection.author.strip()[:MAX_CREATOR_HANDLE_LEN],
            tags=_normalize_tag_list(collection.tags),
            packs=_normalize_id_list(collection.packs),
            mods=_normalize_id_list(collection.mods),
            created_at=collection.created_at or now,
            updated_at=now,
        )

        replaced: bool = False
        for i, existing in enumerate(collections):
            if existing.id == normalized.id:
                normalized.created_at = existing.created_at or normalized.created_at
                collections[i] = normalized
                replaced = True
                break
        if not replaced:
            collections.append(normalized)

        self.save_all(collections)
        return normalized

    def delete_collection(self, collection_id: str) -> bool:
        """Removes a collection by ID. Returns True if one was deleted."""
        collections: list[ModCollection] = self.load()
        remaining: list[ModCollection] = [c for c in collections if c.id != collection_id]
        if len(remaining) == len(collections):
            return False
        self.save_all(remaining)
        return True

    def duplicate_collection(
        self, collection_id: str, new_name: str
    ) -> Optional[ModCollection]:
        """Creates a copy of an existing collection under a new name and unique ID."""
        source: Optional[ModCollection] = self.get_collection(collection_id)
        if source is None:
            return None
        cleaned_name: str = new_name.strip() or f"{source.name} (Copy)"
        new_id: str = self.make_unique_id(cleaned_name)
        clone = ModCollection(
            id=new_id,
            name=cleaned_name,
            description=source.description,
            author=source.author,
            tags=list(source.tags),
            packs=list(source.packs),
            mods=list(source.mods),
        )
        return self.save_collection(clone)

    def add_item_to_collection(
        self, collection_id: str, item_id: str, *, is_pack: bool
    ) -> tuple[bool, str]:
        """Adds a modpack or mod ID to an existing collection."""
        col: Optional[ModCollection] = self.get_collection(collection_id)
        if col is None:
            return False, f"Collection '{collection_id}' not found."
        cleaned: str = item_id.strip()
        if not cleaned:
            return False, "Item ID cannot be empty."
        target_list: list[str] = col.packs if is_pack else col.mods
        if cleaned in target_list:
            return True, f"'{cleaned}' is already in '{col.name}'."
        target_list.append(cleaned)
        self.save_collection(col)
        return True, f"Added '{cleaned}' to '{col.name}'."

    def create_from_current_enabled(
        self,
        mods_dir: Path,
        name: str,
        *,
        description: str = "",
        author: str = "",
        settings_manager: Optional[SettingsManager] = None,
    ) -> ModCollection:
        """Snapshots currently enabled installed packs and standalone mods into a collection."""
        mgr: SettingsManager = settings_manager or SettingsManager.get()
        packs = get_available_packs(mods_dir, IGNORED_MOD_FOLDERS, include_disabled=True)
        entries = get_detailed_mod_list(
            mods_dir, IGNORED_MOD_FOLDERS, include_disabled=True
        )

        enabled_packs: list[str] = [
            pid
            for pid in sorted(packs.keys(), key=str.lower)
            if not mgr.is_pack_disabled(pid)
        ]
        enabled_mods: list[str] = [
            e.mod_id
            for e in sorted(entries, key=lambda x: x.mod_id.lower())
            if e.pack_id is None and not mgr.is_mod_disabled(e.mod_id)
        ]

        cleaned_name: str = name.strip() or "My Collection"
        col = ModCollection(
            id=self.make_unique_id(cleaned_name),
            name=cleaned_name,
            description=description.strip(),
            author=author.strip() or mgr.settings.creator_name,
            packs=enabled_packs,
            mods=enabled_mods,
        )
        return self.save_collection(col)

    def export_collection(
        self, collection_id: str, target_path: Path
    ) -> tuple[bool, str]:
        """Exports a collection as a shareable JSON file."""
        col: Optional[ModCollection] = self.get_collection(collection_id)
        if col is None:
            return False, f"Collection '{collection_id}' not found."
        try:
            payload: dict[str, Any] = {
                "schema_version": COLLECTIONS_SCHEMA_VERSION,
                "type": _EXPORT_FORMAT_TAG,
                "collection": col.to_dict(),
            }
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            return True, f"Exported collection '{col.name}' to '{target_path.name}'."
        except Exception as exc:
            return False, f"Failed to export collection: {exc}"

    def import_collection(
        self, source_path: Path
    ) -> tuple[bool, str, Optional[ModCollection]]:
        """Imports a collection from a JSON file, assigning a unique ID on collision."""
        if not source_path.is_file():
            return False, f"File not found: {source_path}", None
        if source_path.stat().st_size > MAX_COLLECTION_JSON_BYTES:
            return (
                False,
                (
                    "Collection file exceeds maximum allowed size "
                    f"({MAX_COLLECTION_JSON_BYTES // 1024} KB)."
                ),
                None,
            )
        try:
            raw: Any = json.loads(source_path.read_text(encoding="utf-8"))
        except Exception as exc:
            return False, f"Invalid JSON file: {exc}", None

        if not isinstance(raw, dict):
            return False, "Collection file must contain a JSON object.", None

        data: Any = (
            raw.get("collection")
            if isinstance(raw.get("collection"), dict) else raw
        )
        if not isinstance(data, dict):
            return False, "Invalid collection format.", None

        raw_name: str = str(data.get("name") or "").strip()
        if not raw_name:
            return False, "Collection JSON is missing a non-empty 'name' field.", None

        packs_val: Any = data.get("packs", [])
        mods_val: Any = data.get("mods", [])
        if not isinstance(packs_val, list) or not isinstance(mods_val, list):
            return False, "Collection 'packs' and 'mods' fields must be lists.", None

        col = ModCollection.from_dict(data)
        existing_ids: set[str] = {c.id for c in self.load()}
        if col.id in existing_ids:
            col.id = self.make_unique_id(col.name)
        saved: ModCollection = self.save_collection(col)
        return True, f"Imported collection '{saved.name}'.", saved

    def evaluate_collection(
        self,
        collection: ModCollection,
        mods_dir: Path,
        *,
        settings_manager: Optional[SettingsManager] = None,
    ) -> CollectionStatusReport:
        """Evaluates which items in `collection` are installed, enabled, or missing."""
        mgr: SettingsManager = settings_manager or SettingsManager.get()
        packs = get_available_packs(mods_dir, IGNORED_MOD_FOLDERS, include_disabled=True)
        entries = get_detailed_mod_list(
            mods_dir, IGNORED_MOD_FOLDERS, include_disabled=True
        )
        entries_by_id: dict[str, ModEntryInfo] = {e.mod_id: e for e in entries}

        items: list[CollectionItemStatus] = []
        missing: list[str] = []
        installed_count: int = 0
        all_enabled: bool = True

        pack_entries_map: dict[str, list[ModEntryInfo]] = {}
        for e in entries:
            if e.pack_id:
                pack_entries_map.setdefault(e.pack_id, []).append(e)

        for pid in collection.packs:
            pack: Optional[ModPack] = packs.get(pid)
            if pack is None:
                items.append(
                    CollectionItemStatus(
                        item_id=pid,
                        is_pack=True,
                        display_name=pid,
                        installed=False,
                        enabled=False,
                    )
                )
                missing.append(pid)
                all_enabled = False
                continue

            installed_count += 1
            user_disabled: bool = mgr.is_pack_disabled(pid)
            dep_err: str = next(
                (
                    e.dependency_error
                    for e in pack_entries_map.get(pid, [])
                    if e.disabled_by_dependency and e.dependency_error
                ),
                "",
            )
            enabled: bool = (not user_disabled) and (not dep_err)
            if not enabled:
                all_enabled = False
            items.append(
                CollectionItemStatus(
                    item_id=pid,
                    is_pack=True,
                    display_name=pack.name,
                    installed=True,
                    enabled=enabled,
                    missing_dependency_error=dep_err,
                )
            )

        for mid in collection.mods:
            entry: Optional[ModEntryInfo] = entries_by_id.get(mid)
            if entry is None:
                items.append(
                    CollectionItemStatus(
                        item_id=mid,
                        is_pack=False,
                        display_name=mid,
                        installed=False,
                        enabled=False,
                    )
                )
                missing.append(mid)
                all_enabled = False
                continue

            installed_count += 1
            dep_err = entry.dependency_error if entry.disabled_by_dependency else ""
            enabled = (
                not mgr.is_mod_disabled(entry.mod_id, entry.pack_id)
                and not entry.disabled_by_dependency
            )
            if not enabled:
                all_enabled = False
            items.append(
                CollectionItemStatus(
                    item_id=mid,
                    is_pack=False,
                    display_name=entry.display_name,
                    installed=True,
                    enabled=enabled,
                    missing_dependency_error=dep_err,
                )
            )

        target_pack_set: set[str] = set(collection.packs)
        for mid in collection.mods:
            entry = entries_by_id.get(mid)
            if entry is not None and entry.pack_id:
                target_pack_set.add(entry.pack_id)
        target_standalone_set: set[str] = {
            mid
            for mid in collection.mods
            if mid in entries_by_id and entries_by_id[mid].pack_id is None
        }

        has_extra_enabled: bool = False
        for pid in packs:
            if pid not in target_pack_set and not mgr.is_pack_disabled(pid):
                has_extra_enabled = True
                break
        if not has_extra_enabled:
            for e in entries:
                if (
                    e.pack_id is None
                    and e.mod_id not in target_standalone_set
                    and not mgr.is_mod_disabled(e.mod_id)
                ):
                    has_extra_enabled = True
                    break

        is_exact_active: bool = (
            installed_count > 0 and
            all_enabled and
            not missing and
            not has_extra_enabled
        )

        return CollectionStatusReport(
            collection_id=collection.id,
            items=tuple(items),
            installed_count=installed_count,
            missing_ids=tuple(missing),
            is_fully_installed=not missing,
            is_all_enabled=(installed_count > 0 and all_enabled),
            is_exact_active=is_exact_active,
        )

    def apply_collection(
        self,
        collection: ModCollection,
        mods_dir: Path,
        *,
        mode: CollectionApplyMode = CollectionApplyMode.SWITCH,
        settings_manager: Optional[SettingsManager] = None,
    ) -> CollectionApplyResult:
        """
        Applies a collection's enabled/disabled state, auto-including installed
        transitive required dependencies.
        """
        mgr: SettingsManager = settings_manager or SettingsManager.get()
        packs: dict[str, ModPack] = get_available_packs(
            mods_dir, IGNORED_MOD_FOLDERS, include_disabled=True
        )
        entries: list[ModEntryInfo] = get_detailed_mod_list(
            mods_dir, IGNORED_MOD_FOLDERS, include_disabled=True
        )
        entries_by_id: dict[str, ModEntryInfo] = {e.mod_id: e for e in entries}
        standalone_ids: set[str] = {e.mod_id for e in entries if e.pack_id is None}
        pack_members: dict[str, set[str]] = {}
        for e in entries:
            if e.pack_id is None: continue
            pack_members.setdefault(e.pack_id, set()).add(e.mod_id)

        full_packs: set[str] = {pid for pid in collection.packs if pid in packs}
        target_packs: set[str] = set(full_packs)
        target_mods: set[str] = {mid for mid in collection.mods if mid in entries_by_id}
        missing: list[str] = [
            pid for pid in collection.packs if pid not in packs
        ] + [mid for mid in collection.mods if mid not in entries_by_id]

        for mid in list(target_mods):
            parent_pack = entries_by_id[mid].pack_id
            if parent_pack and parent_pack in packs:
                target_packs.add(parent_pack)

        # Transitive required-dependency closure across installed packs and mods
        auto_deps: list[str] = []
        visited: set[tuple[bool, str]] = set()
        queue: deque[tuple[bool, str]] = deque()
        for pid in target_packs:
            queue.append((True, pid))
        for mid in target_mods:
            queue.append((False, mid))

        while queue:
            is_pack_node, node_id = queue.popleft()
            if (is_pack_node, node_id) in visited:
                continue
            visited.add((is_pack_node, node_id))

            raw_reqs: list[str]
            if is_pack_node:
                pack_obj: Optional[ModPack] = packs.get(node_id)
                raw_reqs = (
                    list(pack_obj.manifest.dependencies) if pack_obj is not None else []
                )
            else:
                entry_obj = entries_by_id.get(node_id)
                raw_reqs = list(entry_obj.dependencies) if entry_obj is not None else []

            for raw_spec in raw_reqs:
                spec = parse_dependency_spec(raw_spec, is_optional=False)
                if not spec.is_valid or not spec.mod_id:
                    continue
                dep_id: str = spec.mod_id
                if dep_id in packs:
                    if dep_id not in target_packs:
                        target_packs.add(dep_id)
                        full_packs.add(dep_id)
                        auto_deps.append(dep_id)
                        queue.append((True, dep_id))
                elif dep_id in entries_by_id:
                    if dep_id not in target_mods:
                        target_mods.add(dep_id)
                        auto_deps.append(dep_id)
                        queue.append((False, dep_id))
                    dep_pack = entries_by_id[dep_id].pack_id
                    if dep_pack and dep_pack in packs and dep_pack not in target_packs:
                        target_packs.add(dep_pack)
                        queue.append((True, dep_pack))

        old_disabled_packs: set[str] = set(mgr.settings.disabled_packs)
        old_disabled_mods: set[str] = set(mgr.settings.disabled_mods)
        new_disabled_packs: set[str] = set(old_disabled_packs)
        new_disabled_mods: set[str] = set(old_disabled_mods)

        # Enable targets
        for pid in target_packs:
            new_disabled_packs.discard(pid)
        for pid in full_packs:
            for member_id in pack_members.get(pid, set()):
                new_disabled_mods.discard(member_id)
        for mid in target_mods:
            new_disabled_mods.discard(mid)

        # Disable non-targets in SWITCH mode
        if mode == CollectionApplyMode.SWITCH:
            for pid in packs:
                if pid not in target_packs:
                    new_disabled_packs.add(pid)
            for mid in standalone_ids:
                if mid not in target_mods:
                    new_disabled_mods.add(mid)
            for pid in target_packs - full_packs:
                for member_id in pack_members.get(pid, set()):
                    if member_id not in target_mods:
                        new_disabled_mods.add(member_id)

        enabled_packs: tuple[str, ...] = tuple(sorted(old_disabled_packs - new_disabled_packs))
        disabled_packs: tuple[str, ...] = tuple(sorted(new_disabled_packs - old_disabled_packs))
        enabled_mods: tuple[str, ...] = tuple(sorted(old_disabled_mods - new_disabled_mods))
        disabled_mods: tuple[str, ...] = tuple(sorted(new_disabled_mods - old_disabled_mods))
        changed: bool = bool(
            enabled_packs or disabled_packs or enabled_mods or disabled_mods
        )

        if changed:
            mgr.update_settings(
                disabled_packs=sorted(new_disabled_packs),
                disabled_mods=sorted(new_disabled_mods),
            )
            invalidate_mod_list_cache(mods_dir)

        needs_restart: bool = False
        if changed:
            for pid in enabled_packs + disabled_packs:
                pack_dir = mods_dir / pid
                if has_pack_script(pack_dir) or ModPackRegistry.is_pack_loaded(pid):
                    needs_restart = True
                    break
        if changed and not needs_restart:
            for mid in enabled_mods + disabled_mods:
                entry = entries_by_id.get(mid)
                if (
                    entry is not None
                    and resolve_behavior_script_path(entry.folder_path) is not None
                ):
                    needs_restart = True
                    break

        mode_label: str = (
            "Switched to" if mode == CollectionApplyMode.SWITCH else "Enabled"
        )
        summary_parts: list[str] = [f"{mode_label} collection '{collection.name}'."]
        if auto_deps:
            summary_parts.append(
                f"Auto-included required dependency(ies): {', '.join(auto_deps)}."
            )
        if missing:
            summary_parts.append(
                f"{len(missing)} item(s) not installed locally and skipped."
            )

        return CollectionApplyResult(
            success=True,
            message=" ".join(summary_parts),
            enabled_packs=enabled_packs,
            disabled_packs=disabled_packs,
            enabled_mods=enabled_mods,
            disabled_mods=disabled_mods,
            auto_included_deps=tuple(auto_deps),
            missing_ids=tuple(missing),
            changed=changed,
            needs_restart=needs_restart,
        )
