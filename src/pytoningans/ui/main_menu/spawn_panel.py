from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QPushButton, QLabel, QComboBox, QFrame,
    QSpinBox, QHBoxLayout, QCheckBox, QDialog, QMessageBox
)
from PySide6.QtCore import Signal, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QScreen, QPixmap

from ...core.world import WorldOverlay
from ...core.settings import SettingsManager
from ...core.spawning import SpawnAreaMode
from ..hints import HintSpec, create_section_header_with_hint
from ..loading_screen import StartupLoadingScreen, run_with_loading
from ..mod_catalog import (
    ModPickerPopup, clear_mod_preview_cache, load_mod_preview_pixmap
)
from ..theme import (
    IconLabel,
    PillGroupWidget,
    PillTone,
    UiIcon,
    apply_button_icon,
    entity_type_pill_tone,
    get_active_palette,
)

if TYPE_CHECKING:
    from PySide6.QtCore import QRect
    from ...core.entity_manager import EntityManager
    from ...core.spawning import SpawningSystem
    from ...core.mod_manager.discovery import ModEntryInfo
    from ..theme.tokens import ThemePalette


class SpawnPanel(QWidget):
    """Panel managing object selection, spawn area configuration, and interactive placement."""

    size_change_requested = Signal()

    def __init__(self, manager: EntityManager, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.manager: EntityManager = manager
        self._selected_mod_id: Optional[str] = None
        self._entries_by_id: dict[str, ModEntryInfo] = {}
        self._acknowledged_outdated_ids: set[str] = set()
        self._picker_popup: Optional[ModPickerPopup] = None
        self._picker_dirty: bool = True
        self._setup_ui()
        self._connect_signals()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(8)

        layout.addWidget(
            create_section_header_with_hint(
                "Spawn Objects:",
                HintSpec(
                    title="Spawning Objects",
                    summary=(
                        "Browse installed entities, structures, or items and spawn "
                        "them randomly inside an area or place them directly with "
                        "your cursor."
                    ),
                    tips=(
                        "Use {ui:Avoid Desktop Windows} to prevent spawning inside open windows.",
                        "When multiple monitors are connected, choose a target screen above.",
                    ),
                    shortcuts=("{key:global.cancel_interactive}", "{key:global.context_hint}"),
                    category="Quick Tip",
                    help_topic="builtin:quickstart",
                ),
            )
        )

        # Monitor Selection Row (Shown only if multiple monitors exist)
        self.monitor_layout = QHBoxLayout()
        self.monitor_label = QLabel("Monitor:")
        self.monitor_combo = QComboBox()
        self.monitor_layout.addWidget(self.monitor_label)
        self.monitor_layout.addWidget(self.monitor_combo, stretch=1)
        layout.addLayout(self.monitor_layout)
        self._populate_monitors()

        # Target Mod Selector with Quick Inline Preview
        self.mod_selector_frame = QFrame()
        self.mod_selector_frame.setObjectName("ActionRow")
        selector_layout = QHBoxLayout(self.mod_selector_frame)
        selector_layout.setContentsMargins(8, 6, 8, 6)
        selector_layout.setSpacing(8)

        self.selected_thumb_lbl = QLabel()
        self.selected_thumb_lbl.setFixedSize(36, 36)
        self.selected_thumb_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.selected_thumb_lbl.setObjectName("ThumbPreviewBox")
        selector_layout.addWidget(self.selected_thumb_lbl)

        info_col = QVBoxLayout()
        info_col.setContentsMargins(0, 0, 0, 0)
        info_col.setSpacing(3)
        self.selected_name_lbl = QLabel("No mod selected")
        self.selected_name_lbl.setStyleSheet("font-weight: bold;")
        self.selected_meta_pills = PillGroupWidget(self, h_spacing=4, v_spacing=3)
        self.selected_meta_empty_lbl = QLabel("")
        self.selected_meta_empty_lbl.setObjectName("HelperText")
        info_col.addWidget(self.selected_name_lbl)
        info_col.addWidget(self.selected_meta_pills)
        info_col.addWidget(self.selected_meta_empty_lbl)
        selector_layout.addLayout(info_col, stretch=1)

        self.select_mod_btn = QPushButton("Browse")
        apply_button_icon(self.select_mod_btn, UiIcon.ARROW_DOWN, size=11)
        self.select_mod_btn.setObjectName("RowBtn")
        self.select_mod_btn.setToolTip("Open searchable, sortable mod picker")
        self.select_mod_btn.clicked.connect(self._on_browse_mods_clicked)
        selector_layout.addWidget(self.select_mod_btn)

        self.refresh_mods_btn = QPushButton("")
        apply_button_icon(self.refresh_mods_btn, UiIcon.REFRESH, size=14)
        self.refresh_mods_btn.setObjectName("RowBtn")
        self.refresh_mods_btn.setFixedWidth(30)
        self.refresh_mods_btn.setToolTip("Rescan mods folder from disk")
        self.refresh_mods_btn.clicked.connect(
            lambda: self.refresh_spawn_list(force_refresh=True)
        )
        selector_layout.addWidget(self.refresh_mods_btn)

        layout.addWidget(self.mod_selector_frame)

        self.outdated_warning_lbl = IconLabel(
            "", icon_name=UiIcon.WARNING, icon_size=14, icon_color_token="warning_icon"
        )
        self.outdated_warning_lbl.setWordWrap(True)
        self._style_outdated_warning()
        self.outdated_warning_lbl.hide()
        layout.addWidget(self.outdated_warning_lbl)

        self.limit_warning_lbl = QLabel("")
        self.limit_warning_lbl.setObjectName("StatusWarning")
        self.limit_warning_lbl.setWordWrap(True)
        self.limit_warning_lbl.hide()
        layout.addWidget(self.limit_warning_lbl)

        self._limit_warning_timer = QTimer(self)
        self._limit_warning_timer.setSingleShot(True)
        self._limit_warning_timer.timeout.connect(self._hide_limit_warning)

        # Spawning Area Selection Row
        area_layout = QHBoxLayout()
        area_layout.addWidget(QLabel("Area:"))
        self.area_combo = QComboBox()
        self.area_combo.addItem("World Bounds (Full Screen)", SpawnAreaMode.SCREEN)
        self.area_combo.addItem("Ground Level", SpawnAreaMode.GROUND)
        self.area_combo.addItem("Sky / High Air", SpawnAreaMode.SKY)
        self.area_combo.addItem("Custom Region...", SpawnAreaMode.CUSTOM)

        saved_area: str = SettingsManager.get().settings.spawn_area_mode
        area_idx: int = self.area_combo.findData(saved_area)
        if area_idx >= 0:
            self.area_combo.setCurrentIndex(area_idx)
        self.area_combo.currentIndexChanged.connect(self._on_area_changed)
        area_layout.addWidget(self.area_combo, stretch=1)
        layout.addLayout(area_layout)

        # Custom Region Row (Visible only when Custom Region is chosen)
        self.custom_region_frame = QFrame()
        self.custom_region_frame.setObjectName("ActionRow")
        custom_reg_layout = QHBoxLayout(self.custom_region_frame)
        custom_reg_layout.setContentsMargins(8, 4, 8, 4); custom_reg_layout.setSpacing(6)

        self.region_info_label = QLabel("Region: Not Set")
        self.region_info_label.setObjectName("HelperText")
        self.region_info_label.setWordWrap(True)
        self.select_region_btn = QPushButton("Select on Screen")
        self.select_region_btn.setObjectName("RowBtn")
        self.select_region_btn.clicked.connect(self._on_select_region_clicked)

        custom_reg_layout.addWidget(self.region_info_label, stretch=1)
        custom_reg_layout.addWidget(self.select_region_btn)
        layout.addWidget(self.custom_region_frame)
        self.custom_region_frame.setVisible(self.area_combo.currentData() == SpawnAreaMode.CUSTOM)

        # Spawning Options Row (Avoid Desktop Windows)
        options_layout = QHBoxLayout()
        self.avoid_windows_chk = QCheckBox("Avoid Desktop Windows")
        self.avoid_windows_chk.setToolTip(
            "Prevent entities from spawning inside windows to avoid crushing/ejection deaths"
        )
        self.avoid_windows_chk.setChecked(SettingsManager.get().settings.avoid_window_spawn)
        self.avoid_windows_chk.toggled.connect(self._on_avoid_windows_toggled)
        options_layout.addWidget(self.avoid_windows_chk)
        layout.addLayout(options_layout)

        # Actions Row: Amount + Spawn Random + Place with Cursor
        spawn_action_layout = QHBoxLayout(); spawn_action_layout.setSpacing(6)
        self.amount_spin = QSpinBox(); self.amount_spin.setPrefix(" ")
        self.amount_spin.setRange(1, 100); self.amount_spin.setValue(1)
        self.amount_spin.setToolTip("Number of items to spawn")
        self.amount_spin.setMinimumWidth(50)

        self.spawn_btn: QPushButton = QPushButton("Spawn Random")
        self.spawn_btn.clicked.connect(self._on_spawn_clicked)

        self.place_btn: QPushButton = QPushButton("Place with Cursor")
        self.place_btn.setToolTip(
            "Interactively place entities on the desktop with a ghost cursor preview"
        )
        self.place_btn.clicked.connect(self._on_place_clicked)

        spawn_action_layout.addWidget(self.amount_spin)
        spawn_action_layout.addWidget(self.spawn_btn, stretch=1)
        spawn_action_layout.addWidget(self.place_btn, stretch=1)
        layout.addLayout(spawn_action_layout)

        # Interactive Mode Status Banner
        self.placement_banner = QFrame()
        self.placement_banner.setObjectName("ActionRow")
        banner_layout = QHBoxLayout(self.placement_banner)
        banner_layout.setContentsMargins(10, 6, 10, 6); banner_layout.setSpacing(8)

        self.placement_status_label = QLabel("Click to place. [Esc] to cancel.")
        self.placement_status_label.setWordWrap(True)
        self.cancel_interactive_btn = QPushButton("Cancel")
        self.cancel_interactive_btn.setObjectName("RowBtn")
        self.cancel_interactive_btn.clicked.connect(self._on_cancel_interactive_clicked)

        banner_layout.addWidget(self.placement_status_label, stretch=1)
        banner_layout.addWidget(self.cancel_interactive_btn)
        layout.addWidget(self.placement_banner)
        self.placement_banner.hide()

        layout.addStretch()
        self.refresh_spawn_list()

    def _style_outdated_warning(self) -> None:
        p: ThemePalette = get_active_palette()
        self.outdated_warning_lbl.setStyleSheet(
            f"IconLabel {{ background-color: {p.badge_warning_bg}; "
            f"border: 1px solid {p.badge_warning_border}; "
            "border-radius: 4px; padding: 4px 8px; }"
        )
        self.outdated_warning_lbl.set_text_style(
            f"color: {p.badge_warning_text};"
        )

    def refresh_theme(self) -> None:
        """Re-applies themed colors to the outdated warning banner."""
        self._style_outdated_warning()

    def _connect_signals(self) -> None:
        spawning_sys: SpawningSystem = self.manager.spawning_system
        spawning_sys.placement_started.connect(self._on_placement_started)
        spawning_sys.placement_count_changed.connect(self._on_placement_count_changed)
        spawning_sys.placement_ended.connect(self._on_placement_ended)
        spawning_sys.region_selection_started.connect(self._on_region_selection_started)
        spawning_sys.region_selection_ended.connect(self._on_region_selection_ended)

    def _populate_monitors(self) -> None:
        """Populates the monitor combo box if more than one screen is active."""
        self.monitor_combo.clear()
        worlds: list[WorldOverlay] = self.manager.active_worlds

        if len(worlds) <= 1:
            self.monitor_label.hide()
            self.monitor_combo.hide()
            return

        self.monitor_label.show()
        self.monitor_combo.show()

        primary_screen: Optional[QScreen] = QGuiApplication.primaryScreen()
        for i, world in enumerate(worlds):
            is_primary: bool = (world.target_screen == primary_screen)
            label: str = f"Monitor {i + 1} ({'Primary' if is_primary else 'Secondary'})"
            self.monitor_combo.addItem(label, userData=world)

        self.monitor_combo.addItem("Random Monitor", userData="random")

    def refresh_spawn_list(self, force_refresh: bool = False) -> None:
        """Refreshes available mods and updates the inline preview."""
        if force_refresh:
            clear_mod_preview_cache()
        self._picker_dirty = True

        entries: list[ModEntryInfo] = self.manager.mod_manager.get_detailed_mod_list(
            force_refresh=force_refresh
        )
        self._entries_by_id = {e.mod_id: e for e in entries}

        if not entries:
            self._selected_mod_id = None
            self._update_selected_preview(None)
            return

        if self._selected_mod_id not in self._entries_by_id:
            self._selected_mod_id = entries[0].mod_id

        self._update_selected_preview(self._entries_by_id.get(self._selected_mod_id))

    def _update_selected_preview(self, entry: Optional[ModEntryInfo]) -> None:
        """Updates the compact inline sprite thumbnail and metadata labels."""
        if entry is None:
            self.selected_thumb_lbl.setPixmap(QPixmap())
            self.selected_thumb_lbl.setText("—")
            self.selected_name_lbl.setText("No mods available")
            self.selected_meta_pills.clear()
            self.selected_meta_empty_lbl.setText("Install or create a mod")
            self.selected_meta_empty_lbl.show()
            self.outdated_warning_lbl.hide()
            return

        pix: QPixmap = load_mod_preview_pixmap(entry, size=32)
        if not pix.isNull():
            self.selected_thumb_lbl.setText("")
            self.selected_thumb_lbl.setPixmap(pix)
        else:
            self.selected_thumb_lbl.setPixmap(QPixmap())
            self.selected_thumb_lbl.setText("?")

        self.selected_name_lbl.setText(entry.display_name)
        self.selected_meta_empty_lbl.hide()
        meta_pills: list[tuple[str, PillTone]] = [
            (entry.entity_type.capitalize(), entity_type_pill_tone(entry.entity_type)),
            (
                (f"Pack: {entry.pack_name}", PillTone.PACK)
                if entry.pack_name
                else ("Standalone", PillTone.NEUTRAL)
            ),
            (
                (f"v{entry.app_version}", PillTone.MUTED)
                if entry.app_version
                else ("Legacy", PillTone.WARNING)
            ),
        ]
        self.selected_meta_pills.set_pills(meta_pills)
        if entry.is_outdated and entry.outdated_reason:
            self.outdated_warning_lbl.setText(f"Outdated: {entry.outdated_reason}")
            self.outdated_warning_lbl.show()
        else:
            self.outdated_warning_lbl.hide()
        self.size_change_requested.emit()

    def _confirm_outdated_selected(self) -> bool:
        if not self._selected_mod_id:
            return False
        entry: Optional[ModEntryInfo] = self._entries_by_id.get(self._selected_mod_id)
        if entry is None or not entry.is_outdated:
            return True
        if entry.mod_id in self._acknowledged_outdated_ids:
            return True
        reply = QMessageBox.warning(
            self,
            "Outdated Mod Warning",
            f"'{entry.display_name}' may not be fully compatible with this version of PyToNingans.\n\n"
            f"{entry.outdated_reason}\n\n"
            "Do you want to continue spawning it anyway?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._acknowledged_outdated_ids.add(entry.mod_id)
            return True
        return False

    def preload_picker(self) -> None:
        """Initializes and populates the cached ModPickerPopup without showing it."""
        if self._picker_popup is not None:
            return
        popup = ModPickerPopup(
            self.manager.mod_manager,
            current_mod_id=self._selected_mod_id,
            parent=self,
            defer_initial_populate=True,
        )
        popup.finish_initial_populate()
        self._picker_popup = popup
        self._picker_dirty = False

    def _on_browse_mods_clicked(self) -> None:
        """Opens the cached searchable, sortable mod picker popup."""
        if self._picker_popup is None:
            def _init_picker(loader: StartupLoadingScreen) -> None:
                popup = ModPickerPopup(
                    self.manager.mod_manager,
                    current_mod_id=self._selected_mod_id,
                    parent=self,
                    defer_initial_populate=True,
                )
                loader.set_progress(
                    65, "Opening Mod Selector...", "Loading installed mods..."
                )
                popup.finish_initial_populate()
                loader.set_progress(100, "Opening Mod Selector...", "Ready!")
                self._picker_popup = popup
                self._picker_dirty = False

            run_with_loading(
                "Opening Mod Selector...",
                "Preparing mod catalog...",
                _init_picker,
            )
        elif self._picker_dirty:
            popup: ModPickerPopup = self._picker_popup

            def _refresh_picker(loader: StartupLoadingScreen) -> None:
                loader.set_progress(
                    60, "Refreshing Mod Selector...", "Updating mod catalog..."
                )
                popup.refresh_from_manager(force_refresh=False)
                self._picker_dirty = False
                loader.set_progress(100, "Refreshing Mod Selector...", "Ready!")

            run_with_loading(
                "Refreshing Mod Selector...",
                "Updating mod catalog...",
                _refresh_picker,
            )

        if self._picker_popup is None:
            return
        if self._picker_popup.exec() == QDialog.DialogCode.Accepted:
            chosen_id: Optional[str] = self._picker_popup.selected_mod_id
            if not chosen_id:
                return
            self._selected_mod_id = chosen_id
            if self._picker_popup.outdated_confirmed:
                self._acknowledged_outdated_ids.add(chosen_id)
            entry: Optional[ModEntryInfo] = self._entries_by_id.get(chosen_id)
            if entry is None:
                self.refresh_spawn_list()
            else:
                self._update_selected_preview(entry)

    def cleanup(self) -> None:
        """Destroys cached child dialogs on application shutdown."""
        if self._picker_popup is not None:
            self._picker_popup.close()
            self._picker_popup.deleteLater()
            self._picker_popup = None

    def _on_area_changed(self, _: int) -> None:
        mode: str = self.area_combo.currentData()
        self.custom_region_frame.setVisible(mode == SpawnAreaMode.CUSTOM)
        SettingsManager.get().update_settings(spawn_area_mode=mode)
        self.size_change_requested.emit()

    def _on_avoid_windows_toggled(self, checked: bool) -> None:
        SettingsManager.get().update_settings(avoid_window_spawn=checked)

    def _on_select_region_clicked(self) -> None:
        self.manager.spawning_system.start_region_selection()

    def _show_limit_warning(self, message: str) -> None:
        self.limit_warning_lbl.setText(message)
        self.limit_warning_lbl.show()
        self._limit_warning_timer.start(4500)
        self.size_change_requested.emit()

    def _hide_limit_warning(self) -> None:
        self._limit_warning_timer.stop()
        if self.limit_warning_lbl.isVisible():
            self.limit_warning_lbl.hide()
            self.size_change_requested.emit()

    def _on_place_clicked(self) -> None:
        selected_mod: Optional[str] = self._selected_mod_id
        if not selected_mod: return
        if not self._confirm_outdated_selected():
            return
        self._hide_limit_warning()
        amount: int = self.amount_spin.value()
        avoid_win: bool = self.avoid_windows_chk.isChecked()
        self.manager.spawning_system.start_placement(selected_mod, amount, avoid_win)
        if (
            not self.manager.spawning_system.is_placing
            and self.manager.last_spawn_block_reason
        ):
            self._show_limit_warning(self.manager.last_spawn_block_reason)

    def _on_cancel_interactive_clicked(self) -> None:
        self.manager.spawning_system.cancel_all()

    def _on_placement_started(self, mod_name: str, count: int) -> None:
        self.placement_status_label.setText(
            f"Placing '{mod_name}' ({count} left)\n"
            "Click to spawn, Esc to cancel"
        )
        self.placement_banner.show()
        self.place_btn.setEnabled(False)
        self.spawn_btn.setEnabled(False)
        self.size_change_requested.emit()

    def _on_placement_count_changed(self, count: int) -> None:
        mod_name: str = self.manager.spawning_system.placement_mod_name
        self.placement_status_label.setText(
            f"Placing '{mod_name}' ({count} left)\n"
            "Click to spawn, Esc to cancel"
        )
        self.size_change_requested.emit()

    def _on_placement_ended(self) -> None:
        self.placement_banner.hide()
        self.place_btn.setEnabled(True)
        self.spawn_btn.setEnabled(True)
        if self.manager.last_spawn_block_reason:
            self._show_limit_warning(self.manager.last_spawn_block_reason)
        self.size_change_requested.emit()

    def _on_region_selection_started(self) -> None:
        self.placement_status_label.setText(
            "Click and drag on screen to select region.\nEsc to cancel."
        )
        self.placement_banner.show()
        self.select_region_btn.setEnabled(False)
        self.size_change_requested.emit()

    def _on_region_selection_ended(self, succeeded: bool, rect: QRect) -> None:
        self.placement_banner.hide()
        self.select_region_btn.setEnabled(True)
        if succeeded and not rect.isEmpty():
            self.region_info_label.setText(
                f"Region: {rect.width()}x{rect.height()} "
                f"at ({rect.x()},{rect.y()})"
            )
        self.size_change_requested.emit()

    def _on_spawn_clicked(self) -> None:
        selected_mod: Optional[str] = self._selected_mod_id
        if not selected_mod or not self.manager.active_worlds:
            return
        if not self._confirm_outdated_selected():
            return

        selected_target: Optional[str] = (
            self.monitor_combo.currentData() if self.monitor_combo.isVisible() else None
        )
        amount: int = self.amount_spin.value()
        area_mode: str = self.area_combo.currentData()
        avoid_win: bool = self.avoid_windows_chk.isChecked()
        custom_rect: Optional[QRect] = (
            self.manager.spawning_system.custom_region
            if area_mode == SpawnAreaMode.CUSTOM else None
        )

        target_world: Optional[WorldOverlay]
        if selected_target == "random":
            target_world = None
        elif isinstance(selected_target, WorldOverlay):
            target_world = selected_target
        else:
            target_world = self.manager.active_worlds[0]

        self._hide_limit_warning()
        spawned = self.manager.spawning_system.spawn_random(
            mod_folder=selected_mod,
            amount=amount,
            target_world=target_world,
            area_mode=area_mode,
            custom_rect=custom_rect,
            avoid_windows=avoid_win,
        )
        reason: str = self.manager.last_spawn_block_reason
        if reason:
            if spawned:
                self._show_limit_warning(f"Spawned {len(spawned)}/{amount}: {reason}")
            else:
                self._show_limit_warning(reason)

