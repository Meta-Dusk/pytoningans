from __future__ import annotations

from typing import TYPE_CHECKING, Optional
from PySide6.QtWidgets import QFormLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout

from ....core.audio import AudioManager, SystemSound
from ....core.mod_manager import (
    create_pack_script,
    get_pack_script_path,
    has_pack_script,
    remove_pack_script,
)
from ..components import CollapsibleSection
from ....utils import open_script_in_editor
from .base_panel import BasePanel

if TYPE_CHECKING:
    from pathlib import Path
    from ..controller import ModEditorController


class ModPackControllerPanel(BasePanel):
    """Manages a modpack's shared controller script (`pack.py`) inside the Mod Editor."""

    def __init__(self, controller: ModEditorController) -> None:
        super().__init__(controller)
        self._build_ui()
        self._connect_signals()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.section = CollapsibleSection("Modpack Controller")
        form = QFormLayout()

        self.pack_status_label = QLabel("")
        self.pack_status_label.setObjectName("HelperText")
        self.pack_status_label.setWordWrap(True)

        self.add_btn = QPushButton("Create Pack Controller")
        self.edit_btn = QPushButton("Open in VS Code")
        self.delete_btn = QPushButton("Delete Pack Controller")

        form.addRow(self.pack_status_label)
        form.addWidget(self.add_btn)
        form.addWidget(self.edit_btn)
        form.addWidget(self.delete_btn)

        self.section.content_layout.addLayout(form)
        layout.addWidget(self.section)

    def _connect_signals(self) -> None:
        self.add_btn.clicked.connect(self._create_script)
        self.edit_btn.clicked.connect(self._open_script)
        self.delete_btn.clicked.connect(self._delete_script)

    def _get_pack_dir(self) -> Optional[Path]:
        mm = self.controller.manager
        if not mm.pack_id:
            return None
        if mm.pack is not None:
            return mm.pack.folder_path
        return mm.mods_dir / mm.pack_id

    def load_data(self) -> None:
        pack_dir: Optional[Path] = self._get_pack_dir()
        if pack_dir is None:
            self.hide()
            return

        self.show()
        script_path: Path = get_pack_script_path(pack_dir)
        exists: bool = has_pack_script(pack_dir)
        pack_name: str = (
            self.controller.manager.pack.name
            if self.controller.manager.pack is not None
            else (self.controller.manager.pack_id or pack_dir.name)
        )
        status_text: str = (
            f"Pack: {pack_name}\nController: {script_path.name} (present)"
            if exists
            else f"Pack: {pack_name}\nController: {script_path.name} (not created)"
        )
        self.pack_status_label.setText(status_text)
        self.add_btn.setEnabled(not exists)
        self.edit_btn.setEnabled(exists)
        self.delete_btn.setEnabled(exists)

    def _create_script(self) -> None:
        pack_dir: Optional[Path] = self._get_pack_dir()
        if pack_dir is None:
            return
        pack_name: Optional[str] = (
            self.controller.manager.pack.name
            if self.controller.manager.pack is not None
            else None
        )
        result = create_pack_script(pack_dir, pack_name=pack_name)
        if not result.success:
            QMessageBox.warning(self, "Modpack Controller", result.message)
        else:
            AudioManager.get().play_ui_action(SystemSound.ACTION_CREATE)
        self.load_data()

    def _open_script(self) -> None:
        pack_dir: Optional[Path] = self._get_pack_dir()
        if pack_dir is None:
            return
        script_path: Path = get_pack_script_path(pack_dir)
        if not script_path.is_file():
            self._create_script()
            if not script_path.is_file():
                return
        open_script_in_editor(self.controller.manager.mods_dir, script_path)

    def _delete_script(self) -> None:
        pack_dir: Optional[Path] = self._get_pack_dir()
        if pack_dir is None:
            return
        script_path: Path = get_pack_script_path(pack_dir)
        if not script_path.is_file():
            self.load_data()
            return
        confirm = QMessageBox.question(
            self,
            "Delete Pack Controller",
            f"Are you sure you want to delete '{script_path.name}' from '{pack_dir.name}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        result = remove_pack_script(pack_dir)
        if not result.success:
            QMessageBox.warning(self, "Modpack Controller", result.message)
        else:
            AudioManager.get().play_ui_action(SystemSound.ACTION_DELETE)
        self.load_data()
