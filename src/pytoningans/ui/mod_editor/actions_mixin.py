"""File, publish, sprite-sheet, and Sprite Editor launcher actions for `ModEditorWindow`."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional, cast

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QMessageBox
from shiboken6 import isValid

from ...core.mod_manager import resolve_mod_path
from .resize_dialog import ResizeSpriteDialog

if TYPE_CHECKING:
    from pathlib import Path
    from typing import Any
    from PySide6.QtWidgets import QWidget
    from .controller import ModEditorController
    from .panels import AnimationSubsystem
    from ..sprite_editor import SpriteEditorWindow


class _ModEditorActionsMixin:
    """Provides reload, publish, folder, sprite-sheet, and Sprite Editor actions."""

    if TYPE_CHECKING:
        controller: ModEditorController
        anim_sys: AnimationSubsystem
        _current_loaded_mod: Optional[str]
        _has_unsaved_changes: bool
        sprite_editor_window: Optional[SpriteEditorWindow]
        mods_updated: Any

        def _on_mod_changed(
            self, mod_folder: Optional[str], *, defer_warnings: bool = False
        ) -> bool: ...
        def _save_changes(self, *, show_confirmation: bool = True) -> None: ...

    def _on_reload_clicked(self) -> None:
        mod_folder: Optional[str] = self._current_loaded_mod
        if mod_folder is None:
            return
        parent = cast("QWidget", self)
        reply: QMessageBox.StandardButton = QMessageBox.question(
            parent,
            "Discard Changes",
            "This will wipe all unsaved tweaks (including cropping boundaries)"
            " and reload the last saved config.json.\n\nAre you sure?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._current_loaded_mod = None
            self._on_mod_changed(mod_folder)
            self.anim_sys.crop_check.setChecked(False)

    def _on_publish_clicked(self) -> None:
        mod_folder: Optional[str] = self._current_loaded_mod
        if not mod_folder:
            return
        from ..mod_browser import ModBrowserClient
        from ..mod_browser.components import PublishModDialog

        parent = cast("QWidget", self)
        client = ModBrowserClient(self.controller.manager.mods_dir)
        dlg = PublishModDialog(
            self.controller.manager, client, parent, selected_mod_id=mod_folder
        )
        dlg.exec()

    def _on_open_folder_clicked(self) -> None:
        mod_folder: Optional[str] = self._current_loaded_mod
        if mod_folder is None:
            return
        resolved_path = resolve_mod_path(
            self.controller.manager.mods_dir, mod_folder
        ).mod_dir
        target_dir: Path = (
            resolved_path
            if resolved_path is not None
            else (self.controller.manager.mods_dir / mod_folder)
        )
        if not target_dir.exists():
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target_dir.resolve())))

    def _on_change_sheet_clicked(self) -> None:
        mod_folder: Optional[str] = self._current_loaded_mod
        if mod_folder is None:
            return
        parent = cast("QWidget", self)
        file_path, _ = QFileDialog.getOpenFileName(
            parent, "Select New Sprite Sheet", "", "Images (*.png)"
        )
        if not file_path:
            return
        reply: QMessageBox.StandardButton = QMessageBox.question(
            parent,
            "Confirm Replacement",
            "This will overwrite the current sprite_sheet.png for this mod. Continue?",
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        success, msg = self.controller.replace_sprite_sheet(mod_folder, file_path)
        if success:
            self._current_loaded_mod = None
            self._on_mod_changed(mod_folder)
            QMessageBox.information(
                parent, "Success", "Sprite sheet updated successfully!"
            )
            return
        QMessageBox.warning(
            parent, "Error", f"Failed to replace sprite sheet: {msg}"
        )

    def _on_resize_sheet_clicked(self) -> None:
        mod_folder: Optional[str] = self._current_loaded_mod
        if mod_folder is None:
            return
        parent = cast("QWidget", self)
        info = self.controller.get_sheet_info()
        sw, sh = info.width, info.height
        if sw <= 0 or sh <= 0:
            QMessageBox.warning(
                parent, "No Sprite Sheet", "No sprite sheet image is currently loaded."
            )
            return
        cols, rows = self.controller.get_global_grid()
        is_static: bool = self.controller.manager.is_static
        dlg = ResizeSpriteDialog(sw, sh, cols, rows, is_static, parent)
        if dlg.exec() != ResizeSpriteDialog.DialogCode.Accepted:
            return
        params = dlg.get_values()
        if (params.width, params.height) == (sw, sh):
            return
        if self.controller.resize_sprite_sheet(
            params.width,
            params.height,
            smooth=params.smooth,
            scale_metadata=params.scale_metadata,
        ):
            self._current_loaded_mod = None
            self._on_mod_changed(mod_folder)
            self.mods_updated.emit()
            QMessageBox.information(
                parent,
                "Success",
                f"Resized sprite sheet to {params.width} × {params.height} px!",
            )
        else:
            QMessageBox.warning(parent, "Error", "Failed to resize sprite sheet.")

    def _on_open_sprite_editor_clicked(self) -> None:
        mod_folder: Optional[str] = self._current_loaded_mod
        if mod_folder is None:
            return
        from ..sprite_editor import SpriteEditorWindow

        parent = cast("QWidget", self)
        if self._has_unsaved_changes:
            reply = QMessageBox.question(
                parent,
                "Unsaved Config Changes",
                "You have unsaved Mod Editor changes. Save them before opening the "
                "Sprite Editor so grid updates stay in sync?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.Yes:
                self._save_changes(show_confirmation=False)

        win: Optional[SpriteEditorWindow] = self.sprite_editor_window
        if not isinstance(win, SpriteEditorWindow) or not isValid(win):
            win = SpriteEditorWindow()
            win.sheet_saved.connect(self._on_sprite_editor_saved)
            self.sprite_editor_window = win
        if win.load_mod(self.controller.manager, mod_folder):
            win.show()
            win.raise_()
            win.activateWindow()

    def _on_sprite_editor_saved(self, mod_id: str, _cols: int, _rows: int) -> None:
        if self._current_loaded_mod == mod_id:
            self._current_loaded_mod = None
            self._on_mod_changed(mod_id)
        self.mods_updated.emit()
