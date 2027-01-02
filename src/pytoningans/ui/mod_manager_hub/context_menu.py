from __future__ import annotations

from typing import TYPE_CHECKING, Optional
from PySide6.QtWidgets import QMenu

from ...core.mod_manager import get_pack_script_path, has_pack_script
from ..theme import UiIcon, get_active_palette, get_themed_icon

if TYPE_CHECKING:
    from pathlib import Path
    from ...core.mod_manager import ModEntryInfo
    from ..mod_catalog import CatalogFolderInfo
    from .hub import ModManagerHub


def _add_pack_controller_actions(
    menu: QMenu, hub: ModManagerHub, pack_dir: Path, pack_name: str
) -> None:
    script_name: str = get_pack_script_path(pack_dir).name
    if has_pack_script(pack_dir):
        open_ctrl_act = menu.addAction(
            get_themed_icon(UiIcon.FILE_CODE, size=16),
            f"Open Pack Controller ({script_name})",
        )
        open_ctrl_act.triggered.connect(
            lambda _checked=False, d=pack_dir: hub._on_open_pack_controller(d)
        )
        rem_ctrl_act = menu.addAction(
            get_themed_icon(UiIcon.TRASH, size=16, color="#f87171"),
            f"Remove Pack Controller ({script_name})...",
        )
        rem_ctrl_act.triggered.connect(
            lambda _checked=False, d=pack_dir,
            n=pack_name: hub._on_remove_pack_controller(d, n)
        )
        return

    create_ctrl_act = menu.addAction(
        get_themed_icon(UiIcon.FILE_CODE, size=16),
        f"Create Pack Controller ({script_name})",
    )
    create_ctrl_act.triggered.connect(
        lambda _checked=False, d=pack_dir,
        n=pack_name: hub._on_create_pack_controller(d, n)
    )


def _populate_folder_menu(
    menu: QMenu, hub: ModManagerHub, folder: CatalogFolderInfo
) -> None:
    if folder.pack_id is None:
        open_act = menu.addAction(
            get_themed_icon(UiIcon.FOLDER, size=16), "Open Standalone Mods"
        )
        open_act.triggered.connect(lambda: hub.catalog_table.enter_folder(folder.folder_key))
        vscode_ws_act = menu.addAction(
            get_themed_icon(UiIcon.FILE_CODE, size=16), "Open Mods Workspace in VS Code"
        )
        vscode_ws_act.triggered.connect(hub._on_open_mods_vscode_clicked)
        mods_dir_act = menu.addAction(
            get_themed_icon(UiIcon.FOLDER, size=16), "Open Mods Folder"
        )
        mods_dir_act.triggered.connect(hub._on_open_mods_folder_clicked)
        return

    open_act = menu.addAction(
        get_themed_icon(UiIcon.FOLDER, size=16), "Open Pack"
    )
    open_act.triggered.connect(lambda: hub.catalog_table.enter_folder(folder.folder_key))
    rename_act = menu.addAction(
        get_themed_icon(UiIcon.EDIT, size=16), "Rename Pack..."
    )
    rename_act.triggered.connect(hub._on_rename_clicked)
    if folder.is_disabled:
        toggle_act = menu.addAction(
            get_themed_icon(UiIcon.CHECK, size=16, color="#22c55e"), "Enable Pack"
        )
    else:
        toggle_act = menu.addAction(
            get_themed_icon(UiIcon.CROSS, size=16, color="#fbbf24"), "Disable Pack"
        )
    toggle_act.triggered.connect(hub._on_toggle_enabled_clicked)
    menu.addSeparator()
    pack_dir: Path = folder.folder_path or (hub.mod_manager.mods_dir / folder.pack_id)
    _add_pack_controller_actions(menu, hub, pack_dir, folder.name)
    menu.addSeparator()
    upgrade_act = menu.addAction(
        get_themed_icon(UiIcon.UPDATE, size=16), "Force Upgrade Pack Configs"
    )
    upgrade_act.triggered.connect(hub._on_force_upgrade_clicked)
    link_acct_act = menu.addAction(
        get_themed_icon(UiIcon.SHIELD, size=16), "Attach Verified Account..."
    )
    link_acct_act.triggered.connect(hub._on_attach_account_clicked)
    add_col_act = menu.addAction(
        get_themed_icon(UiIcon.FLAT_LIST, size=16), "Add Pack to Collection..."
    )
    add_col_act.triggered.connect(hub._on_add_to_collection_clicked)
    menu.addSeparator()
    inspect_act = menu.addAction(
        get_themed_icon(UiIcon.SHIELD, size=16), "Inspect and Audit Pack"
    )
    inspect_act.triggered.connect(hub._on_inspect_clicked)
    export_act = menu.addAction(
        get_themed_icon(UiIcon.COPY, size=16), "Export Pack (.zip)..."
    )
    export_act.triggered.connect(hub._on_export_clicked)
    vscode_pack_act = menu.addAction(
        get_themed_icon(UiIcon.FILE_CODE, size=16), "Open Pack in VS Code"
    )
    vscode_pack_act.triggered.connect(hub._on_open_in_vscode_clicked)
    vscode_ws_act = menu.addAction(
        get_themed_icon(UiIcon.FILE_CODE, size=16), "Open Mods Workspace in VS Code"
    )
    vscode_ws_act.triggered.connect(hub._on_open_mods_vscode_clicked)
    folder_act = menu.addAction(
        get_themed_icon(UiIcon.FOLDER, size=16), "Open Pack Folder"
    )
    folder_act.triggered.connect(hub._on_open_folder_clicked)
    menu.addSeparator()
    del_act = menu.addAction(
        get_themed_icon(UiIcon.TRASH, size=16, color="#f87171"), "Delete Pack..."
    )
    del_act.triggered.connect(hub._on_delete_clicked)


def _populate_entry_menu(
    menu: QMenu, hub: ModManagerHub, entry: ModEntryInfo
) -> None:
    edit_act = menu.addAction(
        get_themed_icon(UiIcon.EDIT, size=16), "Edit in Mod Editor"
    )
    edit_act.triggered.connect(hub._on_edit_clicked)
    sprite_act = menu.addAction(
        get_themed_icon(UiIcon.FILE_IMAGE, size=16), "Open in Sprite Editor"
    )
    sprite_act.triggered.connect(hub._on_open_sprite_editor_clicked)
    rename_act = menu.addAction(
        get_themed_icon(UiIcon.EDIT, size=16), "Rename Mod..."
    )
    rename_act.triggered.connect(hub._on_rename_clicked)
    if entry.disabled_by_pack:
        toggle_act = menu.addAction(
            get_themed_icon(UiIcon.CHECK, size=16, color="#22c55e"),
            "Enable Parent Pack...",
        )
    elif entry.is_disabled:
        toggle_act = menu.addAction(
            get_themed_icon(UiIcon.CHECK, size=16, color="#22c55e"), "Enable Mod"
        )
    else:
        toggle_act = menu.addAction(
            get_themed_icon(UiIcon.CROSS, size=16, color="#fbbf24"), "Disable Mod"
        )
    toggle_act.triggered.connect(hub._on_toggle_enabled_clicked)
    menu.addSeparator()

    if entry.pack_id:
        rem_pack_act = menu.addAction(
            get_themed_icon(UiIcon.EXTERNAL_LINK, size=16),
            "Remove from Modpack (Make Standalone)",
        )
        rem_pack_act.triggered.connect(hub._on_remove_from_pack_clicked)
        if len(hub.mod_manager.get_available_packs()) >= 2:
            move_pack_act = menu.addAction(
                get_themed_icon(UiIcon.PACK, size=16), "Move to Another Modpack..."
            )
            move_pack_act.triggered.connect(hub._on_add_to_pack_clicked)
    else:
        add_pack_act = menu.addAction(
            get_themed_icon(UiIcon.PACK, size=16), "Add to Modpack..."
        )
        add_pack_act.triggered.connect(hub._on_add_to_pack_clicked)

    menu.addSeparator()
    upgrade_act = menu.addAction(
        get_themed_icon(UiIcon.UPDATE, size=16), "Force Upgrade Config"
    )
    upgrade_act.triggered.connect(hub._on_force_upgrade_clicked)
    link_acct_act = menu.addAction(
        get_themed_icon(UiIcon.SHIELD, size=16), "Attach Verified Account..."
    )
    link_acct_act.triggered.connect(hub._on_attach_account_clicked)
    add_col_act = menu.addAction(
        get_themed_icon(UiIcon.FLAT_LIST, size=16), "Add to Collection..."
    )
    add_col_act.triggered.connect(hub._on_add_to_collection_clicked)
    menu.addSeparator()
    inspect_act = menu.addAction(
        get_themed_icon(UiIcon.SHIELD, size=16), "Inspect and Audit"
    )
    inspect_act.triggered.connect(hub._on_inspect_clicked)
    export_act = menu.addAction(
        get_themed_icon(UiIcon.COPY, size=16), "Export (.zip)..."
    )
    export_act.triggered.connect(hub._on_export_clicked)
    vscode_mod_act = menu.addAction(
        get_themed_icon(UiIcon.FILE_CODE, size=16), "Open Mod in VS Code"
    )
    vscode_mod_act.triggered.connect(hub._on_open_in_vscode_clicked)
    vscode_ws_act = menu.addAction(
        get_themed_icon(UiIcon.FILE_CODE, size=16), "Open Mods Workspace in VS Code"
    )
    vscode_ws_act.triggered.connect(hub._on_open_mods_vscode_clicked)
    folder_act = menu.addAction(
        get_themed_icon(UiIcon.FOLDER, size=16), "Open Folder"
    )
    folder_act.triggered.connect(hub._on_open_folder_clicked)
    menu.addSeparator()
    del_act = menu.addAction(
        get_themed_icon(
            UiIcon.TRASH, size=16, color=get_active_palette().danger_icon
        ),
        "Delete Mod...",
    )
    del_act.triggered.connect(hub._on_delete_clicked)


def _populate_empty_menu(menu: QMenu, hub: ModManagerHub) -> None:
    create_act = menu.addAction(
        get_themed_icon(UiIcon.PLUS, size=16), "Create New Mod"
    )
    create_act.triggered.connect(hub._on_create_clicked)
    import_act = menu.addAction(
        get_themed_icon(UiIcon.DOWNLOAD, size=16), "Import (.zip)..."
    )
    import_act.triggered.connect(hub._on_import_clicked)
    refresh_act = menu.addAction(
        get_themed_icon(UiIcon.REFRESH, size=16), "Refresh Mod List"
    )
    refresh_act.triggered.connect(hub._on_refresh_clicked)
    menu.addSeparator()
    p = get_active_palette()
    enable_all_act = menu.addAction(
        get_themed_icon(UiIcon.CHECK, size=16, color=p.success_icon), "Enable All Mods"
    )
    enable_all_act.triggered.connect(hub._on_enable_all_clicked)
    disable_all_act = menu.addAction(
        get_themed_icon(UiIcon.CROSS, size=16, color=p.warning_icon), "Disable All Mods"
    )
    disable_all_act.triggered.connect(hub._on_disable_all_clicked)
    upgrade_all_act = menu.addAction(
        get_themed_icon(UiIcon.UPDATE, size=16), "Force Upgrade All Outdated..."
    )
    upgrade_all_act.triggered.connect(hub._on_force_upgrade_all_clicked)
    menu.addSeparator()
    vscode_ws_act = menu.addAction(
        get_themed_icon(UiIcon.FILE_CODE, size=16), "Open Mods Workspace in VS Code"
    )
    vscode_ws_act.triggered.connect(hub._on_open_mods_vscode_clicked)
    mods_dir_act = menu.addAction(
        get_themed_icon(UiIcon.FOLDER, size=16), "Open Mods Folder"
    )
    mods_dir_act.triggered.connect(hub._on_open_mods_folder_clicked)

    cur_pack: Optional[CatalogFolderInfo] = hub.catalog_table.get_current_pack_folder()
    if cur_pack is not None and cur_pack.pack_id is not None:
        menu.addSeparator()
        cur_pack_dir: Path = (
            cur_pack.folder_path or (hub.mod_manager.mods_dir / cur_pack.pack_id)
        )
        _add_pack_controller_actions(menu, hub, cur_pack_dir, cur_pack.name)
        upgrade_pack_act = menu.addAction(
            get_themed_icon(UiIcon.UPDATE, size=16),
            f"Force Upgrade Pack '{cur_pack.name}' Configs",
        )
        upgrade_pack_act.triggered.connect(
            lambda: hub._on_force_upgrade_pack_folder(cur_pack)
        )
        link_pack_acct_act = menu.addAction(
            get_themed_icon(UiIcon.SHIELD, size=16),
            f"Attach Verified Account to '{cur_pack.name}'...",
        )
        link_pack_acct_act.triggered.connect(
            lambda: hub._on_attach_account_pack_folder(cur_pack)
        )
        menu.addSeparator()
        del_cur_pack_act = menu.addAction(
            get_themed_icon(UiIcon.TRASH, size=16, color="#f87171"),
            f"Delete Pack '{cur_pack.name}'...",
        )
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
