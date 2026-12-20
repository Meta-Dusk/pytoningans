from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtWidgets import QMenu

if TYPE_CHECKING:
    from ...core.mod_manager import ModEntryInfo
    from ..mod_catalog import CatalogFolderInfo
    from .hub import ModManagerHub


def _populate_folder_menu(
    menu: QMenu, hub: ModManagerHub, folder: CatalogFolderInfo
) -> None:
    if folder.pack_id is None:
        open_act = menu.addAction("Open Standalone Mods")
        open_act.triggered.connect(lambda: hub.catalog_table.enter_folder(folder.folder_key))
        mods_dir_act = menu.addAction("Open Mods Folder")
        mods_dir_act.triggered.connect(hub._on_open_mods_folder_clicked)
        return

    open_act = menu.addAction("Open Pack")
    open_act.triggered.connect(lambda: hub.catalog_table.enter_folder(folder.folder_key))
    rename_act = menu.addAction("Rename Pack...")
    rename_act.triggered.connect(hub._on_rename_clicked)
    menu.addSeparator()
    inspect_act = menu.addAction("Inspect and Audit Pack")
    inspect_act.triggered.connect(hub._on_inspect_clicked)
    export_act = menu.addAction("Export Pack (.zip)...")
    export_act.triggered.connect(hub._on_export_clicked)
    folder_act = menu.addAction("Open Pack Folder")
    folder_act.triggered.connect(hub._on_open_folder_clicked)
    menu.addSeparator()
    del_act = menu.addAction("Delete Pack...")
    del_act.triggered.connect(hub._on_delete_clicked)


def _populate_entry_menu(
    menu: QMenu, hub: ModManagerHub, entry: ModEntryInfo
) -> None:
    edit_act = menu.addAction("Edit in Mod Editor")
    edit_act.triggered.connect(hub._on_edit_clicked)
    rename_act = menu.addAction("Rename Mod...")
    rename_act.triggered.connect(hub._on_rename_clicked)
    menu.addSeparator()

    if entry.pack_id:
        rem_pack_act = menu.addAction("Remove from Modpack (Make Standalone)")
        rem_pack_act.triggered.connect(hub._on_remove_from_pack_clicked)
        if len(hub.mod_manager.get_available_packs()) >= 2:
            move_pack_act = menu.addAction("Move to Another Modpack...")
            move_pack_act.triggered.connect(hub._on_add_to_pack_clicked)
    else:
        add_pack_act = menu.addAction("Add to Modpack...")
        add_pack_act.triggered.connect(hub._on_add_to_pack_clicked)

    menu.addSeparator()
    inspect_act = menu.addAction("Inspect and Audit")
    inspect_act.triggered.connect(hub._on_inspect_clicked)
    export_act = menu.addAction("Export (.zip)...")
    export_act.triggered.connect(hub._on_export_clicked)
    folder_act = menu.addAction("Open Folder")
    folder_act.triggered.connect(hub._on_open_folder_clicked)
    menu.addSeparator()
    del_act = menu.addAction("Delete Mod...")
    del_act.triggered.connect(hub._on_delete_clicked)


def _populate_empty_menu(menu: QMenu, hub: ModManagerHub) -> None:
    create_act = menu.addAction("Create New Mod")
    create_act.triggered.connect(hub._on_create_clicked)
    import_act = menu.addAction("Import (.zip)...")
    import_act.triggered.connect(hub._on_import_clicked)
    refresh_act = menu.addAction("Refresh Mod List")
    refresh_act.triggered.connect(hub._on_refresh_clicked)
    mods_dir_act = menu.addAction("Open Mods Folder")
    mods_dir_act.triggered.connect(hub._on_open_mods_folder_clicked)

    cur_pack: Optional[CatalogFolderInfo] = hub.catalog_table.get_current_pack_folder()
    if cur_pack is not None:
        menu.addSeparator()
        del_cur_pack_act = menu.addAction(f"Delete Pack '{cur_pack.name}'...")
        del_cur_pack_act.triggered.connect(lambda: hub._on_delete_pack_folder(cur_pack))


def build_catalog_context_menu(hub: ModManagerHub) -> QMenu:
    """Builds the context menu for the current selection in the hub's catalog table."""
    menu = QMenu(hub)
    folder: Optional[CatalogFolderInfo] = hub.catalog_table.get_selected_folder()
    if folder is not None:
        _populate_folder_menu(menu, hub, folder)
        return menu

    entry: Optional[ModEntryInfo] = hub.catalog_table.get_selected_entry()
    if entry is not None:
        _populate_entry_menu(menu, hub, entry)
        return menu

    _populate_empty_menu(menu, hub)
    return menu
