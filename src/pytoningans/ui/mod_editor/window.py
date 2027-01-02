from __future__ import annotations

from typing import Callable, Optional, TYPE_CHECKING, cast

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from ...core.audio import AudioManager, SystemSound
from ...core.constants import EntityType
from ...core.discord_rpc import DiscordRPCManager
from ...core.mod_manager import (
    CURRENT_CONFIG_VERSION,
    ModManager,
    get_mod_type_display,
)
from ...ui.hints import set_window_help_topic
from ...ui.mod_editor.actions_mixin import _ModEditorActionsMixin
from ...ui.mod_editor.components import CollapsibleSection, CustomSizeGrip
from ...ui.mod_editor.controller import ModEditorController
from ...ui.mod_editor.panels import (
    AnimationSubsystem,
    BasePanel,
    DependenciesPanel,
    InstanceNamesPanel,
    ModPackControllerPanel,
    TagsPanel,
)
from ...ui.theme import PillGroupWidget, UiIcon, apply_button_icon, repolish
from ...ui.title_bar import CustomTitleBar
from ...ui.tutorial import TourId, create_titlebar_tour_button
from ...utils import get_main_icon

if TYPE_CHECKING:
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QCloseEvent, QResizeEvent, QScreen
    from PySide6.QtWidgets import QAbstractButton
    from ...core.mod_manager import ModPack
    from ..sprite_editor import SpriteEditorWindow
    from .panels import (
        BehaviorScriptPanel,
        BehaviorStatsPanel,
        DialoguePanel,
        ItemBehaviorPanel,
        PhysicsPanel,
        SoundPanel,
        StructureBehaviorPanel,
    )


class ModEditorWindow(_ModEditorActionsMixin, QWidget):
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
        self._was_maximized: bool = False
        self._pre_maximize_preview_height: Optional[int] = None

        # Lazily materialized secondary tab panels
        self._physics_panel: Optional[PhysicsPanel] = None
        self._behavior_stats: Optional[BehaviorStatsPanel] = None
        self._behavior_script: Optional[BehaviorScriptPanel] = None
        self._structure_behavior: Optional[StructureBehaviorPanel] = None
        self._item_behavior: Optional[ItemBehaviorPanel] = None
        self._dialogue_panel: Optional[DialoguePanel] = None
        self._sound_panel: Optional[SoundPanel] = None
        self._physics_needs_load: bool = False
        self._behavior_needs_load: bool = False
        self._general_panels: list[BasePanel] = []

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

    def is_physics_tab_loaded(self) -> bool:
        """Returns True if the lazy Physics tab has been materialized."""
        return self._physics_panel is not None

    def is_behavior_tab_loaded(self) -> bool:
        """Returns True if the lazy Behavior & Scripts tab has been materialized."""
        return self._behavior_stats is not None

    @property
    def physics_panel(self) -> PhysicsPanel:
        return self._ensure_physics_tab_built()

    @property
    def behavior_stats(self) -> BehaviorStatsPanel:
        self._ensure_behavior_tab_built()
        return cast("BehaviorStatsPanel", self._behavior_stats)

    @property
    def behavior_script(self) -> BehaviorScriptPanel:
        self._ensure_behavior_tab_built()
        return cast("BehaviorScriptPanel", self._behavior_script)

    @property
    def structure_behavior(self) -> StructureBehaviorPanel:
        self._ensure_behavior_tab_built()
        return cast("StructureBehaviorPanel", self._structure_behavior)

    @property
    def item_behavior(self) -> ItemBehaviorPanel:
        self._ensure_behavior_tab_built()
        return cast("ItemBehaviorPanel", self._item_behavior)

    @property
    def dialogue_panel(self) -> DialoguePanel:
        self._ensure_behavior_tab_built()
        return cast("DialoguePanel", self._dialogue_panel)

    @property
    def sound_panel(self) -> SoundPanel:
        self._ensure_behavior_tab_built()
        return cast("SoundPanel", self._sound_panel)

    @property
    def panels(self) -> list[BasePanel]:
        """Returns all currently materialized Mod Editor panels."""
        active: list[BasePanel] = list(self._general_panels)
        if self._physics_panel is not None:
            active.append(self._physics_panel)
        if self._behavior_stats is not None:
            active.extend(
                cast(
                    "list[BasePanel]",
                    [
                        self._dialogue_panel,
                        self._sound_panel,
                        self._behavior_stats,
                        self._behavior_script,
                        self._structure_behavior,
                        self._item_behavior,
                    ],
                )
            )
        return active

    def _stop_sound_preview(self) -> None:
        if self._sound_panel is not None:
            self._sound_panel.preview_bar.stop()

    def _check_initial_load(self) -> None:
        """
        Loads the initial target mod requested by the caller,
        or falls back to the first mod.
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
            self._current_loaded_mod is not None
            and self._current_loaded_mod != mod_folder
            and not force_reload
            and not self.confirm_unsaved_changes(action_label="switching mods")
        ):
            return False
        if force_reload or self._current_loaded_mod != mod_folder:
            self._stop_sound_preview()
            if force_reload:
                self._current_loaded_mod = None
            return self._on_mod_changed(mod_folder, defer_warnings=defer_warnings)
        return True

    def _refresh_unsaved_indicator(self) -> bool:
        dirty: bool = bool(
            self._current_loaded_mod is not None
            and self.controller.has_unsaved_changes()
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
            self._stop_sound_preview()
            self._reload_current_mod_from_disk()
            return True
        if clicked == cancel_btn:
            return False
        return False

    def clear_loaded_mod(self, *, hide_window: bool = False) -> None:
        """Clears the active mod state and stops timers/audio previews."""
        self._stop_sound_preview()
        self._dirty_check_timer.stop()
        if self.anim_sys is not None and self.anim_sys._preview_timer:
            self.anim_sys._preview_timer.stop()
        self.anim_sys.crop_check.setChecked(False)
        self._current_loaded_mod = None
        self._physics_needs_load = False
        self._behavior_needs_load = False
        self.controller.clear_snapshot()
        self._has_unsaved_changes = False
        self.unsaved_badge.hide()
        if hide_window and self.isVisible():
            DiscordRPCManager.get().pop_context("mod_editor")
            self.hide()

    def prepare_for_show(self) -> None:
        """Restarts active timers and refreshes indicators before showing the cached editor."""
        if (
            self._current_loaded_mod is not None
            and not self._dirty_check_timer.isActive()
        ):
            self._dirty_check_timer.start()
        if (
            self.anim_sys is not None
            and self.anim_sys._preview_timer
            and not self.anim_sys.manual_mode_btn.isChecked()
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
        mod_name: str = (
            self.controller.get_mod_name() or self._current_loaded_mod or "Mod"
        )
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

    def _make_scroll(self, parent: QWidget) -> tuple[QScrollArea, QWidget, QVBoxLayout]:
        scroll = QScrollArea(parent)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
        )
        scroll.viewport().setAutoFillBackground(False)
        inner = QWidget(scroll.viewport())
        inner_layout = QVBoxLayout(inner)
        inner_layout.setContentsMargins(8, 8, 8, 8)
        inner_layout.setSpacing(8)
        inner_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(inner)
        return scroll, inner, inner_layout

    def _setup_ui(self) -> None:
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.resize(1150, 680)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        self.title_bar = CustomTitleBar(self, "Mod Editor")
        self.title_bar.add_action_widget(
            create_titlebar_tour_button(self, TourId.MOD_EDITOR)
        )
        set_window_help_topic(self, "builtin:mod_editor")
        main_layout.addWidget(self.title_bar)

        content_widget = QWidget(self)
        content_layout = QVBoxLayout(content_widget)
        content_layout.setContentsMargins(16, 12, 16, 5)
        main_layout.addWidget(content_widget, stretch=1)

        # Responsive Splitter: Left Preview Pane | Right Categorized Tabs
        self.splitter = QSplitter(Qt.Orientation.Horizontal, content_widget)
        self.splitter.setObjectName("EditorSplitter")
        content_layout.addWidget(self.splitter, stretch=1)

        left_scroll, left_inner, self.left_layout = self._make_scroll(self.splitter)

        self.sheet_info_strip = QFrame(left_inner)
        self.sheet_info_strip.setObjectName("BannerStrip")
        strip_layout = QHBoxLayout(self.sheet_info_strip)
        strip_layout.setContentsMargins(8, 5, 8, 5)
        strip_layout.setSpacing(0)
        self.sheet_info_pills = PillGroupWidget(
            self.sheet_info_strip,
            h_spacing=6,
            v_spacing=3,
            align_center=True,
            hide_when_empty=False,
        )
        strip_layout.addWidget(self.sheet_info_pills)

        # Instantiate eager subsystems (Left Preview + General + Animations)
        self.anim_sys = AnimationSubsystem(self.controller, self.sheet_info_pills)
        self.anim_sys.preview_label.physics_editable = True
        self.instance_names_panel = InstanceNamesPanel(self.controller)
        self.tags_panel = TagsPanel(self.controller)
        self.dependencies_panel = DependenciesPanel(self.controller)
        self.modpack_controller_panel = ModPackControllerPanel(self.controller)

        self._general_panels = [
            self.anim_sys,
            self.instance_names_panel,
            self.tags_panel,
            self.dependencies_panel,
            self.modpack_controller_panel,
        ]

        # Build Top Mod Header inside Left Preview Pane
        mod_header_layout = QVBoxLayout()
        mod_header_layout.setContentsMargins(0, 0, 0, 4)
        mod_header_layout.setSpacing(4)

        top_row = QHBoxLayout()
        self.mod_context_label = QLabel("STANDALONE MOD", left_inner)
        self.mod_context_label.setObjectName("ModContextStandalone")
        top_row.addWidget(self.mod_context_label)
        top_row.addStretch()

        self.switch_mod_btn = QPushButton("Switch Mod...", left_inner)
        self.switch_mod_btn.setToolTip("Focus Mod Manager Hub to select another mod to edit")
        top_row.addWidget(self.switch_mod_btn)
        mod_header_layout.addLayout(top_row)

        pill_row = QHBoxLayout()
        pill_row.setSpacing(6)
        self.target_mod_label = QLabel("No mod selected", left_inner)
        self.target_mod_label.setObjectName("PillModName")
        pill_row.addWidget(self.target_mod_label)

        # Entity type badge
        self.type_badge = QLabel(left_inner)
        self.type_badge.setObjectName("PillEntityType")
        pill_row.addWidget(self.type_badge)

        # Version indicator
        self.version_label = QLabel("v?", left_inner)
        self._set_version_pill_style(is_legacy=False)
        pill_row.addWidget(self.version_label)

        self.unsaved_badge = QLabel("Unsaved", left_inner)
        self.unsaved_badge.setObjectName("PillUnsaved")
        self.unsaved_badge.setToolTip("You have unsaved changes for this mod")
        self.unsaved_badge.hide()
        pill_row.addWidget(self.unsaved_badge)
        pill_row.addStretch()
        mod_header_layout.addLayout(pill_row)

        self.left_layout.addLayout(mod_header_layout)
        self.left_layout.addWidget(self.sheet_info_strip)
        self.left_layout.addWidget(self.anim_sys.preview_panel)

        # Replace and Resize Sprite Sheet Buttons below preview
        sheet_layout = QHBoxLayout()
        self.change_sheet_btn = QPushButton("Replace Sprite Sheet", left_inner)
        self.resize_sheet_btn = QPushButton("Resize Sprite Sheet", left_inner)
        self.open_sprite_editor_btn = QPushButton("Sprite Editor", left_inner)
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
        self.category_tabs = QTabWidget(self.splitter)

        general_scroll, general_inner, general_layout = self._make_scroll(self.category_tabs)
        name_layout = QHBoxLayout()
        name_layout.addWidget(QLabel("Display Name:", general_inner))
        self.name_input = QLineEdit(general_inner)
        self.name_input.setPlaceholderText("e.g. My Cool Entity")
        name_layout.addWidget(self.name_input)
        general_layout.addLayout(name_layout)
        general_layout.addWidget(self.instance_names_panel)
        general_layout.addWidget(self.tags_panel)
        general_layout.addWidget(self.dependencies_panel)
        general_layout.addWidget(self.modpack_controller_panel)
        self.modpack_controller_panel.hide()

        anim_scroll, anim_inner, anim_layout = self._make_scroll(self.category_tabs)
        header_lbl = QLabel(
            "Grid automatically splits your sprite sheet. Ensure every state is mapped.",
            anim_inner,
        )
        header_lbl.setObjectName("HelperText")
        header_lbl.setWordWrap(True)
        anim_layout.addWidget(header_lbl)
        anim_layout.addWidget(self.anim_sys.grid_panel)
        anim_layout.addWidget(self.anim_sys.state_panel)
        anim_layout.addWidget(self.anim_sys.debug_panel)

        # Empty scroll-area placeholders for lazy Physics & Behavior tabs
        physics_scroll, self._physics_inner, self._physics_layout = self._make_scroll(
            self.category_tabs
        )
        behavior_scroll, self._behavior_inner, self._behavior_layout = self._make_scroll(
            self.category_tabs
        )
        self.right_layout = self._behavior_layout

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

        # Footer
        footer_layout = QHBoxLayout()
        footer_layout.setContentsMargins(20, 10, 0, 15)

        self.open_folder_btn = QPushButton("Open Mod Folder", self)
        self.open_folder_btn.setMinimumSize(140, 35)

        self.publish_btn = QPushButton("Publish / Export", self)
        self.publish_btn.setObjectName("SuccessBtn")
        self.publish_btn.setMinimumSize(150, 35)
        self.publish_btn.setToolTip(
            "Package and publish this mod or pack to the community catalog"
        )

        self.reload_btn = QPushButton("Discard Unsaved Changes", self)
        self.reload_btn.setMinimumSize(180, 35)

        self.save_btn = QPushButton("Save config.json", self)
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

    def _on_attack_range_changed(self) -> None:
        if self._physics_panel is not None:
            self._physics_panel.refresh_attack_range()

    def _ensure_physics_tab_built(self) -> PhysicsPanel:
        if self._physics_panel is not None:
            return self._physics_panel
        from .panels.physics_panel import PhysicsPanel

        panel = PhysicsPanel(
            self.controller,
            preview_label=self.anim_sys.preview_label,
            parent=self._physics_inner,
        )
        self._physics_panel = panel
        self._physics_layout.addWidget(panel)

        self.anim_sys.active_animation_changed.connect(panel.set_active_animation)
        self.anim_sys.manual_frame_changed.connect(panel.set_active_frame)
        panel.animation_selected.connect(self.anim_sys.select_animation)
        panel.frame_selected.connect(self.anim_sys.set_manual_frame)
        panel.section.btn.toggled.connect(self._on_physics_section_toggled)

        if self._current_loaded_mod is not None and self._physics_needs_load:
            panel.load_data()
            self._physics_needs_load = False
        return panel

    def _sync_behavior_panel_visibility(self) -> None:
        if (
            self._dialogue_panel is None
            or self._behavior_script is None
            or self._behavior_stats is None
            or self._structure_behavior is None
            or self._item_behavior is None
        ):
            return
        entity_type: str = self.controller.manager.entity_type
        if entity_type == EntityType.STRUCTURE:
            self._dialogue_panel.hide()
            self._behavior_script.hide()
            self._behavior_stats.hide()
            self._structure_behavior.show()
            self._item_behavior.hide()
        elif entity_type == EntityType.ITEM:
            self._dialogue_panel.hide()
            self._behavior_script.hide()
            self._behavior_stats.hide()
            self._structure_behavior.hide()
            self._item_behavior.show()
        else:
            self._dialogue_panel.show()
            self._behavior_script.show()
            self._behavior_stats.show()
            self._structure_behavior.hide()
            self._item_behavior.hide()

    def _ensure_behavior_tab_built(self) -> None:
        if self._behavior_stats is not None:
            return
        from .panels.behavior_panel import (
            BehaviorScriptPanel,
            BehaviorStatsPanel,
            ItemBehaviorPanel,
            StructureBehaviorPanel,
        )
        from .panels.dialogue_panel import DialoguePanel
        from .panels.sound_panel import SoundPanel

        self._behavior_stats = BehaviorStatsPanel(self.controller)
        self._structure_behavior = StructureBehaviorPanel(self.controller)
        self._item_behavior = ItemBehaviorPanel(self.controller)
        self._behavior_script = BehaviorScriptPanel(self.controller)
        self._dialogue_panel = DialoguePanel(
            self.controller, parent=self._behavior_inner
        )
        self._sound_panel = SoundPanel(self.controller, parent=self._behavior_inner)

        self._behavior_layout.addWidget(self._behavior_stats)
        self._behavior_layout.addWidget(self._structure_behavior)
        self._behavior_layout.addWidget(self._item_behavior)
        self._behavior_layout.addWidget(self._behavior_script)
        self._behavior_layout.addWidget(self._dialogue_panel)
        self._behavior_layout.addWidget(self._sound_panel)
        self._structure_behavior.hide()
        self._item_behavior.hide()

        self._behavior_stats.attack_range_changed.connect(self._on_attack_range_changed)
        self._behavior_stats.can_drag_changed.connect(
            self.anim_sys.refresh_state_mappings
        )

        self._sync_behavior_panel_visibility()
        if self._current_loaded_mod is not None and self._behavior_needs_load:
            for panel in (
                self._behavior_stats,
                self._structure_behavior,
                self._item_behavior,
                self._behavior_script,
                self._dialogue_panel,
                self._sound_panel,
            ):
                if panel is not None:
                    panel.load_data()
            self._behavior_needs_load = False

    def _on_category_tab_changed(self, index: int) -> None:
        if self._previous_tab_idx != index:
            prev_widget = self.category_tabs.widget(self._previous_tab_idx)
            if prev_widget is not None:
                for sec in prev_widget.findChildren(CollapsibleSection):
                    if sec.btn.isChecked():
                        sec.btn.setChecked(False)
            if self._previous_tab_idx == self._physics_tab_idx:
                self.anim_sys.physics_overlay_check.setChecked(False)
                if self._physics_panel is not None:
                    self._physics_panel.show_range_check.setChecked(False)
                if not self.anim_sys.range_check.isChecked():
                    self.anim_sys.preview_label.show_attack_range = False
                    self.anim_sys.preview_label.update()
            elif self._previous_tab_idx == self._anim_tab_idx:
                self.anim_sys.crop_check.setChecked(False)

        self._previous_tab_idx = index
        if index == self._physics_tab_idx:
            panel = self._ensure_physics_tab_built()
            if not panel.section.btn.isChecked():
                panel.section.btn.setChecked(True)
            else:
                self.anim_sys.physics_overlay_check.setChecked(True)
                panel.load_data()
        elif index == self._behavior_tab_idx:
            self._ensure_behavior_tab_built()

    def _on_physics_section_toggled(self, expanded: bool) -> None:
        self.anim_sys.physics_overlay_check.setChecked(expanded)
        if expanded and self._physics_panel is not None:
            self._physics_panel.load_data()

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

            for panel in self._general_panels:
                panel.load_data()

            if self._physics_panel is not None:
                self._physics_panel.load_data()
                self._physics_needs_load = False
            else:
                self._physics_needs_load = True

            if self._behavior_stats is not None:
                self._sync_behavior_panel_visibility()
                for panel in (
                    self._behavior_stats,
                    self._structure_behavior,
                    self._item_behavior,
                    self._behavior_script,
                    self._dialogue_panel,
                    self._sound_panel,
                ):
                    if panel is not None:
                        panel.load_data()
                self._behavior_needs_load = False
            else:
                self._behavior_needs_load = True

            self.controller.mark_clean()
            self._has_unsaved_changes = False
            self._update_header_display()
            if self.isVisible():
                self._update_discord_presence()
            return True
        else:
            self._current_loaded_mod = None
            self._physics_needs_load = False
            self._behavior_needs_load = False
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

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            is_max: bool = bool(self.windowState() & Qt.WindowState.WindowMaximized)
            if is_max and not self._was_maximized:
                cur_h: int = self.anim_sys.preview_label.height()
                self._pre_maximize_preview_height = cur_h
                target_h: int = max(420, min(620, int(self.height() * 0.50)))
                if cur_h < target_h:
                    self.anim_sys.preview_panel.set_expanded(
                        True, expanded_height=target_h
                    )
            elif not is_max and self._was_maximized:
                restore_h: int = (
                    self._pre_maximize_preview_height
                    if self._pre_maximize_preview_height is not None
                    else 220
                )
                self.anim_sys.preview_panel.set_preview_height(restore_h)
                self._pre_maximize_preview_height = None
            self._was_maximized = is_max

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
            self._stop_sound_preview()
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
        if self._sound_panel is not None:
            self._sound_panel.preview_bar.cleanup()
        super().closeEvent(event)

    def _on_name_changed(self, text: str) -> None:
        if not text.strip(): return
        self.controller.update_mod_name(text.strip())
        self._refresh_unsaved_indicator()
