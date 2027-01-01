from __future__ import annotations

import json, os
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from ...utils import get_mod_meta_cache_path
from ..api.modpack import ModPackType
from ..constants import EntityType
from ..settings import SettingsManager
from .dependencies import (
    DependencyResolutionSnapshot,
    invalidate_dependency_cache,
    normalize_dependency_list,
    parse_dependency_spec,
    resolve_dependency_states,
)
from .modpack import ModPack, ModPackRegistry, load_pack_manifest
from .versioning import get_mod_compatibility

if TYPE_CHECKING:
    from ..api.modpack import ModPackConfig


type StartupProgressCallback = Callable[[int, int, str], None]
type _ModListCacheKey = tuple[
    Path, frozenset[str], bool, tuple[tuple[str, ...], tuple[str, ...]]
]

IGNORED_MOD_FOLDERS: set[str] = {"api", "__pycache__"}
SCRIPT_HELPER_FOLDERS: frozenset[str] = frozenset(
    {"scripts", "helpers", "utils", "lib", "src"}
)
_MOD_LIST_CACHE: dict[_ModListCacheKey, list[ModEntryInfo]] = {}
_DISK_META_SCHEMA_VERSION: int = 1
_DISK_META_CACHE: dict[str, dict[str, Any]] = {}
_DISK_META_LOADED: bool = False
_DISK_META_DIRTY: bool = False

# TODO: Refactor the discovery script to be more modular!
def _ensure_disk_meta_cache_loaded(cache_path: Optional[Path] = None) -> None:
    global _DISK_META_LOADED, _DISK_META_CACHE, _DISK_META_DIRTY
    if _DISK_META_LOADED:
        return
    _DISK_META_LOADED = True
    _DISK_META_DIRTY = False
    path: Path = cache_path if cache_path is not None else get_mod_meta_cache_path()
    if not path.is_file():
        return
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if (
            isinstance(raw, dict) and
            raw.get("version") == _DISK_META_SCHEMA_VERSION and
            isinstance(raw.get("entries"), dict)
        ):
            _DISK_META_CACHE = raw["entries"]
    except Exception:
        _DISK_META_CACHE = {}


def _flush_disk_meta_cache(cache_path: Optional[Path] = None) -> None:
    global _DISK_META_DIRTY
    if not _DISK_META_DIRTY:
        return
    path: Path = cache_path if cache_path is not None else get_mod_meta_cache_path()
    tmp_path: Path = path.with_suffix(".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {
            "version": _DISK_META_SCHEMA_VERSION,
            "entries": _DISK_META_CACHE,
        }
        tmp_path.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp_path, path)
        _DISK_META_DIRTY = False
    except OSError:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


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


def invalidate_mod_list_cache(mods_dir: Optional[Path] = None) -> None:
    """Clears cached mod discovery entries for `mods_dir` (or all directories if None)."""
    invalidate_dependency_cache(mods_dir)
    if mods_dir is None:
        _MOD_LIST_CACHE.clear()
        return
    resolved: Path = mods_dir.resolve()
    for key in [k for k in _MOD_LIST_CACHE if k[0] == resolved]:
        _MOD_LIST_CACHE.pop(key, None)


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


def _iter_pack_sub_mod_dirs(pack_dir: Path) -> list[tuple[Path, str, EntityType]]:
    """
    Scans pack_dir for all valid sub-mod directories (both categorized under
    entities/, items/, structures/ and direct subdirectories).
    Returns a sorted list of (sub_dir, relative_path, default_entity_type).
    """
    if not pack_dir.is_dir():
        return []

    category_dirs: list[tuple[Path, EntityType]] = [
        (pack_dir / "entities", EntityType.ENTITY),
        (pack_dir / "items", EntityType.ITEM),
        (pack_dir / "structures", EntityType.STRUCTURE),
    ]

    discovered: list[tuple[Path, str, EntityType]] = []
    found_dirs: set[Path] = set()

    for cat_dir, default_type in category_dirs:
        if not cat_dir.is_dir():
            continue
        for sub_dir in sorted(cat_dir.iterdir(), key=lambda p: p.name.lower()):
            if not sub_dir.is_dir() or sub_dir.name.startswith(("_", ".")) or sub_dir.name == "__pycache__":
                continue
            if not (sub_dir / "sprite_sheet.png").exists() and not (sub_dir / "config.json").exists():
                continue

            found_dirs.add(sub_dir.resolve())
            discovered.append((sub_dir, f"{cat_dir.name}/{sub_dir.name}", default_type))

    # Also search direct subdirectories with config.json/sprite_sheet.png
    excluded_direct: frozenset[str] = SCRIPT_HELPER_FOLDERS | frozenset(
        {"entities", "items", "structures", "__pycache__", "assets"}
    )
    for sub_dir in sorted(pack_dir.iterdir(), key=lambda p: p.name.lower()):
        if (
            not sub_dir.is_dir()
            or sub_dir.name.startswith(("_", "."))
            or sub_dir.name in excluded_direct
        ):
            continue
        if sub_dir.resolve() in found_dirs:
            continue
        if not (sub_dir / "sprite_sheet.png").exists() and not (sub_dir / "config.json").exists():
            continue

        discovered.append((sub_dir, sub_dir.name, EntityType.ENTITY))

    return discovered


def scan_pack_sub_mods(pack_dir: Path) -> list[str]:
    """
    Live-scans pack_dir for all valid sub-mod folders and returns their relative
    paths (e.g. ['entities/hero', 'items/apple']).
    """
    return [relative_name for _, relative_name, _ in _iter_pack_sub_mod_dirs(pack_dir)]


def _scan_sub_entities_in_pack(
    pack_dir: Path, pack_id: str, pack_name: str
) -> list[ModEntryInfo]:
    """Discovers all entity/item/structure definitions within a modpack folder."""
    results: list[ModEntryInfo] = []

    for sub_dir, relative_name, default_type in _iter_pack_sub_mod_dirs(pack_dir):
        mod_id: str = f"{pack_id}:{relative_name}"
        meta = _parse_mod_meta(sub_dir, default_type)
        compat = get_mod_compatibility(meta.app_version, meta.config_version)

        results.append(
            ModEntryInfo(
                mod_id=mod_id,
                display_name=meta.display_name,
                entity_type=meta.entity_type,
                is_static=meta.is_static,
                folder_path=sub_dir,
                pack_id=pack_id,
                pack_name=pack_name,
                tags=meta.tags,
                dependencies=meta.dependencies,
                optional_dependencies=meta.optional_dependencies,
                app_version=meta.app_version,
                config_version=meta.config_version,
                is_outdated=compat.is_outdated,
                outdated_reason=compat.reason,
            )
        )

    return results


def _parse_mod_meta(
    mod_dir: Path, default_type: str = EntityType.ENTITY
) -> _ParsedModMeta:
    """
    Extracts mod metadata fields from a mod directory with persistent mtime caching.
    """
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
            cached_entry = _DISK_META_CACHE.get(cache_key)
            if (
                isinstance(cached_entry, dict) and
                cached_entry.get("mtime_ns") == cfg_mtime_ns and
                cached_entry.get("size") == cfg_size and
                isinstance(cached_entry.get("meta"), dict)
            ):
                m: dict[str, Any] = cached_entry["meta"]
                return _ParsedModMeta(
                    display_name=str(m.get("display_name", mod_dir.name)),
                    entity_type=str(m.get("entity_type", default_type)),
                    tags=list(m.get("tags", [])),
                    dependencies=list(m.get("dependencies", [])),
                    optional_dependencies=list(m.get("optional_dependencies", [])),
                    is_static=bool(m.get("is_static", False)),
                    app_version=str(m.get("app_version", "")),
                    config_version=int(m.get("config_version", 1)),
                )
        except Exception:
            cache_key = ""

    display_name: str = mod_dir.name
    entity_type: str = default_type
    tags: list[str] = []
    dependencies: list[str] = []
    optional_dependencies: list[str] = []
    is_static: bool = False
    app_version: str = ""
    config_version: int = 1

    if config_path.exists():
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                data: dict[str, Any] = json.load(f)
                display_name = data.get("name", mod_dir.name)
                entity_type = data.get("entity_type", default_type)
                behavior_data: dict[str, Any] = data.get("behavior", {})
                raw_tags: list[str] = data.get("tags", behavior_data.get("tags", []))
                tags = [
                    t.lower().strip() for t in raw_tags
                    if isinstance(t, str) and t.strip()
                ]
                dependencies = normalize_dependency_list(data.get("dependencies"))
                optional_dependencies = normalize_dependency_list(
                    data.get("optional_dependencies")
                )
                is_static = data.get("is_static", False)
                if not is_static and entity_type in (
                    EntityType.ITEM, EntityType.STRUCTURE
                ):
                    if data.get("columns", 1) == 1 and data.get("rows", 1) == 1:
                        is_static = True
                app_version = str(data.get("app_version") or "").strip()
                raw_ver = data.get("version", 1)
                try:
                    config_version = int(raw_ver)
                except (TypeError, ValueError):
                    config_version = 1
        except Exception:
            pass

    meta = _ParsedModMeta(
        display_name=display_name,
        entity_type=entity_type,
        tags=tags,
        dependencies=dependencies,
        optional_dependencies=optional_dependencies,
        is_static=is_static,
        app_version=app_version,
        config_version=config_version,
    )
    if cache_key and cfg_mtime_ns >= 0:
        _DISK_META_CACHE[cache_key] = {
            "mtime_ns": cfg_mtime_ns,
            "size": cfg_size,
            "meta": asdict(meta),
        }
        _DISK_META_DIRTY = True
    return meta


def get_available_mods_with_type(
    mods_dir: Path,
    ignored_folders: set[str] = IGNORED_MOD_FOLDERS,
    *,
    force_refresh: bool = False,
    include_disabled: bool = False,
) -> dict[str, tuple[str, str]]:
    """
    Scans mods_dir and returns a dict mapping mod_id -> (display_name, entity_type).
    Discovers both Tier 1 Standalone Mods and Tier 2 Modpacks.
    """
    valid_mods: dict[str, tuple[str, str]] = {}
    if not mods_dir.exists():
        return valid_mods

    entries: list[ModEntryInfo] = get_detailed_mod_list(
        mods_dir,
        ignored_folders,
        force_refresh=force_refresh,
        include_disabled=include_disabled,
    )
    for entry in entries:
        label: str
        if entry.pack_name:
            label = f"[{entry.pack_name}] {entry.display_name}"
        else:
            label = entry.display_name
        valid_mods[entry.mod_id] = (label, entry.entity_type)

    return valid_mods


def _load_pack_entries(
    item: Path,
    *,
    include_disabled: bool,
    settings_mgr: SettingsManager,
    dep_snap: DependencyResolutionSnapshot,
) -> tuple[str, list[ModEntryInfo]]:
    pack_manifest = load_pack_manifest(item)
    pack_id: str = pack_manifest.id if pack_manifest else item.name
    pack_name: str = pack_manifest.name if pack_manifest else pack_id
    pack_user_disabled: bool = settings_mgr.is_pack_disabled(pack_id)
    pack_dep_error: str = dep_snap.disabled_packs_by_dep.get(pack_id, "")
    pack_dep_disabled: bool = bool(pack_dep_error)
    pack_disabled: bool = pack_user_disabled or pack_dep_disabled

    if pack_disabled:
        ModPackRegistry.unload_pack(pack_id)
        if not include_disabled:
            return pack_name, []

    sub_entries = _scan_sub_entities_in_pack(item, pack_id, pack_name)
    visible: list[ModEntryInfo] = []
    for sub in sub_entries:
        sub_self_disabled: bool = settings_mgr.is_mod_disabled(sub.mod_id)
        sub_dep_error: str = dep_snap.disabled_mods_by_dep.get(sub.mod_id, "")
        sub_dep_disabled: bool = pack_dep_disabled or bool(sub_dep_error)
        sub.disabled_by_pack = pack_disabled
        sub.disabled_by_dependency = sub_dep_disabled
        sub.dependency_error = sub_dep_error or pack_dep_error
        sub.is_disabled = pack_disabled or sub_self_disabled or sub_dep_disabled
        if include_disabled or not sub.is_disabled:
            visible.append(sub)

    if not pack_disabled:
        pack_obj = ModPackRegistry.get_or_load(item)
        if pack_obj is not None:
            for sub in sub_entries:
                if not sub.is_disabled:
                    pack_obj.entities[sub.mod_id] = (
                        sub.display_name, sub.entity_type
                    )

    return pack_name, visible


def order_pack_dirs_by_dependencies(pack_dirs: list[Path]) -> list[Path]:
    """
    Orders modpack directories with Kahn's topological sort so dependencies
    (especially `library` packs) load before packs that depend on them.
    Cycles are broken deterministically without raising or dropping packs.
    """
    if len(pack_dirs) <= 1:
        return list(pack_dirs)

    info_by_id: dict[str, tuple[Path, ModPackType, tuple[str, ...]]] = {}
    for pdir in pack_dirs:
        manifest: Optional[ModPackConfig] = load_pack_manifest(pdir)
        pid: str = manifest.id if manifest is not None else pdir.name
        ptype: ModPackType = (
            manifest.pack_type if manifest is not None else ModPackType.CONTENT
        )
        raw_deps: list[str] = []
        if manifest is not None:
            raw_deps.extend(manifest.dependencies)
            raw_deps.extend(manifest.optional_dependencies)
        dep_ids: tuple[str, ...] = tuple(
            spec.mod_id
            for raw in raw_deps
            if (spec := parse_dependency_spec(raw)).is_valid and spec.mod_id
        )
        info_by_id[pid] = (pdir, ptype, dep_ids)

    in_degree: dict[str, int] = {pid: 0 for pid in info_by_id}
    dependents: dict[str, list[str]] = {pid: [] for pid in info_by_id}
    for pid, (_, _, deps) in info_by_id.items():
        seen_deps: set[str] = set()
        for raw_dep_id in deps:
            dep_pack_id: str = raw_dep_id.split(":", 1)[0]
            if (
                dep_pack_id == pid or
                dep_pack_id not in info_by_id or
                dep_pack_id in seen_deps
            ):
                continue
            seen_deps.add(dep_pack_id)
            dependents[dep_pack_id].append(pid)
            in_degree[pid] += 1

    def _sort_key(pid: str) -> tuple[int, str]:
        ptype: ModPackType = info_by_id[pid][1]
        return (0 if ptype == ModPackType.LIBRARY else 1, pid.lower())

    ready: list[str] = sorted(
        (pid for pid, deg in in_degree.items() if deg == 0), key=_sort_key
    )
    ordered_ids: list[str] = []
    while ready:
        current: str = ready.pop(0)
        ordered_ids.append(current)
        for dep_pid in dependents[current]:
            in_degree[dep_pid] -= 1
            if in_degree[dep_pid] == 0:
                ready.append(dep_pid)
        ready.sort(key=_sort_key)

    if len(ordered_ids) < len(info_by_id):
        remaining: list[str] = sorted(
            (pid for pid in info_by_id if pid not in ordered_ids), key=_sort_key
        )
        ordered_ids.extend(remaining)

    return [info_by_id[pid][0] for pid in ordered_ids]


def get_detailed_mod_list(
    mods_dir: Path,
    ignored_folders: set[str] = IGNORED_MOD_FOLDERS,
    *,
    force_refresh: bool = False,
    include_disabled: bool = False,
    on_progress: Optional[StartupProgressCallback] = None,
) -> list[ModEntryInfo]:
    """
    Returns a full list of ModEntryInfo for standalone mods and pack sub-entities.
    Disabled mods and modpacks are excluded unless `include_disabled=True`.
    """
    settings_mgr: SettingsManager = SettingsManager.get()
    disabled_key: tuple[tuple[str, ...], tuple[str, ...]] = (
        tuple(settings_mgr.settings.disabled_mods),
        tuple(settings_mgr.settings.disabled_packs),
    )
    cache_key: _ModListCacheKey = (
        mods_dir.resolve(),
        frozenset(ignored_folders),
        include_disabled,
        disabled_key,
    )
    if not force_refresh and cache_key in _MOD_LIST_CACHE:
        return list(_MOD_LIST_CACHE[cache_key])

    results: list[ModEntryInfo] = []
    if not mods_dir.exists():
        return results

    candidates: list[Path] = [
        item for item in sorted(mods_dir.iterdir(), key=lambda p: p.name.lower())
        if (
            item.is_dir() and
            not item.name.startswith(("_", ".")) and
            item.name.lower() not in ignored_folders
        )
    ]
    dep_snap: DependencyResolutionSnapshot = resolve_dependency_states(
        mods_dir, ignored_folders, force_refresh=force_refresh
    )
    pack_candidates: list[Path] = order_pack_dirs_by_dependencies(
        [item for item in candidates if (item / "pack.json").exists()]
    )
    other_candidates: list[Path] = [
        item for item in candidates if not (item / "pack.json").exists()
    ]
    ordered_candidates: list[Path] = pack_candidates + other_candidates
    total: int = len(ordered_candidates)

    for idx, item in enumerate(ordered_candidates, start=1):
        if (item / "pack.json").exists():
            pack_name, sub_entries = _load_pack_entries(
                item,
                include_disabled=include_disabled,
                settings_mgr=settings_mgr,
                dep_snap=dep_snap,
            )
            results.extend(sub_entries)
            if on_progress is not None:
                on_progress(idx, total, f"Pack: {pack_name}")
            continue

        if (item / "sprite_sheet.png").exists() or (item / "config.json").exists():
            mod_user_disabled: bool = settings_mgr.is_mod_disabled(item.name)
            mod_dep_error: str = dep_snap.disabled_mods_by_dep.get(item.name, "")
            mod_dep_disabled: bool = bool(mod_dep_error)
            mod_disabled: bool = mod_user_disabled or mod_dep_disabled
            if mod_disabled and not include_disabled:
                if on_progress is not None:
                    on_progress(idx, total, f"Skipped: {item.name}")
                continue
            meta = _parse_mod_meta(item, EntityType.ENTITY)
            compat = get_mod_compatibility(meta.app_version, meta.config_version)
            results.append(
                ModEntryInfo(
                    mod_id=item.name,
                    display_name=meta.display_name,
                    entity_type=meta.entity_type,
                    is_static=meta.is_static,
                    folder_path=item,
                    pack_id=None,
                    pack_name=None,
                    tags=meta.tags,
                    dependencies=meta.dependencies,
                    optional_dependencies=meta.optional_dependencies,
                    app_version=meta.app_version,
                    config_version=meta.config_version,
                    is_outdated=compat.is_outdated,
                    outdated_reason=compat.reason,
                    is_disabled=mod_disabled,
                    disabled_by_pack=False,
                    disabled_by_dependency=mod_dep_disabled,
                    dependency_error=mod_dep_error,
                )
            )
            if on_progress is not None:
                on_progress(idx, total, meta.display_name)
        elif on_progress is not None:
            on_progress(idx, total, item.name)

    _flush_disk_meta_cache()
    _MOD_LIST_CACHE[cache_key] = list(results)
    if not include_disabled:
        try:
            from .config_io import generate_mods_enum
            generate_mods_enum(mods_dir, results)
        except Exception:
            pass
    return results


def get_available_packs(
    mods_dir: Path,
    ignored_folders: set[str] = IGNORED_MOD_FOLDERS,
    *,
    include_disabled: bool = False,
) -> dict[str, ModPack]:
    """
    Returns a dict mapping pack_id -> ModPack for all modpacks in `mods_dir`.
    Disabled packs are skipped unless `include_disabled=True`, in which case a
    lightweight manifest-only `ModPack` is returned without executing `pack.py`.
    """
    packs: dict[str, ModPack] = {}
    if not mods_dir.exists():
        return packs

    settings_mgr: SettingsManager = SettingsManager.get()
    dep_snap: DependencyResolutionSnapshot = resolve_dependency_states(
        mods_dir, ignored_folders
    )
    pack_dirs: list[Path] = order_pack_dirs_by_dependencies(
        [
            item
            for item in mods_dir.iterdir()
            if (
                item.is_dir() and
                not item.name.startswith(("_", ".")) and
                item.name.lower() not in ignored_folders and
                (item / "pack.json").exists()
            )
        ]
    )
    for item in pack_dirs:
        manifest: Optional[ModPackConfig] = load_pack_manifest(item)
        if manifest is None:
            continue
        is_pack_disabled: bool = (
            settings_mgr.is_pack_disabled(manifest.id) or
            manifest.id in dep_snap.disabled_packs_by_dep
        )
        if is_pack_disabled:
            ModPackRegistry.unload_pack(manifest.id)
            if include_disabled:
                packs[manifest.id] = ModPack(manifest=manifest, folder_path=item)
            continue

        pack = ModPackRegistry.get_or_load(item)
        if pack is not None:
            packs[pack.id] = pack

    return packs


@dataclass(frozen=True, slots=True, kw_only=True)
class ResolvedModPath:
    """Lightweight DTO returned when resolving a mod or modpack ID on disk."""

    mod_dir: Optional[Path] = None
    pack_id: Optional[str] = None
    sub_id: Optional[str] = None


def resolve_mod_path(
    mods_dir: Path, mod_id: str, debug: bool = False
) -> ResolvedModPath:
    """
    Resolves any mod_id (standalone folder name, 'pack:sub_id', or relative path)
    to a ResolvedModPath DTO. Returns empty fields if not found.
    """
    if debug:
        print(
            "[resolve_mod_path] Attempting to resolve:\n"
            f" -> mods_dir: {mods_dir}\n"
            f" -> mod_id: {mod_id}"
        )

    if not mods_dir.exists():
        if debug:
            print("[resolve_mod_path] mods_dir doesn't exist!")
        return ResolvedModPath()

    # Handle namespaced modpack ID: "pack_id:sub_path"
    if ":" in mod_id:
        pack_id, sub_path = mod_id.split(":", 1)
        sub_path = sub_path.strip().replace("\\", "/")

        # Search for folder in mods_dir / pack_id
        pack_dir: Path = mods_dir / pack_id
        if not pack_dir.exists():
            # Search if any pack has matching manifest id
            for item in mods_dir.iterdir():
                if not item.is_dir() or not (item / "pack.json").exists():
                    continue
                manifest: Optional[ModPackConfig] = load_pack_manifest(item)

                if manifest is None or manifest.id != pack_id:
                    continue
                pack_dir = item
                break

        candidates: list[Path] = [
            pack_dir / sub_path,
            pack_dir / "entities" / sub_path,
            pack_dir / "items" / sub_path,
            pack_dir / "structures" / sub_path,
        ]
        for cand in candidates:
            if cand.is_dir() and (
                (cand / "config.json").exists() or (cand / "sprite_sheet.png").exists()
            ):
                if debug:
                    print(f"=> Returning: {cand}, {pack_id}, {sub_path}")
                return ResolvedModPath(mod_dir=cand, pack_id=pack_id, sub_id=sub_path)

        # If sub_path was e.g. "entities/hero", also try basename "hero"
        base_name: str = Path(sub_path).name
        candidates_base: list[Path] = [
            pack_dir / "entities" / base_name,
            pack_dir / "items" / base_name,
            pack_dir / "structures" / base_name,
            pack_dir / base_name,
        ]
        for cand in candidates_base:
            if cand.is_dir() and (
                (cand / "config.json").exists() or (cand / "sprite_sheet.png").exists()
            ):
                if debug:
                    print(f"=> Returning: {cand}, {pack_id}, {sub_path}")
                return ResolvedModPath(mod_dir=cand, pack_id=pack_id, sub_id=sub_path)

        if debug:
            print(f"=> Returning: None, {pack_id}, {sub_path}")
        return ResolvedModPath(mod_dir=None, pack_id=pack_id, sub_id=sub_path)

    # Handle direct standalone mod
    direct_path: Path = mods_dir / mod_id
    if direct_path.is_dir() and (
        (direct_path / "config.json").exists() or (direct_path / "sprite_sheet.png").exists()
    ):
        if debug:
            print(f"=> Returning: {direct_path}, None, None")
        return ResolvedModPath(mod_dir=direct_path)

    # Check if modpack
    if direct_path.is_dir() and (
        (direct_path / "pack.json").exists() or (direct_path / "pack.py").exists()
    ):
        if debug:
            print(f"=> Returning: {direct_path}, None, None")
        return ResolvedModPath(mod_dir=direct_path)

    # Fallback: check if mod_id matches a sub-entity inside any modpack
    for item in mods_dir.iterdir():
        if not item.is_dir() or not (item / "pack.json").exists(): continue
        cand_pack: Path = item
        manifest = load_pack_manifest(cand_pack)
        pack_id = manifest.id if manifest else cand_pack.name
        for cand in [
            cand_pack / "entities" / mod_id,
            cand_pack / "items" / mod_id,
            cand_pack / "structures" / mod_id,
            cand_pack / mod_id,
        ]:
            if cand.is_dir() and (
                (cand / "config.json").exists() or (cand / "sprite_sheet.png").exists()
            ):
                if debug:
                    print(f"=> Returning: {cand}, {pack_id}, {mod_id}")
                return ResolvedModPath(mod_dir=cand, pack_id=pack_id, sub_id=mod_id)

    if debug:
        print("=> Failed...")
    return ResolvedModPath()


def is_mod_static(mod_path: Path) -> bool:
    """Checks whether the mod at mod_path is static (single-sprite / non-animated)."""
    config_path: Path = mod_path / "config.json"
    if not config_path.exists():
        return False
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            data: dict[str, Any] = json.load(f)
            if data.get("is_static", False):
                return True
            if data.get("columns", 1) == 1 and data.get("rows", 1) == 1:
                entity_type: str = data.get("entity_type", EntityType.ENTITY)
                if entity_type in (EntityType.ITEM, EntityType.STRUCTURE):
                    return True
    except Exception:
        pass
    return False


def get_mod_type_display(entity_type: str, is_static: bool = False) -> str:
    """Returns a user-friendly label for the mod entity type and animated/static nature."""
    if entity_type == EntityType.ITEM:
        return "Static Item" if is_static else "Animated Item"
    elif entity_type == EntityType.STRUCTURE:
        return "Static Structure" if is_static else "Animated Structure"
    elif is_static:
        return "Static Entity"
    else:
        return "Living Entity"
