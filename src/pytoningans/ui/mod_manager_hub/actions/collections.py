"""Mod Collections actions for Mod Manager Hub."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtWidgets import QInputDialog, QMessageBox

from ....core.discord_rpc import DiscordRPCManager
from ....core.mod_manager import ModCollection, ModCollectionManager
from ....core.settings import SettingsManager
from ...mod_collections import ModCollectionsDialog
from .common import refresh_hub_after_change

if TYPE_CHECKING:
    from ....core.mod_manager import ModEntryInfo
    from ...mod_catalog import CatalogFolderInfo
    from ..hub import ModManagerHub


def open_collections_dialog(
    hub: ModManagerHub, *, initial_tab: int = 0
) -> None:
    """Opens the Mod Collections manager dialog."""
    dialog = ModCollectionsDialog(
        hub.mod_manager,
        main_menu=hub.main_menu,
        initial_tab=initial_tab,
        parent=hub,
    )
    dialog.collections_applied.connect(lambda: refresh_hub_after_change(hub))
    DiscordRPCManager.get().push_context(
        "mod_manager_hub:collections",
        details="Managing Mods",
        state="Browsing Collections",
        widget=dialog,
    )
    try:
        dialog.exec()
    finally:
        DiscordRPCManager.get().pop_context("mod_manager_hub:collections")


def add_selected_to_collection(hub: ModManagerHub) -> None:
    """Adds the currently selected modpack or mod to an existing or new collection."""
    folder: Optional[CatalogFolderInfo] = hub.catalog_table.get_selected_folder()
    item_id: Optional[str] = None
    display_name: str = ""
    is_pack: bool = False
    if folder is not None and folder.pack_id is not None:
        item_id = folder.pack_id
        display_name = folder.name
        is_pack = True
    else:
        entry: Optional[ModEntryInfo] = hub.catalog_table.get_selected_entry()
        if entry is not None:
            item_id = entry.mod_id
            display_name = entry.display_name
            is_pack = False
    if not item_id:
        return

    col_mgr = ModCollectionManager()
    collections: list[ModCollection] = col_mgr.list_collections()
    create_sentinel: str = "<Create New Collection...>"
    if not collections:
        reply = QMessageBox.question(
            hub,
            "No Collections Yet",
            f"You don't have any collections yet.\n\n"
            f"Create a new collection containing '{display_name}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        choice = create_sentinel
    else:
        labels: list[str] = [c.name for c in collections] + [create_sentinel]
        choice, ok = QInputDialog.getItem(
            hub,
            "Add to Collection",
            f"Select a collection for '{display_name}':",
            labels,
            current=0,
            editable=False,
        )
        if not ok or not choice:
            return

    if choice == create_sentinel:
        new_name, ok = QInputDialog.getText(
            hub,
            "New Collection",
            "Name for the new collection:",
            text=f"{display_name} Collection",
        )
        cleaned: str = new_name.strip()
        if not ok or not cleaned:
            return
        new_col = ModCollection(
            id=col_mgr.make_unique_id(cleaned),
            name=cleaned,
            author=SettingsManager.get().settings.creator_name,
            packs=[item_id] if is_pack else [],
            mods=[] if is_pack else [item_id],
        )
        col_mgr.save_collection(new_col)
        QMessageBox.information(
            hub,
            "Added to Collection",
            f"Created '{new_col.name}' and added '{display_name}'.",
        )
        return

    chosen_idx: int = [c.name for c in collections].index(choice)
    target_col = collections[chosen_idx]
    ok, msg = col_mgr.add_item_to_collection(
        target_col.id, item_id, is_pack=is_pack
    )
    if ok:
        QMessageBox.information(hub, "Added to Collection", msg)
    else:
        QMessageBox.warning(hub, "Add to Collection Failed", msg)
