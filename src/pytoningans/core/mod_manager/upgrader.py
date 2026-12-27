"""Force-upgrade helpers for migrating mod and modpack configs to the latest schema."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from ...utils.paths import get_app_version
from ..config_schema import CURRENT_CONFIG_VERSION
from .dependencies import normalize_dependency_list
from .discovery import (
    IGNORED_MOD_FOLDERS,
    get_available_packs,
    get_detailed_mod_list,
    invalidate_mod_list_cache,
    resolve_mod_path,
    scan_pack_sub_mods,
)
from .manager import ModManager
from .modpack import ModPackRegistry, sync_pack_manifest
from .versioning import get_pack_compatibility

if TYPE_CHECKING:
    from ..mod_manager import ModEntryInfo, ModPack


@dataclass(frozen=True, slots=True, kw_only=True)
class ForceUpgradeItemResult:
    """Result of force-upgrading a single mod or modpack manifest."""

    target_id: str
    display_name: str
    is_pack: bool
    success: bool
    previous_app_version: str = ""
    previous_config_version: int = 0
    new_app_version: str = ""
    new_config_version: int = CURRENT_CONFIG_VERSION
    error: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class ForceUpgradeBatchResult:
    """Aggregated outcome of force-upgrading a pack or all outdated mods/packs."""

    success: bool
    message: str
    upgraded: tuple[ForceUpgradeItemResult, ...] = ()
    failed: tuple[ForceUpgradeItemResult, ...] = ()
    skipped_count: int = 0


def _read_previous_versions(config_path: Path) -> tuple[str, int, str]:
    """Reads (app_version, config_version, name) from an existing config.json."""
    if not config_path.is_file():
        return "", 0, ""
    try:
        data: Any = json.loads(config_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return "", 0, ""
        prev_app: str = str(data.get("app_version") or "").strip()
        raw_ver: Any = data.get("version", 0)
        try:
            prev_cfg: int = int(raw_ver)
        except (TypeError, ValueError):
            prev_cfg = 0
        name: str = str(data.get("name") or "").strip()
        return prev_app, prev_cfg, name
    except Exception:
        return "", 0, ""


def force_upgrade_mod(
    mods_dir: Path,
    mod_id: str,
    *,
    sync_pack: bool = True,
    invalidate_cache: bool = True,
) -> ForceUpgradeItemResult:
    """
    Loads and re-saves a mod's config.json through the full migration pipeline
    without executing any Python behavior scripts.
    """
    resolved = resolve_mod_path(mods_dir, mod_id)
    mod_dir: Optional[Path] = resolved.mod_dir
    if mod_dir is None or not mod_dir.is_dir():
        return ForceUpgradeItemResult(
            target_id=mod_id,
            display_name=mod_id,
            is_pack=False,
            success=False,
            error=f"Mod folder not found for '{mod_id}'.",
        )
    if not (mod_dir / "sprite_sheet.png").is_file():
        return ForceUpgradeItemResult(
            target_id=mod_id,
            display_name=mod_dir.name,
            is_pack=False,
            success=False,
            error=f"Missing sprite_sheet.png in '{mod_id}'.",
        )

    prev_app, prev_cfg, prev_name = _read_previous_versions(mod_dir / "config.json")
    try:
        temp_mgr = ModManager(mods_dir)
        if not temp_mgr.load_mod(mod_id, compile_behavior=False):
            return ForceUpgradeItemResult(
                target_id=mod_id,
                display_name=prev_name or mod_dir.name,
                is_pack=False,
                success=False,
                previous_app_version=prev_app,
                previous_config_version=prev_cfg,
                error=f"Failed to load mod configuration for '{mod_id}'.",
            )
        temp_mgr.save_mod_config(
            mod_id,
            temp_mgr.current_mod_name,
            sync_pack=sync_pack,
            invalidate_cache=invalidate_cache,
        )
        return ForceUpgradeItemResult(
            target_id=mod_id,
            display_name=temp_mgr.current_mod_name or mod_dir.name,
            is_pack=False,
            success=True,
            previous_app_version=prev_app,
            previous_config_version=prev_cfg,
            new_app_version=temp_mgr.app_version,
            new_config_version=CURRENT_CONFIG_VERSION,
        )
    except Exception as exc:
        return ForceUpgradeItemResult(
            target_id=mod_id,
            display_name=prev_name or mod_dir.name,
            is_pack=False,
            success=False,
            previous_app_version=prev_app,
            previous_config_version=prev_cfg,
            error=str(exc),
        )


def _normalize_and_stamp_pack_json(
    pack_dir: Path, *, stamp_app_version: bool, app_version: str
) -> None:
    manifest_path: Path = pack_dir / "pack.json"
    if not manifest_path.is_file():
        return
    try:
        raw: Any = json.loads(manifest_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return
        changed: bool = False
        if "dependencies" in raw:
            norm_deps: list[str] = normalize_dependency_list(raw.get("dependencies"))
            if raw.get("dependencies") != norm_deps:
                raw["dependencies"] = norm_deps
                changed = True
        if "optional_dependencies" in raw:
            norm_opt: list[str] = normalize_dependency_list(
                raw.get("optional_dependencies")
            )
            if raw.get("optional_dependencies") != norm_opt:
                raw["optional_dependencies"] = norm_opt
                changed = True
        if stamp_app_version and raw.get("app_version") != app_version:
            raw["app_version"] = app_version
            changed = True
        if changed:
            manifest_path.write_text(json.dumps(raw, indent=4), encoding="utf-8")
    except Exception:
        pass


def force_upgrade_pack(
    mods_dir: Path,
    pack_id: str,
    *,
    invalidate_cache: bool = True,
) -> ForceUpgradeBatchResult:
    """
    Force-upgrades every sub-mod inside a modpack and synchronizes its pack.json.
    """
    pack_dir: Path = mods_dir / pack_id
    manifest_path: Path = pack_dir / "pack.json"
    if not pack_dir.is_dir() or not manifest_path.is_file():
        fail = ForceUpgradeItemResult(
            target_id=pack_id,
            display_name=pack_id,
            is_pack=True,
            success=False,
            error=f"Modpack manifest pack.json not found for '{pack_id}'.",
        )
        return ForceUpgradeBatchResult(
            success=False,
            message=fail.error,
            failed=(fail,),
        )

    sub_mods: list[str] = scan_pack_sub_mods(pack_dir)
    upgraded: list[ForceUpgradeItemResult] = []
    failed: list[ForceUpgradeItemResult] = []

    for rel_sub in sub_mods:
        res: ForceUpgradeItemResult = force_upgrade_mod(
            mods_dir,
            f"{pack_id}:{rel_sub}",
            sync_pack=False,
            invalidate_cache=False,
        )
        if res.success:
            upgraded.append(res)
        else:
            failed.append(res)

    app_ver: str = get_app_version()
    sync_pack_manifest(pack_dir)
    _normalize_and_stamp_pack_json(
        pack_dir,
        stamp_app_version=not failed,
        app_version=app_ver,
    )

    if invalidate_cache:
        ModPackRegistry.clear()
        invalidate_mod_list_cache(mods_dir)

    if not sub_mods:
        pack_res = ForceUpgradeItemResult(
            target_id=pack_id,
            display_name=pack_id,
            is_pack=True,
            success=True,
            new_app_version=app_ver,
            new_config_version=CURRENT_CONFIG_VERSION,
        )
        return ForceUpgradeBatchResult(
            success=True,
            message=f"Updated pack.json for '{pack_id}' to PyToNingans v{app_ver}.",
            upgraded=(pack_res,),
        )

    if not failed:
        return ForceUpgradeBatchResult(
            success=True,
            message=(
                f"Force-upgraded {len(upgraded)} sub-mod(s) in '{pack_id}' "
                f"to PyToNingans v{app_ver} (schema v{CURRENT_CONFIG_VERSION})."
            ),
            upgraded=tuple(upgraded),
        )

    error_lines: str = "\n".join(f"• {f.target_id}: {f.error}" for f in failed)
    return ForceUpgradeBatchResult(
        success=False,
        message=(
            f"Upgraded {len(upgraded)} of {len(sub_mods)} sub-mod(s) in '{pack_id}'.\n\n"
            f"Failed:\n{error_lines}"
        ),
        upgraded=tuple(upgraded),
        failed=tuple(failed),
    )


def force_upgrade_all_outdated(mods_dir: Path) -> ForceUpgradeBatchResult:
    """
    Finds and force-upgrades all outdated standalone mods and modpacks in `mods_dir`.
    """
    packs: dict[str, ModPack] = get_available_packs(
        mods_dir, IGNORED_MOD_FOLDERS, include_disabled=True
    )
    entries: list[ModEntryInfo] = get_detailed_mod_list(
        mods_dir,
        IGNORED_MOD_FOLDERS,
        force_refresh=True,
        include_disabled=True,
    )

    entries_by_pack: dict[str, list[Any]] = {}
    outdated_standalone: list[Any] = []
    for entry in entries:
        if entry.pack_id:
            entries_by_pack.setdefault(entry.pack_id, []).append(entry)
        elif entry.is_outdated:
            outdated_standalone.append(entry)

    outdated_pack_ids: list[str] = []
    for pid, pack in sorted(packs.items(), key=lambda kv: kv[0].lower()):
        children: list[Any] = entries_by_pack.get(pid, [])
        if any(c.is_outdated for c in children):
            outdated_pack_ids.append(pid)
            continue
        child_versions: list[tuple[Any, Any]] = [
            (c.app_version, c.config_version)
            for c in children
        ]
        if get_pack_compatibility(
            pack.manifest.app_version, child_versions
        ).is_outdated:
            outdated_pack_ids.append(pid)

    if not outdated_pack_ids and not outdated_standalone:
        return ForceUpgradeBatchResult(
            success=True,
            message="All installed mods and modpacks are already up to date.",
            skipped_count=len(entries),
        )

    upgraded: list[ForceUpgradeItemResult] = []
    failed: list[ForceUpgradeItemResult] = []
    for pid in outdated_pack_ids:
        res = force_upgrade_pack(mods_dir, pid, invalidate_cache=False)
        upgraded.extend(res.upgraded)
        failed.extend(res.failed)

    for entry in outdated_standalone:
        res = force_upgrade_mod(
            mods_dir,
            entry.mod_id,
            sync_pack=False,
            invalidate_cache=False,
        )
        if res.success:
            upgraded.append(res)
        else:
            failed.append(res)

    ModPackRegistry.clear()
    invalidate_mod_list_cache(mods_dir)

    skipped: int = max(0, len(entries) - len(upgraded) - len(failed))
    app_ver: str = get_app_version()
    if not failed:
        return ForceUpgradeBatchResult(
            success=True,
            message=(
                f"Force-upgraded {len(upgraded)} mod/pack item(s) "
                f"to PyToNingans v{app_ver} (schema v{CURRENT_CONFIG_VERSION})."
            ),
            upgraded=tuple(upgraded),
            skipped_count=skipped,
        )

    error_lines: str = "\n".join(f"• {f.target_id}: {f.error}" for f in failed)
    return ForceUpgradeBatchResult(
        success=False,
        message=(
            f"Force-upgraded {len(upgraded)} item(s) with {len(failed)} error(s).\n\n"
            f"Failed:\n{error_lines}"
        ),
        upgraded=tuple(upgraded),
        failed=tuple(failed),
        skipped_count=skipped,
    )
