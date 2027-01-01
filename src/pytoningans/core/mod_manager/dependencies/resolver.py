"""On-disk mod/pack scanning and fixed-point dependency resolution."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from ...settings import SettingsManager
from . import cache
from .evaluator import evaluate_dependencies
from .models import (
    DEFAULT_IGNORED_MOD_FOLDERS,
    DependencyReport,
    DependencyResolutionSnapshot,
    InstalledModVersion,
    _DiskItem,
)
from .parser import normalize_dependency_list


def _read_json_safe(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data: Any = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _extract_mod_version(data: dict[str, Any]) -> str:
    if "mod_version" in data and str(data["mod_version"]).strip():
        return str(data["mod_version"]).strip()
    raw_v: Any = data.get("version")
    if isinstance(raw_v, str) and ("." in raw_v or not raw_v.strip().isdigit()):
        return raw_v.strip() or "1.0.0"
    return "1.0.0"


def _scan_disk_items(
    mods_dir: Path,
    ignored_folders: frozenset[str],
    *,
    use_disk_cache: bool = True,
    cache_path: Optional[Path] = None,
) -> dict[str, _DiskItem]:
    items: dict[str, _DiskItem] = {}
    if not mods_dir.exists():
        return items

    root_key: str = f"{mods_dir.resolve()}|{'|'.join(sorted(ignored_folders))}"
    fingerprint: str = cache._compute_mods_dir_fingerprint(mods_dir, ignored_folders)
    if use_disk_cache:
        restored = cache.get_cached_disk_items(
            root_key, fingerprint, cache_path=cache_path
        )
        if restored is not None:
            return restored

    for entry in sorted(mods_dir.iterdir(), key=lambda p: p.name.lower()):
        if (
            not entry.is_dir() or
            entry.name.startswith(("_", ".")) or
            entry.name.lower() in ignored_folders
        ):
            continue

        pack_json: Path = entry / "pack.json"
        if pack_json.is_file():
            data: dict[str, Any] = _read_json_safe(pack_json)
            pack_id: str = str(data.get("id", entry.name)).strip() or entry.name
            pack_name: str = str(data.get("name", pack_id)).strip() or pack_id
            pack_ver: str = str(data.get("version", "1.0.0")).strip() or "1.0.0"
            items[pack_id] = _DiskItem(
                item_id=pack_id,
                version=pack_ver,
                display_name=pack_name,
                is_pack=True,
                parent_pack_id=None,
                required=tuple(normalize_dependency_list(data.get("dependencies"))),
                optional=tuple(
                    normalize_dependency_list(data.get("optional_dependencies"))
                ),
            )
            for sub_dir, rel_name in cache._iter_pack_subdirs(entry):
                sub_id: str = f"{pack_id}:{rel_name}"
                sub_data: dict[str, Any] = _read_json_safe(sub_dir / "config.json")
                sub_ver: str = (
                    _extract_mod_version(sub_data)
                    if (
                        "mod_version" in sub_data
                        or isinstance(sub_data.get("version"), str)
                    )
                    else pack_ver
                )
                sub_name: str = (
                    str(sub_data.get("name", sub_dir.name)).strip() or sub_dir.name
                )
                items[sub_id] = _DiskItem(
                    item_id=sub_id,
                    version=sub_ver,
                    display_name=sub_name,
                    is_pack=False,
                    parent_pack_id=pack_id,
                    required=tuple(
                        normalize_dependency_list(sub_data.get("dependencies"))
                    ),
                    optional=tuple(
                        normalize_dependency_list(sub_data.get("optional_dependencies"))
                    ),
                )
            continue

        if (entry / "sprite_sheet.png").exists() or (entry / "config.json").exists():
            cfg_data: dict[str, Any] = _read_json_safe(entry / "config.json")
            mod_name: str = str(cfg_data.get("name", entry.name)).strip() or entry.name
            items[entry.name] = _DiskItem(
                item_id=entry.name,
                version=_extract_mod_version(cfg_data),
                display_name=mod_name,
                is_pack=False,
                parent_pack_id=None,
                required=tuple(normalize_dependency_list(cfg_data.get("dependencies"))),
                optional=tuple(
                    normalize_dependency_list(cfg_data.get("optional_dependencies"))
                ),
            )

    cache.store_cached_disk_items(
        root_key, fingerprint, items, cache_path=cache_path
    )
    return items


def resolve_dependency_states(
    mods_dir: Path,
    ignored_folders: set[str] | frozenset[str] = DEFAULT_IGNORED_MOD_FOLDERS,
    *,
    force_refresh: bool = False,
) -> DependencyResolutionSnapshot:
    """
    Runs a bounded fixed-point dependency resolution pass over `mods_dir`.
    Never writes to SettingsManager; mods with missing required dependencies are
    marked disabled only in the returned snapshot and re-enable automatically
    once their dependencies are detected and enabled.
    """
    settings_mgr: SettingsManager = SettingsManager.get()
    ignored_fs: frozenset[str] = frozenset(s.lower() for s in ignored_folders)
    cache_key: cache._DepCacheKey = (
        mods_dir.resolve(),
        ignored_fs,
        tuple(settings_mgr.settings.disabled_mods),
        tuple(settings_mgr.settings.disabled_packs),
    )
    if not force_refresh and cache_key in cache._DEP_CACHE:
        return cache._DEP_CACHE[cache_key]

    disk_items: dict[str, _DiskItem] = _scan_disk_items(
        mods_dir, ignored_fs, use_disk_cache=not force_refresh
    )
    effective_enabled: dict[str, bool] = {}
    for item_id, d_item in disk_items.items():
        if d_item.is_pack:
            effective_enabled[item_id] = not settings_mgr.is_pack_disabled(item_id)
        else:
            effective_enabled[item_id] = not settings_mgr.is_mod_disabled(item_id)

    disabled_packs_by_dep: dict[str, str] = {}
    disabled_mods_by_dep: dict[str, str] = {}
    max_iters: int = len(disk_items) + 2

    def _snapshot_installed() -> dict[str, InstalledModVersion]:
        return {
            iid: InstalledModVersion(
                mod_id=iid,
                version=d.version,
                is_enabled=effective_enabled.get(iid, False),
                is_pack=d.is_pack,
                display_name=d.display_name,
            )
            for iid, d in disk_items.items()
        }

    for _ in range(max_iters):
        changed: bool = False
        # Propagate disabled pack state to child sub-mods first
        for iid, d_item in disk_items.items():
            if d_item.parent_pack_id is not None and not effective_enabled.get(
                d_item.parent_pack_id, False
            ):
                if effective_enabled.get(iid, False):
                    effective_enabled[iid] = False
                    changed = True

        installed_now: dict[str, InstalledModVersion] = _snapshot_installed()
        for iid, d_item in disk_items.items():
            if not effective_enabled.get(iid, False) or not d_item.required:
                continue
            report = evaluate_dependencies(
                d_item.required, (), installed_now, check_enabled=True
            )
            if not report.is_satisfied:
                effective_enabled[iid] = False
                reason: str = report.summary_reason or "Missing required dependency."
                if d_item.is_pack:
                    disabled_packs_by_dep[iid] = reason
                else:
                    disabled_mods_by_dep[iid] = reason
                changed = True

        if not changed:
            break

    # Final propagation & evaluation reports
    final_installed: dict[str, InstalledModVersion] = _snapshot_installed()
    pack_reports: dict[str, DependencyReport] = {}
    mod_reports: dict[str, DependencyReport] = {}
    for iid, d_item in disk_items.items():
        if d_item.is_pack:
            pack_reports[iid] = evaluate_dependencies(
                d_item.required, d_item.optional, final_installed, check_enabled=True
            )
            continue
        mod_reports[iid] = evaluate_dependencies(
            d_item.required, d_item.optional, final_installed, check_enabled=True
        )
        if (
            d_item.parent_pack_id is not None
            and d_item.parent_pack_id in disabled_packs_by_dep
            and iid not in disabled_mods_by_dep
        ):
            disabled_mods_by_dep[iid] = disabled_packs_by_dep[d_item.parent_pack_id]

    snapshot = DependencyResolutionSnapshot(
        installed=final_installed,
        pack_reports=pack_reports,
        mod_reports=mod_reports,
        disabled_packs_by_dep=disabled_packs_by_dep,
        disabled_mods_by_dep=disabled_mods_by_dep,
    )
    cache._DEP_CACHE[cache_key] = snapshot
    return snapshot
