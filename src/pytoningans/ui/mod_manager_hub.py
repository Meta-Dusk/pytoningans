from __future__ import annotations

import json
from pathlib import Path
from typing import Optional, TYPE_CHECKING

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QLabel, QMessageBox, QDialog, QFileDialog, QFrame,
    QInputDialog, QMenu,
)
from PySide6.QtCore import Qt, Signal, QUrl, QPoint
from PySide6.QtGui import QGuiApplication, QDesktopServices, QPixmap

from ..core.discord_rpc import DiscordRPCManager
from ..core.mod_manager import (
    ModManager,
    ModPackRegistry,
    add_mod_to_pack,
    delete_mod_or_pack,
    export_mod_or_pack_to_zip,
    extract_mod_or_pack_from_zip,
    remove_mod_from_pack,
    resolve_mod_path,
)
from ..utils import get_main_icon

from ..ui.title_bar import CustomTitleBar
from ..ui.mod_catalog import (
    CatalogFolderInfo,
    ModCatalogTableWidget,
    clear_mod_preview_cache,
    load_folder_preview_pixmap,
    load_mod_preview_pixmap,
)
from ..ui.mod_creation_dialog import ModCreationDialog
from ..ui.mod_editor import ModEditorWindow
from ..ui.mod_editor.components import CustomSizeGrip
from ..ui.mod_inspector import ModInspectorDialog

if TYPE_CHECKING:
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QScreen, QResizeEvent, QCloseEvent
    from PySide6.QtWidgets import QAbstractButton, QLineEdit
    from .main_menu import MainMenu


# TODO: Refactor the ModManagerHub to be more modular!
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
        self.setMinimumSize(760, 480)
        
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0); main_layout.setSpacing(0)
        
        self.title_bar = CustomTitleBar(self, "Mod Manager Hub")
        main_layout.addWidget(self.title_bar)
        
        content_widget = QWidget()
        content_layout = QHBoxLayout(content_widget)
        content_layout.setContentsMargins(16, 16, 16, 16); content_layout.setSpacing(16)
        
        # --- Left Column: Switch Hint + Search and Catalogue List ---
        left_column = QWidget()
        left_layout = QVBoxLayout(left_column)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(6)

        self.switch_hint_label = QLabel(
            "Select a mod below and click Edit (or double-click) to switch in Mod Editor."
        )
        self.switch_hint_label.setWordWrap(True)
        self.switch_hint_label.setObjectName("SwitchHintText")
        self.switch_hint_label.hide()
        left_layout.addWidget(self.switch_hint_label)

        self.catalog_table = ModCatalogTableWidget(self)
        self.catalog_table.selection_changed.connect(self._on_selection_changed)
        self.catalog_table.mod_activated.connect(lambda _mod_id: self._on_edit_clicked())
        self.catalog_table.refresh_requested.connect(self._on_refresh_clicked)
        self.catalog_table.item_context_menu_requested.connect(self._on_catalog_context_menu)
        left_layout.addWidget(self.catalog_table, stretch=1)
        content_layout.addWidget(left_column, stretch=1)
        
        # --- Right Column: Preview Card + Actions ---
        right_panel = QWidget()
        right_panel.setFixedWidth(240)
        btn_layout = QVBoxLayout(right_panel)
        btn_layout.setContentsMargins(0, 0, 0, 0)
        btn_layout.setSpacing(8)

        # Compact Selection Preview Card
        self.preview_card = QFrame()
        self.preview_card.setObjectName("ActionRow")
        prev_layout = QVBoxLayout(self.preview_card)
        prev_layout.setContentsMargins(10, 10, 10, 10)
        prev_layout.setSpacing(6)

        prev_top = QHBoxLayout()
        prev_top.setSpacing(8)
        self.preview_thumb = QLabel("—")
        self.preview_thumb.setFixedSize(48, 48)
        self.preview_thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_thumb.setStyleSheet(
            "background-color: #181825; border: 1px solid #313244; "
            "border-radius: 5px; color: #6c7086;"
        )
        prev_top.addWidget(self.preview_thumb)

        prev_text_col = QVBoxLayout()
        prev_text_col.setContentsMargins(0, 0, 0, 0)
        prev_text_col.setSpacing(2)
        self.preview_name_lbl = QLabel("No selection")
        self.preview_name_lbl.setWordWrap(True)
        self.preview_name_lbl.setStyleSheet("font-weight: bold;")
        self.preview_meta_lbl = QLabel("")
        self.preview_meta_lbl.setObjectName("HelperText")
        self.preview_meta_lbl.setWordWrap(True)
        prev_text_col.addWidget(self.preview_name_lbl)
        prev_text_col.addWidget(self.preview_meta_lbl)
        prev_top.addLayout(prev_text_col, stretch=1)
        prev_layout.addLayout(prev_top)

        self.preview_detail_lbl = QLabel("")
        self.preview_detail_lbl.setObjectName("HelperText")
        self.preview_detail_lbl.setWordWrap(True)
        self.preview_detail_lbl.hide()
        prev_layout.addWidget(self.preview_detail_lbl)

        btn_layout.addWidget(self.preview_card)
        
        selected_header = QLabel("Selected:")
        selected_header.setObjectName("SectionHeader")
        btn_layout.addWidget(selected_header)

        self.edit_btn = QPushButton("Edit Selected")
        self.edit_btn.setToolTip("Open selected mod in Mod Editor (or open folder)")
        self.edit_btn.setEnabled(False)
        self.edit_btn.clicked.connect(self._on_edit_clicked)
        btn_layout.addWidget(self.edit_btn)

        self.rename_btn = QPushButton("Rename Selected")
        self.rename_btn.setToolTip("Rename the selected mod or modpack")
        self.rename_btn.setEnabled(False)
        self.rename_btn.clicked.connect(self._on_rename_clicked)
        btn_layout.addWidget(self.rename_btn)

        self.delete_btn = QPushButton("Delete Selected")
        self.delete_btn.setObjectName("DangerBtn")
        self.delete_btn.setToolTip("Permanently remove selected mod or modpack")
        self.delete_btn.setEnabled(False)
        self.delete_btn.clicked.connect(self._on_delete_clicked)
        btn_layout.addWidget(self.delete_btn)

        library_header = QLabel("Library:")
        library_header.setObjectName("SectionHeader")
        btn_layout.addWidget(library_header)
        
        self.browser_btn = QPushButton("Browse Online Mods")
        self.browser_btn.setToolTip("Explore, install, and rate community mods and modpacks")
        self.browser_btn.setObjectName("PrimaryBtn")
        self.browser_btn.clicked.connect(self.main_menu.open_browser)
        btn_layout.addWidget(self.browser_btn)

        self.create_btn = QPushButton("Create New Mod")
        self.create_btn.setToolTip("Create a new custom entity, item, or structure mod")
        self.create_btn.clicked.connect(self._on_create_clicked)
        btn_layout.addWidget(self.create_btn)

        self.import_zip_btn = QPushButton("Import (.zip)")
        self.import_zip_btn.setToolTip("Safely extract and install a mod or modpack .zip package")
        self.import_zip_btn.clicked.connect(self._on_import_clicked)
        btn_layout.addWidget(self.import_zip_btn)
        
        self.open_mods_folder_btn = QPushButton("Open Mods Folder")
        self.open_mods_folder_btn.setToolTip("Open the mods folder in File Explorer")
        self.open_mods_folder_btn.clicked.connect(self._on_open_mods_folder_clicked)
        btn_layout.addWidget(self.open_mods_folder_btn)

        context_hint = QLabel("Right-click an item for Inspect, Export, and Folder options.")
        context_hint.setObjectName("HelperText")
        context_hint.setWordWrap(True)
        btn_layout.addWidget(context_hint)
        
        btn_layout.addStretch()
        content_layout.addWidget(right_panel, stretch=0)
        
        main_layout.addWidget(content_widget)
        
        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)

        target_w: int = max(1020, self.sizeHint().width())
        target_h: int = max(580, self.sizeHint().height())
        screen: Optional[QScreen] = QGuiApplication.primaryScreen()
        if screen is not None:
            avail_geom: QRect = screen.availableGeometry()
            target_w = min(target_w, int(avail_geom.width() * 0.9))
            target_h = min(target_h, int(avail_geom.height() * 0.9))
        self.resize(target_w, target_h)
        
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

    def _refresh_list(self, *, force_refresh: bool = False) -> None:
        """Reloads mods into the catalog list, preserving sort and selection."""
        self.catalog_table.populate(
            self.mod_manager.get_detailed_mod_list(force_refresh=force_refresh),
            packs=self.mod_manager.get_available_packs(),
        )

        self._on_selection_changed()

    def _on_refresh_clicked(self) -> None:
        clear_mod_preview_cache()
        self._refresh_list(force_refresh=True)
        self.mods_updated.emit()

    def _update_preview_card(self) -> None:
        folder: Optional[CatalogFolderInfo] = self.catalog_table.get_selected_folder()
        if folder is not None:
            pix = load_folder_preview_pixmap(folder, size=42)
            if not pix.isNull():
                self.preview_thumb.setText("")
                self.preview_thumb.setPixmap(pix)
            else:
                self.preview_thumb.setPixmap(QPixmap())
                self.preview_thumb.setText("📁" if folder.is_standalone else "📦")

            self.preview_name_lbl.setText(folder.name)
            meta_parts: list[str] = [
                f"{len(folder.entries)} {'mod' if len(folder.entries) == 1 else 'mods'}"
            ]
            if folder.version:
                meta_parts.append(f"v{folder.version}")
            if not folder.is_standalone:
                meta_parts.append(
                    f"App v{folder.app_version}" if folder.app_version else "Legacy"
                )
            if folder.author:
                meta_parts.append(f"by {folder.author}")
            self.preview_meta_lbl.setText(" • ".join(meta_parts))

            details: list[str] = []
            if folder.is_outdated and folder.outdated_reason:
                details.append(f"⚠ {folder.outdated_reason}")
            if folder.description.strip():
                details.append(folder.description.strip())
            if folder.tags:
                details.append("Tags: " + ", ".join(folder.tags[:6]))
            if details:
                self.preview_detail_lbl.setText("\n".join(details))
                self.preview_detail_lbl.show()
            else:
                self.preview_detail_lbl.hide()
            return

        entry = self.catalog_table.get_selected_entry()
        if entry is None:
            self.preview_thumb.setPixmap(QPixmap())
            self.preview_thumb.setText("—")
            self.preview_name_lbl.setText("No selection")
            self.preview_meta_lbl.setText("")
            self.preview_detail_lbl.hide()
            return

        pix = load_mod_preview_pixmap(entry, size=42)
        if not pix.isNull():
            self.preview_thumb.setText("")
            self.preview_thumb.setPixmap(pix)
        else:
            self.preview_thumb.setPixmap(QPixmap())
            self.preview_thumb.setText("?")

        self.preview_name_lbl.setText(entry.display_name)
        pack_label = f"\"{entry.pack_name}\"" if entry.pack_name else "(Standalone)"
        ver_label = f"v{entry.app_version}" if entry.app_version else f"Legacy (cfg v{entry.config_version})"
        self.preview_meta_lbl.setText(
            f"{pack_label} {entry.entity_type.capitalize()} • {ver_label}"
        )
        detail_lines: list[str] = []
        if entry.is_outdated and entry.outdated_reason:
            detail_lines.append(f"⚠ {entry.outdated_reason}")
        if entry.tags:
            detail_lines.append("Tags: " + ", ".join(entry.tags[:8]))
        if detail_lines:
            self.preview_detail_lbl.setText("\n".join(detail_lines))
            self.preview_detail_lbl.show()
        else:
            self.preview_detail_lbl.hide()

    def _on_selection_changed(self) -> None:
        self._update_preview_card()
        folder: Optional[CatalogFolderInfo] = self.catalog_table.get_selected_folder()
        if folder is not None:
            is_pack = folder.pack_id is not None
            self.edit_btn.setText("Open Pack" if is_pack else "Open Standalone")
            self.edit_btn.setEnabled(True)
            self.rename_btn.setEnabled(is_pack)
            self.delete_btn.setText("Delete Pack" if is_pack else "Delete Selected")
            self.delete_btn.setEnabled(is_pack)
            return

        self.edit_btn.setText("Edit Selected")
        self.delete_btn.setText("Delete Selected")
        has_selection: bool = self._get_selected_folder() is not None
        self.edit_btn.setEnabled(has_selection)
        self.rename_btn.setEnabled(has_selection)
        self.delete_btn.setEnabled(has_selection)

    def _build_catalog_context_menu(self) -> QMenu:
        menu = QMenu(self)
        folder: Optional[CatalogFolderInfo] = self.catalog_table.get_selected_folder()
        if folder is not None:
            if folder.pack_id is not None:
                open_act = menu.addAction("Open Pack")
                open_act.triggered.connect(
                    lambda: self.catalog_table.enter_folder(folder.folder_key)
                )
                rename_act = menu.addAction("Rename Pack...")
                rename_act.triggered.connect(self._on_rename_clicked)
                menu.addSeparator()
                inspect_act = menu.addAction("Inspect and Audit Pack")
                inspect_act.triggered.connect(self._on_inspect_clicked)
                export_act = menu.addAction("Export Pack (.zip)...")
                export_act.triggered.connect(self._on_export_clicked)
                folder_act = menu.addAction("Open Pack Folder")
                folder_act.triggered.connect(self._on_open_folder_clicked)
                menu.addSeparator()
                del_act = menu.addAction("Delete Pack...")
                del_act.triggered.connect(self._on_delete_clicked)
            else:
                open_act = menu.addAction("Open Standalone Mods")
                open_act.triggered.connect(
                    lambda: self.catalog_table.enter_folder(folder.folder_key)
                )
                mods_dir_act = menu.addAction("Open Mods Folder")
                mods_dir_act.triggered.connect(self._on_open_mods_folder_clicked)
            return menu

        entry = self.catalog_table.get_selected_entry()
        if entry is not None:
            edit_act = menu.addAction("Edit in Mod Editor")
            edit_act.triggered.connect(self._on_edit_clicked)
            rename_act = menu.addAction("Rename Mod...")
            rename_act.triggered.connect(self._on_rename_clicked)
            menu.addSeparator()
            if entry.pack_id:
                rem_pack_act = menu.addAction("Remove from Modpack (Make Standalone)")
                rem_pack_act.triggered.connect(self._on_remove_from_pack_clicked)
                available_packs = self.mod_manager.get_available_packs()
                if len(available_packs) >= 2:
                    move_pack_act = menu.addAction("Move to Another Modpack...")
                    move_pack_act.triggered.connect(self._on_add_to_pack_clicked)
            else:
                add_pack_act = menu.addAction("Add to Modpack...")
                add_pack_act.triggered.connect(self._on_add_to_pack_clicked)
            menu.addSeparator()
            inspect_act = menu.addAction("Inspect and Audit")
            inspect_act.triggered.connect(self._on_inspect_clicked)
            export_act = menu.addAction("Export (.zip)...")
            export_act.triggered.connect(self._on_export_clicked)
            folder_act = menu.addAction("Open Folder")
            folder_act.triggered.connect(self._on_open_folder_clicked)
            menu.addSeparator()
            del_act = menu.addAction("Delete Mod...")
            del_act.triggered.connect(self._on_delete_clicked)
            return menu

        create_act = menu.addAction("Create New Mod")
        create_act.triggered.connect(self._on_create_clicked)
        import_act = menu.addAction("Import (.zip)...")
        import_act.triggered.connect(self._on_import_clicked)
        refresh_act = menu.addAction("Refresh Mod List")
        refresh_act.triggered.connect(self._on_refresh_clicked)
        mods_dir_act = menu.addAction("Open Mods Folder")
        mods_dir_act.triggered.connect(self._on_open_mods_folder_clicked)
        cur_pack: Optional[CatalogFolderInfo] = self.catalog_table.get_current_pack_folder()
        if cur_pack is not None:
            menu.addSeparator()
            del_cur_pack_act = menu.addAction(f"Delete Pack '{cur_pack.name}'...")
            del_cur_pack_act.triggered.connect(lambda: self._on_delete_pack_folder(cur_pack))
        return menu

    def _on_catalog_context_menu(self, global_pos: QPoint) -> None:
        menu = self._build_catalog_context_menu()
        menu.exec(global_pos)

    def _on_rename_clicked(self) -> None:
        folder: Optional[CatalogFolderInfo] = self.catalog_table.get_selected_folder()
        if folder is not None:
            if folder.pack_id is None:
                return
            new_name, ok = QInputDialog.getText(
                self, "Rename Modpack", "New modpack display name:", text=folder.name
            )
            cleaned = new_name.strip()
            if not ok or not cleaned or cleaned == folder.name:
                return
            manifest_path: Path = self.mod_manager.mods_dir / folder.pack_id / "pack.json"
            try:
                data = (
                    json.loads(manifest_path.read_text(encoding="utf-8"))
                    if manifest_path.is_file()
                    else {"id": folder.pack_id}
                )
                data["name"] = cleaned
                manifest_path.write_text(json.dumps(data, indent=4), encoding="utf-8")
                ModPackRegistry.clear()
                self.mod_manager.invalidate_mod_list_cache()
                clear_mod_preview_cache()
                self._refresh_list(force_refresh=True)
                self.mods_updated.emit()
            except Exception as e:
                QMessageBox.critical(self, "Rename Failed", f"Could not rename modpack: {e}")
            return

        entry = self.catalog_table.get_selected_entry()
        if entry is None:
            return
        new_name, ok = QInputDialog.getText(
            self, "Rename Mod", "New mod display name:", text=entry.display_name
        )
        cleaned = new_name.strip()
        if not ok or not cleaned or cleaned == entry.display_name:
            return
        cfg_path: Path = entry.folder_path / "config.json"
        try:
            data = (
                json.loads(cfg_path.read_text(encoding="utf-8"))
                if cfg_path.is_file()
                else {}
            )
            data["name"] = cleaned
            cfg_path.write_text(json.dumps(data, indent=4), encoding="utf-8")
            self.mod_manager.invalidate_mod_list_cache()
            clear_mod_preview_cache()
            self._refresh_list(force_refresh=True)
            self._select_folder(entry.mod_id)
            self.mods_updated.emit()
        except Exception as e:
            QMessageBox.critical(self, "Rename Failed", f"Could not rename mod: {e}")

    def _on_inspect_clicked(self) -> None:
        folder: Optional[CatalogFolderInfo] = self.catalog_table.get_selected_folder()
        if folder is not None:
            if folder.pack_id is None:
                return
            target_dir: Path = self.mod_manager.mods_dir / folder.pack_id
        else:
            selected_id: Optional[str] = self._get_selected_folder()
            if selected_id is None:
                return

            resolved = resolve_mod_path(self.mod_manager.mods_dir, selected_id)
            resolved_path, pack_id = resolved.mod_dir, resolved.pack_id
            if resolved_path is None or not resolved_path.exists():
                QMessageBox.warning(
                    self, "Mod Not Found", f"Could not find folder for '{selected_id}'."
                )
                return

            target_dir = (self.mod_manager.mods_dir / pack_id) if pack_id else resolved_path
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
            clear_mod_preview_cache()
            self._refresh_list(force_refresh=True)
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
        folder: Optional[CatalogFolderInfo] = self.catalog_table.get_selected_folder()
        if folder is not None:
            self.catalog_table.enter_folder(folder.folder_key)
            return
        selected_folder: Optional[str] = self._get_selected_folder()
        if selected_folder is None: return
        self._open_editor(selected_folder)

    def _on_editor_destroyed(self) -> None:
        self.editor_window = None

    def _focus_hub_for_mod_switch(self) -> None:
        self.switch_hint_label.show()
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()
        search_input: QLineEdit = self.catalog_table.search_input
        search_input.setFocus()

    def _open_editor(self, mod_folder: str) -> None:
        self.switch_hint_label.hide()
        if self.editor_window is None or not self.editor_window.isVisible():
            self.editor_window = ModEditorWindow(
                self.mod_manager,
                initial_mod=mod_folder,
                on_request_switch_mod=self._focus_hub_for_mod_switch,
            )
            self.editor_window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            self.editor_window.destroyed.connect(self._on_editor_destroyed)
            self.editor_window.mods_updated.connect(self._on_editor_saved)
            self.editor_window.show()
        else:
            self.editor_window.load_mod(mod_folder)
            if self.editor_window.isMinimized():
                self.editor_window.showNormal()
            self.editor_window.raise_()
            self.editor_window.activateWindow()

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

        ext_res = extract_mod_or_pack_from_zip(
            Path(file_path), self.mod_manager.mods_dir
        )
        if ext_res.success:
            QMessageBox.information(self, "Import Successful", ext_res.message)
            clear_mod_preview_cache()
            self._refresh_list(force_refresh=True)
            self.mods_updated.emit()
        else:
            QMessageBox.critical(self, "Import Failed", ext_res.message)

    def _on_export_clicked(self) -> None:
        folder: Optional[CatalogFolderInfo] = self.catalog_table.get_selected_folder()
        if folder is not None:
            if folder.pack_id is None:
                return
            target_dir_to_export: Path = self.mod_manager.mods_dir / folder.pack_id
            default_name: str = folder.pack_id
        else:
            selected_id: Optional[str] = self._get_selected_folder()
            if selected_id is None:
                return

            resolved = resolve_mod_path(self.mod_manager.mods_dir, selected_id)
            resolved_path, pack_id = resolved.mod_dir, resolved.pack_id
            if resolved_path is None or not resolved_path.exists():
                QMessageBox.warning(
                    self, "Mod Not Found", f"Could not find folder for '{selected_id}'."
                )
                return

            target_dir_to_export = resolved_path
            default_name = selected_id.replace(":", "_").replace("/", "_").replace("\\", "_")

            if pack_id:
                msg_box = QMessageBox(self)
                msg_box.setWindowTitle("Export Modpack Option")
                msg_box.setText(
                    f"'{selected_id}' belongs to modpack '{pack_id}'.\n"
                    "What would you like to export?"
                )
                msg_box.addButton(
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

        exp_res = export_mod_or_pack_to_zip(
            target_dir_to_export, Path(save_path)
        )
        if exp_res.success:
            QMessageBox.information(self, "Export Successful", exp_res.message)
        else:
            QMessageBox.critical(self, "Export Failed", exp_res.message)

    def _reload_after_mod_transfer(
        self, old_mod_id: str, new_mod_id: Optional[str]
    ) -> None:
        clear_mod_preview_cache()
        self._refresh_list(force_refresh=True)
        if new_mod_id is not None:
            self._select_folder(new_mod_id)
            if (
                self.editor_window is not None and
                self.editor_window.isVisible() and
                self.editor_window._current_loaded_mod == old_mod_id
            ):
                self.editor_window.load_mod(new_mod_id)
        self.mods_updated.emit()

    def _on_add_to_pack_clicked(self) -> None:
        entry = self.catalog_table.get_selected_entry()
        if entry is None:
            return
        packs = self.mod_manager.get_available_packs()
        candidates = [
            (pid, pack)
            for pid, pack in sorted(packs.items(), key=lambda kv: kv[1].name.lower())
            if pid != entry.pack_id
        ]
        if not candidates:
            QMessageBox.information(
                self,
                "No Modpacks Available",
                "Create a modpack first before adding mods to one.",
            )
            return

        labels: list[str] = [f"{pack.name} ({pid})" for pid, pack in candidates]
        chosen_label, ok = QInputDialog.getItem(
            self,
            "Add to Modpack" if entry.pack_id is None else "Move to Modpack",
            f"Select destination modpack for '{entry.display_name}':",
            labels,
            current=0,
            editable=False,
        )
        if not ok or not chosen_label:
            return
        target_pack_id: str = candidates[labels.index(chosen_label)][0]
        result = add_mod_to_pack(
            self.mod_manager.mods_dir, entry.mod_id, target_pack_id
        )
        if result.success:
            self._reload_after_mod_transfer(entry.mod_id, result.new_mod_id)
        else:
            QMessageBox.critical(self, "Transfer Failed", result.message)

    def _on_remove_from_pack_clicked(self) -> None:
        entry = self.catalog_table.get_selected_entry()
        if entry is None or not entry.pack_id:
            return
        folder_name: Optional[str] = entry.folder_path.name
        dest_dir: Path = self.mod_manager.mods_dir / folder_name
        if dest_dir.exists():
            alt_name, ok = QInputDialog.getText(
                self,
                "Folder Name Already Exists",
                f"A standalone mod folder named '{folder_name}' already exists.\n"
                "Enter a different folder name:",
                text=f"{folder_name}_standalone",
            )
            if not ok or not alt_name.strip():
                return
            folder_name = alt_name.strip()

        result = remove_mod_from_pack(
            self.mod_manager.mods_dir, entry.mod_id, target_folder_name=folder_name
        )
        if result.success:
            self._reload_after_mod_transfer(entry.mod_id, result.new_mod_id)
        else:
            QMessageBox.critical(self, "Transfer Failed", result.message)

    def _on_delete_pack_folder(self, folder: CatalogFolderInfo) -> None:
        if folder.pack_id is None:
            return
        target_dir: Path = folder.folder_path or (self.mod_manager.mods_dir / folder.pack_id)
        confirm: QMessageBox.StandardButton = QMessageBox.question(
            self,
            "Confirm Delete Entire Pack",
            "Are you sure you want to permanently delete the entire modpack folder "
            f"'{folder.name}' ({folder.pack_id})?\nAll contained entities will be removed.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        result = delete_mod_or_pack(self.mod_manager.mods_dir, target_dir)
        if not result.success:
            QMessageBox.critical(self, "Error", result.message)
            return
        if (
            self.editor_window is not None and
            self.editor_window.isVisible() and
            self.editor_window._current_loaded_mod and
            self.editor_window._current_loaded_mod.startswith(f"{folder.pack_id}:")
        ):
            self.editor_window.close()
        cur_pack = self.catalog_table.get_current_pack_folder()
        if cur_pack is not None and cur_pack.pack_id == folder.pack_id:
            self.catalog_table.exit_folder()
        clear_mod_preview_cache()
        self._refresh_list(force_refresh=True)
        self.mods_updated.emit()

    def _on_delete_clicked(self) -> None:
        folder: Optional[CatalogFolderInfo] = self.catalog_table.get_selected_folder()
        if folder is not None:
            self._on_delete_pack_folder(folder)
            return

        selected_id: Optional[str] = self._get_selected_folder()
        if selected_id is None:
            return

        resolved = resolve_mod_path(self.mod_manager.mods_dir, selected_id)
        resolved_path, pack_id = resolved.mod_dir, resolved.pack_id
        if resolved_path is None or not resolved_path.exists():
            QMessageBox.warning(
                self, "Mod Not Found",
                f"Could not find folder for '{selected_id}'."
            )
            return

        parent_pack_dir: Optional[Path] = None
        deleted_pack_id: Optional[str] = None
        target_dir: Path
        if pack_id:
            msg_box = QMessageBox(self)
            msg_box.setWindowTitle("Confirm Deletion")
            msg_box.setText(
                f"'{selected_id}' is part of modpack '{pack_id}'.\n"
                "What would you like to delete?"
            )
            msg_box.addButton(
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
                pack_obj = self.mod_manager.get_available_packs().get(pack_id)
                target_dir = (
                    pack_obj.folder_path
                    if pack_obj is not None
                    else (self.mod_manager.mods_dir / pack_id)
                )
                confirm = QMessageBox.question(
                    self,
                    "Confirm Delete Entire Pack",
                    "Are you sure you want to permanently delete the entire modpack folder "
                    f"'{pack_id}'?\nAll contained entities will be removed.",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                )
                if confirm != QMessageBox.StandardButton.Yes:
                    return
                deleted_pack_id = pack_id
            else:
                target_dir = resolved_path
                pack_obj = self.mod_manager.get_available_packs().get(pack_id)
                parent_pack_dir = (
                    pack_obj.folder_path
                    if pack_obj is not None
                    else (self.mod_manager.mods_dir / pack_id)
                )
        else:
            reply: QMessageBox.StandardButton = QMessageBox.question(
                self,
                "Confirm Deletion",
                f"Are you sure you want to permanently delete the '{selected_id}' "
                "mod?\n\nThis action cannot be undone.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
            target_dir = resolved_path

        result = delete_mod_or_pack(
            self.mod_manager.mods_dir, target_dir, parent_pack_dir=parent_pack_dir
        )
        if not result.success:
            QMessageBox.critical(self, "Error", result.message)
            return

        if self.editor_window is not None and self.editor_window.isVisible():
            cur_ed_mod = self.editor_window._current_loaded_mod
            if cur_ed_mod == selected_id or (
                deleted_pack_id and cur_ed_mod and cur_ed_mod.startswith(f"{deleted_pack_id}:")
            ):
                self.editor_window.close()
        if deleted_pack_id:
            cur_pack = self.catalog_table.get_current_pack_folder()
            if cur_pack is not None and cur_pack.pack_id == deleted_pack_id:
                self.catalog_table.exit_folder()

        clear_mod_preview_cache()
        self._refresh_list(force_refresh=True)
        self.mods_updated.emit()

    def _on_open_folder_clicked(self) -> None:
        folder: Optional[CatalogFolderInfo] = self.catalog_table.get_selected_folder()
        if folder is not None:
            if folder.pack_id is None:
                return
            target_dir: Path = self.mod_manager.mods_dir / folder.pack_id
        else:
            selected_folder: Optional[str] = self._get_selected_folder()
            if selected_folder is None: return
            
            resolved_path = resolve_mod_path(
                self.mod_manager.mods_dir, selected_folder
            ).mod_dir
            target_dir = (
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
        clear_mod_preview_cache()
        self._refresh_list(force_refresh=True)
        if selected_folder is not None:
            self._select_folder(selected_folder)
        self.mods_updated.emit()
