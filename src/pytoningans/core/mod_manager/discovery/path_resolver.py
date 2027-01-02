"""Mod and modpack ID path resolution helpers."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Optional

from ..modpack import load_pack_manifest
from .models import ResolvedModPath

if TYPE_CHECKING:
    from ...api.modpack import ModPackConfig

__all__ = ["resolve_mod_path"]


def _is_valid_mod_dir(path: Path) -> bool:
    return path.is_dir() and (
        (path / "config.json").exists() or (path / "sprite_sheet.png").exists()
    )


def _find_pack_dir_by_id(mods_dir: Path, pack_id: str) -> Path:
    pack_dir: Path = mods_dir / pack_id
    if pack_dir.exists():
        return pack_dir
    for item in mods_dir.iterdir():
        if not item.is_dir() or not (item / "pack.json").exists():
            continue
        manifest: Optional[ModPackConfig] = load_pack_manifest(item)
        if manifest is not None and manifest.id == pack_id:
            return item
    return pack_dir


def _resolve_namespaced_mod_path(
    mods_dir: Path, mod_id: str, debug: bool
) -> ResolvedModPath:
    pack_id, sub_path = mod_id.split(":", 1)
    sub_path = sub_path.strip().replace("\\", "/")
    pack_dir: Path = _find_pack_dir_by_id(mods_dir, pack_id)

    base_name: str = Path(sub_path).name
    candidates: list[Path] = [
        pack_dir / sub_path,
        pack_dir / "entities" / sub_path,
        pack_dir / "items" / sub_path,
        pack_dir / "structures" / sub_path,
        pack_dir / "entities" / base_name,
        pack_dir / "items" / base_name,
        pack_dir / "structures" / base_name,
        pack_dir / base_name,
    ]
    for cand in candidates:
        if _is_valid_mod_dir(cand):
            if debug:
                print(f"=> Returning: {cand}, {pack_id}, {sub_path}")
            return ResolvedModPath(mod_dir=cand, pack_id=pack_id, sub_id=sub_path)

    if debug:
        print(f"=> Returning: None, {pack_id}, {sub_path}")
    return ResolvedModPath(mod_dir=None, pack_id=pack_id, sub_id=sub_path)


def _resolve_fallback_pack_sub_mod(
    mods_dir: Path, mod_id: str, debug: bool
) -> ResolvedModPath:
    for item in mods_dir.iterdir():
        if not item.is_dir() or not (item / "pack.json").exists():
            continue
        manifest: Optional[ModPackConfig] = load_pack_manifest(item)
        pack_id: str = manifest.id if manifest else item.name
        for cand in (
            item / "entities" / mod_id,
            item / "items" / mod_id,
            item / "structures" / mod_id,
            item / mod_id,
        ):
            if _is_valid_mod_dir(cand):
                if debug:
                    print(f"=> Returning: {cand}, {pack_id}, {mod_id}")
                return ResolvedModPath(mod_dir=cand, pack_id=pack_id, sub_id=mod_id)
    if debug:
        print("=> Failed...")
    return ResolvedModPath()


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

    if ":" in mod_id:
        return _resolve_namespaced_mod_path(mods_dir, mod_id, debug)

    direct_path: Path = mods_dir / mod_id
    if _is_valid_mod_dir(direct_path):
        if debug:
            print(f"=> Returning: {direct_path}, None, None")
        return ResolvedModPath(mod_dir=direct_path)

    if direct_path.is_dir() and (
        (direct_path / "pack.json").exists() or (direct_path / "pack.py").exists()
    ):
        if debug:
            print(f"=> Returning: {direct_path}, None, None")
        return ResolvedModPath(mod_dir=direct_path)

    return _resolve_fallback_pack_sub_mod(mods_dir, mod_id, debug)
