"""
PyToNingans Mod Browser - Installer Service
===========================================
Handles package installation, remote zip extraction, local scaffolding,
version manifest updates, uninstallation, and placeholder asset generation.
"""
from __future__ import annotations

import json, re, shutil, tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from ...core.config_schema import CURRENT_CONFIG_VERSION
from ...core.constants import EntityType
from ...core.mod_manager import (
    resolve_mod_path, extract_mod_or_pack_from_zip, invalidate_mod_list_cache
)
from ...core.validation import resolve_safe_child_dir
from .github_hosting import download_github_package

if TYPE_CHECKING:
    from .supabase_client import SupabaseClient
    from .models import CommunityModItem


def _is_strictly_inside(base_dir: Path, candidate: Path) -> bool:
    base_resolved: Path = base_dir.resolve()
    cand_resolved: Path = candidate.resolve()
    return cand_resolved != base_resolved and cand_resolved.is_relative_to(base_resolved)


def create_placeholder_sprite(path: Path) -> None:
    """Generates a valid 32x32 transparent colored PNG sprite sheet placeholder."""
    from PySide6.QtGui import QImage, QColor
    img = QImage(32, 32, QImage.Format.Format_ARGB32)
    img.fill(QColor(99, 102, 241, 255))
    img.save(str(path))


def _stamp_installed_manifest(target_dir: Path, item: CommunityModItem) -> None:
    """
    Ensures local manifest files (config.json or pack.json) record item.version
    and CURRENT_CONFIG_VERSION, ensuring local disk state matches catalog release.
    """
    try:
        from pytoningans.core.mod_manager import ModPackRegistry
        ModPackRegistry.clear()
    except Exception:
        pass
    invalidate_mod_list_cache()

    if not target_dir.exists():
        return

    is_pack_dir: bool = item.is_pack or (target_dir / "pack.json").exists()

    try:
        if is_pack_dir:
            pack_json: Path = target_dir / "pack.json"
            if pack_json.exists():
                try:
                    p_data = json.loads(pack_json.read_text(encoding="utf-8"))
                except Exception:
                    p_data = {}
                p_data["version"] = item.version
                if item.description:
                    p_data["description"] = item.description
                pack_json.write_text(json.dumps(p_data, indent=2), encoding="utf-8")

            # Ensure all sub-entity configs in the pack carry CURRENT_CONFIG_VERSION
            for cfg in target_dir.rglob("config.json"):
                if any(
                    part.startswith(".") or part == "__pycache__"
                    for part in cfg.parts
                ):
                    continue
                try:
                    c_data = json.loads(cfg.read_text(encoding="utf-8"))
                    c_data["version"] = CURRENT_CONFIG_VERSION
                    cfg.write_text(json.dumps(c_data, indent=2), encoding="utf-8")
                except Exception:
                    pass
        else:
            cfg_file: Path = target_dir / "config.json"
            if cfg_file.exists():
                try:
                    c_data = json.loads(cfg_file.read_text(encoding="utf-8"))
                except Exception:
                    c_data = {}
                c_data["mod_version"] = item.version
                c_data["version"] = CURRENT_CONFIG_VERSION
                cfg_file.write_text(json.dumps(c_data, indent=2), encoding="utf-8")
            else:
                for cfg in target_dir.rglob("config.json"):
                    if any(
                        part.startswith(".") or part == "__pycache__"
                        for part in cfg.parts
                    ):
                        continue
                    try:
                        c_data = json.loads(cfg.read_text(encoding="utf-8"))
                        c_data["mod_version"] = item.version
                        c_data["version"] = CURRENT_CONFIG_VERSION
                        cfg.write_text(json.dumps(c_data, indent=2), encoding="utf-8")
                    except Exception:
                        pass
    except Exception as e:
        print(f"[_stamp_installed_manifest] Error stamping manifest: {e}")

    try:
        from pytoningans.core.mod_manager import ModPackRegistry
        ModPackRegistry.clear()
    except Exception:
        pass
    invalidate_mod_list_cache()


def install_catalog_item(
    item: CommunityModItem,
    mods_dir: Path,
    cloud: Optional[SupabaseClient] = None,
) -> tuple[bool, str]:
    """
    Installs a community mod or modpack into mods_dir.
    If package_url is present and cloud is available, downloads the real archive and extracts it safely.
    Otherwise falls back to generating a valid local scaffold.
    """
    mods_dir.mkdir(parents=True, exist_ok=True)
    target_dir: Optional[Path] = resolve_safe_child_dir(mods_dir, item.id)
    if target_dir is None:
        return False, f"Security violation: invalid mod ID '{item.id}'."

    if target_dir.exists():
        print(f"[install_catalog_item] Mod folder '{item.id}' already exists locally.")
        return False, f"Mod folder '{item.id}' already exists locally."

    # Case 1: Real package download from GitHub archive URL
    if item.package_url:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_zip: Path = Path(temp_dir) / f"{item.id}.zip"
            dl_res = download_github_package(
                item.package_url,
                temp_zip,
                expected_sha256=item.latest_package_hash,
            )
            print(f"[install_catalog_item] Download Message: {dl_res.message}")
            if not dl_res.success:
                return False, f"Failed to download '{item.name}': {dl_res.message}"

            ext_res = extract_mod_or_pack_from_zip(
                temp_zip, mods_dir, dest_folder_name=item.id
            )
            print(f"[install_catalog_item] Extract Message:\n{ext_res.message}")
            if not ext_res.success:
                return False, f"Failed to extract '{item.name}': {ext_res.message}"

            effective_dir: Path = (
                ext_res.path if (ext_res.path and ext_res.path.exists()) else target_dir
            )
            _stamp_installed_manifest(effective_dir, item)
            item.is_installed = True
            item.installed_version = item.version
            item.config_version = CURRENT_CONFIG_VERSION
            item.has_update = False
            item.downloads += 1
            if cloud is not None and cloud.is_configured:
                try:
                    cloud.increment_mod_downloads(item.id)
                except Exception:
                    pass
            print(
                "[install_catalog_item] Successfully downloaded and installed "
                f"'{item.name}'"
            )
            return True, f"Successfully downloaded and installed '{item.name}'."

    # Case 2: Offline scaffold fallback
    try:
        target_dir.mkdir(parents=True, exist_ok=True)

        if item.is_pack:
            manifest_data: dict[str, Any] = {
                "id": item.id,
                "name": item.name,
                "version": item.version,
                "author": item.author,
                "description": item.description,
                "tags": item.tags,
                "shared_script": "pack.py",
                "sub_mods": [
                    f"entities/{e.lower().replace(' ', '_')}" 
                    for e in item.contained_entities
                ],
            }
            if item.dependencies:
                manifest_data["dependencies"] = list(item.dependencies)
            if item.optional_dependencies:
                manifest_data["optional_dependencies"] = list(
                    item.optional_dependencies
                )
            (target_dir / "pack.json").write_text(
                json.dumps(manifest_data, indent=2), encoding="utf-8"
            )
            (target_dir / "pack.py").write_text(
                f'"""Shared controller for {item.name}."""\n'
                "from api import BaseModPack, PackMenuAction\n\n"
                "class PackController(BaseModPack):\n"
                "    def on_pack_loaded(self) -> None:\n"
                "        self.shared_state['status'] = 'Active'\n"
                f"        print('Modpack [{item.name}] loaded successfully.')\n",
                encoding="utf-8",
            )

            entities_root: Path = (target_dir / "entities").resolve()
            for entity_name in item.contained_entities:
                slug: str = re.sub(
                    r"[^a-z0-9_-]+", "_", entity_name.lower()
                ).strip("_") or "entity"
                entity_dir: Path = (entities_root / slug).resolve()
                if not entity_dir.is_relative_to(entities_root):
                    continue
                entity_dir.mkdir(parents=True, exist_ok=True)
                entity_config: dict[str, Any] = {
                    "name": entity_name,
                    "entity_type": EntityType.ENTITY,
                    "version": CURRENT_CONFIG_VERSION,
                    "columns": 1,
                    "rows": 1,
                }
                (entity_dir / "config.json").write_text(
                    json.dumps(entity_config, indent=2), encoding="utf-8"
                )
                create_placeholder_sprite(entity_dir / "sprite_sheet.png")

        else:
            config_data: dict[str, Any] = {
                "name": item.name,
                "entity_type": item.entity_type,
                "version": CURRENT_CONFIG_VERSION,
                "mod_version": item.version,
                "columns": 1,
                "rows": 1,
                "behavior": {
                    "can_fly": "flying" in item.tags,
                    "tags": item.tags,
                },
            }
            if item.dependencies:
                config_data["dependencies"] = list(item.dependencies)
            if item.optional_dependencies:
                config_data["optional_dependencies"] = list(
                    item.optional_dependencies
                )
            (target_dir / "config.json").write_text(
                json.dumps(config_data, indent=2), encoding="utf-8"
            )
            create_placeholder_sprite(target_dir / "sprite_sheet.png")

        item.is_installed = True
        item.installed_version = item.version
        item.config_version = CURRENT_CONFIG_VERSION
        item.has_update = False
        item.downloads += 1
        try:
            from pytoningans.core.mod_manager import ModPackRegistry
            ModPackRegistry.clear()
        except Exception:
            pass
        print(f"[install_catalog_item] Successfully installed '{item.name}'.")
        return True, f"Successfully installed '{item.name}'."

    except Exception as e:
        if target_dir.exists():
            shutil.rmtree(target_dir, ignore_errors=True)
        print(f"[install_catalog_item] Failed to install mod: {e}")
        return False, f"Failed to install mod: {e}"


def update_installed_mod(
    item: CommunityModItem,
    mods_dir: Path,
    cloud: Optional[SupabaseClient] = None,
) -> tuple[bool, str]:
    """
    Updates an installed mod or modpack to the latest catalog release version.
    Downloads the updated package if available, or refreshes manifests cleanly.
    """
    target_dir: Optional[Path] = resolve_safe_child_dir(mods_dir, item.id)
    if target_dir is None:
        return False, f"Security violation: invalid mod ID '{item.id}'."
    if not target_dir.exists():
        resolved = resolve_mod_path(mods_dir, item.id)
        if resolved.mod_dir is not None and resolved.mod_dir.exists():
            candidate = (
                mods_dir / resolved.pack_id if resolved.pack_id else resolved.mod_dir
            )
            if not _is_strictly_inside(mods_dir, candidate):
                return False, f"Security violation: invalid path for '{item.id}'."
            target_dir = candidate.resolve()
        else:
            return False, f"Local installation for '{item.name}' not found."

    # If remote package URL exists, perform clean GitHub archive update
    if item.package_url:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_zip = Path(temp_dir) / f"{item.id}.zip"
            dl_res = download_github_package(
                item.package_url,
                temp_zip,
                expected_sha256=item.latest_package_hash,
            )
            if not dl_res.success:
                print(f"[update_installed_mod] Failed to download package: {dl_res.message}")
                return (
                    False,
                    f"Failed to download update for '{item.name}': {dl_res.message}"
                )

            ext_res = extract_mod_or_pack_from_zip(
                temp_zip,
                mods_dir,
                overwrite=True,
                dest_folder_name=target_dir.name,
            )
            print(f"[update_installed_mod] Extract Message:\n{ext_res.message}")
            if not ext_res.success:
                return (
                    False,
                    f"Failed to extract update for '{item.name}': {ext_res.message}"
                )

            effective_dir: Path = (
                ext_res.path if (ext_res.path and ext_res.path.exists()) else target_dir
            )
            _stamp_installed_manifest(effective_dir, item)
            item.installed_version = item.version
            item.config_version = CURRENT_CONFIG_VERSION
            item.has_update = False
            print(f"[update_installed_mod] Successfully upgraded '{item.name}' to v{item.version}")
            return True, f"Successfully upgraded '{item.name}' to v{item.version}!"

    # Offline/fallback update: directly stamp manifest on disk
    try:
        _stamp_installed_manifest(target_dir, item)
        item.installed_version = item.version
        item.config_version = CURRENT_CONFIG_VERSION
        item.has_update = False
        return True, f"Successfully updated '{item.name}' to v{item.version}!"
    except Exception as e:
        return False, f"Failed to update '{item.name}': {e}"


def uninstall_installed_mod(
    item: CommunityModItem,
    mods_dir: Path,
) -> tuple[bool, str]:
    """Safely removes an installed mod or modpack from mods_dir."""
    target_dir: Optional[Path] = resolve_safe_child_dir(mods_dir, item.id)
    if target_dir is None:
        return False, f"Security violation: invalid mod ID '{item.id}'."
    if not target_dir.exists():
        resolved = resolve_mod_path(mods_dir, item.id)
        if resolved.mod_dir is not None and resolved.mod_dir.exists():
            candidate = (
                mods_dir / resolved.pack_id if resolved.pack_id else resolved.mod_dir
            )
            if not _is_strictly_inside(mods_dir, candidate):
                return False, f"Security violation: invalid path for '{item.id}'."
            target_dir = candidate.resolve()
        else:
            return False, f"Could not find installed folder for '{item.id}'."

    try:
        shutil.rmtree(target_dir)
        try:
            from pytoningans.core.mod_manager import ModPackRegistry
            ModPackRegistry.clear()
        except Exception:
            pass
        invalidate_mod_list_cache(mods_dir)
        item.is_installed = False
        item.installed_version = None
        item.has_update = False
        return True, f"Successfully uninstalled '{item.name}'."
    except Exception as e:
        return False, f"Failed to delete mod folder: {e}"

