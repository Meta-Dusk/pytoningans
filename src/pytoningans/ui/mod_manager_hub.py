from __future__ import annotations

import shutil
from pathlib import Path
from typing import Optional, TYPE_CHECKING

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QLabel, QMessageBox, QDialog, QFileDialog
)
from PySide6.QtCore import Qt, Signal, QUrl
from PySide6.QtGui import QGuiApplication, QDesktopServices

from ..core.discord_rpc import DiscordRPCManager
from ..core.mod_manager import (
    ModManager, extract_mod_or_pack_from_zip, export_mod_or_pack_to_zip, resolve_mod_path,
)
from ..utils import get_main_icon

from ..ui.title_bar import CustomTitleBar
from ..ui.mod_catalog_table import ModCatalogTableWidget
from ..ui.mod_creation_dialog import ModCreationDialog
from ..ui.mod_editor import ModEditorWindow
from ..ui.mod_editor.components import CustomSizeGrip
from ..ui.mod_inspector import ModInspectorDialog

if TYPE_CHECKING:
    from PySide6.QtCore import QRect, QModelIndex
    from PySide6.QtGui import QScreen, QResizeEvent, QCloseEvent
    from PySide6.QtWidgets import QAbstractButton
    from .main_menu import MainMenu


class ModManagerHub(QWidget):
    mods_updated = Signal()
    
    def __init__(self, main_menu: MainMenu) -> None:
        super().__init__(
            windowTitle="Mod Manager Hub", windowIcon=get_main_icon()
        )
        self.main_menu: MainMenu = main_menu
        self.mod_manager: ModManager = main_menu.manager.mod_manager
        self.editor_window: Optional[ModEditorWindow] = None
        
        self._setup_ui()
        self._refresh_list()
        DiscordRPCManager.get().push_context(
            "mod_manager_hub",
            details="Managing Mods",
            state="Viewing Mod List",
            widget=self,
        )

    def _setup_ui(self) -> None:
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(880, 480); self.setMinimumSize(600, 340)
        
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0); main_layout.setSpacing(0)
        
        self.title_bar = CustomTitleBar(self, "Mod Manager Hub")
        main_layout.addWidget(self.title_bar)
        
        content_widget = QWidget()
        content_layout = QHBoxLayout(content_widget)
        content_layout.setContentsMargins(16, 16, 16, 16); content_layout.setSpacing(16)
        
        # --- Left Column: Search and Table ---
        self.catalog_table = ModCatalogTableWidget(self)
        self.catalog_table.selection_changed.connect(self._on_selection_changed)
        self.catalog_table.mod_activated.connect(lambda _mod_id: self._on_edit_clicked())
        content_layout.addWidget(self.catalog_table, stretch=3)
        
        # --- Right Column: Actions ---
        btn_layout = QVBoxLayout()
        btn_layout.setSpacing(8)
        
        actions_header = QLabel("Actions:")
        actions_header.setObjectName("SectionHeader")
        btn_layout.addWidget(actions_header)
        
        self.browser_btn = QPushButton("Browse Online Mods")
        self.browser_btn.setToolTip("Explore, install, and rate community mods and modpacks")
        self.browser_btn.setStyleSheet("background-color: #3b82f6; color: white; font-weight: bold;")
        self.browser_btn.clicked.connect(self.main_menu.open_browser)
        btn_layout.addWidget(self.browser_btn)

        self.create_btn = QPushButton("Create New Mod")
        self.create_btn.setToolTip("Create a new custom entity, item, or structure mod")
        self.create_btn.clicked.connect(self._on_create_clicked)
        btn_layout.addWidget(self.create_btn)
        
        self.edit_btn = QPushButton("Edit Selected")
        self.edit_btn.setToolTip("Open selected mod in Mod Editor")
        self.edit_btn.setEnabled(False)
        self.edit_btn.clicked.connect(self._on_edit_clicked)
        btn_layout.addWidget(self.edit_btn)

        self.inspect_btn = QPushButton("Inspect and Audit")
        self.inspect_btn.setToolTip("Inspect package files, view source code, and run AST security audit")
        self.inspect_btn.setEnabled(False)
        self.inspect_btn.clicked.connect(self._on_inspect_clicked)
        btn_layout.addWidget(self.inspect_btn)

        self.import_zip_btn = QPushButton("Import (.zip)")
        self.import_zip_btn.setToolTip("Safely extract and install a mod or modpack .zip package")
        self.import_zip_btn.clicked.connect(self._on_import_clicked)
        btn_layout.addWidget(self.import_zip_btn)

        self.export_zip_btn = QPushButton("Export (.zip)")
        self.export_zip_btn.setToolTip("Package and export the selected mod or modpack to a .zip archive")
        self.export_zip_btn.setEnabled(False)
        self.export_zip_btn.clicked.connect(self._on_export_clicked)
        btn_layout.addWidget(self.export_zip_btn)
        
        self.open_folder_btn = QPushButton("Open Folder")
        self.open_folder_btn.setToolTip("Open mod folder in File Explorer")
        self.open_folder_btn.setEnabled(False)
        self.open_folder_btn.clicked.connect(self._on_open_folder_clicked)
        btn_layout.addWidget(self.open_folder_btn)
        
        self.open_mods_folder_btn = QPushButton("Open Mods Folder")
        self.open_mods_folder_btn.setToolTip("Open the mods folder in File Explorer")
        self.open_mods_folder_btn.clicked.connect(self._on_open_mods_folder_clicked)
        btn_layout.addWidget(self.open_mods_folder_btn)
        
        self.delete_btn = QPushButton("Delete Selected")
        self.delete_btn.setObjectName("DangerBtn")
        self.delete_btn.setToolTip("Permanently remove selected mod folder")
        self.delete_btn.setEnabled(False)
        self.delete_btn.clicked.connect(self._on_delete_clicked)
        btn_layout.addWidget(self.delete_btn)
        
        btn_layout.addStretch()
        content_layout.addLayout(btn_layout, stretch=1)
        
        main_layout.addWidget(content_widget)
        
        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)
        
        self._center_window()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height()
        )

    def _center_window(self) -> None:
        screen: QScreen = QGuiApplication.primaryScreen()
        if not screen: return
        
        screen_geom: QRect = screen.availableGeometry()
        window_geom: QRect = self.frameGeometry()
        window_geom.moveCenter(screen_geom.center())
        self.move(window_geom.topLeft())

    def _get_selected_folder(self) -> Optional[str]:
        """Returns the folder or mod_id associated with the currently selected row."""
        return self.catalog_table.get_selected_mod_id()

    def _select_folder(self, folder: str) -> None:
        """Selects the row matching the specified folder / mod_id."""
        self.catalog_table.select_mod_id(folder)

    def _refresh_list(self) -> None:
        """Reloads mods from disk into the 4-column table, preserving sort and selection."""
        self.catalog_table.populate(self.mod_manager.get_detailed_mod_list())
            
        self._on_selection_changed()

    def _on_selection_changed(self) -> None:
        has_selection: bool = self._get_selected_folder() is not None
        self.edit_btn.setEnabled(has_selection)
        self.inspect_btn.setEnabled(has_selection)
        self.export_zip_btn.setEnabled(has_selection)
        self.open_folder_btn.setEnabled(has_selection)
        self.delete_btn.setEnabled(has_selection)

    def _on_inspect_clicked(self) -> None:
        selected_id: Optional[str] = self._get_selected_folder()
        if selected_id is None:
            return

        resolved_path, pack_id, sub_id = resolve_mod_path(self.mod_manager.mods_dir, selected_id)
        if resolved_path is None or not resolved_path.exists():
            QMessageBox.warning(self, "Mod Not Found", f"Could not find folder for '{selected_id}'.")
            return

        target_dir: Path = (self.mod_manager.mods_dir / pack_id) if pack_id else resolved_path
        dialog = ModInspectorDialog(target_dir, self)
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

    def _on_create_clicked(self) -> None:
        dialog = ModCreationDialog(self.mod_manager.mods_dir, self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        result: int = dialog.exec()
        if result == QDialog.DialogCode.Accepted:
            self._refresh_list()
            self.mods_updated.emit()
            if dialog.is_pack_creation:
                QMessageBox.information(
                    self, "Modpack Created",
                    f"Modpack bundle '{dialog.new_mod_folder}' was successfully created.\n\n"
                    "You can now add entities, items, or structures into this modpack by selecting "
                    "'Add Object into Existing Modpack' in the Mod Creator.",
                )
            else:
                self._select_folder(dialog.new_mod_folder)
                self._open_editor(dialog.new_mod_folder)
        try:
            dialog.deleteLater()
        except Exception:
            pass

    def _on_edit_clicked(self) -> None:
        selected_folder: Optional[str] = self._get_selected_folder()
        if selected_folder is None: return
        self._open_editor(selected_folder)

    def _on_editor_destroyed(self) -> None:
        self.editor_window = None

    def _open_editor(self, mod_folder: str) -> None:
        if self.editor_window is None or not self.editor_window.isVisible():
            self.editor_window = ModEditorWindow(self.mod_manager)
            self.editor_window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            self.editor_window.destroyed.connect(self._on_editor_destroyed)
            self.editor_window.mods_updated.connect(self._on_editor_saved)
            self.editor_window.show()
        else:
            self.editor_window.activateWindow()
            
        idx: int = self.editor_window.mod_combo.findData(mod_folder)
        if idx >= 0:
            self.editor_window.mod_combo.setCurrentIndex(idx)

    def closeEvent(self, event: QCloseEvent) -> None:
        DiscordRPCManager.get().pop_context("mod_manager_hub")
        if self.editor_window is not None:
            self.editor_window.close()
            self.editor_window = None
        super().closeEvent(event)

    def _on_import_clicked(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Import Mod or Modpack Package", dir="",
            filter="Zip Archives (*.zip);;All Files (*.*)"
        )
        if not file_path:
            return

        success, message, _ = extract_mod_or_pack_from_zip(Path(file_path), self.mod_manager.mods_dir)
        if success:
            QMessageBox.information(self, "Import Successful", message)
            self._refresh_list()
            self.mods_updated.emit()
        else:
            QMessageBox.critical(self, "Import Failed", message)

    def _on_export_clicked(self) -> None:
        selected_id: Optional[str] = self._get_selected_folder()
        if selected_id is None:
            return

        resolved_path, pack_id, sub_id = resolve_mod_path(self.mod_manager.mods_dir, selected_id)
        if resolved_path is None or not resolved_path.exists():
            QMessageBox.warning(self, "Mod Not Found", f"Could not find folder for '{selected_id}'.")
            return

        target_dir_to_export: Path = resolved_path
        default_name: str = selected_id.replace(":", "_").replace("/", "_").replace("\\", "_")

        if pack_id:
            msg_box = QMessageBox(self)
            msg_box.setWindowTitle("Export Modpack Option")
            msg_box.setText(f"'{selected_id}' belongs to modpack '{pack_id}'.\nWhat would you like to export?")
            export_entity_btn: QPushButton = msg_box.addButton(
                "Export Entity Only", QMessageBox.ButtonRole.ActionRole
            )
            export_pack_btn: QPushButton = msg_box.addButton(
                "Export Entire Pack", QMessageBox.ButtonRole.AcceptRole
            )
            cancel_btn: QPushButton = msg_box.addButton(
                "Cancel", QMessageBox.ButtonRole.RejectRole
            )
            msg_box.exec()

            clicked: QAbstractButton = msg_box.clickedButton()
            if clicked == cancel_btn:
                return
            elif clicked == export_pack_btn:
                target_dir_to_export = self.mod_manager.mods_dir / pack_id
                default_name = pack_id
            else:
                target_dir_to_export = resolved_path
                default_name = resolved_path.name

        save_path, _ = QFileDialog.getSaveFileName(
            self, "Export Mod / Pack (.zip)",
            dir=f"{default_name}.zip",
            filter="Zip Archives (*.zip);;All Files (*.*)"
        )
        if not save_path:
            return

        success, message, _ = export_mod_or_pack_to_zip(target_dir_to_export, Path(save_path))
        if success:
            QMessageBox.information(self, "Export Successful", message)
        else:
            QMessageBox.critical(self, "Export Failed", message)

    def _on_delete_clicked(self) -> None:
        selected_id: Optional[str] = self._get_selected_folder()
        if selected_id is None:
            return

        resolved_path, pack_id, sub_id = resolve_mod_path(self.mod_manager.mods_dir, selected_id)
        if resolved_path is None or not resolved_path.exists():
            QMessageBox.warning(self, "Mod Not Found", f"Could not find folder for '{selected_id}'.")
            return
        
        target_dir: Path
        if pack_id:
            msg_box = QMessageBox(self)
            msg_box.setWindowTitle("Confirm Deletion")
            msg_box.setText(f"'{selected_id}' is part of modpack '{pack_id}'.\nWhat would you like to delete?")
            del_entity_btn: QPushButton = msg_box.addButton(
                "Delete Entity Only", QMessageBox.ButtonRole.ActionRole
            )
            del_pack_btn: QPushButton = msg_box.addButton(
                "Delete Entire Pack", QMessageBox.ButtonRole.DestructiveRole
            )
            cancel_btn: QPushButton = msg_box.addButton(
                "Cancel", QMessageBox.ButtonRole.RejectRole
            )
            msg_box.exec()

            clicked: QAbstractButton = msg_box.clickedButton()
            if clicked == cancel_btn:
                return
            elif clicked == del_pack_btn:
                target_dir = self.mod_manager.mods_dir / pack_id
                confirm: QMessageBox.StandardButton = QMessageBox.question(
                    self, "Confirm Delete Entire Pack",
                    "Are you sure you want to permanently delete the entire modpack folder "
                    f"'{pack_id}'?\nAll contained entities will be removed.",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                )
                if confirm != QMessageBox.StandardButton.Yes:
                    return
            else:
                target_dir = resolved_path
        else:
            reply: QMessageBox.StandardButton = QMessageBox.question(
                self, "Confirm Deletion",
                f"Are you sure you want to permanently delete the '{selected_id}' "
                "mod?\n\nThis action cannot be undone.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
            target_dir = resolved_path

        try:
            shutil.rmtree(target_dir)
            self._refresh_list()
            self.mods_updated.emit()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to delete: {str(e)}")

    def _on_open_folder_clicked(self) -> None:
        selected_folder: Optional[str] = self._get_selected_folder()
        if selected_folder is None: return
        
        resolved_path, _, _ = resolve_mod_path(self.mod_manager.mods_dir, selected_folder)
        target_dir: Path = (
            resolved_path if resolved_path is not None else
            (self.mod_manager.mods_dir / selected_folder)
        )
        if not target_dir.exists(): return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target_dir.resolve())))
    
    def _on_open_mods_folder_clicked(self) -> None:
        target_dir: Path = self.mod_manager.mods_dir
        if not target_dir.exists(): return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target_dir.resolve())))

    def _on_editor_saved(self) -> None:
        """Refreshes the hub's list when the editor saves, preserving selection."""
        selected_folder: Optional[str] = self._get_selected_folder()
        self._refresh_list()
        if selected_folder is not None:
            self._select_folder(selected_folder)
        self.mods_updated.emit()
