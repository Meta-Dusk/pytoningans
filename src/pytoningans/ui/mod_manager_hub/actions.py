from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Optional, Any

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QFileDialog, QInputDialog, QMessageBox

from ...core.discord_rpc import DiscordRPCManager
from ...core.mod_manager import (
    CURRENT_CONFIG_VERSION,
    ModCollection,
    ModCollectionManager,
    ModPackRegistry,
    add_mod_to_pack,
    create_pack_script,
    delete_mod_or_pack,
    export_mod_or_pack_to_zip,
    extract_mod_or_pack_from_zip,
    force_upgrade_all_outdated,
    force_upgrade_mod,
    force_upgrade_pack,
    get_pack_compatibility,
    get_pack_script_path,
    has_pack_script,
    remove_mod_from_pack,
    remove_pack_script,
    resolve_mod_path,
)
from ...core.mod_manager.script_imports import resolve_behavior_script_path
from ...core.settings import SettingsManager
from ...utils import (
    get_app_version,
    open_folder_in_vscode,
    open_script_in_editor,
    restart_application,
)
from ..mod_catalog import clear_mod_preview_cache
from ..mod_collections import ModCollectionsDialog
from ..mod_creation_dialog import ModCreationDialog
from ..mod_inspector import ModInspectorDialog

if TYPE_CHECKING:
    from PySide6.QtWidgets import QAbstractButton, QPushButton
    from ...core.mod_manager import ModEntryInfo, ModManager, ModPack
    from ...core.entity_manager import EntityManager
    from ..mod_catalog import CatalogFolderInfo
    from .hub import ModManagerHub


@dataclass(frozen=True, slots=True)
class _ExportTarget:
    target_dir: Path
    default_name: str


@dataclass(frozen=True, slots=True, kw_only=True)
class _DeleteTarget:
    target_dir: Path
    parent_pack_dir: Optional[Path]
    deleted_pack_id: Optional[str]

# TODO: Segragate actions.py into organized subfolders
def refresh_hub_after_change(
    hub: ModManagerHub, *, select_mod_id: Optional[str] = None
) -> None:
    """
    Clears caches, reloads the catalog list, optionally re-selects a mod,
    and notifies listeners.
    """
    clear_mod_preview_cache()
    hub._refresh_list(force_refresh=True)
    if select_mod_id is not None:
        hub._select_folder(select_mod_id)
    hub.mods_updated.emit()


def _close_editor_if_matching(
    hub: ModManagerHub,
    *,
    mod_id: Optional[str] = None,
    pack_id: Optional[str] = None,
) -> None:
    editor = hub.editor_window
    if editor is None or not editor.isVisible():
        return
    cur_ed_mod: Optional[str] = editor._current_loaded_mod
    if mod_id is not None and cur_ed_mod == mod_id:
        editor.close()
        return
    if pack_id and cur_ed_mod and cur_ed_mod.startswith(f"{pack_id}:"):
        editor.close()


def _rename_pack(hub: ModManagerHub, folder: CatalogFolderInfo) -> None:
    if folder.pack_id is None:
        return
    new_name, ok = QInputDialog.getText(
        hub, "Rename Modpack", "New modpack display name:", text=folder.name
    )
    cleaned: str = new_name.strip()
    if not ok or not cleaned or cleaned == folder.name:
        return

    manifest_path: Path = hub.mod_manager.mods_dir / folder.pack_id / "pack.json"
    try:
        data: dict[str, Any] = (
            json.loads(manifest_path.read_text(encoding="utf-8"))
            if manifest_path.is_file()
            else {"id": folder.pack_id}
        )
        data["name"] = cleaned
        manifest_path.write_text(json.dumps(data, indent=4), encoding="utf-8")
        ModPackRegistry.clear()
        hub.mod_manager.invalidate_mod_list_cache()
        refresh_hub_after_change(hub)
    except Exception as e:
        QMessageBox.critical(hub, "Rename Failed", f"Could not rename modpack: {e}")


def _rename_mod(hub: ModManagerHub, entry: ModEntryInfo) -> None:
    new_name, ok = QInputDialog.getText(
        hub, "Rename Mod", "New mod display name:", text=entry.display_name
    )
    cleaned: str = new_name.strip()
    if not ok or not cleaned or cleaned == entry.display_name:
        return

    cfg_path: Path = entry.folder_path / "config.json"
    try:
        data: dict[str, Any] = (
            json.loads(cfg_path.read_text(encoding="utf-8"))
            if cfg_path.is_file()
            else {}
        )
        data["name"] = cleaned
        cfg_path.write_text(json.dumps(data, indent=4), encoding="utf-8")
        hub.mod_manager.invalidate_mod_list_cache()
        refresh_hub_after_change(hub, select_mod_id=entry.mod_id)
    except Exception as e:
        QMessageBox.critical(hub, "Rename Failed", f"Could not rename mod: {e}")


def rename_selected(hub: ModManagerHub) -> None:
    folder: Optional[CatalogFolderInfo] = hub.catalog_table.get_selected_folder()
    if folder is not None:
        _rename_pack(hub, folder)
        return
    entry: Optional[ModEntryInfo] = hub.catalog_table.get_selected_entry()
    if entry is not None:
        _rename_mod(hub, entry)


def _has_active_instances(
    hub: ModManagerHub,
    *,
    mod_id: Optional[str] = None,
    pack_id: Optional[str] = None,
) -> bool:
    em: EntityManager = hub.main_menu.manager
    groups = (em.active_entities, em.active_items, em.active_structures)
    for group in groups:
        for obj in group:
            mm: Optional[ModManager] = obj.mod_manager
            if mm is None:
                continue
            obj_mod_id: str = mm.current_mod_folder or ""
            if mod_id is not None and obj_mod_id == mod_id:
                return True
            if pack_id is not None and obj_mod_id.startswith(f"{pack_id}:"):
                return True
    return False


def _prompt_restart_for_toggle(hub: ModManagerHub, label: str, action: str) -> None:
    msg_box = QMessageBox(hub)
    msg_box.setWindowTitle("Restart Required")
    msg_box.setIcon(QMessageBox.Icon.Information)
    msg_box.setText(
        f"{action.capitalize()} '{label}' requires restarting PyToNingans "
        "to cleanly load or unload its scripts and active instances."
    )
    restart_btn: QPushButton = msg_box.addButton(
        "Restart Now", QMessageBox.ButtonRole.AcceptRole
    )
    msg_box.addButton("Later", QMessageBox.ButtonRole.RejectRole)
    msg_box.exec()
    if msg_box.clickedButton() == restart_btn:
        restart_application()


def _toggle_pack_enabled(hub: ModManagerHub, folder: CatalogFolderInfo) -> None:
    if folder.pack_id is None:
        return
    settings_mgr = SettingsManager.get()
    user_disabled: bool = settings_mgr.is_pack_disabled(folder.pack_id)
    if folder.disabled_by_dependency and not user_disabled:
        QMessageBox.warning(
            hub,
            "Required Dependency Missing",
            f"'{folder.name}' is automatically disabled because a required dependency "
            f"is missing, mismatched, or disabled:\n\n{folder.dependency_error}\n\n"
            "It will re-enable automatically once the dependency is detected and enabled.",
        )
        return
    new_disabled: bool = not user_disabled
    changed: bool = settings_mgr.set_pack_disabled(folder.pack_id, new_disabled)
    if not changed:
        return

    pack_dir: Path = folder.folder_path or (hub.mod_manager.mods_dir / folder.pack_id)
    needs_restart: bool = (
        has_pack_script(pack_dir)
        or ModPackRegistry.is_pack_loaded(folder.pack_id)
        or _has_active_instances(hub, pack_id=folder.pack_id)
    )
    hub.mod_manager.invalidate_mod_list_cache()
    refresh_hub_after_change(hub)
    if needs_restart:
        action: str = "disabling" if new_disabled else "enabling"
        _prompt_restart_for_toggle(hub, folder.name, action)


def toggle_selected_enabled(hub: ModManagerHub) -> None:
    """Enables or disables the selected modpack or mod entry, prompting restart."""
    folder: Optional[CatalogFolderInfo] = hub.catalog_table.get_selected_folder()
    if folder is not None:
        _toggle_pack_enabled(hub, folder)
        return

    entry: Optional[ModEntryInfo] = hub.catalog_table.get_selected_entry()
    if entry is None:
        return

    settings_mgr = SettingsManager.get()
    user_disabled: bool = settings_mgr.is_mod_disabled(entry.mod_id)
    if entry.disabled_by_dependency and not user_disabled and not entry.disabled_by_pack:
        QMessageBox.warning(
            hub,
            "Required Dependency Missing",
            f"'{entry.display_name}' is automatically disabled because a required dependency "
            f"is missing, mismatched, or disabled:\n\n{entry.dependency_error}\n\n"
            "It will re-enable automatically once the dependency is detected and enabled.",
        )
        return
    if entry.disabled_by_pack and entry.pack_id:
        pack_label: str = entry.pack_name or entry.pack_id
        reply: QMessageBox.StandardButton = QMessageBox.question(
            hub,
            "Parent Modpack Disabled",
            f"'{entry.display_name}' is disabled because its parent modpack "
            f"'{pack_label}' is disabled.\n\n"
            f"Enable modpack '{pack_label}' now?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        settings_mgr.set_pack_disabled(entry.pack_id, False)
        settings_mgr.set_mod_disabled(entry.mod_id, False)
        hub.mod_manager.invalidate_mod_list_cache()
        refresh_hub_after_change(hub, select_mod_id=entry.mod_id)
        _prompt_restart_for_toggle(hub, pack_label, "enabling")
        return

    new_disabled: bool = not entry.is_disabled
    if not settings_mgr.set_mod_disabled(entry.mod_id, new_disabled):
        return

    has_behavior: bool = resolve_behavior_script_path(entry.folder_path) is not None
    needs_restart: bool = (
        has_behavior or _has_active_instances(hub, mod_id=entry.mod_id)
    )
    hub.mod_manager.invalidate_mod_list_cache()
    refresh_hub_after_change(hub, select_mod_id=entry.mod_id)
    if needs_restart:
        action: str = "disabling" if new_disabled else "enabling"
        _prompt_restart_for_toggle(hub, entry.display_name, action)


def inspect_selected(hub: ModManagerHub) -> None:
    folder: Optional[CatalogFolderInfo] = hub.catalog_table.get_selected_folder()
    if folder is not None:
        if folder.pack_id is None:
            return
        target_dir: Path = hub.mod_manager.mods_dir / folder.pack_id
    else:
        selected_id: Optional[str] = hub._get_selected_folder()
        if selected_id is None:
            return
        resolved = resolve_mod_path(hub.mod_manager.mods_dir, selected_id)
        if resolved.mod_dir is None or not resolved.mod_dir.exists():
            QMessageBox.warning(
                hub, "Mod Not Found", f"Could not find folder for '{selected_id}'."
            )
            return
        target_dir = (
            (hub.mod_manager.mods_dir / resolved.pack_id)
            if resolved.pack_id
            else resolved.mod_dir
        )

    dialog = ModInspectorDialog(target_dir, hub)
    DiscordRPCManager.get().push_context(
        "mod_manager_hub:inspect",
        details="Managing Mods",
        state=f"Inspecting {target_dir.name}",
        widget=dialog,
    )
    try:
        dialog.exec()
    finally:
        DiscordRPCManager.get().pop_context("mod_manager_hub:inspect")


def create_mod(hub: ModManagerHub) -> None:
    dialog = ModCreationDialog(hub.mod_manager.mods_dir, hub)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    result: int = dialog.exec()
    if result == QDialog.DialogCode.Accepted:
        refresh_hub_after_change(hub)
        if dialog.is_pack_creation:
            QMessageBox.information(
                hub,
                "Modpack Created",
                f"Modpack bundle '{dialog.new_mod_folder}' was successfully created.\n\n"
                "You can now add entities, items, or structures into this modpack by selecting "
                "'Add Object into Existing Modpack' in the Mod Creator.",
            )
        else:
            hub._select_folder(dialog.new_mod_folder)
            hub._open_editor(dialog.new_mod_folder)
    try:
        dialog.deleteLater()
    except Exception:
        pass


def import_zip(hub: ModManagerHub) -> None:
    file_path, _ = QFileDialog.getOpenFileName(
        hub,
        "Import Mod or Modpack Package",
        dir="",
        filter="Zip Archives (*.zip);;All Files (*.*)",
    )
    if not file_path:
        return

    ext_res = extract_mod_or_pack_from_zip(Path(file_path), hub.mod_manager.mods_dir)
    if not ext_res.success:
        QMessageBox.critical(hub, "Import Failed", ext_res.message)
        return
    QMessageBox.information(hub, "Import Successful", ext_res.message)
    refresh_hub_after_change(hub)


def _resolve_export_target(hub: ModManagerHub) -> Optional[_ExportTarget]:
    folder: Optional[CatalogFolderInfo] = hub.catalog_table.get_selected_folder()
    if folder is not None:
        if folder.pack_id is None:
            return None
        return _ExportTarget(hub.mod_manager.mods_dir / folder.pack_id, folder.pack_id)

    selected_id: Optional[str] = hub._get_selected_folder()
    if selected_id is None:
        return None
    resolved = resolve_mod_path(hub.mod_manager.mods_dir, selected_id)
    if resolved.mod_dir is None or not resolved.mod_dir.exists():
        QMessageBox.warning(
            hub, "Mod Not Found", f"Could not find folder for '{selected_id}'."
        )
        return None

    default_name: str = selected_id.replace(":", "_").replace("/", "_").replace("\\", "_")
    if not resolved.pack_id:
        return _ExportTarget(resolved.mod_dir, default_name)

    msg_box = QMessageBox(hub)
    msg_box.setWindowTitle("Export Modpack Option")
    msg_box.setText(
        f"'{selected_id}' belongs to modpack '{resolved.pack_id}'.\n"
        "What would you like to export?"
    )
    msg_box.addButton("Export Entity Only", QMessageBox.ButtonRole.ActionRole)
    export_pack_btn: QPushButton = msg_box.addButton(
        "Export Entire Pack", QMessageBox.ButtonRole.AcceptRole
    )
    cancel_btn: QPushButton = msg_box.addButton(
        "Cancel", QMessageBox.ButtonRole.RejectRole
    )
    msg_box.exec()

    clicked: QAbstractButton = msg_box.clickedButton()
    if clicked == cancel_btn:
        return None
    if clicked == export_pack_btn:
        return _ExportTarget(hub.mod_manager.mods_dir / resolved.pack_id, resolved.pack_id)
    return _ExportTarget(resolved.mod_dir, resolved.mod_dir.name)


def export_selected(hub: ModManagerHub) -> None:
    target: Optional[_ExportTarget] = _resolve_export_target(hub)
    if target is None:
        return

    save_path, _ = QFileDialog.getSaveFileName(
        hub,
        "Export Mod / Pack (.zip)",
        dir=f"{target.default_name}.zip",
        filter="Zip Archives (*.zip);;All Files (*.*)",
    )
    if not save_path:
        return

    exp_res = export_mod_or_pack_to_zip(target.target_dir, Path(save_path))
    if exp_res.success:
        QMessageBox.information(hub, "Export Successful", exp_res.message)
    else:
        QMessageBox.critical(hub, "Export Failed", exp_res.message)


def _reload_after_mod_transfer(
    hub: ModManagerHub, old_mod_id: str, new_mod_id: Optional[str]
) -> None:
    refresh_hub_after_change(hub, select_mod_id=new_mod_id)
    editor = hub.editor_window
    if (
        new_mod_id is not None
        and editor is not None
        and editor.isVisible()
        and editor._current_loaded_mod == old_mod_id
    ):
        editor.load_mod(new_mod_id)


def add_to_pack(hub: ModManagerHub) -> None:
    entry: Optional[ModEntryInfo] = hub.catalog_table.get_selected_entry()
    if entry is None:
        return
    packs = hub.mod_manager.get_available_packs()
    candidates = [
        (pid, pack)
        for pid, pack in sorted(packs.items(), key=lambda kv: kv[1].name.lower())
        if pid != entry.pack_id
    ]
    if not candidates:
        QMessageBox.information(
            hub,
            "No Modpacks Available",
            "Create a modpack first before adding mods to one.",
        )
        return

    labels: list[str] = [f"{pack.name} ({pid})" for pid, pack in candidates]
    chosen_label, ok = QInputDialog.getItem(
        hub,
        "Add to Modpack" if entry.pack_id is None else "Move to Modpack",
        f"Select destination modpack for '{entry.display_name}':",
        labels,
        current=0,
        editable=False,
    )
    if not ok or not chosen_label:
        return

    target_pack_id: str = candidates[labels.index(chosen_label)][0]
    result = add_mod_to_pack(hub.mod_manager.mods_dir, entry.mod_id, target_pack_id)
    if not result.success:
        QMessageBox.critical(hub, "Transfer Failed", result.message)
        return
    _reload_after_mod_transfer(hub, entry.mod_id, result.new_mod_id)


def remove_from_pack(hub: ModManagerHub) -> None:
    entry: Optional[ModEntryInfo] = hub.catalog_table.get_selected_entry()
    if entry is None or not entry.pack_id:
        return

    folder_name: str = entry.folder_path.name
    dest_dir: Path = hub.mod_manager.mods_dir / folder_name
    if dest_dir.exists():
        alt_name, ok = QInputDialog.getText(
            hub,
            "Folder Name Already Exists",
            f"A standalone mod folder named '{folder_name}' already exists.\n"
            "Enter a different folder name:",
            text=f"{folder_name}_standalone",
        )
        if not ok or not alt_name.strip():
            return
        folder_name = alt_name.strip()

    result = remove_mod_from_pack(
        hub.mod_manager.mods_dir, entry.mod_id, target_folder_name=folder_name
    )
    if not result.success:
        QMessageBox.critical(hub, "Transfer Failed", result.message)
        return
    _reload_after_mod_transfer(hub, entry.mod_id, result.new_mod_id)


def delete_pack_folder(hub: ModManagerHub, folder: CatalogFolderInfo) -> None:
    if folder.pack_id is None:
        return
    target_dir: Path = folder.folder_path or (hub.mod_manager.mods_dir / folder.pack_id)
    confirm: QMessageBox.StandardButton = QMessageBox.question(
        hub,
        "Confirm Delete Entire Pack",
        "Are you sure you want to permanently delete the entire modpack folder "
        f"'{folder.name}' ({folder.pack_id})?\nAll contained entities will be removed.",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
    )
    if confirm != QMessageBox.StandardButton.Yes:
        return

    result = delete_mod_or_pack(hub.mod_manager.mods_dir, target_dir)
    if not result.success:
        QMessageBox.critical(hub, "Error", result.message)
        return

    _close_editor_if_matching(hub, pack_id=folder.pack_id)
    cur_pack = hub.catalog_table.get_current_pack_folder()
    if cur_pack is not None and cur_pack.pack_id == folder.pack_id:
        hub.catalog_table.exit_folder()
    refresh_hub_after_change(hub)


def _resolve_pack_member_delete_target(
    hub: ModManagerHub, selected_id: str, resolved_path: Path, pack_id: str
) -> Optional[_DeleteTarget]:
    msg_box = QMessageBox(hub)
    msg_box.setWindowTitle("Confirm Deletion")
    msg_box.setText(
        f"'{selected_id}' is part of modpack '{pack_id}'.\n"
        "What would you like to delete?"
    )
    msg_box.addButton("Delete Entity Only", QMessageBox.ButtonRole.ActionRole)
    del_pack_btn: QPushButton = msg_box.addButton(
        "Delete Entire Pack", QMessageBox.ButtonRole.DestructiveRole
    )
    cancel_btn: QPushButton = msg_box.addButton(
        "Cancel", QMessageBox.ButtonRole.RejectRole
    )
    msg_box.exec()

    clicked: QAbstractButton = msg_box.clickedButton()
    if clicked == cancel_btn:
        return None

    pack_obj = hub.mod_manager.get_available_packs().get(pack_id)
    pack_dir: Path = (
        pack_obj.folder_path if pack_obj is not None else (hub.mod_manager.mods_dir / pack_id)
    )
    if clicked != del_pack_btn:
        return _DeleteTarget(
            target_dir=resolved_path,
            parent_pack_dir=pack_dir,
            deleted_pack_id=None,
        )

    confirm = QMessageBox.question(
        hub,
        "Confirm Delete Entire Pack",
        "Are you sure you want to permanently delete the entire modpack folder "
        f"'{pack_id}'?\nAll contained entities will be removed.",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
    )
    if confirm != QMessageBox.StandardButton.Yes:
        return None
    return _DeleteTarget(
        target_dir=pack_dir,
        parent_pack_dir=None,
        deleted_pack_id=pack_id,
    )


def delete_selected(hub: ModManagerHub) -> None:
    folder: Optional[CatalogFolderInfo] = hub.catalog_table.get_selected_folder()
    if folder is not None:
        delete_pack_folder(hub, folder)
        return

    selected_id: Optional[str] = hub._get_selected_folder()
    if selected_id is None:
        return
    resolved = resolve_mod_path(hub.mod_manager.mods_dir, selected_id)
    if resolved.mod_dir is None or not resolved.mod_dir.exists():
        QMessageBox.warning(
            hub, "Mod Not Found", f"Could not find folder for '{selected_id}'."
        )
        return

    target: Optional[_DeleteTarget]
    if resolved.pack_id:
        target = _resolve_pack_member_delete_target(
            hub, selected_id, resolved.mod_dir, resolved.pack_id
        )
    else:
        reply: QMessageBox.StandardButton = QMessageBox.question(
            hub,
            "Confirm Deletion",
            f"Are you sure you want to permanently delete the '{selected_id}' "
            "mod?\n\nThis action cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        target = _DeleteTarget(
            target_dir=resolved.mod_dir,
            parent_pack_dir=None,
            deleted_pack_id=None,
        )

    if target is None:
        return

    result = delete_mod_or_pack(
        hub.mod_manager.mods_dir,
        target.target_dir,
        parent_pack_dir=target.parent_pack_dir,
    )
    if not result.success:
        QMessageBox.critical(hub, "Error", result.message)
        return

    _close_editor_if_matching(hub, mod_id=selected_id, pack_id=target.deleted_pack_id)
    if target.deleted_pack_id:
        cur_pack = hub.catalog_table.get_current_pack_folder()
        if cur_pack is not None and cur_pack.pack_id == target.deleted_pack_id:
            hub.catalog_table.exit_folder()
    refresh_hub_after_change(hub)


def open_selected_folder(hub: ModManagerHub) -> None:
    folder: Optional[CatalogFolderInfo] = hub.catalog_table.get_selected_folder()
    if folder is not None:
        if folder.pack_id is None:
            return
        target_dir: Path = hub.mod_manager.mods_dir / folder.pack_id
    else:
        selected_folder: Optional[str] = hub._get_selected_folder()
        if selected_folder is None:
            return
        resolved_path = resolve_mod_path(
            hub.mod_manager.mods_dir, selected_folder
        ).mod_dir
        target_dir = (
            resolved_path
            if resolved_path is not None
            else (hub.mod_manager.mods_dir / selected_folder)
        )
    if target_dir.exists():
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target_dir.resolve())))


def open_mods_folder(hub: ModManagerHub) -> None:
    target_dir: Path = hub.mod_manager.mods_dir
    if target_dir.exists():
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target_dir.resolve())))


def open_folder_in_code(hub: ModManagerHub, target_dir: Path) -> None:
    ok, msg = open_folder_in_vscode(target_dir)
    if not ok:
        QMessageBox.warning(hub, "VS Code Not Found", msg)


def open_selected_in_vscode(hub: ModManagerHub) -> None:
    folder: Optional[CatalogFolderInfo] = hub.catalog_table.get_selected_folder()
    if folder is not None:
        if folder.pack_id is not None:
            target_dir: Path = (
                folder.folder_path or (hub.mod_manager.mods_dir / folder.pack_id)
            )
        else:
            target_dir = hub.mod_manager.mods_dir
        open_folder_in_code(hub, target_dir)
        return

    entry: Optional[ModEntryInfo] = hub.catalog_table.get_selected_entry()
    if entry is not None:
        open_folder_in_code(hub, entry.folder_path)
        return

    open_folder_in_code(hub, hub.mod_manager.mods_dir)


def open_mods_workspace_in_vscode(hub: ModManagerHub) -> None:
    open_folder_in_code(hub, hub.mod_manager.mods_dir)


def _reload_editor_pack_controller(hub: ModManagerHub) -> None:
    editor = hub.editor_window
    if editor is not None and editor.isVisible():
        editor.modpack_controller_panel.load_data()


def create_pack_controller(hub: ModManagerHub, pack_dir: Path, pack_name: str) -> None:
    result = create_pack_script(pack_dir, pack_name=pack_name)
    if not result.success:
        QMessageBox.warning(hub, "Modpack Controller", result.message)
        return
    refresh_hub_after_change(hub)
    _reload_editor_pack_controller(hub)
    if result.script_path is None:
        return
    reply = QMessageBox.question(
        hub,
        "Controller Created",
        f"Created '{result.script_path.name}' for '{pack_name}'.\n\n"
        "Open it in your editor now?",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
    )
    if reply == QMessageBox.StandardButton.Yes:
        workspace_dir: Path = (
            pack_dir
            if (pack_dir / "pyproject.toml").is_file()
            else hub.mod_manager.mods_dir
        )
        open_script_in_editor(workspace_dir, result.script_path)


def open_pack_controller(hub: ModManagerHub, pack_dir: Path) -> None:
    script_path: Path = get_pack_script_path(pack_dir)
    if not script_path.is_file():
        QMessageBox.warning(
            hub, "Modpack Controller", f"'{script_path.name}' does not exist."
        )
        return
    workspace_dir: Path = (
        pack_dir
        if (pack_dir / "pyproject.toml").is_file()
        else hub.mod_manager.mods_dir
    )
    open_script_in_editor(workspace_dir, script_path)


def remove_pack_controller(hub: ModManagerHub, pack_dir: Path, pack_name: str) -> None:
    script_path: Path = get_pack_script_path(pack_dir)
    if not script_path.is_file():
        return
    confirm = QMessageBox.question(
        hub,
        "Remove Pack Controller",
        f"Are you sure you want to delete '{script_path.name}' from '{pack_name}'?",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
    )
    if confirm != QMessageBox.StandardButton.Yes:
        return
    result = remove_pack_script(pack_dir)
    if not result.success:
        QMessageBox.warning(hub, "Modpack Controller", result.message)
        return
    refresh_hub_after_change(hub)
    _reload_editor_pack_controller(hub)


def _reload_editor_if_upgraded(
    hub: ModManagerHub,
    *,
    upgraded_ids: set[str],
    pack_id: Optional[str] = None,
) -> None:
    editor = hub.editor_window
    if editor is None or not editor.isVisible():
        return
    cur_mod: Optional[str] = editor._current_loaded_mod
    if not cur_mod:
        return
    if cur_mod in upgraded_ids or (pack_id and cur_mod.startswith(f"{pack_id}:")):
        editor.load_mod(cur_mod)


def force_upgrade_pack_folder(hub: ModManagerHub, folder: CatalogFolderInfo) -> None:
    """Force-upgrades every sub-mod config in the given modpack folder."""
    if folder.pack_id is None:
        return
    app_ver: str = get_app_version()
    confirm = QMessageBox.question(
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
    _reload_editor_if_upgraded(hub, upgraded_ids=upgraded_ids, pack_id=folder.pack_id)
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
    _reload_editor_if_upgraded(hub, upgraded_ids={entry.mod_id})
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
        children = entries_by_pack.get(pid, [])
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
    upgraded_ids = {item.target_id for item in result.upgraded}
    _reload_editor_if_upgraded(hub, upgraded_ids=upgraded_ids)
    if result.success:
        QMessageBox.information(hub, "Force Upgrade Complete", result.message)
    else:
        QMessageBox.warning(hub, "Force Upgrade Completed with Errors", result.message)


def open_collections_dialog(hub: ModManagerHub) -> None:
    """Opens the Mod Collections manager dialog."""
    dialog = ModCollectionsDialog(
        hub.mod_manager, main_menu=hub.main_menu, parent=hub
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


def enable_all_mods(hub: ModManagerHub) -> None:
    """Clears all user-disabled modpacks and mods, prompting restart if scripts exist."""
    settings_mgr = SettingsManager.get()
    disabled_packs: list[str] = list(settings_mgr.settings.disabled_packs)
    disabled_mods: list[str] = list(settings_mgr.settings.disabled_mods)
    if not disabled_packs and not disabled_mods:
        QMessageBox.information(
            hub,
            "Already Enabled",
            "All installed mods and modpacks are already enabled.",
        )
        return

    confirm = QMessageBox.question(
        hub,
        "Enable All Mods",
        f"Re-enable {len(disabled_packs)} disabled modpack(s) and "
        f"{len(disabled_mods)} disabled mod(s)?",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
    )
    if confirm != QMessageBox.StandardButton.Yes:
        return

    settings_mgr.update_settings(disabled_packs=[], disabled_mods=[])
    hub.mod_manager.invalidate_mod_list_cache()
    refresh_hub_after_change(hub)

    needs_restart: bool = False
    for pid in disabled_packs:
        if has_pack_script(hub.mod_manager.mods_dir / pid):
            needs_restart = True
            break
    if not needs_restart:
        for mid in disabled_mods:
            resolved = resolve_mod_path(hub.mod_manager.mods_dir, mid)
            if (
                resolved.mod_dir is not None and
                resolve_behavior_script_path(resolved.mod_dir) is not None
            ):
                needs_restart = True
                break

    if needs_restart:
        _prompt_restart_for_toggle(hub, "all mods", "enabling")


def disable_all_mods(hub: ModManagerHub) -> None:
    """Disables all currently enabled modpacks and standalone mods."""
    settings_mgr = SettingsManager.get()
    packs = hub.mod_manager.get_available_packs(include_disabled=True)
    entries = hub.mod_manager.get_detailed_mod_list(
        force_refresh=True, include_disabled=True
    )
    enabled_packs: list[str] = [
        pid for pid in packs if not settings_mgr.is_pack_disabled(pid)
    ]
    enabled_standalone: list[str] = [
        e.mod_id
        for e in entries
        if e.pack_id is None and not settings_mgr.is_mod_disabled(e.mod_id)
    ]
    if not enabled_packs and not enabled_standalone:
        QMessageBox.information(
            hub,
            "Already Disabled",
            "All installed mods and modpacks are already disabled.",
        )
        return

    confirm = QMessageBox.question(
        hub,
        "Disable All Mods",
        f"Disable {len(enabled_packs)} modpack(s) and "
        f"{len(enabled_standalone)} standalone mod(s)?",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
    )
    if confirm != QMessageBox.StandardButton.Yes:
        return

    new_disabled_packs: list[str] = sorted(
        set(settings_mgr.settings.disabled_packs) | set(enabled_packs)
    )
    new_disabled_mods: list[str] = sorted(
        set(settings_mgr.settings.disabled_mods) | set(enabled_standalone)
    )
    settings_mgr.update_settings(
        disabled_packs=new_disabled_packs,
        disabled_mods=new_disabled_mods,
    )
    hub.mod_manager.invalidate_mod_list_cache()
    refresh_hub_after_change(hub)

    needs_restart: bool = False
    for pid in enabled_packs:
        pack_dir: Path = hub.mod_manager.mods_dir / pid
        if (
            has_pack_script(pack_dir) or
            ModPackRegistry.is_pack_loaded(pid) or
            _has_active_instances(hub, pack_id=pid)
        ):
            needs_restart = True
            break
    if not needs_restart:
        entries_by_id = {e.mod_id: e for e in entries}
        for mid in enabled_standalone:
            entry: Optional[ModEntryInfo] = entries_by_id.get(mid)
            if (
                (
                    entry is not None and
                    resolve_behavior_script_path(entry.folder_path) is not None
                ) or _has_active_instances(hub, mod_id=mid)
            ):
                needs_restart = True
                break

    if needs_restart:
        _prompt_restart_for_toggle(hub, "all mods", "disabling")
