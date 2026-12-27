"""Inspect/audit, File Explorer, and VS Code workspace launcher actions."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMessageBox

from ....core.discord_rpc import DiscordRPCManager
from ....core.mod_manager import resolve_mod_path
from ....utils import open_folder_in_vscode
from ...mod_inspector import ModInspectorDialog

if TYPE_CHECKING:
    from pathlib import Path
    from ....core.mod_manager import ModEntryInfo
    from ...mod_catalog import CatalogFolderInfo
    from ..hub import ModManagerHub


def inspect_selected(hub: ModManagerHub) -> None:
    """Opens the Mod Inspector and AST security audit dialog for the selection."""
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


def open_selected_folder(hub: ModManagerHub) -> None:
    """Opens the selected modpack or mod folder in the system file manager."""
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
            resolved_path if resolved_path is not None
            else (hub.mod_manager.mods_dir / selected_folder)
        )
    if target_dir.exists():
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target_dir.resolve())))


def open_mods_folder(hub: ModManagerHub) -> None:
    """Opens the root mods directory in the system file manager."""
    target_dir: Path = hub.mod_manager.mods_dir
    if target_dir.exists():
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target_dir.resolve())))


def open_folder_in_code(hub: ModManagerHub, target_dir: Path) -> None:
    """Opens `target_dir` in VS Code or displays a warning if unavailable."""
    ok, msg = open_folder_in_vscode(target_dir)
    if not ok:
        QMessageBox.warning(hub, "VS Code Not Found", msg)


def open_selected_in_vscode(hub: ModManagerHub) -> None:
    """Opens the selected mod/pack folder (or root mods dir) in VS Code."""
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
    """Opens the root mods workspace directory in VS Code."""
    open_folder_in_code(hub, hub.mod_manager.mods_dir)
