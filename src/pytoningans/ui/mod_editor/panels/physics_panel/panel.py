from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import QPoint, QRect, Signal
from PySide6.QtWidgets import QMessageBox, QVBoxLayout

from pytoningans.core.constants import EntityType, HitboxShapeKind
from pytoningans.core.mod_manager.config_io import normalize_hitbox_shape
from ...components import CollapsibleSection
from ..base_panel import BasePanel
from .controls import (
    AnchorGroup,
    BatchActionsGroup,
    CollisionHitboxGroup,
    CombatHitboxGroup,
    HoldAnchorGroup,
    PhysicsTopControls,
    TriggersGroup,
)
from .extra_hitboxes import ExtraHitboxesGroup
from .frame_io import (
    FramePhysicsValues,
    apply_base_physics,
    apply_static_physics,
    magic_propagate_hitboxes,
    read_frame_override_state,
    save_frame_override,
)

if TYPE_CHECKING:
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QWidget
    from pytoningans.core.constants import AnimationMeta
    from ...components import PreviewLabel
    from ...controller import ModEditorController


class PhysicsPanel(BasePanel):
    animation_selected = Signal(str)
    frame_selected = Signal(int)

    def __init__(
        self,
        controller: ModEditorController,
        preview_label: Optional[PreviewLabel] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(controller, parent=parent)
        self.preview_label: Optional[PreviewLabel] = preview_label
        self._is_loading: bool = False
        self._copied_physics: Optional[FramePhysicsValues] = None
        self._setup_ui()
        self._connect_signals()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.section = CollapsibleSection("Physics and Alignment", parent=self)
        layout.addWidget(self.section)
        content = self.section.content_layout

        self.top_controls = PhysicsTopControls()
        self.anchor_group = AnchorGroup()
        self.hitbox_group = CollisionHitboxGroup()
        self.extra_hitboxes_group = ExtraHitboxesGroup()
        self.extra_hitboxes_group.set_default_rect_provider(
            lambda: QRect(
                self.hx_spin.value(),
                self.hy_spin.value(),
                self.hw_spin.value(),
                self.hh_spin.value(),
            )
        )
        self.hold_group = HoldAnchorGroup()
        self.combat_group = CombatHitboxGroup()
        self.triggers_group = TriggersGroup()
        self.actions_group = BatchActionsGroup()

        # Convenience aliases for panel widgets
        self.state_label = self.top_controls.state_label
        self.state_combo = self.top_controls.state_combo
        self.frame_spin = self.top_controls.frame_spin
        self.copy_btn = self.top_controls.copy_btn
        self.paste_btn = self.top_controls.paste_btn
        self.static_indicator = self.top_controls.static_indicator
        self.overlay_hitbox_check = self.top_controls.overlay_hitbox_check
        self.overlay_anchor_check = self.top_controls.overlay_anchor_check
        self.overlay_attack_check = self.top_controls.overlay_attack_check
        self.overlay_hold_check = self.top_controls.overlay_hold_check
        self.overlay_extra_check = self.top_controls.overlay_extra_check
        self.ax_spin = self.anchor_group.ax_spin
        self.ay_spin = self.anchor_group.ay_spin
        self.hx_spin = self.hitbox_group.hx_spin
        self.hy_spin = self.hitbox_group.hy_spin
        self.hw_spin = self.hitbox_group.hw_spin
        self.hh_spin = self.hitbox_group.hh_spin
        self.hitbox_shape_combo = self.hitbox_group.shape_combo
        self.hold_check = self.hold_group.hold_check
        self.hold_x_spin = self.hold_group.hold_x_spin
        self.hold_y_spin = self.hold_group.hold_y_spin
        self.attack_frame_check = self.combat_group.attack_frame_check
        self.show_range_check = self.combat_group.show_range_check
        self.atkx_spin = self.combat_group.atkx_spin
        self.atky_spin = self.combat_group.atky_spin
        self.atkw_spin = self.combat_group.atkw_spin
        self.atkh_spin = self.combat_group.atkh_spin
        self.triggers_input = self.triggers_group.triggers_input
        self.apply_base_btn = self.actions_group.apply_base_btn
        self.magic_btn = self.actions_group.magic_btn

        content.addWidget(self.top_controls)
        content.addWidget(self.anchor_group)
        content.addWidget(self.hitbox_group)
        content.addWidget(self.extra_hitboxes_group)
        content.addWidget(self.hold_group)
        content.addWidget(self.combat_group)
        content.addWidget(self.triggers_group)
        content.addWidget(self.actions_group)

    def _connect_signals(self) -> None:
        self.state_combo.currentIndexChanged.connect(self._on_state_combo_changed)
        self.frame_spin.valueChanged.connect(self._on_frame_spin_changed)

        for check in (
            self.overlay_hitbox_check,
            self.overlay_anchor_check,
            self.overlay_attack_check,
            self.overlay_hold_check,
            self.overlay_extra_check,
        ):
            check.stateChanged.connect(self._on_overlay_toggles_changed)

        self.copy_btn.clicked.connect(self._on_copy)
        self.paste_btn.clicked.connect(self._on_paste)

        if self.preview_label is not None:
            self.preview_label.physics_changed.connect(self._on_canvas_dragged)
            self.preview_label.extra_hitbox_changed.connect(self.extra_hitboxes_group.update_entry_rect)

        self.apply_base_btn.clicked.connect(self._apply_to_base)
        self.hold_check.stateChanged.connect(self._on_hold_check_toggled)
        self.attack_frame_check.stateChanged.connect(self._on_attack_frame_toggled)
        self.show_range_check.stateChanged.connect(self._on_show_range_toggled)
        self.triggers_input.textChanged.connect(self._on_triggers_changed)
        self.magic_btn.clicked.connect(self._on_magic_propagate)

        self.extra_hitboxes_group.entries_changed.connect(self._on_extra_entries_changed)
        self.extra_hitboxes_group.selection_changed.connect(lambda _row: self._sync_extra_overlay())

        for spin in (
            self.ax_spin, self.ay_spin,
            self.hx_spin, self.hy_spin, self.hw_spin, self.hh_spin,
            self.atkx_spin, self.atky_spin, self.atkw_spin, self.atkh_spin,
            self.hold_x_spin, self.hold_y_spin,
        ):
            spin.valueChanged.connect(self._on_spinbox_changed)
        self.hitbox_shape_combo.currentIndexChanged.connect(self._on_spinbox_changed)

    def _is_living_entity(self) -> bool:
        return self.controller.manager.entity_type == EntityType.ENTITY

    def _update_visibility_groups(self) -> None:
        is_living: bool = self._is_living_entity()
        self.hold_group.update_visibility(is_living)
        self.combat_group.update_visibility(is_living)

    def _on_attack_frame_toggled(self, state: int) -> None:
        self._update_visibility_groups()
        if self._is_loading:
            return
        if bool(state) and self.atkw_spin.value() == 0 and self.atkh_spin.value() == 0:
            self.atkx_spin.setValue(self.hx_spin.value())
            self.atky_spin.setValue(self.hy_spin.value())
            self.atkw_spin.setValue(max(10, self.hw_spin.value()))
            self.atkh_spin.setValue(max(10, self.hh_spin.value()))
        self._on_spinbox_changed()

    def _on_hold_check_toggled(self, state: int) -> None:
        self._update_visibility_groups()
        if self._is_loading:
            return
        if bool(state) and self.hold_x_spin.value() == 0 and self.hold_y_spin.value() == 0:
            pixmap: Optional[QPixmap] = (
                self.preview_label.pixmap() if self.preview_label is not None else None
            )
            if pixmap is not None and not pixmap.isNull():
                self.hold_x_spin.setValue(pixmap.width() // 2)
                self.hold_y_spin.setValue(max(0, int(pixmap.height() * 0.2)))
        self._on_spinbox_changed()

    def _sync_states_dropdown(self) -> None:
        prev_data: Optional[str] = self.state_combo.currentData()
        self.state_combo.blockSignals(True)
        self.state_combo.clear()

        target_idx: int = 0
        for i, anim_name in enumerate(self.controller.manager.animations.keys()):
            self.state_combo.addItem(anim_name, userData=anim_name)
            if prev_data is not None and anim_name == prev_data:
                target_idx = i

        if self.state_combo.count() > 0:
            self.state_combo.setCurrentIndex(target_idx)
        self._update_visibility_groups()
        self.state_combo.blockSignals(False)

    def _on_state_combo_changed(self) -> None:
        self.frame_spin.setValue(0)
        state: Optional[str] = self.state_combo.currentData()
        if state and not self._is_loading:
            self.animation_selected.emit(state)
        self.load_data()

    def _on_frame_spin_changed(self, value: int) -> None:
        if not self._is_loading:
            self.frame_selected.emit(value)
        self.load_data()

    def _on_overlay_toggles_changed(self) -> None:
        if self.preview_label is None:
            return
        self.preview_label.show_hitbox_overlay = self.overlay_hitbox_check.isChecked()
        self.preview_label.show_anchor_overlay = self.overlay_anchor_check.isChecked()
        self.preview_label.show_attack_overlay = self.overlay_attack_check.isChecked()
        self.preview_label.show_hold_overlay = self.overlay_hold_check.isChecked()
        self.preview_label.show_extra_hitboxes_overlay = self.overlay_extra_check.isChecked()
        self.preview_label.update()

    def set_active_animation(self, anim_name: str) -> None:
        idx: int = self.state_combo.findData(anim_name)
        if idx >= 0 and idx != self.state_combo.currentIndex():
            self._is_loading = True
            self.state_combo.setCurrentIndex(idx)
            self.frame_spin.setValue(0)
            self._is_loading = False
            self.load_data()

    def set_active_frame(self, frame_idx: int) -> None:
        if frame_idx != self.frame_spin.value():
            self._is_loading = True
            self.frame_spin.setValue(frame_idx)
            self._is_loading = False
            self.load_data()

    def load_data(self) -> None:
        if not self.controller.manager.current_mod_folder:
            return
        self._is_loading = True

        available_keys: list[str] = list(self.controller.manager.animations.keys())
        combo_keys: list[Any] = [
            self.state_combo.itemData(i) for i in range(self.state_combo.count())
        ]
        if combo_keys != available_keys:
            self._sync_states_dropdown()

        state: Optional[str] = self.state_combo.currentData()
        if state is None:
            self._is_loading = False
            return

        is_living: bool = self._is_living_entity()
        is_static: bool = self.controller.manager.is_static
        self.state_label.setVisible(not is_static)
        self.state_combo.setVisible(not is_static)
        self.frame_spin.setVisible(not is_static)
        self.copy_btn.setVisible(not is_static)
        self.paste_btn.setVisible(not is_static)
        self.paste_btn.setEnabled(self._copied_physics is not None)
        self.actions_group.setVisible(not is_static)
        self.triggers_group.setVisible(not is_static)
        self.static_indicator.setVisible(is_static)
        self.overlay_hold_check.setVisible(is_living)
        self.overlay_attack_check.setVisible(is_living)

        frame_idx: int = self.frame_spin.value()
        meta: Optional[AnimationMeta] = self.controller.manager.animations.get(state)
        ov_state = read_frame_override_state(meta, frame_idx)
        if meta is not None:
            self.frame_spin.setMaximum(ov_state.total_frames - 1)
            self.frame_spin.setSuffix(f"/{ov_state.total_frames - 1}")

        pixmap: Optional[QPixmap] = self.controller.manager.get_frame(
            state, frame_idx, anim_override=state
        )
        if pixmap is None:
            self._is_loading = False
            return

        anchor, hitbox = self.controller.manager.get_frame_physics(
            state, frame_idx, anim_override=state
        )
        self.ax_spin.setValue(anchor.x())
        self.ay_spin.setValue(anchor.y())
        self.hx_spin.setValue(hitbox.x())
        self.hy_spin.setValue(hitbox.y())
        self.hw_spin.setValue(hitbox.width())
        self.hh_spin.setValue(hitbox.height())
        hb_shape: HitboxShapeKind = self.controller.manager.get_frame_hitbox_shape(
            state, frame_idx, anim_override=state
        )
        shape_idx: int = self.hitbox_shape_combo.findData(hb_shape)
        self.hitbox_shape_combo.blockSignals(True)
        self.hitbox_shape_combo.setCurrentIndex(max(0, shape_idx))
        self.hitbox_shape_combo.blockSignals(False)
        self.atkx_spin.setValue(ov_state.attack_hitbox.x())
        self.atky_spin.setValue(ov_state.attack_hitbox.y())
        self.atkw_spin.setValue(ov_state.attack_hitbox.width())
        self.atkh_spin.setValue(ov_state.attack_hitbox.height())

        self.hold_check.blockSignals(True)
        self.hold_check.setChecked(ov_state.has_hold)
        self.hold_check.blockSignals(False)
        self.hold_x_spin.setValue(ov_state.hold_x)
        self.hold_y_spin.setValue(ov_state.hold_y)

        self.attack_frame_check.blockSignals(True)
        self.attack_frame_check.setChecked(ov_state.is_attack)
        self.attack_frame_check.blockSignals(False)
        self._update_visibility_groups()

        self.triggers_input.blockSignals(True)
        self.triggers_input.setText(", ".join(ov_state.triggers))
        self.triggers_input.blockSignals(False)

        raw_extra_specs = self.controller.manager.get_frame_extra_hitbox_specs(
            state, frame_idx, anim_override=state
        )
        self.extra_hitboxes_group.set_entries_from_specs(raw_extra_specs)

        if self.preview_label is not None:
            self.preview_label.attack_range = (
                self.controller.manager.attack_range if is_living else 0
            )
            self.preview_label.update_physics_overlay(
                anchor,
                hitbox,
                atk_hitbox=ov_state.attack_hitbox if is_living else QRect(),
                hold_anchor=QPoint(ov_state.hold_x, ov_state.hold_y) if is_living else None,
                has_hold_point=ov_state.has_hold if is_living else False,
                is_attack_frame=ov_state.is_attack if is_living else False,
                extra_hitboxes=self.extra_hitboxes_group.to_qrect_tuples(),
                selected_extra_index=self.extra_hitboxes_group.current_row(),
                hitbox_shape=hb_shape,
                extra_hitbox_shapes=self.extra_hitboxes_group.to_shape_list(),
            )
        self._is_loading = False

    def _sync_extra_overlay(self) -> None:
        if self.preview_label is None:
            return
        self.preview_label.extra_hitboxes = self.extra_hitboxes_group.to_qrect_tuples()
        self.preview_label.extra_hitbox_shapes = self.extra_hitboxes_group.to_shape_list()
        self.preview_label.selected_extra_hitbox_index = self.extra_hitboxes_group.current_row()
        self.preview_label.update()

    def _on_extra_entries_changed(self) -> None:
        if self._is_loading:
            return
        self._save_to_override()
        self._sync_extra_overlay()

    def _on_canvas_dragged(
        self,
        anchor: QPoint,
        hitbox: QRect,
        atk_hitbox: QRect,
        hold_anchor: QPoint,
        has_hold_point: bool,
    ) -> None:
        self._is_loading = True
        self.ax_spin.setValue(anchor.x())
        self.ay_spin.setValue(anchor.y())
        self.hx_spin.setValue(hitbox.x())
        self.hy_spin.setValue(hitbox.y())
        self.atkx_spin.setValue(atk_hitbox.x())
        self.atky_spin.setValue(atk_hitbox.y())
        self.hold_check.setChecked(has_hold_point)
        self.hold_x_spin.setValue(hold_anchor.x())
        self.hold_y_spin.setValue(hold_anchor.y())
        self._update_visibility_groups()
        self._is_loading = False
        self._save_to_override()

    def _on_spinbox_changed(self) -> None:
        if self._is_loading:
            return
        anchor = QPoint(self.ax_spin.value(), self.ay_spin.value())
        hitbox = QRect(
            self.hx_spin.value(), self.hy_spin.value(),
            self.hw_spin.value(), self.hh_spin.value(),
        )
        is_structure: bool = self.controller.manager.entity_type == EntityType.STRUCTURE.value
        is_living: bool = self._is_living_entity()
        atk_hitbox = QRect(0, 0, 0, 0) if is_structure else QRect(
            self.atkx_spin.value(), self.atky_spin.value(),
            self.atkw_spin.value(), self.atkh_spin.value(),
        )
        has_hold: bool = self.hold_check.isChecked() if is_living else False
        hold_anchor = (
            QPoint(self.hold_x_spin.value(), self.hold_y_spin.value())
            if is_living
            else QPoint(0, 0)
        )
        is_attack: bool = self.attack_frame_check.isChecked() and not is_structure

        if self.preview_label is not None:
            self.preview_label.update_physics_overlay(
                anchor,
                hitbox,
                atk_hitbox,
                hold_anchor,
                has_hold,
                is_attack_frame=is_attack,
                hitbox_shape=normalize_hitbox_shape(self.hitbox_shape_combo.currentData()),
            )
        self._save_to_override()
        self._update_visibility_groups()

    def _collect_values(self) -> FramePhysicsValues:
        return FramePhysicsValues(
            anchor_x=self.ax_spin.value(),
            anchor_y=self.ay_spin.value(),
            hitbox_x=self.hx_spin.value(),
            hitbox_y=self.hy_spin.value(),
            hitbox_w=self.hw_spin.value(),
            hitbox_h=self.hh_spin.value(),
            hitbox_shape=normalize_hitbox_shape(self.hitbox_shape_combo.currentData()).value,
            is_attack_frame=self.attack_frame_check.isChecked(),
            attack_x=self.atkx_spin.value(),
            attack_y=self.atky_spin.value(),
            attack_w=self.atkw_spin.value(),
            attack_h=self.atkh_spin.value(),
            has_hold_point=self.hold_check.isChecked(),
            hold_x=self.hold_x_spin.value(),
            hold_y=self.hold_y_spin.value(),
            triggers_text=self.triggers_input.text(),
            extra_hitboxes=tuple(self.extra_hitboxes_group.get_entries()),
        )

    def _save_to_override(self) -> None:
        is_living: bool = self._is_living_entity()
        values: FramePhysicsValues = self._collect_values()
        if self.controller.manager.is_static:
            apply_static_physics(self.controller.manager, values, is_living=is_living)
            return
        state: Optional[str] = self.state_combo.currentData()
        if not state:
            return
        meta: Optional[AnimationMeta] = self.controller.manager.animations.get(state)
        if meta is None:
            return
        save_frame_override(meta, self.frame_spin.value(), values, is_living=is_living)

    def _on_triggers_changed(self) -> None:
        if not self._is_loading:
            self._save_to_override()

    def _apply_to_base(self) -> None:
        is_living: bool = self._is_living_entity()
        values: FramePhysicsValues = self._collect_values()
        if self.controller.manager.is_static:
            apply_static_physics(self.controller.manager, values, is_living=is_living)
            self.load_data()
            return
        state: Optional[str] = self.state_combo.currentData()
        if state is None:
            return
        meta: Optional[AnimationMeta] = self.controller.manager.animations.get(state)
        if meta is None:
            return
        apply_base_physics(meta, values, is_living=is_living)
        self.load_data()

    def _on_copy(self) -> None:
        self._copied_physics = self._collect_values()
        self.paste_btn.setEnabled(True)

    def _on_paste(self) -> None:
        vals: Optional[FramePhysicsValues] = self._copied_physics
        if vals is None:
            return
        self.ax_spin.setValue(vals.anchor_x)
        self.ay_spin.setValue(vals.anchor_y)
        self.hx_spin.setValue(vals.hitbox_x)
        self.hy_spin.setValue(vals.hitbox_y)
        self.hw_spin.setValue(vals.hitbox_w)
        self.hh_spin.setValue(vals.hitbox_h)
        shape_idx: int = self.hitbox_shape_combo.findData(
            normalize_hitbox_shape(vals.hitbox_shape)
        )
        self.hitbox_shape_combo.setCurrentIndex(max(0, shape_idx))
        self.attack_frame_check.setChecked(vals.is_attack_frame)
        self.atkx_spin.setValue(vals.attack_x)
        self.atky_spin.setValue(vals.attack_y)
        self.atkw_spin.setValue(vals.attack_w)
        self.atkh_spin.setValue(vals.attack_h)
        self.hold_check.setChecked(vals.has_hold_point)
        self.hold_x_spin.setValue(vals.hold_x)
        self.hold_y_spin.setValue(vals.hold_y)
        self.triggers_input.setText(vals.triggers_text)
        extra_entries = vals.clone_extra_hitboxes()
        self.extra_hitboxes_group.set_entries(
            extra_entries, select_row=0 if extra_entries else -1
        )
        self._save_to_override()
        self._sync_extra_overlay()
        self._update_visibility_groups()

    def _on_magic_propagate(self) -> None:
        state: Optional[str] = self.state_combo.currentData()
        if state is None:
            return
        meta: Optional[AnimationMeta] = self.controller.manager.animations.get(state)
        if meta is None:
            return
        target_hw: int = self.hw_spin.value()
        target_hh: int = self.hh_spin.value()
        target_shape: str = normalize_hitbox_shape(self.hitbox_shape_combo.currentData()).value
        magic_propagate_hitboxes(meta, target_hw, target_hh, hitbox_shape=target_shape)
        self.load_data()
        QMessageBox.information(
            self,
            "Magic Propagate",
            f"Hitbox ({target_hw}x{target_hh}) propagated to all frames!\n\n"
            "Each hitbox is now bottom-centered on its frame anchor.",
        )

    def _on_show_range_toggled(self, state: int) -> None:
        if self.preview_label is not None:
            self.preview_label.show_attack_range = bool(state)
            self.preview_label.update()

    def refresh_attack_range(self, attack_range: Optional[int] = None) -> None:
        """
        Refreshes the aggro range circle on the universal sprite viewer when attack_range changes.
        """
        if self.preview_label is None:
            return
        is_combat_entity: bool = self.controller.manager.entity_type in (
            EntityType.ENTITY,
            EntityType.ITEM,
        )
        if not is_combat_entity:
            self.preview_label.attack_range = 0
        elif attack_range is not None:
            self.preview_label.attack_range = attack_range
        else:
            self.preview_label.attack_range = self.controller.manager.attack_range
        self.preview_label.update()
