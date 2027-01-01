from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QTimer, Signal

from pytoningans.core.constants import AnimationMeta
from pytoningans.ui.theme import PillGroupWidget, PillTone
from ..base_panel import BasePanel
from .mapping_mixin import _AnimationMappingMixin
from .preview_mixin import _AnimationPreviewMixin
from .preview_panel import AnimationPreviewPanel
from .settings_panel import DebugSettingsPanel, GridSettingsPanel
from .state_panel import StateConfigPanel

if TYPE_CHECKING:
    from PySide6.QtWidgets import QLabel
    from ...controller import ModEditorController


class AnimationSubsystem(_AnimationMappingMixin, _AnimationPreviewMixin, BasePanel):
    """Manages all animation-related UI panels, timers, and state bridging."""

    manual_frame_changed = Signal(int)
    active_animation_changed = Signal(str)

    def __init__(
        self,
        controller: ModEditorController,
        dynamic_info_display: PillGroupWidget | QLabel,
    ) -> None:
        super().__init__(controller)
        self.info_label: PillGroupWidget | QLabel = dynamic_info_display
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
        self.prev_frame_btn.clicked.connect(
            lambda: self.set_manual_frame(self._preview_frame - 1)
        )
        self.next_frame_btn.clicked.connect(
            lambda: self.set_manual_frame(self._preview_frame + 1)
        )
        self.manual_frame_spin.valueChanged.connect(self._on_manual_frame_spin_changed)

        for widget in (
            self.row_spin, self.start_spin, self.end_spin,
            self.cell_width_spin, self.cell_height_spin,
            self.width_spin, self.height_spin,
            self.offset_x_spin, self.offset_y_spin, self.fps_spin,
        ):
            widget.valueChanged.connect(self._on_meta_edited)

        self.loop_check.stateChanged.connect(self._on_meta_edited)
        self.reverse_check.stateChanged.connect(self._on_meta_edited)
        self.preview_label.crop_updated.connect(self._on_crop_dragged)
        self.preview_label.crop_drag_finished.connect(self._update_preview)
        self.reset_crop_btn.clicked.connect(self._on_reset_crop_clicked)
        self.bake_btn.clicked.connect(self._on_bake_clicked)
        self.apply_all_btn.clicked.connect(self._on_apply_all_clicked)

    def _refresh_dynamic_info(self) -> None:
        info = self.controller.get_sheet_info()
        sw, sh, base_w, base_h = (
            info.width, info.height, info.tile_width, info.tile_height
        )
        if isinstance(self.info_label, PillGroupWidget):
            self.info_label.set_pills([
                (f"Sheet: {sw} x {sh} px", PillTone.NEUTRAL),
                (f"Base Tile: {base_w} x {base_h} px", PillTone.INFO),
            ])
        else:
            self.info_label.setText(
                f"Sheet: {sw} x {sh} px | Base Tile: {base_w} x {base_h} px"
            )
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
        scale: float = self.controller.get_scale()
        out_w = int(round(base_w * scale))
        out_h = int(round(base_h * scale))
        self.rendered_size_label.setText(
            f"Final Size: {base_w}×{base_h} → {out_w}×{out_h} px"
        )

    def _on_global_edited(self, *_) -> None:
        if self._is_updating_ui:
            return
        self.controller.update_global_grid(
            self.cols_spin.value(), self.rows_spin.value()
        )
        self._refresh_dynamic_info()
        self._update_preview()

    def _on_scale_edited(self, *_) -> None:
        if self._is_updating_ui:
            return
        self.controller.set_scale(self.scale_spin.value())
        self.controller.set_smooth_scaling(self.smooth_scaling_check.isChecked())
        self._refresh_scale_readout()

    def _on_state_changed(self, *_) -> None:
        state_data: Optional[str] = self.state_combo.currentData()
        if state_data is None:
            return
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

    def _on_meta_edited(self, *_) -> None:
        if self._is_updating_ui:
            return
        state: Optional[str] = self.state_combo.currentData()
        if state is None:
            return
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
