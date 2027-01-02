"""Rename, create, enable/disable, bulk toggle, and delete actions for Hub."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QInputDialog, QMessageBox

from ....core.audio import AudioManager, SystemSound
from ....core.mod_manager import (
    ModPackRegistry,
    delete_mod_or_pack,
    has_pack_script,
    resolve_mod_path,
)
from ....core.mod_manager.script_imports import resolve_behavior_script_path
from ....core.settings import SettingsManager
from ...mod_creation_dialog import ModCreationDialog
from .common import (
    close_editor_if_matching,
    has_active_instances,
    prompt_restart_for_toggle,
    refresh_hub_after_change,
)

if TYPE_CHECKING:
    from PySide6.QtWidgets import QAbstractButton, QPushButton
    from ....core.mod_manager import ModEntryInfo, ModPack
    from ...mod_catalog import CatalogFolderInfo
    from ..hub import ModManagerHub


@dataclass(frozen=True, slots=True, kw_only=True)
class _DeleteTarget:
    target_dir: Path
    parent_pack_dir: Optional[Path]
    deleted_pack_id: Optional[str]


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
        AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)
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
        AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)
        refresh_hub_after_change(hub, select_mod_id=entry.mod_id)
    except Exception as e:
        QMessageBox.critical(hub, "Rename Failed", f"Could not rename mod: {e}")


def rename_selected(hub: ModManagerHub) -> None:
    """Renames the currently selected modpack or mod entry."""
    folder: Optional[CatalogFolderInfo] = hub.catalog_table.get_selected_folder()
    if folder is not None:
        _rename_pack(hub, folder)
        return
    entry: Optional[ModEntryInfo] = hub.catalog_table.get_selected_entry()
    if entry is not None:
        _rename_mod(hub, entry)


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
    if not settings_mgr.set_pack_disabled(folder.pack_id, new_disabled):
        return

    pack_dir: Path = folder.folder_path or (hub.mod_manager.mods_dir / folder.pack_id)
    needs_restart: bool = (
        has_pack_script(pack_dir)
        or ModPackRegistry.is_pack_loaded(folder.pack_id)
        or has_active_instances(hub, pack_id=folder.pack_id)
    )
    hub.mod_manager.invalidate_mod_list_cache()
    refresh_hub_after_change(hub)
    if needs_restart:
        action: str = "disabling" if new_disabled else "enabling"
        prompt_restart_for_toggle(hub, folder.name, action)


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
        AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)
        refresh_hub_after_change(hub, select_mod_id=entry.mod_id)
        prompt_restart_for_toggle(hub, pack_label, "enabling")
        return

    new_disabled: bool = not entry.is_disabled
    if not settings_mgr.set_mod_disabled(entry.mod_id, new_disabled):
        return

    has_behavior: bool = resolve_behavior_script_path(entry.folder_path) is not None
    needs_restart: bool = (
        has_behavior or has_active_instances(hub, mod_id=entry.mod_id)
    )
    hub.mod_manager.invalidate_mod_list_cache()
    refresh_hub_after_change(hub, select_mod_id=entry.mod_id)
    if needs_restart:
        action: str = "disabling" if new_disabled else "enabling"
        prompt_restart_for_toggle(hub, entry.display_name, action)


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
        prompt_restart_for_toggle(hub, "all mods", "enabling")


def disable_all_mods(hub: ModManagerHub) -> None:
    """Disables all currently enabled modpacks and standalone mods."""
    settings_mgr = SettingsManager.get()
    packs: dict[str, ModPack] = hub.mod_manager.get_available_packs(include_disabled=True)
    entries: list[ModEntryInfo] = hub.mod_manager.get_detailed_mod_list(
        force_refresh=True, include_disabled=True
    )
    enabled_packs: list[str] = [
        pid for pid in packs if not settings_mgr.is_pack_disabled(pid)
    ]
    enabled_standalone: list[str] = [
        e.mod_id for e in entries
        if e.pack_id is None and not settings_mgr.is_mod_disabled(e.mod_id)
    ]
    if not enabled_packs and not enabled_standalone:
        QMessageBox.information(
            hub,
            "Already Disabled",
            "All installed mods and modpacks are already disabled.",
        )
        return

    confirm: QMessageBox.StandardButton = QMessageBox.question(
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
            has_active_instances(hub, pack_id=pid)
        ):
            needs_restart = True
            break
    if not needs_restart:
        entries_by_id: dict[str, ModEntryInfo] = {e.mod_id: e for e in entries}
        for mid in enabled_standalone:
            entry: Optional[ModEntryInfo] = entries_by_id.get(mid)
            if (
                (
                    entry is not None and
                    resolve_behavior_script_path(entry.folder_path) is not None
                ) or
                has_active_instances(hub, mod_id=mid)
            ):
                needs_restart = True
                break

    if needs_restart:
        prompt_restart_for_toggle(hub, "all mods", "disabling")


def create_mod(hub: ModManagerHub) -> None:
    """Opens the ModCreationDialog to scaffold a new mod or modpack."""
    dialog = ModCreationDialog(hub.mod_manager.mods_dir, hub)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    result: int = dialog.exec()
    if result == QDialog.DialogCode.Accepted:
        AudioManager.get().play_ui_action(SystemSound.ACTION_CREATE)
        refresh_hub_after_change(hub)
        if dialog.is_pack_creation:
            from ....core.api.modpack import ModPackType, get_pack_type_display

            pack_type: ModPackType = getattr(
                dialog, "created_pack_type", ModPackType.CONTENT
            )
            type_label: str = get_pack_type_display(pack_type)
            if pack_type == ModPackType.CONTENT:
                detail_msg: str = (
                    "You can now add entities, items, or structures into this modpack "
                    "by selecting 'Add Object into Existing Modpack' in the Mod Creator."
                )
            else:
                detail_msg = (
                    "Right-click this pack in the Hub (or select it and click "
                    "'Open Pack Script') to customize its pack.py controller."
                )
            QMessageBox.information(
                hub,
                f"{type_label} Created",
                f"{type_label} '{dialog.new_mod_folder}' was successfully created.\n\n"
                f"{detail_msg}",
            )
        else:
            hub._select_folder(dialog.new_mod_folder)
            hub._open_editor(dialog.new_mod_folder)
    try:
        dialog.deleteLater()
    except Exception:
        pass


def delete_pack_folder(hub: ModManagerHub, folder: CatalogFolderInfo) -> None:
    """Confirms and permanently deletes a modpack folder and all contained entities."""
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

    close_editor_if_matching(hub, pack_id=folder.pack_id)
    cur_pack: Optional[CatalogFolderInfo] = hub.catalog_table.get_current_pack_folder()
    if cur_pack is not None and cur_pack.pack_id == folder.pack_id:
        hub.catalog_table.exit_folder()
    AudioManager.get().play_ui_action(SystemSound.ACTION_DELETE)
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

    pack_obj: Optional[ModPack] = hub.mod_manager.get_available_packs().get(pack_id)
    pack_dir: Path = (
        pack_obj.folder_path if pack_obj is not None
        else (hub.mod_manager.mods_dir / pack_id)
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
    """Confirms and deletes the currently selected modpack or mod entry."""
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

    close_editor_if_matching(hub, mod_id=selected_id, pack_id=target.deleted_pack_id)
    if target.deleted_pack_id:
        cur_pack: Optional[CatalogFolderInfo] = (
            hub.catalog_table.get_current_pack_folder()
        )
        if cur_pack is not None and cur_pack.pack_id == target.deleted_pack_id:
            hub.catalog_table.exit_folder()
    AudioManager.get().play_ui_action(SystemSound.ACTION_DELETE)
    refresh_hub_after_change(hub)
