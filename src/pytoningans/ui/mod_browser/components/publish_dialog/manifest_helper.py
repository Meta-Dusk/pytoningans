"""Local manifest inspection and version stamping helpers for publishing."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from pytoningans.core.config_schema import CURRENT_CONFIG_VERSION
from pytoningans.core.constants import EntityType
from pytoningans.core.mod_manager import (
    ModPackRegistry,
    is_valid_account_uuid,
    normalize_dependency_list,
    normalize_pack_type,
    pack_type_to_catalog_entity_type,
    resolve_mod_path,
    scan_pack_sub_mods,
)


@dataclass(frozen=True, slots=True, kw_only=True)
class LocalModPublishInfo:
    """Metadata extracted from a local mod or modpack folder before publishing."""

    target_dir: Path
    is_pack: bool
    name: str
    entity_type: str
    contained_entities: tuple[str, ...] = ()
    dependencies: tuple[str, ...] = ()
    optional_dependencies: tuple[str, ...] = ()


def resolve_publish_target_dir(mods_dir: Path, target_id: str) -> Optional[Path]:
    """Resolves the root directory of a standalone mod or modpack ID."""
    resolved = resolve_mod_path(mods_dir, target_id)
    if resolved.pack_id is not None:
        return mods_dir / resolved.pack_id
    return resolved.mod_dir


def _read_json_dict(path: Path) -> dict[str, Any]:
    data: Any = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _is_ignored_config(path: Path) -> bool:
    return any(part.startswith(".") or part == "__pycache__" for part in path.parts)


def inspect_local_mod_for_publish(target_dir: Path) -> LocalModPublishInfo:
    """Reads name, type, and contained entity names from a local mod/pack folder."""
    is_pack: bool = (target_dir / "pack.json").is_file()
    entity_name: str = target_dir.name
    entity_type: str = "pack" if is_pack else EntityType.ENTITY

    if is_pack:
        pack_json: Path = target_dir / "pack.json"
        pack_deps: tuple[str, ...] = ()
        pack_opt_deps: tuple[str, ...] = ()
        try:
            pack_data: dict[str, Any] = _read_json_dict(pack_json)
            entity_name = str(pack_data.get("name", entity_name))
            pack_type = normalize_pack_type(pack_data.get("pack_type"))
            entity_type = pack_type_to_catalog_entity_type(pack_type)
            pack_deps = tuple(normalize_dependency_list(pack_data.get("dependencies")))
            pack_opt_deps = tuple(
                normalize_dependency_list(pack_data.get("optional_dependencies"))
            )
        except Exception as e:
            print(f"[PublishModDialog] Error reading pack.json: {e}")

        contained: list[str] = []
        for sub_rel in scan_pack_sub_mods(target_dir):
            sub_cfg: Path = target_dir / sub_rel / "config.json"
            fallback_name: str = Path(sub_rel).name
            if not sub_cfg.is_file():
                contained.append(fallback_name)
                continue
            try:
                sub_data = _read_json_dict(sub_cfg)
                contained.append(str(sub_data.get("name", fallback_name)))
            except Exception as e:
                print(f"[PublishModDialog] Failed to parse {sub_cfg}: {e}")
                contained.append(fallback_name)

        return LocalModPublishInfo(
            target_dir=target_dir,
            is_pack=True,
            name=entity_name,
            entity_type=entity_type,
            contained_entities=tuple(contained),
            dependencies=pack_deps,
            optional_dependencies=pack_opt_deps,
        )

    cfg_path: Path = target_dir / "config.json"
    mod_deps: tuple[str, ...] = ()
    mod_opt_deps: tuple[str, ...] = ()
    if cfg_path.is_file():
        try:
            c_data: dict[str, Any] = _read_json_dict(cfg_path)
            entity_name = str(c_data.get("name", entity_name))
            entity_type = str(c_data.get("entity_type", EntityType.ENTITY))
            mod_deps = tuple(normalize_dependency_list(c_data.get("dependencies")))
            mod_opt_deps = tuple(
                normalize_dependency_list(c_data.get("optional_dependencies"))
            )
        except Exception:
            pass

    return LocalModPublishInfo(
        target_dir=target_dir,
        is_pack=False,
        name=entity_name,
        entity_type=entity_type,
        dependencies=mod_deps,
        optional_dependencies=mod_opt_deps,
    )


def _stamp_sub_configs(
    target_dir: Path,
    *,
    mod_version: Optional[str] = None,
    author: Optional[str] = None,
    author_id: Optional[str] = None,
) -> None:
    valid_id: bool = is_valid_account_uuid(author_id)
    for sub_cfg in target_dir.rglob("config.json"):
        if _is_ignored_config(sub_cfg):
            continue
        try:
            cfg_info: dict[str, Any] = _read_json_dict(sub_cfg)
            if mod_version is not None:
                cfg_info["mod_version"] = mod_version
            if author is not None:
                cfg_info["author"] = author
            if valid_id and author_id is not None:
                cfg_info["author_id"] = author_id.strip()
            cfg_info["version"] = CURRENT_CONFIG_VERSION
            sub_cfg.write_text(json.dumps(cfg_info, indent=2), encoding="utf-8")
        except Exception:
            pass


def stamp_publish_version(
    target_dir: Path,
    *,
    is_pack: bool,
    version_str: str,
    author: str,
    description: str,
    author_id: Optional[str] = None,
) -> None:
    """Stamps release version, author metadata, and CURRENT_CONFIG_VERSION into manifests."""
    clean_author_id: Optional[str] = (
        author_id.strip() if (author_id and is_valid_account_uuid(author_id)) else None
    )
    try:
        if is_pack:
            pack_json: Path = target_dir / "pack.json"
            if pack_json.is_file():
                p_info: dict[str, Any] = _read_json_dict(pack_json)
                p_info["version"] = version_str
                p_info["author"] = author
                if clean_author_id is not None:
                    p_info["author_id"] = clean_author_id
                if description:
                    p_info["description"] = description
                p_info["sub_mods"] = scan_pack_sub_mods(target_dir)
                pack_json.write_text(json.dumps(p_info, indent=2), encoding="utf-8")
            _stamp_sub_configs(
                target_dir, author=author, author_id=clean_author_id
            )
            ModPackRegistry.clear()
            return

        cfg_file: Path = target_dir / "config.json"
        if cfg_file.is_file():
            c_info = _read_json_dict(cfg_file)
            c_info["mod_version"] = version_str
            c_info["author"] = author
            if clean_author_id is not None:
                c_info["author_id"] = clean_author_id
            c_info["version"] = CURRENT_CONFIG_VERSION
            cfg_file.write_text(json.dumps(c_info, indent=2), encoding="utf-8")
        else:
            _stamp_sub_configs(
                target_dir,
                mod_version=version_str,
                author=author,
                author_id=clean_author_id,
            )
    except Exception as e:
        print(f"[PublishModDialog] Warning: Could not stamp version into manifest: {e}")
