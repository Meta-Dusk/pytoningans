from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional, TYPE_CHECKING

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QScrollArea, QFrame, QSplitter,
    QMessageBox, QLabel, QLineEdit, QFileDialog, QTabWidget
)
from PySide6.QtCore import Qt, Signal, QUrl, QTimer
from PySide6.QtGui import QGuiApplication, QDesktopServices
from shiboken6 import isValid


from ...core.audio import AudioManager, SystemSound
from ...core.mod_manager import (
    ModManager, CURRENT_CONFIG_VERSION, get_mod_type_display, resolve_mod_path
)
from ...core.constants import EntityType
from ...core.discord_rpc import DiscordRPCManager
from ...utils import get_main_icon

from ...ui.title_bar import CustomTitleBar
from ...ui.theme import UiIcon, apply_button_icon, repolish
from ...ui.mod_editor.components import CollapsibleSection, CustomSizeGrip
from ...ui.mod_editor.controller import ModEditorController
from ...ui.mod_editor.resize_dialog import ResizeSpriteDialog
from ...ui.mod_editor.panels import (
    BasePanel, AnimationSubsystem, BehaviorStatsPanel, BehaviorScriptPanel,
    StructureBehaviorPanel, ItemBehaviorPanel, DialoguePanel, SoundPanel, PhysicsPanel,
    InstanceNamesPanel, TagsPanel, DependenciesPanel, ModPackControllerPanel,
)

if TYPE_CHECKING:
    from PySide6.QtWidgets import QAbstractButton
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QScreen, QCloseEvent, QResizeEvent
    from ...core.mod_manager import ModPack
    from ..sprite_editor import SpriteEditorWindow

# TODO: Refactor ModEditorWindow to be more modular or have mixins
class ModEditorWindow(QWidget):
    mods_updated = Signal()
    switch_mod_requested = Signal()
    
    def __init__(
        self,
        mod_manager: ModManager,
        initial_mod: Optional[str] = None,
        on_request_switch_mod: Optional[Callable[[], None]] = None,
        *,
        defer_initial_load: bool = False,
    ) -> None:
        super().__init__(
            windowTitle="Mod Editor", windowIcon=get_main_icon()
        )
        self.controller = ModEditorController(mod_manager)
        self._current_loaded_mod: Optional[str] = None
        self._initial_mod: Optional[str] = initial_mod
        self.sprite_editor_window: Optional[SpriteEditorWindow] = None
        self._on_request_switch_mod: Optional[Callable[[], None]] = on_request_switch_mod
        self._pending_load_warning: Optional[tuple[str, str]] = None
        self._force_close: bool = False
        self._has_unsaved_changes: bool = False
        self._dirty_check_timer: QTimer = QTimer(self)
        self._dirty_check_timer.setInterval(250)
        self._dirty_check_timer.timeout.connect(self._refresh_unsaved_indicator)
        
        self._setup_ui()
        self._connect_signals()
        
        # Load the requested mod (or first available mod) once the window is initialized.
        if defer_initial_load:
            if self.anim_sys._preview_timer:
                self.anim_sys._preview_timer.stop()
        else:
            QTimer.singleShot(0, self._check_initial_load)
            
        self._center_window()
    
    def _check_initial_load(self) -> None:
        """
        Loads the initial target mod requested by the caller, or falls back to the first mod.
        """
        if self._current_loaded_mod is not None:
            return
        if self._initial_mod:
            self.load_mod(self._initial_mod)
            return
        mods: dict[str, tuple[str, str]] = self.controller.get_mod_list()
        if mods:
            self.load_mod(next(iter(mods.keys())))

    def load_mod(
        self,
        mod_folder: str,
        *,
        defer_warnings: bool = False,
        force_reload: bool = False,
    ) -> bool:
        """Switches the editor to load the specified mod folder or pack sub-mod ID."""
        if (
            self._current_loaded_mod is not None and
            self._current_loaded_mod != mod_folder and
            not force_reload and
            not self.confirm_unsaved_changes(action_label="switching mods")
        ):
            return False
        if force_reload or self._current_loaded_mod != mod_folder:
            self.sound_panel.preview_bar.stop()
            if force_reload:
                self._current_loaded_mod = None
            return self._on_mod_changed(mod_folder, defer_warnings=defer_warnings)
        return True

    def _refresh_unsaved_indicator(self) -> bool:
        dirty: bool = bool(
            self._current_loaded_mod is not None and
            self.controller.has_unsaved_changes()
        )
        if dirty != self._has_unsaved_changes:
            self._has_unsaved_changes = dirty
            self._update_header_display()
        return dirty

    def has_unsaved_changes(self) -> bool:
        """Returns True if the loaded mod has unsaved edits compared to its saved snapshot."""
        return self._refresh_unsaved_indicator()

    def _reload_current_mod_from_disk(self) -> None:
        mod_folder: Optional[str] = self._current_loaded_mod
        if mod_folder is None:
            return
        self._current_loaded_mod = None
        self._on_mod_changed(mod_folder, defer_warnings=True)
        self.anim_sys.crop_check.setChecked(False)

    def confirm_unsaved_changes(self, *, action_label: str = "closing") -> bool:
        """Prompts Save/Discard/Cancel when unsaved edits exist. Returns False to cancel."""
        if self._current_loaded_mod is None or not self.has_unsaved_changes():
            return True
        mod_name: str = self.controller.get_mod_name() or self._current_loaded_mod
        msg_box = QMessageBox(self)
        msg_box.setIcon(QMessageBox.Icon.Warning)
        msg_box.setWindowTitle("Unsaved Changes")
        msg_box.setText(f"'{mod_name}' has unsaved changes.")
        msg_box.setInformativeText(
            f"Do you want to save your changes before {action_label}?"
        )
        save_btn = msg_box.addButton("Save", QMessageBox.ButtonRole.AcceptRole)
        discard_btn = msg_box.addButton("Discard", QMessageBox.ButtonRole.DestructiveRole)
        cancel_btn = msg_box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        msg_box.setDefaultButton(save_btn)
        msg_box.exec()
        clicked: QAbstractButton = msg_box.clickedButton()
        if clicked == save_btn:
            self._save_changes(show_confirmation=False)
            return True
        if clicked == discard_btn:
            self.sound_panel.preview_bar.stop()
            self._reload_current_mod_from_disk()
            return True
        if clicked == cancel_btn:
            return False
        return False

    def clear_loaded_mod(self, *, hide_window: bool = False) -> None:
        """Clears the active mod state and stops timers/audio previews."""
        self.sound_panel.preview_bar.stop()
        self._dirty_check_timer.stop()
        if self.anim_sys is not None and self.anim_sys._preview_timer:
            self.anim_sys._preview_timer.stop()
        self.anim_sys.crop_check.setChecked(False)
        self._current_loaded_mod = None
        self.controller.clear_snapshot()
        self._has_unsaved_changes = False
        self.unsaved_badge.hide()
        if hide_window and self.isVisible():
            DiscordRPCManager.get().pop_context("mod_editor")
            self.hide()

    def prepare_for_show(self) -> None:
        """Restarts active timers and refreshes indicators before showing the cached editor."""
        if (
            self._current_loaded_mod is not None and
            not self._dirty_check_timer.isActive()
        ):
            self._dirty_check_timer.start()
        if (
            self.anim_sys is not None and
            self.anim_sys._preview_timer and
            not self.anim_sys.manual_mode_btn.isChecked()
        ):
            self.anim_sys._preview_timer.start()
        self._refresh_unsaved_indicator()
        self._update_discord_presence()

    def force_close(self) -> None:
        """Permanently closes the cached Mod Editor window during app shutdown."""
        self._force_close = True
        self.close()

    def show_pending_load_warning(self) -> None:
        """Displays any deferred warning queued while a loading overlay was active."""
        if self._pending_load_warning is None:
            return
        title, message = self._pending_load_warning
        self._pending_load_warning = None
        QMessageBox.warning(self, title, message)

    def _set_version_pill_style(self, *, is_legacy: bool) -> None:
        self.version_label.setObjectName(
            "PillVersionLegacy" if is_legacy else "PillVersion"
        )
        repolish(self.version_label)

    def _update_header_display(self) -> None:
        mod_name: str = self.controller.get_mod_name() or self._current_loaded_mod or "Mod"
        pack: Optional[ModPack] = self.controller.manager.pack
        if pack is not None:
            self.mod_context_label.setText(f"MODPACK  ·  {pack.name}")
            self.mod_context_label.setObjectName("ModContextPack")
        else:
            self.mod_context_label.setText("STANDALONE MOD")
            self.mod_context_label.setObjectName("ModContextStandalone")
        repolish(self.mod_context_label)
        self.target_mod_label.setText(mod_name)
        self.target_mod_label.setToolTip(f"Mod ID: {self._current_loaded_mod or ''}")
        suffix: str = " *" if self._has_unsaved_changes else ""
        window_title: str = f"Mod Editor — {mod_name}{suffix}"
        self.setWindowTitle(window_title)
        self.title_bar.title_label.setText(window_title)
        self.unsaved_badge.setVisible(self._has_unsaved_changes)

    def _setup_ui(self) -> None:
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.resize(1150, 680)
        
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        self.title_bar = CustomTitleBar(self, "Mod Editor")
        main_layout.addWidget(self.title_bar)
        
        content_widget = QWidget()
        content_layout = QVBoxLayout(content_widget)
        content_layout.setContentsMargins(16, 12, 16, 5)

        self.sheet_info_label = QLabel()
        self.sheet_info_label.setObjectName("BannerText")
        self.sheet_info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Instantiate Subsystems
        self.dialogue_panel = DialoguePanel(self.controller)
        self.sound_panel = SoundPanel(self.controller)
        self.behavior_stats = BehaviorStatsPanel(self.controller)
        self.behavior_script = BehaviorScriptPanel(self.controller)
        self.structure_behavior = StructureBehaviorPanel(self.controller)
        self.item_behavior = ItemBehaviorPanel(self.controller)
        self.anim_sys = AnimationSubsystem(self.controller, self.sheet_info_label)
        self.anim_sys.preview_label.physics_editable = True
        self.physics_panel = PhysicsPanel(
            self.controller, preview_label=self.anim_sys.preview_label
        )
        self.instance_names_panel = InstanceNamesPanel(self.controller)
        self.tags_panel = TagsPanel(self.controller)
        self.dependencies_panel = DependenciesPanel(self.controller)
        self.modpack_controller_panel = ModPackControllerPanel(self.controller)

        self.panels: list[BasePanel] = [
            self.dialogue_panel, self.sound_panel, self.behavior_stats, self.behavior_script,
            self.structure_behavior, self.item_behavior, self.anim_sys,
            self.physics_panel, self.instance_names_panel, self.tags_panel,
            self.dependencies_panel, self.modpack_controller_panel,
        ]

        # Responsive Splitter: Left Preview Pane | Right Categorized Tabs
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setObjectName("EditorSplitter")

        def _make_scroll() -> tuple[QScrollArea, QVBoxLayout]:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setStyleSheet(
                "QScrollArea { background: transparent; border: none; }"
            )
            scroll.viewport().setAutoFillBackground(False)
            inner = QWidget()
            inner_layout = QVBoxLayout(inner)
            inner_layout.setContentsMargins(8, 8, 8, 8)
            inner_layout.setSpacing(8)
            inner_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
            scroll.setWidget(inner)
            return scroll, inner_layout

        left_scroll, self.left_layout = _make_scroll()

        # Build Top Mod Header inside Left Preview Pane
        mod_header_layout = QVBoxLayout()
        mod_header_layout.setContentsMargins(0, 0, 0, 4)
        mod_header_layout.setSpacing(4)

        top_row = QHBoxLayout()
        self.mod_context_label = QLabel("STANDALONE MOD")
        self.mod_context_label.setObjectName("ModContextStandalone")
        top_row.addWidget(self.mod_context_label)
        top_row.addStretch()

        self.switch_mod_btn = QPushButton("Switch Mod...")
        self.switch_mod_btn.setToolTip("Focus Mod Manager Hub to select another mod to edit")
        top_row.addWidget(self.switch_mod_btn)
        mod_header_layout.addLayout(top_row)

        pill_row = QHBoxLayout()
        pill_row.setSpacing(6)
        self.target_mod_label = QLabel("No mod selected")
        self.target_mod_label.setObjectName("PillModName")
        pill_row.addWidget(self.target_mod_label)

        # Entity type badge
        self.type_badge = QLabel()
        self.type_badge.setObjectName("PillEntityType")
        pill_row.addWidget(self.type_badge)

        # Version indicator
        self.version_label = QLabel("v?")
        self._set_version_pill_style(is_legacy=False)
        pill_row.addWidget(self.version_label)

        self.unsaved_badge = QLabel("Unsaved")
        self.unsaved_badge.setObjectName("PillUnsaved")
        self.unsaved_badge.setToolTip("You have unsaved changes for this mod")
        self.unsaved_badge.hide()
        pill_row.addWidget(self.unsaved_badge)
        pill_row.addStretch()
        mod_header_layout.addLayout(pill_row)

        self.left_layout.addLayout(mod_header_layout)
        self.left_layout.addWidget(self.sheet_info_label)
        self.left_layout.addWidget(self.anim_sys.preview_panel)

        # Replace and Resize Sprite Sheet Buttons below preview
        sheet_layout = QHBoxLayout()
        self.change_sheet_btn = QPushButton("Replace Sprite Sheet")
        self.resize_sheet_btn = QPushButton("Resize Sprite Sheet")
        self.open_sprite_editor_btn = QPushButton("Sprite Editor")
        self.open_sprite_editor_btn.setToolTip(
            "Open the dedicated Sprite Editor to combine sheets, trim, pad, or flip frames"
        )
        apply_button_icon(self.open_sprite_editor_btn, UiIcon.FILE_IMAGE, size=13)
        sheet_layout.addWidget(self.change_sheet_btn)
        sheet_layout.addWidget(self.resize_sheet_btn)
        sheet_layout.addWidget(self.open_sprite_editor_btn)
        sheet_layout.addStretch()
        self.left_layout.addLayout(sheet_layout)

        # Right Panel: Categorized Configuration Tabs
        self.category_tabs = QTabWidget()

        general_scroll, general_layout = _make_scroll()
        name_layout = QHBoxLayout()
        name_layout.addWidget(QLabel("Display Name:"))
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("e.g. My Cool Entity")
        name_layout.addWidget(self.name_input)
        general_layout.addLayout(name_layout)
        general_layout.addWidget(self.instance_names_panel)
        general_layout.addWidget(self.tags_panel)
        general_layout.addWidget(self.dependencies_panel)
        general_layout.addWidget(self.modpack_controller_panel)
        self.modpack_controller_panel.hide()

        anim_scroll, anim_layout = _make_scroll()
        header_lbl = QLabel(
            "Grid automatically splits your sprite sheet. Ensure every state is mapped."
        )
        header_lbl.setObjectName("HelperText")
        header_lbl.setWordWrap(True)
        anim_layout.addWidget(header_lbl)
        anim_layout.addWidget(self.anim_sys.grid_panel)
        anim_layout.addWidget(self.anim_sys.state_panel)
        anim_layout.addWidget(self.anim_sys.debug_panel)

        physics_scroll, physics_layout = _make_scroll()
        physics_layout.addWidget(self.physics_panel)

        behavior_scroll, behavior_layout = _make_scroll()
        behavior_layout.addWidget(self.behavior_stats)
        behavior_layout.addWidget(self.structure_behavior)
        behavior_layout.addWidget(self.item_behavior)
        behavior_layout.addWidget(self.behavior_script)
        behavior_layout.addWidget(self.dialogue_panel)
        behavior_layout.addWidget(self.sound_panel)
        self.structure_behavior.hide()
        self.item_behavior.hide()

        self.right_layout = behavior_layout

        self._general_tab_idx: int = self.category_tabs.addTab(general_scroll, "General")
        self._anim_tab_idx: int = self.category_tabs.addTab(anim_scroll, "Animations")
        self._physics_tab_idx: int = self.category_tabs.addTab(physics_scroll, "Physics")
        self._behavior_tab_idx: int = self.category_tabs.addTab(
            behavior_scroll, "Behavior and Scripts"
        )
        self._previous_tab_idx: int = self.category_tabs.currentIndex()
        self.category_tabs.currentChanged.connect(self._on_category_tab_changed)

        self.splitter.addWidget(left_scroll)
        self.splitter.addWidget(self.category_tabs)
        self.splitter.setStretchFactor(0, 2)
        self.splitter.setStretchFactor(1, 3)
        self.splitter.setSizes([450, 680])
        self.splitter.setChildrenCollapsible(False)
        content_layout.addWidget(self.splitter, stretch=1)
        main_layout.addWidget(content_widget, stretch=1)
        
        # Footer
        footer_layout = QHBoxLayout()
        footer_layout.setContentsMargins(20, 10, 0, 15)
        
        self.open_folder_btn = QPushButton("Open Mod Folder")
        self.open_folder_btn.setMinimumSize(140, 35)

        self.publish_btn = QPushButton("Publish / Export")
        self.publish_btn.setObjectName("SuccessBtn")
        self.publish_btn.setMinimumSize(150, 35)
        self.publish_btn.setToolTip(
            "Package and publish this mod or pack to the community catalog"
        )
        
        self.reload_btn = QPushButton("Discard Unsaved Changes")
        self.reload_btn.setMinimumSize(180, 35)
         
        self.save_btn = QPushButton("Save config.json")
        self.save_btn.setMinimumSize(180, 35)
        
        footer_layout.addStretch()
        footer_layout.addWidget(self.open_folder_btn)
        footer_layout.addSpacing(15)
        footer_layout.addWidget(self.publish_btn)
        footer_layout.addStretch()
        footer_layout.addWidget(self.reload_btn)
        footer_layout.addSpacing(25)
        footer_layout.addWidget(self.save_btn)
        footer_layout.addStretch()
        
        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)
        main_layout.addLayout(footer_layout)

    def _connect_signals(self) -> None:
        self.switch_mod_btn.clicked.connect(self._on_switch_mod_clicked)
        self.name_input.textChanged.connect(self._on_name_changed)
        self.save_btn.clicked.connect(lambda: self._save_changes(show_confirmation=True))
        self.publish_btn.clicked.connect(self._on_publish_clicked)
        self.reload_btn.clicked.connect(self._on_reload_clicked)
        self.open_folder_btn.clicked.connect(self._on_open_folder_clicked)
        self.change_sheet_btn.clicked.connect(self._on_change_sheet_clicked)
        self.resize_sheet_btn.clicked.connect(self._on_resize_sheet_clicked)
        self.open_sprite_editor_btn.clicked.connect(self._on_open_sprite_editor_clicked)
        self.behavior_stats.attack_range_changed.connect(
            self.physics_panel.refresh_attack_range
        )
        self.behavior_stats.can_drag_changed.connect(
            self.anim_sys.refresh_state_mappings
        )
        self.anim_sys.active_animation_changed.connect(
            self.physics_panel.set_active_animation
        )
        self.anim_sys.manual_frame_changed.connect(
            self.physics_panel.set_active_frame
        )
        self.physics_panel.animation_selected.connect(
            self.anim_sys.select_animation
        )
        self.physics_panel.frame_selected.connect(
            self.anim_sys.set_manual_frame
        )
        self.physics_panel.section.btn.toggled.connect(
            self._on_physics_section_toggled
        )
    
    def _on_category_tab_changed(self, index: int) -> None:
        if self._previous_tab_idx != index:
            prev_widget = self.category_tabs.widget(self._previous_tab_idx)
            if prev_widget is not None:
                for sec in prev_widget.findChildren(CollapsibleSection):
                    if sec.btn.isChecked():
                        sec.btn.setChecked(False)
            if self._previous_tab_idx == self._physics_tab_idx:
                self.anim_sys.physics_overlay_check.setChecked(False)
                self.physics_panel.show_range_check.setChecked(False)
                if not self.anim_sys.range_check.isChecked():
                    self.anim_sys.preview_label.show_attack_range = False
                    self.anim_sys.preview_label.update()
            elif self._previous_tab_idx == self._anim_tab_idx:
                self.anim_sys.crop_check.setChecked(False)

        self._previous_tab_idx = index
        if index == self._physics_tab_idx:
            if not self.physics_panel.section.btn.isChecked():
                self.physics_panel.section.btn.setChecked(True)
            else:
                self.anim_sys.physics_overlay_check.setChecked(True)
                self.physics_panel.load_data()

    def _on_physics_section_toggled(self, expanded: bool) -> None:
        self.anim_sys.physics_overlay_check.setChecked(expanded)
        if expanded:
            self.physics_panel.load_data()

    def _on_switch_mod_clicked(self) -> None:
        self.switch_mod_requested.emit()
        if self._on_request_switch_mod is not None:
            self._on_request_switch_mod()

    def _on_mod_changed(
        self, mod_folder: Optional[str], *, defer_warnings: bool = False
    ) -> bool:
        if mod_folder is None:
            return False
        
        # Block duplicate load events caused by UI initialization triggers
        if self._current_loaded_mod == mod_folder:
            return True
        self._pending_load_warning = None
        self._current_loaded_mod = mod_folder
            
        if self.controller.load_mod(mod_folder):
            current_version: int = self.controller.get_config_version()
            self.version_label.setText(f"v{current_version}")
            
            if current_version < CURRENT_CONFIG_VERSION:
                # Add a visual warning color for outdated mods
                self._set_version_pill_style(is_legacy=True)
                warn_msg = f"Saving will upgrade config to v{CURRENT_CONFIG_VERSION}."
                if defer_warnings:
                    self._pending_load_warning = ("Legacy Mod", warn_msg)
                else:
                    QMessageBox.warning(self, "Legacy Mod", warn_msg)
            else:
                self._set_version_pill_style(is_legacy=False)
            
            # Fill the Display Name box without triggering an edit event
            self.name_input.blockSignals(True)
            self.name_input.setText(self.controller.get_mod_name())
            self.name_input.blockSignals(False)
            
            is_static: bool = self.controller.manager.is_static
            entity_type: str = self.controller.manager.entity_type
            type_display: str = get_mod_type_display(entity_type, is_static)
            self.type_badge.setText(type_display)
            self.change_sheet_btn.setText(
                "Replace Sprite" if is_static else "Replace Sprite Sheet"
            )
            self.resize_sheet_btn.setText(
                "Resize Sprite" if is_static else "Resize Sprite Sheet"
            )

            if is_static:
                self.anim_sys.state_panel.hide()
            else:
                self.anim_sys.state_panel.show()

            if entity_type == EntityType.STRUCTURE:
                self.dialogue_panel.hide()
                self.behavior_script.hide()
                self.behavior_stats.hide()
                self.structure_behavior.show()
                self.item_behavior.hide()
            elif entity_type == EntityType.ITEM:
                self.dialogue_panel.hide()
                self.behavior_script.hide()
                self.behavior_stats.hide()
                self.structure_behavior.hide()
                self.item_behavior.show()
            else:
                self.dialogue_panel.show()
                self.behavior_script.show()
                self.behavior_stats.show()
                self.structure_behavior.hide()
                self.item_behavior.hide()
                
            for panel in self.panels:
                panel.load_data()
            self.controller.mark_clean()
            self._has_unsaved_changes = False
            self._update_header_display()
            if self.isVisible():
                self._update_discord_presence()
            return True
        else:
            self._current_loaded_mod = None
            self.controller.clear_snapshot()
            self._has_unsaved_changes = False
            self.unsaved_badge.hide()
            err_msg = f"Could not load {mod_folder}."
            if defer_warnings:
                self._pending_load_warning = ("Load Error", err_msg)
            else:
                QMessageBox.warning(self, "Load Error", err_msg)
            return False

    def _save_changes(self, *, show_confirmation: bool = True) -> None:
        mod_folder: Optional[str] = self._current_loaded_mod
        if mod_folder is None: return
        
        self.controller.save_mod(mod_folder)
        self._has_unsaved_changes = False
        
        # Update the editor's header, badge, and version label
        is_static: bool = self.controller.manager.is_static
        type: str = self.controller.manager.entity_type
        type_display: str = get_mod_type_display(type, is_static)
        self.type_badge.setText(type_display)
        self._update_header_display()
        
        new_v: int = self.controller.get_config_version()
        self.version_label.setText(f"v{new_v}")
        self._set_version_pill_style(is_legacy=False)
        
        self.mods_updated.emit()
        self._update_discord_presence()
        AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)
        if show_confirmation:
            QMessageBox.information(self, "Success", f"Saved configuration for {mod_folder}!")
            
    def _center_window(self) -> None:
        screen: QScreen = QGuiApplication.primaryScreen()
        if not screen: return
        geom: QRect = self.frameGeometry()
        geom.moveCenter(screen.availableGeometry().center())
        self.move(geom.topLeft())
    
    def _on_reload_clicked(self) -> None:
        mod_folder: Optional[str] = self._current_loaded_mod
        if mod_folder is None: return
        
        reply: QMessageBox.StandardButton = QMessageBox.question(
            self, "Discard Changes",
            "This will wipe all unsaved tweaks (including cropping boundaries)"
            " and reload the last saved config.json.\n\nAre you sure?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            self._current_loaded_mod = None
            # Re-triggering this method flushes the engine's memory cache,
            # reads the disk files again, and forces every panel to update its UI.
            self._on_mod_changed(mod_folder)
            
            # Explicitly kill crop mode in the animation panel
            self.anim_sys.crop_check.setChecked(False)
    
    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        # Move the grip to the absolute bottom-right corner
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height()
        )

    def _update_discord_presence(self) -> None:
        mgr = self.controller.manager
        entity_type: str = mgr.entity_type
        if entity_type == EntityType.STRUCTURE:
            target_label = "a Structure"
        elif entity_type == EntityType.ITEM:
            target_label = "an Item"
        else:
            target_label = "an Entity"

        details: str = f"Modding {target_label}"
        mod_name: str = self.controller.get_mod_name() or "Mod"
        if mgr.pack is not None:
            state = f"Pack: {mgr.pack.name} ({mod_name})"
        else:
            state = f"Editing {mod_name}"

        DiscordRPCManager.get().push_context(
            "mod_editor",
            details=details,
            state=state,
            widget=self,
        )

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._force_close:
            if not self.confirm_unsaved_changes(action_label="closing"):
                event.ignore()
                return
            self.sound_panel.preview_bar.stop()
            self._dirty_check_timer.stop()
            if self.anim_sys is not None and self.anim_sys._preview_timer:
                self.anim_sys._preview_timer.stop()
            self.anim_sys.crop_check.setChecked(False)
            DiscordRPCManager.get().pop_context("mod_editor")
            self.hide()
            event.ignore()
            return
        DiscordRPCManager.get().pop_context("mod_editor")
        self._dirty_check_timer.stop()
        if self.sprite_editor_window is not None and isValid(self.sprite_editor_window):
            self.sprite_editor_window.force_close()
            self.sprite_editor_window = None
        if self.anim_sys is not None and self.anim_sys._preview_timer:
            self.anim_sys._preview_timer.stop()
        self.sound_panel.preview_bar.cleanup()
        super().closeEvent(event)
    
    def _on_publish_clicked(self) -> None:
        mod_folder: Optional[str] = self._current_loaded_mod
        if not mod_folder:
            return
        from ..mod_browser.components import PublishModDialog
        from ..mod_browser import ModBrowserClient
        client = ModBrowserClient(self.controller.manager.mods_dir)
        dlg = PublishModDialog(self.controller.manager, client, self, selected_mod_id=mod_folder)
        dlg.exec()

    def _on_open_folder_clicked(self) -> None:
        mod_folder: Optional[str] = self._current_loaded_mod
        if mod_folder is None: return
        
        resolved_path = resolve_mod_path(self.controller.manager.mods_dir, mod_folder).mod_dir
        target_dir: Path = (
            resolved_path if resolved_path is not None else
            (self.controller.manager.mods_dir / mod_folder)
        )
        if not target_dir.exists(): return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target_dir.resolve())))
    
    def _on_name_changed(self, text: str) -> None:
        if not text.strip(): return
        self.controller.update_mod_name(text.strip())
        self._refresh_unsaved_indicator()
    
    def _on_change_sheet_clicked(self) -> None:
        mod_folder: Optional[str] = self._current_loaded_mod
        if mod_folder is None: return
        
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Select New Sprite Sheet", "", "Images (*.png)"
        )
        if not file_path: return
        
        reply: QMessageBox.StandardButton = QMessageBox.question(
            self, "Confirm Replacement", 
            "This will overwrite the current sprite_sheet.png for this mod. Continue?"
        )
        if reply != QMessageBox.StandardButton.Yes: return
        
        success, msg = self.controller.replace_sprite_sheet(mod_folder, file_path)
        if success:
            self._current_loaded_mod = None
            self._on_mod_changed(mod_folder) # Force full reload to refresh the live preview panels
            QMessageBox.information(self, "Success", "Sprite sheet updated successfully!")
            return
        
        QMessageBox.warning(self, "Error", f"Failed to replace sprite sheet: {msg}")

    def _on_resize_sheet_clicked(self) -> None:
        mod_folder: Optional[str] = self._current_loaded_mod
        if mod_folder is None:
            return
        info = self.controller.get_sheet_info()
        sw, sh = info.width, info.height
        if sw <= 0 or sh <= 0:
            QMessageBox.warning(self, "No Sprite Sheet", "No sprite sheet image is currently loaded.")
            return
        cols, rows = self.controller.get_global_grid()
        is_static: bool = self.controller.manager.is_static
        dlg = ResizeSpriteDialog(sw, sh, cols, rows, is_static, self)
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
                self, "Success", f"Resized sprite sheet to {params.width} × {params.height} px!"
            )
        else:
            QMessageBox.warning(self, "Error", "Failed to resize sprite sheet.")

    def _on_open_sprite_editor_clicked(self) -> None:
        mod_folder: Optional[str] = self._current_loaded_mod
        if mod_folder is None:
            return
        from ..sprite_editor import SpriteEditorWindow

        if self._has_unsaved_changes:
            reply = QMessageBox.question(
                self,
                "Unsaved Config Changes",
                "You have unsaved Mod Editor changes. Save them before opening the "
                "Sprite Editor so grid updates stay in sync?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.Yes:
                self._save_changes(show_confirmation=False)

        win = self.sprite_editor_window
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
