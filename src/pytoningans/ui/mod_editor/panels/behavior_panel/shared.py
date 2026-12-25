"""Shared group-box builders and physics/drag controls for behavior panels."""
from __future__ import annotations

from typing import Optional

from PySide6.QtWidgets import QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox

from ...components import create_double_spinbox, create_info_label


def make_group_box(title: str) -> tuple[QGroupBox, QFormLayout]:
    """Creates a consistently styled QGroupBox + QFormLayout matching PhysicsPanel."""
    group = QGroupBox(title)
    form = QFormLayout(group)
    form.setContentsMargins(10, 10, 10, 10)
    form.setHorizontalSpacing(10)
    form.setVerticalSpacing(6)
    return group, form


class DragRotationControls:
    """Builds the shared 'Dragging and Rotation' form controls."""

    def __init__(self, *, include_flying_hitbox_toggle: bool = False) -> None:
        self.group, form = make_group_box("Dragging and Rotation")
        self.can_drag_check = QCheckBox("Allow Dragging (Left-Click and Drag)")
        self.can_drag_check.setChecked(True)
        self.rotate_on_drag_check = QCheckBox(
            "Rotate While Dragging (Tilt With Cursor Motion)"
        )
        self.rotate_on_drag_check.setChecked(True)
        self.drag_rotation_angle_spin: QDoubleSpinBox = create_double_spinbox(
            0.0, 90.0, step=1.0, decimals=1
        )
        self.drag_rotation_angle_spin.setValue(22.0)
        self.rotate_hitboxes_check = QCheckBox(
            "Rotate Hitboxes With Sprite (Accurate OBB Collisions)"
        )
        self.rotate_hitboxes_check.setToolTip(
            "When enabled, hitboxes tilt with sprite rotation using oriented bounding box "
            "(OBB) collision checks and rotated debug outlines."
        )

        form.addRow("", self.can_drag_check)
        form.addRow("", self.rotate_on_drag_check)
        form.addRow(
            create_info_label(
                "Max Drag Rotation (°):",
                "Maximum tilt angle in degrees while dragging (0-90°).",
            ),
            self.drag_rotation_angle_spin,
        )
        form.addRow("", self.rotate_hitboxes_check)

        self.rotate_flying_hitboxes_check: Optional[QCheckBox] = None
        if include_flying_hitbox_toggle:
            self.rotate_flying_hitboxes_check = QCheckBox(
                "Rotate Hitboxes While Flying (Pitch Tilt)"
            )
            self.rotate_flying_hitboxes_check.setToolTip(
                "When both Flight and Rotate Hitboxes are enabled, flying pitch rotation "
                "also rotates the entity's hitboxes around its center."
            )
            form.addRow("", self.rotate_flying_hitboxes_check)


class WorldPhysicsControls:
    """Builds the shared 'Physics and World Collision' form controls."""

    def __init__(
        self,
        *,
        kind_label: str = "entity",
        include_floating_toggle: bool = False,
        include_living_window_controls: bool = False,
    ) -> None:
        self.group, form = make_group_box("Physics and World Collision")
        self.can_fly_check: Optional[QCheckBox] = None
        if include_floating_toggle:
            self.can_fly_check = QCheckBox("Start Floating (Disable Gravity)")
            self.can_fly_check.setToolTip(
                f"When enabled, this {kind_label} spawns with gravity disabled and floats in place."
            )
            form.addRow("", self.can_fly_check)

        self.bounciness_spin: QDoubleSpinBox = create_double_spinbox(
            0.0, 1.0, step=0.05, decimals=2
        )
        self.slipperiness_spin: QDoubleSpinBox = create_double_spinbox(
            0.0, 1.0, step=0.05, decimals=2
        )
        self.can_roll_check = QCheckBox(
            "Allow Rolling (Ball Physics on Circular Hitbox)"
        )
        self.can_roll_check.setToolTip(
            f"When enabled and the primary hitbox shape is Circle / Ellipse, "
            f"horizontal momentum rolls the {kind_label} continuously and enters the rolling state."
        )
        self.solid_collision_check = QCheckBox(
            "Solid Collision (Blocks and Supports Other Entities)"
        )
        self.allow_wall_climb_check = QCheckBox("Allow Wall Climbing on Sides")
        self.allow_wall_climb_check.setChecked(True)
        self.ignore_window_physics_check = QCheckBox(
            "Ignore Window Physics (Ghost Through Windows)"
        )

        form.addRow(
            create_info_label(
                "Bounciness:", "Restitution factor (0.0 = none, 1.0 = full bounce)."
            ),
            self.bounciness_spin,
        )
        form.addRow(
            create_info_label(
                "Slipperiness:",
                "Ground coasting factor (0.0 = standard friction, 1.0 = ice-like coasting).",
            ),
            self.slipperiness_spin,
        )
        form.addRow("", self.can_roll_check)
        form.addRow("", self.solid_collision_check)
        form.addRow("", self.allow_wall_climb_check)
        form.addRow("", self.ignore_window_physics_check)

        self.can_climb_walls_check: Optional[QCheckBox] = None
        self.can_move_windows_check: Optional[QCheckBox] = None
        self.window_move_mode_combo: Optional[QComboBox] = None
        if include_living_window_controls:
            self.can_climb_walls_check = QCheckBox(
                "Allow Wall Climbing (Runs up Window Sides)"
            )
            self.can_move_windows_check = QCheckBox(
                "Allow Moving Windows (Pushes / Attacks Windows)"
            )
            self.window_move_mode_combo = QComboBox()
            self.window_move_mode_combo.addItem("Attack (Knock back on strike)", "attack")
            self.window_move_mode_combo.addItem("Push (Shove while walking)", "push")
            self.window_move_mode_combo.addItem("Both (Push and attack)", "both")
            form.addRow("", self.can_climb_walls_check)
            form.addRow("", self.can_move_windows_check)
            form.addRow(
                create_info_label(
                    "Window Move Mode:", "How the entity moves desktop windows."
                ),
                self.window_move_mode_combo,
            )
