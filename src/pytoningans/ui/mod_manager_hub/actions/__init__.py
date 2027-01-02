"""Organized action handlers for ModManagerHub."""
from __future__ import annotations

from .authorship import (
    attach_verified_account_to_pack_folder,
    attach_verified_account_to_selected,
)
from .collections import add_selected_to_collection, open_collections_dialog
from .common import refresh_hub_after_change
from .lifecycle import (
    create_mod,
    delete_pack_folder,
    delete_selected,
    disable_all_mods,
    enable_all_mods,
    rename_selected,
    toggle_selected_enabled,
)
from .pack_scripts import (
    create_pack_controller,
    open_pack_controller,
    remove_pack_controller,
)
from .transfer import add_to_pack, export_selected, import_zip, remove_from_pack
from .upgrades import (
    force_upgrade_all_outdated_mods,
    force_upgrade_pack_folder,
    force_upgrade_selected,
)
from .workspace import (
    inspect_selected,
    open_folder_in_code,
    open_mods_folder,
    open_mods_workspace_in_vscode,
    open_selected_folder,
    open_selected_in_vscode,
)

__all__ = [
    "add_selected_to_collection",
    "add_to_pack",
    "attach_verified_account_to_pack_folder",
    "attach_verified_account_to_selected",
    "create_mod",
    "create_pack_controller",
    "delete_pack_folder",
    "delete_selected",
    "disable_all_mods",
    "enable_all_mods",
    "export_selected",
    "force_upgrade_all_outdated_mods",
    "force_upgrade_pack_folder",
    "force_upgrade_selected",
    "import_zip",
    "inspect_selected",
    "open_collections_dialog",
    "open_folder_in_code",
    "open_mods_folder",
    "open_mods_workspace_in_vscode",
    "open_pack_controller",
    "open_selected_folder",
    "open_selected_in_vscode",
    "refresh_hub_after_change",
    "remove_from_pack",
    "remove_pack_controller",
    "rename_selected",
    "toggle_selected_enabled",
]
