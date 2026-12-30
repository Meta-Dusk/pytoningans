from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QWidget,
)
from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal

from pytoningans.core.audio import AudioManager, SystemSound
from pytoningans.core.constants import (
    EntityState, AnimationMeta, EntityType, StructureState, ItemState
)
from ....theme import UiIcon, apply_button_icon
from ..base_panel import BasePanel
from .preview_panel import AnimationPreviewPanel
from .settings_panel import GridSettingsPanel, DebugSettingsPanel
from .state_panel import StateConfigPanel

if TYPE_CHECKING:
    from PySide6.QtWidgets import QLayoutItem
    from enum import StrEnum
    from ...controller import ModEditorController

_ENTITY_STATE_GROUPS: tuple[tuple[str, tuple[EntityState, ...]], ...] = (
    (
        "Core and Interaction",
        (EntityState.IDLE, EntityState.INTERACT, EntityState.DRAG, EntityState.CLICKED),
    ),
    (
        "Movement and Physics",
        (
            EntityState.MOVING,
            EntityState.JUMPING,
            EntityState.FALLING,
            EntityState.CLIMBING,
            EntityState.ROLLING,
        ),
    ),
    (
        "Combat and Lifecycle",
        (EntityState.ATTACK, EntityState.DYING, EntityState.REVIVING),
    ),
)

# TODO: Refactor AnimationSubsystem to be more modular or just have mixins
class AnimationSubsystem(BasePanel):
    """Manages all animation-related UI panels, timers, and state bridging."""

    manual_frame_changed = Signal(int)
    active_animation_changed = Signal(str)

    def __init__(
        self, controller: ModEditorController, dynamic_info_label: QLabel
    ) -> None:
        super().__init__(controller)
        self.info_label: QLabel = dynamic_info_label
        self._is_updating_ui: bool = False
        self._copied_meta: Optional[AnimationMeta] = None
        self._preview_frame: int = 0
        self._last_displayed_frame: int = -1
        self._is_manual_mode: bool = False
        
        self._preview_timer: QTimer = QTimer(self)
        self._preview_timer.timeout.connect(self._update_preview)
        self._preview_timer.setInterval(100)
        
        self._setup_ui()
        self._connect_signals()
        
        self._preview_timer.start()
    
    def _setup_ui(self) -> None:
        self.grid_panel = GridSettingsPanel()
        self.preview_panel = AnimationPreviewPanel()
        self.debug_panel = DebugSettingsPanel()
        self.state_panel = StateConfigPanel()

        # Backward-compatible attribute aliases
        self.cols_spin = self.grid_panel.cols_spin
        self.rows_spin = self.grid_panel.rows_spin
        self.grid_section = self.grid_panel.grid_section
        self.scale_section = self.grid_panel.scale_section
        self.scale_spin = self.grid_panel.scale_spin
        self.smooth_scaling_check = self.grid_panel.smooth_scaling_check
        self.rendered_size_label = self.grid_panel.rendered_size_label

        self.preview_label = self.preview_panel.preview_label
        self.preview_zoom_spin = self.preview_panel.preview_zoom_spin
        self.preview_reset_btn = self.preview_panel.preview_reset_btn
        self.restart_btn = self.preview_panel.restart_btn

        self.debug_section = self.debug_panel.debug_section
        self.borders_check = self.debug_panel.borders_check
        self.range_check = self.debug_panel.range_check
        self.physics_overlay_check = self.debug_panel.physics_overlay_check
        self.manual_mode_btn = self.preview_panel.manual_mode_btn
        self.prev_frame_btn = self.preview_panel.prev_frame_btn
        self.frame_stack = self.preview_panel.frame_stack
        self.live_frame_label = self.preview_panel.live_frame_label
        self.manual_frame_spin = self.preview_panel.frame_spin
        self.next_frame_btn = self.preview_panel.next_frame_btn

        self.state_section = self.state_panel.state_section
        self.state_combo = self.state_panel.state_combo
        self.copy_btn = self.state_panel.copy_btn
        self.paste_btn = self.state_panel.paste_btn
        self.swap_combo = self.state_panel.swap_combo
        self.swap_btn = self.state_panel.swap_btn
        self.row_spin = self.state_panel.row_spin
        self.start_spin = self.state_panel.start_spin
        self.end_spin = self.state_panel.end_spin
        self.loop_check = self.state_panel.loop_check
        self.reverse_check = self.state_panel.reverse_check
        self.crop_check = self.state_panel.crop_check
        self.reset_crop_btn = self.state_panel.reset_crop_btn
        self.apply_all_btn = self.state_panel.apply_all_btn
        self.bake_btn = self.state_panel.bake_btn
        self.cell_width_spin = self.state_panel.cell_width_spin
        self.cell_height_spin = self.state_panel.cell_height_spin
        self.width_spin = self.state_panel.width_spin
        self.height_spin = self.state_panel.height_spin
        self.offset_x_spin = self.state_panel.offset_x_spin
        self.offset_y_spin = self.state_panel.offset_y_spin
        self.fps_spin = self.state_panel.fps_spin

    def load_data(self) -> None:
        self._is_updating_ui = True
        cols, rows = self.controller.get_global_grid()
        self.cols_spin.setValue(cols)
        self.rows_spin.setValue(rows)
        self.scale_spin.setValue(self.controller.get_scale())
        self.smooth_scaling_check.setChecked(self.controller.get_smooth_scaling())
        
        is_static: bool = self.controller.manager.is_static
        self.grid_section.setVisible(not is_static)
        self.restart_btn.setVisible(not is_static)
        self._is_updating_ui = False
        
        self._refresh_dynamic_info()
        self._refresh_state_dropdown()

    def _connect_signals(self) -> None:
        self.cols_spin.valueChanged.connect(self._on_global_edited)
        self.rows_spin.valueChanged.connect(self._on_global_edited)
        self.scale_spin.valueChanged.connect(self._on_scale_edited)
        self.smooth_scaling_check.toggled.connect(self._on_scale_edited)
        
        self.state_combo.currentIndexChanged.connect(self._on_state_changed)
        self.state_panel.add_anim_btn.clicked.connect(self._on_add_animation)
        self.state_panel.rename_anim_btn.clicked.connect(self._on_rename_animation)
        self.state_panel.delete_anim_btn.clicked.connect(self._on_delete_animation)
        self.state_panel.mapping_filter_combo.currentIndexChanged.connect(
            self._apply_state_mapping_filter
        )
        self.copy_btn.clicked.connect(self._on_copy)
        self.paste_btn.clicked.connect(self._on_paste)
        self.swap_btn.clicked.connect(self._on_swap)
        self.restart_btn.clicked.connect(self._restart_preview)
        self.preview_zoom_spin.valueChanged.connect(self.preview_label.set_zoom)
        self.preview_label.zoom_changed.connect(self.preview_zoom_spin.setValue)
        self.preview_reset_btn.clicked.connect(self.preview_label.reset_view)
        
        self.borders_check.stateChanged.connect(self._on_borders_toggled)
        self.range_check.stateChanged.connect(self._on_range_toggled)
        self.physics_overlay_check.stateChanged.connect(self._on_physics_overlay_toggled)
        self.crop_check.stateChanged.connect(self._on_crop_toggled)
        self.manual_mode_btn.toggled.connect(self.set_manual_mode)
        self.prev_frame_btn.clicked.connect(lambda: self.set_manual_frame(self._preview_frame - 1))
        self.next_frame_btn.clicked.connect(lambda: self.set_manual_frame(self._preview_frame + 1))
        self.manual_frame_spin.valueChanged.connect(self._on_manual_frame_spin_changed)
        
        for widget in (
            self.row_spin, self.start_spin, self.end_spin,
            self.cell_width_spin, self.cell_height_spin,
            self.width_spin, self.height_spin,
            self.offset_x_spin, self.offset_y_spin, self.fps_spin
        ):
            widget.valueChanged.connect(self._on_meta_edited)
            
        self.loop_check.stateChanged.connect(self._on_meta_edited)
        self.reverse_check.stateChanged.connect(self._on_meta_edited)
        self.preview_label.crop_updated.connect(self._on_crop_dragged)
        self.preview_label.crop_drag_finished.connect(self._update_preview)
        self.reset_crop_btn.clicked.connect(self._on_reset_crop_clicked)
        self.bake_btn.clicked.connect(self._on_bake_clicked)
        self.apply_all_btn.clicked.connect(self._on_apply_all_clicked)

    # --- Handlers ---
    def _refresh_dynamic_info(self) -> None:
        info = self.controller.get_sheet_info()
        sw, sh, base_w, base_h = info.width, info.height, info.tile_width, info.tile_height
        self.info_label.setText(f"Sheet: {sw} x {sh} px | Base Tile: {base_w} x {base_h} px")
        self._refresh_crop_special_texts(base_w, base_h)
        self._refresh_scale_readout(base_w, base_h)

    def _refresh_crop_special_texts(
        self, base_w: Optional[int] = None, base_h: Optional[int] = None
    ) -> None:
        if base_w is None or base_h is None:
            info = self.controller.get_sheet_info()
            base_w, base_h = info.tile_width, info.tile_height
        cell_w: int = self.cell_width_spin.value()
        cell_h: int = self.cell_height_spin.value()
        stride_w: int = cell_w if cell_w > 0 else base_w
        stride_h: int = cell_h if cell_h > 0 else base_h
        self.cell_width_spin.setSpecialValueText(f"0 (Grid: {base_w}px)")
        self.cell_height_spin.setSpecialValueText(f"0 (Grid: {base_h}px)")
        self.width_spin.setSpecialValueText(f"0 (Auto: {stride_w}px)")
        self.height_spin.setSpecialValueText(f"0 (Auto: {stride_h}px)")

    def _refresh_scale_readout(
        self, base_w: Optional[int] = None, base_h: Optional[int] = None
    ) -> None:
        if base_w is None or base_h is None:
            info = self.controller.get_sheet_info()
            base_w, base_h = info.tile_width, info.tile_height
        scale = self.controller.get_scale()
        out_w = int(round(base_w * scale))
        out_h = int(round(base_h * scale))
        self.rendered_size_label.setText(
            f"Final Size: {base_w}×{base_h} → {out_w}×{out_h} px"
        )

    def _refresh_state_dropdown(self, selected_state: Optional[str] = None) -> None:
        # Determine previous selection as a raw string
        prev_data: Optional[str] = self.state_combo.currentData()
        current_selection: Optional[str] = (
            selected_state or (prev_data if prev_data is not None else None)
        )

        self.state_combo.blockSignals(True)
        self.state_combo.clear()
        
        self.swap_combo.blockSignals(True)
        self.swap_combo.clear()

        anim_names: list[str] = self.controller.get_animation_names()
        target_idx: int = 0
        for i, anim_name in enumerate(anim_names):
            exists, row = self.controller.has_mapped_row(anim_name)
            display_name: str = (
                f"{anim_name} [{'Row ' + str(row) if exists else 'Unmapped'}]"
            )
            
            self.state_combo.addItem(display_name, userData=anim_name)
            self.swap_combo.addItem(anim_name, userData=anim_name)
                
            if current_selection and anim_name == current_selection:
                target_idx = i

        if self.state_combo.count() > 0:
            self.state_combo.setCurrentIndex(target_idx)
            
        if self.swap_combo.count() > 0:
            swap_idx: int = 1 if self.swap_combo.count() > 1 else 0
            self.swap_combo.setCurrentIndex(swap_idx)

        self.state_panel.delete_anim_btn.setEnabled(len(anim_names) > 1)
        self.state_combo.blockSignals(False)
        self.swap_combo.blockSignals(False)

        self.refresh_state_mappings()
        self._on_state_changed()

    def refresh_state_mappings(self, *_) -> None:
        """Rebuilds grouped 2-column State -> Animation mapping controls."""
        groups_layout = self.state_panel.mapping_groups_layout
        while groups_layout.count() > 0:
            item: Optional[QLayoutItem] = groups_layout.takeAt(0)
            if item is None:
                continue
            widget: Optional[QWidget] = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        self.state_panel.state_mapping_combos.clear()
        self.state_panel.state_mapping_preview_btns.clear()
        self.state_panel.state_mapping_cells.clear()
        self.state_panel.state_mapping_groups.clear()

        entity_type: str = self.controller.manager.entity_type
        groups: list[tuple[str, tuple[StrEnum, ...]]]
        state_enum: type[StrEnum]
        if entity_type == EntityType.STRUCTURE:
            state_enum = StructureState
            groups = [("Structure States", tuple(StructureState))]
        elif entity_type == EntityType.ITEM:
            state_enum = ItemState
            groups = [("Item States", tuple(ItemState))]
        else:
            state_enum = EntityState
            groups = list(_ENTITY_STATE_GROUPS)

        grouped_values: set[str] = {s.value for _, items in groups for s in items}
        remaining: tuple[StrEnum, ...] = tuple(
            s for s in state_enum if s.value not in grouped_values
        )
        if remaining:
            groups.append(("Other States", remaining))

        anim_names: list[str] = self.controller.get_animation_names()
        mappings: dict[str, str] = self.controller.get_state_animations()
        can_drag: bool = self.controller.manager.can_drag

        for group_title, states in groups:
            box = QGroupBox(group_title)
            grid = QGridLayout(box)
            grid.setContentsMargins(10, 10, 10, 10)
            grid.setHorizontalSpacing(12)
            grid.setVerticalSpacing(6)
            grid.setColumnStretch(0, 1)
            grid.setColumnStretch(1, 1)

            state_keys: list[str] = []
            for idx_in_group, state in enumerate(states):
                state_val: str = state.value
                state_keys.append(state_val)

                cell = QWidget(box)
                cell_layout = QHBoxLayout(cell)
                cell_layout.setContentsMargins(0, 0, 0, 0)
                cell_layout.setSpacing(6)

                lbl = QLabel(f"{state_val.capitalize()}:", cell)
                lbl.setFixedWidth(74)
                cell_layout.addWidget(lbl)

                combo = QComboBox(cell)
                combo.addItem("(None - Frame 0,0)", userData="")
                for anim_name in anim_names:
                    combo.addItem(anim_name, userData=anim_name)

                mapped_anim: str = mappings.get(state_val, "")
                idx: int = combo.findData(mapped_anim)
                combo.setCurrentIndex(idx if idx >= 0 else 0)

                if entity_type == EntityType.ENTITY:
                    if state_val == EntityState.DRAG and not can_drag:
                        combo.setEnabled(False)
                        combo.setToolTip(
                            "Disabled because 'Allow Dragging' is unchecked in Behavior Stats."
                        )
                    elif state_val == EntityState.CLICKED and can_drag:
                        combo.setEnabled(False)
                        combo.setToolTip(
                            "Disabled while 'Allow Dragging' is enabled (dragging is prioritized on click)."
                        )

                preview_btn = QPushButton("", cell)
                preview_btn.setFixedSize(24, 24)
                preview_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                apply_button_icon(preview_btn, UiIcon.PLAY, size=11)
                preview_btn.setToolTip("Preview mapped animation in Sprite Viewer")
                preview_btn.setEnabled(bool(combo.currentData()))
                preview_btn.clicked.connect(
                    lambda _checked=False, c=combo: self._preview_mapped_animation(c)
                )

                combo.currentIndexChanged.connect(
                    lambda _i, s=state_val, c=combo: self._on_state_mapping_changed(s, c)
                )

                cell_layout.addWidget(combo, stretch=1)
                cell_layout.addWidget(preview_btn)

                grid.addWidget(cell, idx_in_group // 2, idx_in_group % 2)
                self.state_panel.state_mapping_combos[state_val] = combo
                self.state_panel.state_mapping_preview_btns[state_val] = preview_btn
                self.state_panel.state_mapping_cells[state_val] = cell

            groups_layout.addWidget(box)
            self.state_panel.state_mapping_groups.append((box, state_keys))

        self._update_mapping_summary()
        self._apply_state_mapping_filter()

    def _preview_mapped_animation(self, combo: QComboBox) -> None:
        anim_name: str = str(combo.currentData() or "")
        if anim_name:
            self.select_animation(anim_name)

    def _on_state_mapping_changed(self, state_val: str, combo: QComboBox) -> None:
        mapped_anim: str = str(combo.currentData() or "")
        self.controller.set_state_animation(state_val, mapped_anim)
        btn: Optional[QPushButton] = self.state_panel.state_mapping_preview_btns.get(
            state_val
        )
        if btn is not None:
            btn.setEnabled(bool(mapped_anim))
        self._update_mapping_summary()
        self._apply_state_mapping_filter()

    def _update_mapping_summary(self) -> None:
        total: int = len(self.state_panel.state_mapping_combos)
        mapped: int = sum(
            1
            for combo in self.state_panel.state_mapping_combos.values()
            if bool(combo.currentData())
        )
        self.state_panel.mapping_summary_lbl.setText(
            f"{mapped} / {total} states mapped"
        )

    def _apply_state_mapping_filter(self, *_) -> None:
        mode: str = str(self.state_panel.mapping_filter_combo.currentData() or "all")
        for group_box, state_keys in self.state_panel.state_mapping_groups:
            visible_in_group: int = 0
            for key in state_keys:
                cell: Optional[QWidget] = self.state_panel.state_mapping_cells.get(key)
                combo: Optional[QComboBox] = self.state_panel.state_mapping_combos.get(
                    key
                )
                if cell is None or combo is None:
                    continue
                is_mapped: bool = bool(combo.currentData())
                show: bool = (
                    mode == "all" or
                    (mode == "mapped" and is_mapped) or
                    (mode == "unmapped" and not is_mapped)
                )
                cell.setVisible(show)
                if show:
                    visible_in_group += 1
            group_box.setVisible(visible_in_group > 0)

    def _on_add_animation(self) -> None:
        name, ok = QInputDialog.getText(
            self.state_panel,
            "New Animation Config", "Animation name (e.g. singing, walk):"
        )
        if not ok or not name.strip():
            return
        if not self.controller.add_animation(name):
            QMessageBox.warning(
                self.state_panel, "Invalid Name",
                f"Animation '{name.strip()}' already exists or is invalid."
            )
            return
        AudioManager.get().play_ui_action(SystemSound.ACTION_CREATE)
        self._refresh_state_dropdown(selected_state=name.strip())

    def _on_rename_animation(self) -> None:
        old_name: Optional[str] = self.state_combo.currentData()
        if not old_name:
            return
        new_name, ok = QInputDialog.getText(
            self.state_panel, "Rename Animation", f"New name for '{old_name}':", text=old_name
        )
        if not ok or not new_name.strip() or new_name.strip() == old_name:
            return
        if not self.controller.rename_animation(old_name, new_name):
            QMessageBox.warning(
                self.state_panel, "Invalid Name",
                f"Animation '{new_name.strip()}' already exists or is invalid."
            )
            return
        AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)
        self._refresh_state_dropdown(selected_state=new_name.strip())

    def _on_delete_animation(self) -> None:
        name: Optional[str] = self.state_combo.currentData()
        if not name:
            return
        if len(self.controller.get_animation_names()) <= 1:
            QMessageBox.warning(
                self.state_panel, "Cannot Delete", "At least one animation config must remain."
            )
            return
        reply: QMessageBox.StandardButton = QMessageBox.question(
            self.state_panel, "Delete Animation",
            f"Delete animation '{name}'? Any states mapped to it will "
            "fall back to Frame 0,0.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        if reply == QMessageBox.StandardButton.Yes:
            if self.controller.delete_animation(name):
                AudioManager.get().play_ui_action(SystemSound.ACTION_DELETE)
                self._refresh_state_dropdown()

    def _on_global_edited(self, *_) -> None:
        if self._is_updating_ui: return
        self.controller.update_global_grid(self.cols_spin.value(), self.rows_spin.value())
        self._refresh_dynamic_info()
        self._update_preview()

    def _on_scale_edited(self, *_) -> None:
        if self._is_updating_ui:
            return
        self.controller.set_scale(self.scale_spin.value())
        self.controller.set_smooth_scaling(self.smooth_scaling_check.isChecked())
        self._refresh_scale_readout()

    def _on_state_changed(self, *_) -> None:
        state_data = self.state_combo.currentData()
        if state_data is None: return
        
        meta: AnimationMeta = self.controller.get_meta(state_data)
        
        self._is_updating_ui = True
        self.row_spin.setValue(meta.row)
        self.start_spin.setValue(meta.start_frame)
        self.end_spin.setValue(meta.end_frame)
        self.loop_check.setChecked(meta.loop)
        self.reverse_check.setChecked(meta.reverse)
        self.cell_width_spin.setValue(meta.cell_width)
        self.cell_height_spin.setValue(meta.cell_height)
        self.width_spin.setValue(meta.override_width)
        self.height_spin.setValue(meta.override_height)
        self.offset_x_spin.setValue(meta.offset_x)
        self.offset_y_spin.setValue(meta.offset_y)
        self.fps_spin.setValue(meta.fps)
        self._is_updating_ui = False

        self._refresh_crop_special_texts()
        self._preview_timer.setInterval(1000 // max(1, meta.fps))
        self._sync_manual_frame_bounds(meta)
        self.active_animation_changed.emit(state_data)
        self._restart_preview()

    @staticmethod
    def _resolve_playback_frame(
        meta: Optional[AnimationMeta], raw_frame: int
    ) -> tuple[int, int]:
        """Normalizes `raw_frame` to `[0, total_frames - 1]` respecting loop mode."""
        total_frames: int = (
            max(1, (meta.end_frame - meta.start_frame) + 1) if meta else 1
        )
        if meta is None or meta.loop:
            return raw_frame % total_frames, total_frames
        return max(0, min(raw_frame, total_frames - 1)), total_frames

    def _update_live_frame_readout(
        self, frame_idx: int, meta: Optional[AnimationMeta]
    ) -> None:
        total_frames: int = (
            max(1, (meta.end_frame - meta.start_frame) + 1) if meta else 1
        )
        fps: int = meta.fps if meta else 10
        self.live_frame_label.setText(
            f"Frame: {frame_idx}/{total_frames - 1} • {fps} FPS"
        )

    def _sync_manual_frame_bounds(self, meta: Optional[AnimationMeta] = None) -> None:
        if meta is None:
            state: Optional[str] = self.state_combo.currentData()
            if state is None:
                return
            meta = self.controller.get_meta(state)
        total_frames: int = max(1, (meta.end_frame - meta.start_frame) + 1)
        clamped: int = min(max(0, self._preview_frame), total_frames - 1)
        self.manual_frame_spin.blockSignals(True)
        self.manual_frame_spin.setMaximum(total_frames - 1)
        self.manual_frame_spin.setSuffix(f"/{total_frames - 1}")
        self.manual_frame_spin.setValue(clamped)
        self.manual_frame_spin.blockSignals(False)
        self._update_live_frame_readout(clamped, meta)
        self._last_displayed_frame = clamped

    def _on_meta_edited(self, *_) -> None:
        if self._is_updating_ui: return
        state: Optional[str] = self.state_combo.currentData()
        if state is None: return
        
        existing: AnimationMeta = self.controller.get_meta(state)
        new_meta = AnimationMeta(
            row=self.row_spin.value(),
            start_frame=self.start_spin.value(),
            end_frame=self.end_spin.value(),
            loop=self.loop_check.isChecked(),
            reverse=self.reverse_check.isChecked(),
            override_width=self.width_spin.value(),
            override_height=self.height_spin.value(),
            cell_width=self.cell_width_spin.value(),
            cell_height=self.cell_height_spin.value(),
            offset_x=self.offset_x_spin.value(),
            offset_y=self.offset_y_spin.value(),
            fps=self.fps_spin.value(),
            anchor_x=existing.anchor_x,
            anchor_y=existing.anchor_y,
            hitbox_x=existing.hitbox_x,
            hitbox_y=existing.hitbox_y,
            hitbox_w=existing.hitbox_w,
            hitbox_h=existing.hitbox_h,
            has_hold_point=existing.has_hold_point,
            hold_x=existing.hold_x,
            hold_y=existing.hold_y,
            frame_overrides=deepcopy(existing.frame_overrides),
        )
        self.controller.update_meta(state, new_meta)
        self._refresh_crop_special_texts()
        self._sync_manual_frame_bounds(new_meta)
        self._preview_timer.setInterval(1000 // max(1, self.fps_spin.value()))
        if self._is_manual_mode:
            self._update_preview()

    def _on_copy(self) -> None:
        state: Optional[str] = self.state_combo.currentData()
        if state is None: return
        self._copied_meta = deepcopy(self.controller.get_meta(state))
        self.paste_btn.setEnabled(True)

    def _on_paste(self) -> None:
        state: Optional[str] = self.state_combo.currentData()
        if state is None or self._copied_meta is None: return
        self.controller.update_meta(state, deepcopy(self._copied_meta))
        self._refresh_state_dropdown(selected_state=state)
        self._on_state_changed()
        self._restart_preview()

    def _on_swap(self) -> None:
        state_a, state_b = self.state_combo.currentData(), self.swap_combo.currentData()
        if state_a is None or state_b is None or state_a == state_b: return
            
        meta_a: AnimationMeta = deepcopy(self.controller.get_meta(state_a))
        meta_b: AnimationMeta = deepcopy(self.controller.get_meta(state_b))
        self.controller.update_meta(state_a, meta_b)
        self.controller.update_meta(state_b, meta_a)
        self._refresh_state_dropdown(selected_state=state_a)
        self._on_state_changed()
        self._restart_preview()

    def _update_preview(self) -> None:
        state: Optional[str] = self.state_combo.currentData()
        if state is None:
            return

        meta: Optional[AnimationMeta] = self.controller.manager.animations.get(state)
        if not self._is_manual_mode:
            self._preview_frame, total_frames = self._resolve_playback_frame(
                meta, self._preview_frame + 1
            )
        else:
            total_frames = (
                max(1, (meta.end_frame - meta.start_frame) + 1)
                if meta is not None else 1
            )
            self._preview_frame = max(0, min(self._preview_frame, total_frames - 1))

        frame_idx: int = self._preview_frame
        if frame_idx != self._last_displayed_frame:
            self.manual_frame_spin.blockSignals(True)
            self.manual_frame_spin.setValue(frame_idx)
            self.manual_frame_spin.blockSignals(False)
            self._update_live_frame_readout(frame_idx, meta)
            self._last_displayed_frame = frame_idx

        anchor, hitbox = self.controller.manager.get_frame_physics(
            state, frame_idx, anim_override=state
        )
        hold_pt: Optional[QPoint] = self.controller.manager.get_frame_hold_point(
            state, frame_idx, anim_override=state
        )
        is_attack: bool = False
        atk_hitbox = QRect(0, 0, 0, 0)
        if meta is not None:
            mapped_idx: int = (
                frame_idx % total_frames if meta.loop
                else min(frame_idx, total_frames - 1)
            )
            if meta.reverse:
                mapped_idx = (total_frames - 1) - mapped_idx
            ov: Optional[dict[str, Any]] = meta.frame_overrides.get(str(mapped_idx))
            if ov:
                is_attack = bool(ov.get("is_attack_frame", False))
                atk_hitbox = QRect(
                    ov.get("attack_x", 0), ov.get("attack_y", 0),
                    ov.get("attack_w", 0), ov.get("attack_h", 0),
                )

        hb_shape = self.controller.manager.get_frame_hitbox_shape(
            state, frame_idx, anim_override=state
        )
        extra_specs = self.controller.manager.get_frame_extra_hitbox_specs(
            state, frame_idx, anim_override=state
        )
        self.preview_label.attack_range = self.controller.manager.attack_range
        self.preview_label.update_physics_overlay(
            anchor, hitbox, atk_hitbox,
            hold_anchor=hold_pt,
            has_hold_point=hold_pt is not None,
            is_attack_frame=is_attack,
            extra_hitboxes=[(t, r) for t, r, _ in extra_specs],
            hitbox_shape=hb_shape,
            extra_hitbox_shapes=[s for _, _, s in extra_specs],
        )
        
        if self.preview_label.show_crop:
            fixed_pad: Optional[QPoint] = (
                self.preview_label.crop_origin_offset
                if self.preview_label.is_dragging_crop
                else None
            )
            preview = self.controller.get_raw_preview(
                state, frame_idx, fixed_padding=fixed_pad
            )
            frame = preview.canvas
            self.preview_label.crop_rect = preview.crop_rect
            self.preview_label.crop_origin_offset = preview.origin_offset
            self.preview_label.crop_cell_rect = preview.cell_rect
        else:
            self.preview_label.crop_origin_offset = QPoint(0, 0)
            self.preview_label.crop_cell_rect = QRect()
            frame = self.controller.get_frame(state, frame_idx)
            
        self.preview_label.setPixmap(frame) if frame else self.preview_label.setText("No Image")

    def _restart_preview(self) -> None:
        self._last_displayed_frame = -1
        self._preview_frame = 0 if self._is_manual_mode else -1
        self._update_preview()

    def set_manual_mode(self, enabled: bool) -> None:
        self._is_manual_mode = enabled
        self.manual_mode_btn.blockSignals(True)
        self.manual_mode_btn.setChecked(enabled)
        self.manual_mode_btn.setText("Live Mode" if enabled else "Manual Mode")
        apply_button_icon(
            self.manual_mode_btn,
            UiIcon.PLAY if enabled else UiIcon.PAUSE,
            size=12,
        )
        self.manual_mode_btn.blockSignals(False)

        self.prev_frame_btn.setEnabled(enabled)
        self.next_frame_btn.setEnabled(enabled)
        self.frame_stack.setCurrentIndex(1 if enabled else 0)

        meta: Optional[AnimationMeta] = self.controller.manager.animations.get(
            self.state_combo.currentData() or ""
        )
        if enabled:
            self._preview_timer.stop()
            total_frames: int = (
                max(1, (meta.end_frame - meta.start_frame) + 1) if meta else 1
            )
            self._preview_frame = max(0, min(self._preview_frame, total_frames - 1))
            self._sync_manual_frame_bounds(meta)
            self._update_preview()
            self.manual_frame_changed.emit(self._preview_frame)
        else:
            self._sync_manual_frame_bounds(meta)
            self._preview_timer.start()

    def set_manual_frame(self, frame_idx: int) -> None:
        state: Optional[str] = self.state_combo.currentData()
        meta: Optional[AnimationMeta] = self.controller.manager.animations.get(
            state or ""
        )
        total_frames: int = (
            max(1, (meta.end_frame - meta.start_frame) + 1)
            if meta is not None else 1
        )
        clamped: int = max(0, min(frame_idx, total_frames - 1))
        self._preview_frame = clamped
        self.manual_frame_spin.blockSignals(True)
        self.manual_frame_spin.setValue(clamped)
        self.manual_frame_spin.blockSignals(False)
        self._last_displayed_frame = clamped
        if not self._is_manual_mode:
            self.set_manual_mode(True)
        else:
            self._update_preview()
        self.manual_frame_changed.emit(clamped)

    def _on_manual_frame_spin_changed(self, value: int) -> None:
        if self._is_manual_mode:
            self._preview_frame = value
            self._last_displayed_frame = value
            self._update_preview()
            self.manual_frame_changed.emit(value)

    def select_animation(self, anim_name: str) -> None:
        idx: int = self.state_combo.findData(anim_name)
        if idx >= 0 and idx != self.state_combo.currentIndex():
            self.state_combo.setCurrentIndex(idx)

    def _on_physics_overlay_toggled(self, checked: bool) -> None:
        self.preview_label.show_physics_overlay = bool(checked)
        self.preview_label.update()

    def _on_borders_toggled(self, checked: bool) -> None:
        self.preview_label.show_borders = checked
        self.preview_label.update()
        
    def _on_crop_toggled(self, checked: bool) -> None:
        self.preview_label.show_crop = checked
        self._update_preview()
    
    def _on_crop_dragged(self, x: int, y: int, w: int, h: int) -> None:
        """Instantly updates the UI spinboxes while dragging the red overlay."""
        # Block _on_meta_edited from firing prematurely during the fast setValue updates
        self._is_updating_ui = True
        
        self.offset_x_spin.setValue(x)
        self.offset_y_spin.setValue(y)
        self.width_spin.setValue(w)
        self.height_spin.setValue(h)
        
        self._is_updating_ui = False
        
        # Manually trigger the meta save to apply the new coordinates to the Controller
        self._on_meta_edited()
    
    def _on_reset_crop_clicked(self) -> None:
        self._is_updating_ui = True
        self.cell_width_spin.setValue(0)
        self.cell_height_spin.setValue(0)
        self.width_spin.setValue(0)
        self.height_spin.setValue(0)
        self.offset_x_spin.setValue(0)
        self.offset_y_spin.setValue(0)
        self._is_updating_ui = False
        self._on_meta_edited()
        self._update_preview()

    def _on_bake_clicked(self) -> None:
        self.bake_btn.setEnabled(False)
        
        reply: QMessageBox.StandardButton = QMessageBox.question(
            self.state_panel, "Bake Sprite Sheet",
            "This will permanently crop the physical sprite_sheet.png "
            "file and reset your offsets to 0.\n\nAre you sure?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            if self.controller.bake_sprite_sheet():
                self.crop_check.setChecked(False)
                self.preview_label.crop_rect = QRect()
                self.load_data() # Reload UI to reflect the reset 0 offsets
                self._restart_preview()
                QMessageBox.information(
                    self.state_panel, "Success",
                    "Sprite sheet successfully baked and optimized!"
                )
            else:
                QMessageBox.critical(
                    self.state_panel, 
                    "Error", 
                    "Failed to overwrite sprite_sheet.png. Ensure the file isn't open in an image editor."
                )
        
        self.bake_btn.setEnabled(True)
    
    def _on_apply_all_clicked(self) -> None:
        state: Optional[str] = self.state_combo.currentData()
        if state is None: return
        
        reply: QMessageBox.StandardButton = QMessageBox.question(
            self.state_panel, "Apply Crop to All",
            "This will overwrite the Width, Height, Offset X, and Offset Y of "
            "EVERY state with the current state's values.\n\nContinue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            self.controller.apply_crop_to_all(state)
            QMessageBox.information(
                self.state_panel, 
                "Success", 
                "Crop settings successfully applied to all animation states!"
            )
    
    def _on_range_toggled(self, checked: bool) -> None:
        self.preview_label.show_attack_range = checked
        self.preview_label.update()

