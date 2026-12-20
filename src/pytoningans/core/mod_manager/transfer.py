from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from ..constants import EntityType
from .cache import clear_mod_cache, clear_shared_cache
from .discovery import (
    IGNORED_MOD_FOLDERS,
    get_available_packs,
    invalidate_mod_list_cache,
    resolve_mod_path,
)
from .modpack import ModPackRegistry, sync_pack_manifest


@dataclass(frozen=True, slots=True)
class ModOperationResult:
    """Lightweight DTO describing the outcome of a mod/modpack filesystem operation."""

    success: bool
    message: str


@dataclass(frozen=True, slots=True, kw_only=True)
class ModTransferResult:
    """Lightweight DTO describing the outcome of moving a mod between packs/standalone."""

    success: bool
    message: str
    new_mod_id: Optional[str] = None


def _category_for_entity_type(entity_type: str) -> str:
    if entity_type == EntityType.ITEM:
        return "items"
    if entity_type == EntityType.STRUCTURE:
        return "structures"
    return "entities"


def _read_entity_type(mod_dir: Path) -> str:
    cfg_path: Path = mod_dir / "config.json"
    if cfg_path.is_file():
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            val = data.get("entity_type")
            if isinstance(val, str) and val.strip():
                return val.strip()
        except Exception:
            pass
    return EntityType.ENTITY


def _resolve_pack_dir(mods_dir: Path, pack_id: str) -> Optional[Path]:
    pack_obj = get_available_packs(mods_dir).get(pack_id)
    if pack_obj is not None and pack_obj.folder_path.is_dir():
        return pack_obj.folder_path
    fallback: Path = mods_dir / pack_id
    if fallback.is_dir() and (fallback / "pack.json").is_file():
        return fallback
    return None


def _is_valid_folder_name(name: str) -> bool:
    if not name or name in (".", ".."):
        return False
    if any(sep in name for sep in ("/", "\\", ":")):
        return False
    if name.lower() in IGNORED_MOD_FOLDERS:
        return False
    return True


def add_mod_to_pack(
    mods_dir: Path, mod_id: str, target_pack_id: str
) -> ModTransferResult:
    """
    Moves a standalone mod (or sub-mod from another pack) into `target_pack_id`
    under `entities/`, `items/`, or `structures/` based on its `entity_type`.
    """
    resolved = resolve_mod_path(mods_dir, mod_id)
    src_dir, src_pack_id = resolved.mod_dir, resolved.pack_id
    if src_dir is None or not src_dir.is_dir():
        return ModTransferResult(
            success=False,
            message=f"Could not find mod folder for '{mod_id}'."
        )

    if src_pack_id == target_pack_id:
        return ModTransferResult(
            success=False,
            message=(
                f"'{src_dir.name}' is already inside modpack '{target_pack_id}'."
            )
        )

    target_pack_dir: Optional[Path] = _resolve_pack_dir(mods_dir, target_pack_id)
    if target_pack_dir is None:
        return ModTransferResult(
            success=False,
            message=f"Could not find target modpack '{target_pack_id}'."
        )

    src_pack_dir: Optional[Path] = (
        _resolve_pack_dir(mods_dir, src_pack_id) if src_pack_id is not None else None
    )

    category: str = _category_for_entity_type(_read_entity_type(src_dir))
    dest_dir: Path = target_pack_dir / category / src_dir.name
    if dest_dir.exists():
        return ModTransferResult(
            success=False,
            message=(
                f"A mod folder named '{src_dir.name}' already exists in "
                f"'{target_pack_id}/{category}'."
            ),
        )

    try:
        dest_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src_dir), str(dest_dir))
        sync_pack_manifest(target_pack_dir)
        if src_pack_dir is not None and src_pack_dir.is_dir():
            sync_pack_manifest(src_pack_dir)
        ModPackRegistry.clear()
        invalidate_mod_list_cache(mods_dir)
        clear_mod_cache(mod_id)
        new_mod_id: str = f"{target_pack_id}:{category}/{src_dir.name}"
        return ModTransferResult(
            success=True,
            message=f"Moved '{src_dir.name}' into modpack '{target_pack_id}'.",
            new_mod_id=new_mod_id,
        )
    except Exception as e:
        return ModTransferResult(
            success=False,
            message=f"Failed to move mod into pack: {e}"
        )


def remove_mod_from_pack(
    mods_dir: Path, mod_id: str, *, target_folder_name: Optional[str] = None
) -> ModTransferResult:
    """
    Moves a sub-mod out of its modpack into the root `mods_dir` as a standalone mod.
    """
    resolved = resolve_mod_path(mods_dir, mod_id)
    src_dir, src_pack_id = resolved.mod_dir, resolved.pack_id
    if src_dir is None or not src_dir.is_dir():
        return ModTransferResult(
            success=False,
            message=f"Could not find mod folder for '{mod_id}'."
        )

    if src_pack_id is None:
        return ModTransferResult(
            success=False,
            message=f"'{mod_id}' is already a standalone mod."
        )

    dest_name: str = (target_folder_name or src_dir.name).strip()
    if not _is_valid_folder_name(dest_name):
        return ModTransferResult(
            success=False,
            message=f"Invalid standalone folder name: '{dest_name}'."
        )

    dest_dir: Path = mods_dir / dest_name
    if dest_dir.exists():
        return ModTransferResult(
            success=False,
            message=f"A standalone mod folder named '{dest_name}' already exists."
        )

    src_pack_dir: Optional[Path] = _resolve_pack_dir(mods_dir, src_pack_id)

    try:
        shutil.move(str(src_dir), str(dest_dir))
        if src_pack_dir is not None and src_pack_dir.is_dir():
            sync_pack_manifest(src_pack_dir)
        ModPackRegistry.clear()
        invalidate_mod_list_cache(mods_dir)
        clear_mod_cache(mod_id)
        return ModTransferResult(
            success=True,
            message=f"Converted '{dest_name}' to a standalone mod.",
            new_mod_id=dest_name,
        )
    except Exception as e:
        return ModTransferResult(
            success=False,
            message=f"Failed to remove mod from pack: {e}"
        )


def delete_mod_or_pack(
    mods_dir: Path,
    target_dir: Path,
    *,
    parent_pack_dir: Optional[Path] = None,
) -> ModOperationResult:
    """
    Safely deletes a mod or modpack directory strictly inside `mods_dir`,
    syncing `parent_pack_dir/pack.json` when deleting a single sub-mod and
    clearing runtime caches.
    """
    try:
        resolved_mods: Path = mods_dir.resolve()
        resolved_target: Path = target_dir.resolve()
    except OSError as e:
        return ModOperationResult(False, f"Could not resolve directory path: {e}")

    if (
        resolved_target == resolved_mods
        or resolved_mods not in resolved_target.parents
    ):
        return ModOperationResult(
            False, "Refusing to delete a path outside the mods directory."
        )

    if not resolved_target.exists():
        return ModOperationResult(
            False, f"Folder '{resolved_target.name}' does not exist."
        )

    try:
        shutil.rmtree(resolved_target)
        if (
            parent_pack_dir is not None and
            parent_pack_dir.is_dir() and
            (parent_pack_dir / "pack.json").is_file()
        ):
            sync_pack_manifest(parent_pack_dir)
        ModPackRegistry.clear()
        invalidate_mod_list_cache(mods_dir)
        clear_shared_cache()
        return ModOperationResult(True, f"Deleted '{resolved_target.name}'.")
    except Exception as e:
        return ModOperationResult(
            False, f"Failed to delete '{resolved_target.name}': {e}"
        )
