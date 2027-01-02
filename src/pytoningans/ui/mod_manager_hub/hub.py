from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QStyle, QVBoxLayout, QWidget,
)
from shiboken6 import isValid

from ...core.api.modpack import ModPackType
from ...core.discord_rpc import DiscordRPCManager
from ...core.mod_manager import has_pack_script
from ...utils import get_main_icon
from ..hints import HintSpec, create_section_header_with_hint, set_window_help_topic
from ..loading_screen import StartupLoadingScreen, run_with_loading
from ..mod_catalog import ModCatalogTableWidget, clear_mod_preview_cache
from ..mod_editor.components import CustomSizeGrip
from ..theme import UiIcon, apply_button_icon
from ..title_bar import CustomTitleBar
from ..tutorial import TourId, create_titlebar_tour_button
from . import actions
from .context_menu import build_catalog_context_menu
from .preview_card import ModPreviewCard

if TYPE_CHECKING:
    from pathlib import Path
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtGui import QCloseEvent, QResizeEvent, QScreen
    from PySide6.QtWidgets import QLineEdit, QMenu
    from ...core.mod_manager import ModEntryInfo, ModManager
    from ..main_menu import MainMenu
    from ..mod_catalog import CatalogFolderInfo
    from ..mod_editor import ModEditorWindow
    from ..sprite_editor import SpriteEditorWindow


class ModManagerHub(QWidget):
    mods_updated = Signal()

    def __init__(
        self, main_menu: MainMenu, *, defer_initial_refresh: bool = False
    ) -> None:
        super().__init__(
            windowTitle="Mod Manager Hub", windowIcon=get_main_icon()
        )
        self.main_menu: MainMenu = main_menu
        self.mod_manager: ModManager = main_menu.manager.mod_manager
        self.editor_window: Optional[ModEditorWindow] = None
        self.sprite_editor_window: Optional[SpriteEditorWindow] = None
        self._force_close: bool = False
        self._is_dirty: bool = False
        self._zip_transfer_busy: bool = False

        self._setup_ui()
        if not defer_initial_refresh:
            QTimer.singleShot(0, self._refresh_list)
        DiscordRPCManager.get().push_context(
            "mod_manager_hub",
            details="Managing Mods & Packs",
            state="Organizing Mod Library",
            widget=self,
        )

    def _build_left_column(self) -> QWidget:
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
        return left_column

    def _build_right_panel(self) -> QWidget:
        right_panel = QWidget()
        right_panel.setObjectName("TransparentScrollContent")
        btn_layout = QVBoxLayout(right_panel)
        btn_layout.setContentsMargins(0, 0, 8, 0)
        btn_layout.setSpacing(8)

        self.preview_card = ModPreviewCard(right_panel)
        btn_layout.addWidget(self.preview_card)

        selected_header = QLabel("Selected:")
        selected_header.setObjectName("SectionHeader")
        btn_layout.addWidget(selected_header)

        self.edit_btn = QPushButton("Edit Selected")
        self.edit_btn.setToolTip("Open selected mod in Mod Editor (or open folder)")
        self.edit_btn.setEnabled(False)
        self.edit_btn.clicked.connect(self._on_edit_clicked)
        btn_layout.addWidget(self.edit_btn)

        sel_pair_row = QHBoxLayout()
        sel_pair_row.setContentsMargins(0, 0, 0, 0)
        sel_pair_row.setSpacing(6)

        self.rename_btn = QPushButton("Rename")
        self.rename_btn.setToolTip("Rename the selected mod or modpack")
        self.rename_btn.setEnabled(False)
        self.rename_btn.clicked.connect(self._on_rename_clicked)
        sel_pair_row.addWidget(self.rename_btn, stretch=1)

        self.toggle_enabled_btn = QPushButton("Disable")
        self.toggle_enabled_btn.setToolTip(
            "Enable or disable the selected mod or modpack"
        )
        self.toggle_enabled_btn.setEnabled(False)
        self.toggle_enabled_btn.clicked.connect(self._on_toggle_enabled_clicked)
        sel_pair_row.addWidget(self.toggle_enabled_btn, stretch=1)
        btn_layout.addLayout(sel_pair_row)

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
        apply_button_icon(
            self.browser_btn,
            UiIcon.CLOUD,
            size=13,
            color_token="primary_btn_text",
        )
        self.browser_btn.clicked.connect(self.main_menu.open_browser)
        btn_layout.addWidget(self.browser_btn)

        self.collections_btn = QPushButton("Mod Collections")
        self.collections_btn.setToolTip(
            "Create, switch, and share curated collections of mods and modpacks"
        )
        apply_button_icon(self.collections_btn, UiIcon.FLAT_LIST, size=13)
        self.collections_btn.clicked.connect(self._on_collections_clicked)
        btn_layout.addWidget(self.collections_btn)

        self.sprite_editor_btn = QPushButton("Sprite Editor")
        self.sprite_editor_btn.setToolTip(
            "Open the Sprite Editor for the selected mod (or standalone workspace)"
        )
        apply_button_icon(self.sprite_editor_btn, UiIcon.FILE_IMAGE, size=13)
        self.sprite_editor_btn.clicked.connect(self._on_open_sprite_editor_clicked)
        btn_layout.addWidget(self.sprite_editor_btn)

        lib_pair_row = QHBoxLayout()
        lib_pair_row.setContentsMargins(0, 0, 0, 0)
        lib_pair_row.setSpacing(6)

        self.create_btn = QPushButton("New Mod")
        self.create_btn.setToolTip("Create a new custom entity, item, or structure mod")
        apply_button_icon(self.create_btn, UiIcon.PLUS, size=13)
        self.create_btn.clicked.connect(self._on_create_clicked)
        lib_pair_row.addWidget(self.create_btn, stretch=1)

        self.import_zip_btn = QPushButton("Import .zip")
        self.import_zip_btn.setToolTip("Safely extract and install a mod or modpack .zip package")
        apply_button_icon(self.import_zip_btn, UiIcon.DOWNLOAD, size=13)
        self.import_zip_btn.clicked.connect(self._on_import_clicked)
        lib_pair_row.addWidget(self.import_zip_btn, stretch=1)
        btn_layout.addLayout(lib_pair_row)

        btn_layout.addWidget(
            create_section_header_with_hint(
                "Bulk Tools:",
                HintSpec(
                    title="Bulk Library Tools",
                    summary=(
                        "Enable or disable all mods at once, or upgrade outdated "
                        "configs to the latest schema and app version."
                    ),
                    tips=(
                        "Right-click any catalog item for Inspect, Export, Collections, and VS Code options.",
                    ),
                    category="Mod Manager",
                    help_topic="builtin:mod_manager",
                ),
            )
        )

        bulk_pair_row = QHBoxLayout()
        bulk_pair_row.setContentsMargins(0, 0, 0, 0)
        bulk_pair_row.setSpacing(6)

        self.enable_all_btn = QPushButton("Enable All")
        self.enable_all_btn.setToolTip("Enable all installed modpacks and mods")
        apply_button_icon(
            self.enable_all_btn,
            UiIcon.CHECK,
            size=13,
            color_token="success_icon",
        )
        self.enable_all_btn.clicked.connect(self._on_enable_all_clicked)
        bulk_pair_row.addWidget(self.enable_all_btn, stretch=1)

        self.disable_all_btn = QPushButton("Disable All")
        self.disable_all_btn.setToolTip("Disable all installed modpacks and standalone mods")
        apply_button_icon(
            self.disable_all_btn,
            UiIcon.CROSS,
            size=13,
            color_token="warning_icon",
        )
        self.disable_all_btn.clicked.connect(self._on_disable_all_clicked)
        bulk_pair_row.addWidget(self.disable_all_btn, stretch=1)
        btn_layout.addLayout(bulk_pair_row)

        self.force_upgrade_all_btn = QPushButton("Force Upgrade Outdated")
        self.force_upgrade_all_btn.setToolTip(
            "Re-save all outdated mod and modpack configs to the latest schema and app version"
        )
        apply_button_icon(self.force_upgrade_all_btn, UiIcon.UPDATE, size=13)
        self.force_upgrade_all_btn.clicked.connect(self._on_force_upgrade_all_clicked)
        btn_layout.addWidget(self.force_upgrade_all_btn)

        self.open_mods_folder_btn = QPushButton("Open Mods Folder")
        self.open_mods_folder_btn.setToolTip("Open the mods folder in File Explorer")
        apply_button_icon(self.open_mods_folder_btn, UiIcon.FOLDER, size=13)
        self.open_mods_folder_btn.clicked.connect(self._on_open_mods_folder_clicked)
        btn_layout.addWidget(self.open_mods_folder_btn)

        context_hint = QLabel(
            "Right-click any item for Inspect, Export, Collections, and VS Code options."
        )
        context_hint.setObjectName("HelperText")
        context_hint.setWordWrap(True)
        btn_layout.addWidget(context_hint)

        btn_layout.addStretch()

        scroll_area = QScrollArea()
        scroll_area.setObjectName("TransparentScrollArea")
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll_area.viewport().setObjectName("TransparentScrollContent")
        scroll_area.setWidget(right_panel)
        self._right_scroll_area: QScrollArea = scroll_area
        self._right_panel: QWidget = right_panel
        self._sync_right_panel_width()
        return scroll_area

    def _sync_right_panel_width(self) -> None:
        """Sizes the right panel scroll area to fit all styled buttons plus scrollbar."""
        self._right_panel.ensurePolished()
        sb_extent: int = self._right_scroll_area.style().pixelMetric(
            QStyle.PixelMetric.PM_ScrollBarExtent
        )
        min_content_w: int = max(
            self._right_panel.minimumSizeHint().width(),
            self._right_panel.sizeHint().width(),
        )
        self._right_scroll_area.setFixedWidth(max(300, min_content_w + sb_extent + 8))

    def _setup_ui(self) -> None:
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.setMinimumSize(760, 480)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.title_bar = CustomTitleBar(self, "Mod Manager Hub")
        self.title_bar.add_action_widget(
            create_titlebar_tour_button(self, TourId.MOD_MANAGER_HUB)
        )
        set_window_help_topic(self, "builtin:mod_manager")
        main_layout.addWidget(self.title_bar)

        content_widget = QWidget()
        content_layout = QHBoxLayout(content_widget)
        content_layout.setContentsMargins(16, 16, 16, 16)
        content_layout.setSpacing(16)
        content_layout.addWidget(self._build_left_column(), stretch=1)
        content_layout.addWidget(self._build_right_panel(), stretch=0)
        main_layout.addWidget(content_widget)

        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)

        target_w: int = max(1060, self.sizeHint().width())
        target_h: int = max(580, self.sizeHint().height())
        screen: Optional[QScreen] = QGuiApplication.primaryScreen()
        if screen is not None:
            avail_geom: QRect = screen.availableGeometry()
            target_w = min(target_w, int(avail_geom.width() * 0.9))
            target_h = min(target_h, int(avail_geom.height() * 0.9))
        self.resize(target_w, target_h)
        QTimer.singleShot(0, self._sync_right_panel_width)
        self._center_window()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )

    def _center_window(self) -> None:
        screen: Optional[QScreen] = QGuiApplication.primaryScreen()
        if screen is None:
            return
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
            self.mod_manager.get_detailed_mod_list(
                force_refresh=force_refresh, include_disabled=True
            ),
            packs=self.mod_manager.get_available_packs(include_disabled=True),
        )
        self._on_selection_changed()

    def _on_refresh_clicked(self) -> None:
        clear_mod_preview_cache()
        self._refresh_list(force_refresh=True)
        self.mods_updated.emit()

    def _update_preview_card(self) -> None:
        folder: Optional[CatalogFolderInfo] = self.catalog_table.get_selected_folder()
        if folder is not None:
            self.preview_card.show_folder(folder)
            return
        entry: Optional[ModEntryInfo] = self.catalog_table.get_selected_entry()
        if entry is None:
            self.preview_card.show_empty()
            return
        self.preview_card.show_entry(entry)

    def _on_selection_changed(self) -> None:
        self._update_preview_card()
        folder: Optional[CatalogFolderInfo] = self.catalog_table.get_selected_folder()
        if folder is not None:
            is_pack: bool = folder.pack_id is not None
            is_non_content_empty: bool = (
                is_pack and len(folder.entries) == 0 and
                folder.pack_type != ModPackType.CONTENT
            )
            if is_non_content_empty:
                pack_dir: Path = folder.folder_path or (
                    self.mod_manager.mods_dir / str(folder.pack_id)
                )
                self.edit_btn.setText(
                    "Open Pack Script"
                    if has_pack_script(pack_dir)
                    else "Create Pack Script"
                )
            else:
                self.edit_btn.setText("Open Pack" if is_pack else "Open Standalone")
            self.edit_btn.setEnabled(True)
            self.rename_btn.setEnabled(is_pack)
            self.toggle_enabled_btn.setText(
                ("Enable" if folder.is_disabled else "Disable")
                if is_pack
                else "Disable"
            )
            self.toggle_enabled_btn.setEnabled(is_pack)
            self.delete_btn.setText("Delete Pack" if is_pack else "Delete Selected")
            self.delete_btn.setEnabled(is_pack)
            return

        self.edit_btn.setText("Edit Selected")
        self.delete_btn.setText("Delete Selected")
        entry: Optional[ModEntryInfo] = self.catalog_table.get_selected_entry()
        has_selection: bool = entry is not None
        self.edit_btn.setEnabled(has_selection)
        self.rename_btn.setEnabled(has_selection)
        self.toggle_enabled_btn.setText(
            ("Enable" if entry.is_disabled else "Disable")
            if entry is not None
            else "Disable"
        )
        self.toggle_enabled_btn.setEnabled(has_selection)
        self.delete_btn.setEnabled(has_selection)

    def _build_catalog_context_menu(self) -> QMenu:
        return build_catalog_context_menu(self)

    def _on_catalog_context_menu(self, global_pos: QPoint) -> None:
        self._build_catalog_context_menu().exec(global_pos)

    def _on_edit_clicked(self) -> None:
        folder: Optional[CatalogFolderInfo] = self.catalog_table.get_selected_folder()
        if folder is not None:
            if (
                folder.pack_id is not None and
                len(folder.entries) == 0 and
                folder.pack_type != ModPackType.CONTENT
            ):
                pack_dir: Path = folder.folder_path or (
                    self.mod_manager.mods_dir / folder.pack_id
                )
                if has_pack_script(pack_dir):
                    self._on_open_pack_controller(pack_dir)
                else:
                    self._on_create_pack_controller(pack_dir, folder.name)
                return
            self.catalog_table.enter_folder(folder.folder_key)
            return
        selected_folder: Optional[str] = self._get_selected_folder()
        if selected_folder is not None:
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

    def preload_editor(self) -> None:
        """Builds the hidden ModEditorWindow shell once for instant opening."""
        if self.editor_window is not None:
            return
        from ..mod_editor import ModEditorWindow

        editor = ModEditorWindow(
            self.mod_manager,
            on_request_switch_mod=self._focus_hub_for_mod_switch,
            defer_initial_load=True,
        )
        editor.mods_updated.connect(self._on_editor_saved)
        self.editor_window = editor

    def _open_editor(self, mod_folder: str) -> None:
        self.switch_hint_label.hide()
        selected_entry: Optional[ModEntryInfo] = self.catalog_table.get_selected_entry()
        display_name: str = (
            selected_entry.display_name
            if selected_entry is not None and selected_entry.mod_id == mod_folder
            else mod_folder
        )
        if self.editor_window is None:
            def _init_editor(loader: StartupLoadingScreen) -> None:
                from ..mod_editor import ModEditorWindow

                editor = ModEditorWindow(
                    self.mod_manager,
                    initial_mod=mod_folder,
                    on_request_switch_mod=self._focus_hub_for_mod_switch,
                    defer_initial_load=True,
                )
                editor.mods_updated.connect(self._on_editor_saved)
                loader.set_progress(
                    55, "Opening Mod Editor...", f"Loading {display_name}..."
                )
                editor.load_mod(mod_folder, defer_warnings=True)
                loader.set_progress(100, "Opening Mod Editor...", "Ready!")
                self.editor_window = editor

            run_with_loading(
                "Opening Mod Editor...",
                "Building editor workspace...",
                _init_editor,
            )
            if self.editor_window is not None:
                self.editor_window.prepare_for_show()
                self.editor_window.show()
                self.editor_window.raise_()
                self.editor_window.activateWindow()
                self.editor_window.show_pending_load_warning()
            return

        editor = self.editor_window
        if not editor.load_mod(mod_folder, defer_warnings=True):
            return
        editor.prepare_for_show()
        editor.show()
        if editor.isMinimized():
            editor.showNormal()
        editor.raise_()
        editor.activateWindow()
        editor.show_pending_load_warning()

    def _on_editor_saved(self) -> None:
        """Refreshes the hub's list when the editor saves, preserving selection."""
        actions.refresh_hub_after_change(self, select_mod_id=self._get_selected_folder())

    def _on_rename_clicked(self) -> None:
        actions.rename_selected(self)

    def _on_toggle_enabled_clicked(self) -> None:
        actions.toggle_selected_enabled(self)

    def _on_inspect_clicked(self) -> None:
        actions.inspect_selected(self)

    def _on_create_clicked(self) -> None:
        actions.create_mod(self)

    def _on_import_clicked(self) -> None:
        actions.import_zip(self)

    def _on_export_clicked(self) -> None:
        actions.export_selected(self)

    def _on_add_to_pack_clicked(self) -> None:
        actions.add_to_pack(self)

    def _on_remove_from_pack_clicked(self) -> None:
        actions.remove_from_pack(self)

    def _on_delete_pack_folder(self, folder: CatalogFolderInfo) -> None:
        actions.delete_pack_folder(self, folder)

    def _on_delete_clicked(self) -> None:
        actions.delete_selected(self)

    def _on_open_folder_clicked(self) -> None:
        actions.open_selected_folder(self)

    def _on_open_mods_folder_clicked(self) -> None:
        actions.open_mods_folder(self)

    def _on_open_in_vscode_clicked(self) -> None:
        actions.open_selected_in_vscode(self)

    def _on_open_mods_vscode_clicked(self) -> None:
        actions.open_mods_workspace_in_vscode(self)

    def _on_create_pack_controller(self, pack_dir: Path, pack_name: str) -> None:
        actions.create_pack_controller(self, pack_dir, pack_name)

    def _on_open_pack_controller(self, pack_dir: Path) -> None:
        actions.open_pack_controller(self, pack_dir)

    def _on_remove_pack_controller(self, pack_dir: Path, pack_name: str) -> None:
        actions.remove_pack_controller(self, pack_dir, pack_name)

    def _on_force_upgrade_clicked(self) -> None:
        actions.force_upgrade_selected(self)

    def _on_force_upgrade_pack_folder(self, folder: CatalogFolderInfo) -> None:
        actions.force_upgrade_pack_folder(self, folder)

    def _on_force_upgrade_all_clicked(self) -> None:
        actions.force_upgrade_all_outdated_mods(self)

    def _on_attach_account_clicked(self) -> None:
        actions.attach_verified_account_to_selected(self)

    def _on_attach_account_pack_folder(self, folder: CatalogFolderInfo) -> None:
        actions.attach_verified_account_to_pack_folder(self, folder)

    def _on_collections_clicked(self) -> None:
        actions.open_collections_dialog(self)

    def _on_add_to_collection_clicked(self) -> None:
        actions.add_selected_to_collection(self)

    def _on_enable_all_clicked(self) -> None:
        actions.enable_all_mods(self)

    def _on_disable_all_clicked(self) -> None:
        actions.disable_all_mods(self)

    def open_editor_for_tour(self) -> Optional[ModEditorWindow]:
        """Opens (or returns) the Mod Editor shell prepped for the interactive tour."""
        selected: Optional[str] = self._get_selected_folder()
        if selected is not None:
            self._open_editor(selected)
            return self.editor_window
        mods = self.mod_manager.get_available_mods_with_type()
        if mods:
            first_mod: str = next(iter(mods.keys()))
            self._open_editor(first_mod)
            return self.editor_window
        self.preload_editor()
        if self.editor_window is not None:
            self.editor_window.prepare_for_show()
            self.editor_window.show()
            self.editor_window.raise_()
            self.editor_window.activateWindow()
        return self.editor_window

    def open_sprite_editor_for_tour(self) -> Optional[SpriteEditorWindow]:
        """Opens (or returns) the Sprite Editor prepped for the interactive tour."""
        self._on_open_sprite_editor_clicked()
        return self.sprite_editor_window

    def _on_open_sprite_editor_clicked(self) -> None:
        from ..sprite_editor import SpriteEditorWindow

        win: Optional[SpriteEditorWindow] = self.sprite_editor_window
        if not isinstance(win, SpriteEditorWindow) or not isValid(win):
            win = SpriteEditorWindow()
            win.sheet_saved.connect(self._on_sprite_editor_saved)
            self.sprite_editor_window = win
        selected_id: Optional[str] = self._get_selected_folder()
        if selected_id:
            if not win.load_mod(self.mod_manager, selected_id):
                return
        else:
            win.open_standalone()
        win.show()
        win.raise_()
        win.activateWindow()

    def _on_sprite_editor_saved(self, _mod_id: str, _cols: int, _rows: int) -> None:
        clear_mod_preview_cache()
        self._refresh_list(force_refresh=True)
        self.mods_updated.emit()

    def mark_dirty(self) -> None:
        """Marks cached catalog stale so it refreshes on next show."""
        self._is_dirty = True

    def refresh_theme(self) -> None:
        """Re-renders mod catalog rows so inline icons adapt to the active theme."""
        if self.isVisible():
            self._refresh_list(force_refresh=False)
        else:
            self.mark_dirty()

    def prepare_for_show(self, *, refresh_if_dirty: bool = True) -> None:
        """Restores RPC context and refreshes only if invalidated."""
        DiscordRPCManager.get().push_context(
            "mod_manager_hub",
            details="Managing Mods & Packs",
            state="Organizing Mod Library",
            widget=self,
        )
        if refresh_if_dirty and self._is_dirty:
            self._is_dirty = False
            self._refresh_list(force_refresh=False)

    def force_close(self) -> None:
        """Performs permanent shutdown of the cached hub window."""
        self._force_close = True
        if self.sprite_editor_window is not None and isValid(self.sprite_editor_window):
            self.sprite_editor_window.force_close()
            self.sprite_editor_window.deleteLater()
            self.sprite_editor_window = None
        if self.editor_window is not None and isValid(self.editor_window):
            self.editor_window.force_close()
            self.editor_window.deleteLater()
            self.editor_window = None
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        DiscordRPCManager.get().pop_context("mod_manager_hub")
        if not self._force_close:
            self.hide()
            event.ignore()
            return
        if self.sprite_editor_window is not None and isValid(self.sprite_editor_window):
            self.sprite_editor_window.force_close()
            self.sprite_editor_window.deleteLater()
            self.sprite_editor_window = None
        if self.editor_window is not None and isValid(self.editor_window):
            self.editor_window.force_close()
            self.editor_window.deleteLater()
            self.editor_window = None
        super().closeEvent(event)
