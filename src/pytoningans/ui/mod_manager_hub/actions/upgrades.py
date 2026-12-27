"""Force-upgrade config migration actions for Mod Manager Hub."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtWidgets import QMessageBox

from ....core.mod_manager import (
    CURRENT_CONFIG_VERSION,
    force_upgrade_all_outdated,
    force_upgrade_mod,
    force_upgrade_pack,
    get_pack_compatibility,
)
from ....utils import get_app_version
from .common import refresh_hub_after_change, reload_editor_if_upgraded

if TYPE_CHECKING:
    from pathlib import Path
    from ....core.mod_manager import ModEntryInfo, ModPack
    from ...mod_catalog import CatalogFolderInfo
    from ..hub import ModManagerHub


def force_upgrade_pack_folder(hub: ModManagerHub, folder: CatalogFolderInfo) -> None:
    """Force-upgrades every sub-mod config in the given modpack folder."""
    if folder.pack_id is None:
        return
    app_ver: str = get_app_version()
    confirm: QMessageBox.StandardButton = QMessageBox.question(
        hub,
        "Force Upgrade Pack Configs",
        f"Re-save all sub-mod configs in '{folder.name}' to PyToNingans v{app_ver} "
        f"(schema v{CURRENT_CONFIG_VERSION}) and sync pack.json?\n\n"
        "This performs the same migration as opening and saving each mod in Mod Editor.",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
    )
    if confirm != QMessageBox.StandardButton.Yes:
        return
    result = force_upgrade_pack(hub.mod_manager.mods_dir, folder.pack_id)
    refresh_hub_after_change(hub)
    upgraded_ids: set[str] = {item.target_id for item in result.upgraded}
    reload_editor_if_upgraded(hub, upgraded_ids=upgraded_ids, pack_id=folder.pack_id)
    if result.success:
        QMessageBox.information(hub, "Force Upgrade Complete", result.message)
    else:
        QMessageBox.warning(hub, "Force Upgrade Completed with Errors", result.message)


def force_upgrade_selected(hub: ModManagerHub) -> None:
    """Force-upgrades the currently selected modpack or mod entry."""
    folder: Optional[CatalogFolderInfo] = hub.catalog_table.get_selected_folder()
    if folder is not None:
        force_upgrade_pack_folder(hub, folder)
        return

    entry: Optional[ModEntryInfo] = hub.catalog_table.get_selected_entry()
    if entry is None:
        return
    app_ver: str = get_app_version()
    confirm = QMessageBox.question(
        hub,
        "Force Upgrade Config",
        f"Re-save '{entry.display_name}' to PyToNingans v{app_ver} "
        f"(schema v{CURRENT_CONFIG_VERSION})?\n\n"
        "This performs the same migration as opening and saving it in Mod Editor.",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
    )
    if confirm != QMessageBox.StandardButton.Yes:
        return
    result = force_upgrade_mod(hub.mod_manager.mods_dir, entry.mod_id)
    refresh_hub_after_change(hub, select_mod_id=entry.mod_id)
    if not result.success:
        QMessageBox.critical(hub, "Force Upgrade Failed", result.error)
        return
    reload_editor_if_upgraded(hub, upgraded_ids={entry.mod_id})
    prev_label: str = (
        f"v{result.previous_app_version} (schema v{result.previous_config_version})"
        if result.previous_app_version
        else f"schema v{result.previous_config_version}"
    )
    QMessageBox.information(
        hub,
        "Force Upgrade Complete",
        f"Upgraded '{result.display_name}' from {prev_label} to "
        f"v{result.new_app_version} (schema v{result.new_config_version}).",
    )


def force_upgrade_all_outdated_mods(hub: ModManagerHub) -> None:
    """Scans for and force-upgrades all outdated modpacks and standalone mods."""
    mods_dir: Path = hub.mod_manager.mods_dir
    packs: dict[str, ModPack] = hub.mod_manager.get_available_packs(include_disabled=True)
    entries: list[ModEntryInfo] = hub.mod_manager.get_detailed_mod_list(
        force_refresh=True, include_disabled=True
    )
    entries_by_pack: dict[str, list[ModEntryInfo]] = {}
    outdated_standalone_count: int = 0
    for entry in entries:
        if entry.pack_id:
            entries_by_pack.setdefault(entry.pack_id, []).append(entry)
        elif entry.is_outdated:
            outdated_standalone_count += 1

    outdated_pack_count: int = 0
    for pid, pack in packs.items():
        children: list[ModEntryInfo] = entries_by_pack.get(pid, [])
        if any(c.is_outdated for c in children):
            outdated_pack_count += 1
            continue
        child_versions = [(c.app_version, c.config_version) for c in children]
        if get_pack_compatibility(pack.manifest.app_version, child_versions).is_outdated:
            outdated_pack_count += 1

    if outdated_pack_count == 0 and outdated_standalone_count == 0:
        QMessageBox.information(
            hub,
            "All Up to Date",
            "All installed mods and modpacks are already up to date.",
        )
        return

    app_ver: str = get_app_version()
    confirm = QMessageBox.question(
        hub,
        "Force Upgrade All Outdated",
        f"Found {outdated_pack_count} outdated modpack(s) and "
        f"{outdated_standalone_count} outdated standalone mod(s).\n\n"
        f"Force-upgrade all of them to PyToNingans v{app_ver} "
        f"(schema v{CURRENT_CONFIG_VERSION})?",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
    )
    if confirm != QMessageBox.StandardButton.Yes:
        return

    result = force_upgrade_all_outdated(mods_dir)
    refresh_hub_after_change(hub, select_mod_id=hub._get_selected_folder())
    upgraded_ids: set[str] = {item.target_id for item in result.upgraded}
    reload_editor_if_upgraded(hub, upgraded_ids=upgraded_ids)
    if result.success:
        QMessageBox.information(hub, "Force Upgrade Complete", result.message)
    else:
        QMessageBox.warning(hub, "Force Upgrade Completed with Errors", result.message)
