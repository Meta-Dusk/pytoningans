"""Core living-entity stats and physics behavior panel."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QVBoxLayout

from pytoningans.core.constants import AttackType, BehaviorType

from ...components import (
    CollapsibleSection,
    create_double_spinbox,
    create_info_label,
    create_spinbox,
)
from ..base_panel import BasePanel
from .shared import DragRotationControls, WorldPhysicsControls, make_group_box

if TYPE_CHECKING:
    from ...controller import ModEditorController


class BehaviorStatsPanel(BasePanel):
    attack_range_changed = Signal(int)
    can_drag_changed = Signal(bool)

    def __init__(self, controller: ModEditorController) -> None:
        super().__init__(controller)
        self._is_updating_ui = False
        self._build_ui()
        self._connect_signals()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.section = CollapsibleSection("Core Entity Stats")

        # Group 1: AI and Combat
        ai_group, ai_form = make_group_box("AI and Combat")
        self.behavior_type_combo = QComboBox()
        for b_type in BehaviorType:
            self.behavior_type_combo.addItem(b_type.value.capitalize(), userData=b_type)

        self.max_health_spin = create_spinbox(1, 9999)
        self.atk_dmg_spin = create_spinbox(0, 9999)
        self.atk_range_spin = create_spinbox(0, 2000)
        self.atk_type_combo = QComboBox()
        for atk_type in AttackType:
            item_name: str = atk_type.value.capitalize()
            if item_name == "Aoe":
                item_name = "AoE"
            self.atk_type_combo.addItem(item_name, userData=atk_type)
        self.regen_rate_spin = create_double_spinbox(0.0, 1000.0, step=0.5, decimals=1)

        ai_form.addRow(
            create_info_label(
                "Behavior Type:",
                "AI disposition: Passive (social only), Neutral (social, retaliates if hit), "
                "Hostile (attacks other mods), Berserk (attacks all entities including same mod).",
            ), self.behavior_type_combo,
        )
        ai_form.addRow(
            create_info_label(
                "Max Health:", "Total health points."
            ), self.max_health_spin
        )
        ai_form.addRow(
            create_info_label(
                "Attack Damage:", "Damage dealt per hit."
            ), self.atk_dmg_spin
        )
        ai_form.addRow(
            create_info_label(
                "Attack / Interact Range (px):",
                "Combat range for Hostile/Berserk/retaliating entities, and social "
                "interaction range for Passive/Neutral entities.",
            ), self.atk_range_spin,
        )
        ai_form.addRow(
            create_info_label("Attack Type:", "How many entities can be damaged."),
            self.atk_type_combo,
        )
        ai_form.addRow(
            create_info_label(
                "Passive Regen (HP/s):",
                "Passive health regeneration rate per second. 0 to disable.",
            ), self.regen_rate_spin,
        )
        self.section.content_layout.addWidget(ai_group)

        # Group 2: Movement and Flight
        move_group, move_form = make_group_box("Movement and Flight")
        self.move_speed_spin = create_double_spinbox(0.1, 50.0, step=0.5, decimals=1)
        self.jump_height_spin = create_spinbox(0, 100)
        self.min_fall_distance_spin = create_spinbox(0, 500)
        self.min_fall_distance_spin.setValue(32)
        self.can_fly_check = QCheckBox("Enable Flight (Ignores Gravity)")

        move_form.addRow(
            create_info_label(
                "Move Speed (px):", "Base movement speed in pixels per tick."
            ), self.move_speed_spin,
        )
        move_form.addRow(
            create_info_label("Jump Height:", "Initial vertical velocity."),
            self.jump_height_spin,
        )
        move_form.addRow(
            create_info_label(
                "Min Fall Distance (px):",
                "Minimum downward distance (in pixels) this living entity must fall "
                "while airborne before switching to the Falling animation "
                "(prevents flicker on small drops or moving taskbars).",
            ),
            self.min_fall_distance_spin,
        )
        move_form.addRow("", self.can_fly_check)
        self.section.content_layout.addWidget(move_group)

        # Group 3: Dragging and Rotation
        drag = DragRotationControls(include_flying_hitbox_toggle=True)
        self.can_drag_check = drag.can_drag_check
        self.rotate_on_drag_check = drag.rotate_on_drag_check
        self.drag_rotation_angle_spin = drag.drag_rotation_angle_spin
        self.rotate_hitboxes_check = drag.rotate_hitboxes_check
        assert drag.rotate_flying_hitboxes_check is not None
        self.rotate_flying_hitboxes_check = drag.rotate_flying_hitboxes_check
        self.section.content_layout.addWidget(drag.group)

        # Group 4: Physics and World Collision
        phys = WorldPhysicsControls(
            kind_label="entity", include_living_window_controls=True
        )
        self.bounciness_spin = phys.bounciness_spin
        self.slipperiness_spin = phys.slipperiness_spin
        self.can_roll_check = phys.can_roll_check
        self.solid_collision_check = phys.solid_collision_check
        self.allow_wall_climb_check = phys.allow_wall_climb_check
        self.ignore_window_physics_check = phys.ignore_window_physics_check
        assert phys.can_climb_walls_check is not None
        assert phys.can_move_windows_check is not None
        assert phys.window_move_mode_combo is not None
        self.can_climb_walls_check = phys.can_climb_walls_check
        self.can_move_windows_check = phys.can_move_windows_check
        self.window_move_mode_combo = phys.window_move_mode_combo
        self.section.content_layout.addWidget(phys.group)

        layout.addWidget(self.section)

    def _connect_signals(self) -> None:
        self.behavior_type_combo.currentIndexChanged.connect(self._on_edited)
        self.atk_type_combo.currentIndexChanged.connect(self._on_edited)
        self.window_move_mode_combo.currentIndexChanged.connect(self._on_edited)
        self.can_drag_check.stateChanged.connect(self._on_can_drag_toggled)

        for toggle in (
            self.rotate_on_drag_check,
            self.solid_collision_check,
            self.can_fly_check,
            self.rotate_hitboxes_check,
            self.ignore_window_physics_check,
            self.can_move_windows_check,
        ):
            toggle.stateChanged.connect(self._on_dependent_changed)

        for toggle in (
            self.can_roll_check,
            self.allow_wall_climb_check,
            self.rotate_flying_hitboxes_check,
            self.can_climb_walls_check,
        ):
            toggle.stateChanged.connect(self._on_edited)

        for spin in (
            self.drag_rotation_angle_spin,
            self.bounciness_spin,
            self.slipperiness_spin,
            self.max_health_spin,
            self.atk_dmg_spin,
            self.atk_range_spin,
            self.jump_height_spin,
            self.move_speed_spin,
            self.min_fall_distance_spin,
            self.regen_rate_spin,
        ):
            spin.valueChanged.connect(self._on_edited)

    def _sync_dependent_controls(self) -> None:
        can_drag: bool = self.can_drag_check.isChecked()
        rotate_drag: bool = self.rotate_on_drag_check.isChecked()
        is_solid: bool = self.solid_collision_check.isChecked()
        is_ignoring: bool = self.ignore_window_physics_check.isChecked()

        self.rotate_on_drag_check.setEnabled(can_drag)
        self.drag_rotation_angle_spin.setEnabled(can_drag and rotate_drag)
        self.rotate_flying_hitboxes_check.setEnabled(
            self.can_fly_check.isChecked() and self.rotate_hitboxes_check.isChecked()
        )
        self.allow_wall_climb_check.setEnabled(is_solid)
        self.can_climb_walls_check.setEnabled(not is_ignoring)
        self.can_move_windows_check.setEnabled(not is_ignoring)
        self.window_move_mode_combo.setEnabled(
            not is_ignoring and self.can_move_windows_check.isChecked()
        )

    def _on_dependent_changed(self, *_) -> None:
        self._sync_dependent_controls()
        self._on_edited()

    def _on_can_drag_toggled(self, *_) -> None:
        self._sync_dependent_controls()
        self._on_edited()
        if not self._is_updating_ui:
            self.can_drag_changed.emit(self.can_drag_check.isChecked())

    def _on_edited(self, *_) -> None:
        if self._is_updating_ui:
            return
        stats: dict[str, Any] = {
            "type": self.behavior_type_combo.currentData(),
            "can_drag": self.can_drag_check.isChecked(),
            "rotate_on_drag": self.rotate_on_drag_check.isChecked(),
            "drag_rotation_angle": self.drag_rotation_angle_spin.value(),
            "rotate_hitboxes": self.rotate_hitboxes_check.isChecked(),
            "rotate_flying_hitboxes": self.rotate_flying_hitboxes_check.isChecked(),
            "bounciness": self.bounciness_spin.value(),
            "slipperiness": self.slipperiness_spin.value(),
            "can_roll": self.can_roll_check.isChecked(),
            "solid_collision": self.solid_collision_check.isChecked(),
            "allow_wall_climb": self.allow_wall_climb_check.isChecked(),
            "can_fly": self.can_fly_check.isChecked(),
            "ignore_window_physics": self.ignore_window_physics_check.isChecked(),
            "can_climb_walls": self.can_climb_walls_check.isChecked(),
            "can_move_windows": self.can_move_windows_check.isChecked(),
            "window_move_mode": self.window_move_mode_combo.currentData() or "attack",
            "max_health": self.max_health_spin.value(),
            "attack_damage": self.atk_dmg_spin.value(),
            "attack_range": self.atk_range_spin.value(),
            "jump_height": self.jump_height_spin.value(),
            "move_speed": self.move_speed_spin.value(),
            "min_fall_distance": self.min_fall_distance_spin.value(),
            "regen_rate": self.regen_rate_spin.value(),
            "attack_type": self.atk_type_combo.currentData(),
        }
        self.controller.update_behavior_stats(stats)
        self.attack_range_changed.emit(stats["attack_range"])

    def load_data(self) -> None:
        self._is_updating_ui = True
        stats: dict[str, Any] = self.controller.get_behavior_stats()
        self.can_drag_check.setChecked(stats.get("can_drag", True))
        self.rotate_on_drag_check.setChecked(bool(stats.get("rotate_on_drag", True)))
        self.drag_rotation_angle_spin.setValue(float(stats.get("drag_rotation_angle", 22.0)))
        self.rotate_hitboxes_check.setChecked(bool(stats.get("rotate_hitboxes", False)))
        self.rotate_flying_hitboxes_check.setChecked(
            bool(stats.get("rotate_flying_hitboxes", False))
        )
        self.bounciness_spin.setValue(float(stats.get("bounciness", 0.0)))
        self.slipperiness_spin.setValue(float(stats.get("slipperiness", 0.0)))
        self.can_roll_check.setChecked(bool(stats.get("can_roll", False)))
        self.solid_collision_check.setChecked(bool(stats.get("solid_collision", False)))
        self.allow_wall_climb_check.setChecked(bool(stats.get("allow_wall_climb", True)))
        self.can_fly_check.setChecked(stats.get("can_fly", False))
        self.ignore_window_physics_check.setChecked(
            stats.get("ignore_window_physics", False)
        )
        self.can_climb_walls_check.setChecked(stats.get("can_climb_walls", False))
        self.can_move_windows_check.setChecked(stats.get("can_move_windows", False))

        mode_idx: int = self.window_move_mode_combo.findData(
            stats.get("window_move_mode", "attack")
        )
        if mode_idx >= 0:
            self.window_move_mode_combo.setCurrentIndex(mode_idx)

        self.max_health_spin.setValue(stats["max_health"])
        self.atk_dmg_spin.setValue(stats["attack_damage"])
        self.atk_range_spin.setValue(stats["attack_range"])
        self.jump_height_spin.setValue(stats["jump_height"])
        self.move_speed_spin.setValue(float(stats.get("move_speed", 2.0)))
        self.min_fall_distance_spin.setValue(int(stats.get("min_fall_distance", 32)))
        self.regen_rate_spin.setValue(float(stats.get("regen_rate", 0.0)))

        current_type = stats.get("type", BehaviorType.NEUTRAL)
        self.behavior_type_combo.setCurrentIndex(
            self.behavior_type_combo.findData(current_type)
        )
        atk_type = stats.get("attack_type", AttackType.SINGLE)
        self.atk_type_combo.setCurrentIndex(self.atk_type_combo.findData(atk_type))

        self._sync_dependent_controls()
        self._is_updating_ui = False
