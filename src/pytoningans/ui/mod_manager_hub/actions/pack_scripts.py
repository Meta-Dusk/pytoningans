"""Modpack controller script (pack.py) create, open, and remove actions."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtWidgets import QMessageBox

from ....core.audio import AudioManager, SystemSound
from ....core.mod_manager import (
    create_pack_script,
    get_pack_script_path,
    remove_pack_script,
)
from ....utils import open_script_in_editor
from .common import refresh_hub_after_change

if TYPE_CHECKING:
    from pathlib import Path
    from ..hub import ModManagerHub
    from ...mod_editor import ModEditorWindow


def _reload_editor_pack_controller(hub: ModManagerHub) -> None:
    editor: Optional[ModEditorWindow] = hub.editor_window
    if editor is not None and editor.isVisible():
        editor.modpack_controller_panel.load_data()


def create_pack_controller(hub: ModManagerHub, pack_dir: Path, pack_name: str) -> None:
    """Scaffolds a `pack.py` controller script for the given modpack."""
    result = create_pack_script(pack_dir, pack_name=pack_name)
    if not result.success:
        QMessageBox.warning(hub, "Modpack Controller", result.message)
        return
    refresh_hub_after_change(hub)
    _reload_editor_pack_controller(hub)
    AudioManager.get().play_ui_action(SystemSound.ACTION_CREATE)
    if result.script_path is None:
        return
    reply: QMessageBox.StandardButton = QMessageBox.question(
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
    """Opens an existing modpack controller script (`pack.py`) in the code editor."""
    script_path: Path = get_pack_script_path(pack_dir)
    if not script_path.is_file():
        QMessageBox.warning(
            hub, "Modpack Controller", f"'{script_path.name}' does not exist."
        )
        return
    workspace_dir: Path = (
        pack_dir if (pack_dir / "pyproject.toml").is_file()
        else hub.mod_manager.mods_dir
    )
    open_script_in_editor(workspace_dir, script_path)


def remove_pack_controller(hub: ModManagerHub, pack_dir: Path, pack_name: str) -> None:
    """Confirms and removes a modpack's controller script (`pack.py`)."""
    script_path: Path = get_pack_script_path(pack_dir)
    if not script_path.is_file():
        return
    confirm: QMessageBox.StandardButton = QMessageBox.question(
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
    AudioManager.get().play_ui_action(SystemSound.ACTION_DELETE)
    refresh_hub_after_change(hub)
    _reload_editor_pack_controller(hub)
