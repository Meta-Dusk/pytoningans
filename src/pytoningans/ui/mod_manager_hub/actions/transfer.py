"""Import/export (.zip) and modpack transfer actions for Mod Manager Hub."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

from ....core.mod_manager import (
    add_mod_to_pack,
    export_mod_or_pack_to_zip,
    extract_mod_or_pack_from_zip,
    remove_mod_from_pack,
    resolve_mod_path,
)
from ....utils import run_async_task
from .common import refresh_hub_after_change

if TYPE_CHECKING:
    from PySide6.QtWidgets import QAbstractButton, QPushButton
    from ....core.mod_manager import ModEntryInfo, ModPack
    from ...mod_catalog import CatalogFolderInfo
    from ..hub import ModManagerHub
    from ...mod_editor import ModEditorWindow


@dataclass(frozen=True, slots=True)
class _ExportTarget:
    target_dir: Path
    default_name: str


def import_zip(hub: ModManagerHub) -> None:
    """Safely extracts and imports a mod or modpack .zip archive asynchronously."""
    if hub._zip_transfer_busy:
        return
    file_path, _ = QFileDialog.getOpenFileName(
        hub,
        "Import Mod or Modpack Package",
        dir="",
        filter="Zip Archives (*.zip);;All Files (*.*)",
    )
    if not file_path:
        return

    hub._zip_transfer_busy = True
    orig_text: str = hub.import_zip_btn.text()
    hub.import_zip_btn.setEnabled(False)
    hub.import_zip_btn.setText("Importing...")
    zip_path = Path(file_path)
    mods_dir: Path = hub.mod_manager.mods_dir

    def _on_success(ext_res: Any) -> None:
        if not ext_res.success:
            QMessageBox.critical(hub, "Import Failed", ext_res.message)
            return
        QMessageBox.information(hub, "Import Successful", ext_res.message)
        refresh_hub_after_change(hub)

    def _on_error(exc: Exception) -> None:
        QMessageBox.critical(hub, "Import Failed", f"Failed to import zip: {exc}")

    def _on_finished() -> None:
        hub._zip_transfer_busy = False
        hub.import_zip_btn.setText(orig_text)
        hub.import_zip_btn.setEnabled(True)

    run_async_task(
        lambda: extract_mod_or_pack_from_zip(zip_path, mods_dir),
        on_success=_on_success,
        on_error=_on_error,
        on_finished=_on_finished,
        guard=hub,
    )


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
        return _ExportTarget(
            hub.mod_manager.mods_dir / resolved.pack_id, resolved.pack_id
        )
    return _ExportTarget(resolved.mod_dir, resolved.mod_dir.name)


def export_selected(hub: ModManagerHub) -> None:
    """Exports the selected mod or modpack as a .zip archive asynchronously."""
    if hub._zip_transfer_busy:
        return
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

    hub._zip_transfer_busy = True
    orig_text: str = hub.import_zip_btn.text()
    hub.import_zip_btn.setEnabled(False)
    hub.import_zip_btn.setText("Exporting...")
    target_dir: Path = target.target_dir
    out_path = Path(save_path)

    def _on_success(exp_res: Any) -> None:
        if exp_res.success:
            QMessageBox.information(hub, "Export Successful", exp_res.message)
        else:
            QMessageBox.critical(hub, "Export Failed", exp_res.message)

    def _on_error(exc: Exception) -> None:
        QMessageBox.critical(hub, "Export Failed", f"Failed to export zip: {exc}")

    def _on_finished() -> None:
        hub._zip_transfer_busy = False
        hub.import_zip_btn.setText(orig_text)
        hub.import_zip_btn.setEnabled(True)

    run_async_task(
        lambda: export_mod_or_pack_to_zip(target_dir, out_path),
        on_success=_on_success,
        on_error=_on_error,
        on_finished=_on_finished,
        guard=hub,
    )


def _reload_after_mod_transfer(
    hub: ModManagerHub, old_mod_id: str, new_mod_id: Optional[str]
) -> None:
    refresh_hub_after_change(hub, select_mod_id=new_mod_id)
    editor: Optional[ModEditorWindow] = hub.editor_window
    if editor is not None and editor._current_loaded_mod == old_mod_id:
        if new_mod_id is not None and editor.isVisible():
            editor.load_mod(new_mod_id, force_reload=True)
        else:
            editor.clear_loaded_mod()


def add_to_pack(hub: ModManagerHub) -> None:
    """Adds or moves the selected mod entry into a chosen modpack."""
    entry: Optional[ModEntryInfo] = hub.catalog_table.get_selected_entry()
    if entry is None:
        return
    packs: dict[str, ModPack] = hub.mod_manager.get_available_packs()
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
    """Extracts the selected sub-mod out of its modpack into a standalone mod."""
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
