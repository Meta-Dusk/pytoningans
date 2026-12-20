from __future__ import annotations

from typing import Optional

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from pytoningans.core.constants import HitboxShapeKind
from ...components import create_info_label
from pytoningans.ui.theme import UiIcon, apply_button_icon


def make_spinbox(min_val: int, max_val: int) -> QSpinBox:
    """Creates a QSpinBox configured with the given integer bounds."""
    spin = QSpinBox()
    spin.setRange(min_val, max_val)
    return spin


def make_grid_layout(
    parent: Optional[QWidget] = None,
    *,
    margins: tuple[int, int, int, int] = (10, 10, 10, 10),
) -> QGridLayout:
    """Creates a consistently spaced 4-column physics parameter grid."""
    grid = QGridLayout(parent) if parent is not None else QGridLayout()
    grid.setContentsMargins(*margins)
    grid.setHorizontalSpacing(10)
    grid.setVerticalSpacing(6)
    grid.setColumnStretch(1, 1)
    grid.setColumnStretch(3, 1)
    return grid


class PhysicsTopControls(QWidget):
    """State/frame selector, copy/paste buttons, and preview overlay toggles."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        top_layout = QVBoxLayout(self)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.setSpacing(6)

        row_1 = QHBoxLayout()
        self.state_label = QLabel("State:")
        self.state_combo = QComboBox()
        self.frame_spin = QSpinBox()
        self.frame_spin.setPrefix("Frame: ")
        self.frame_spin.setMinimum(0)
        self.copy_btn = QPushButton("Copy")
        apply_button_icon(self.copy_btn, UiIcon.COPY, size=13)
        self.paste_btn = QPushButton("Paste")
        apply_button_icon(self.paste_btn, UiIcon.PASTE, size=13)
        self.paste_btn.setEnabled(False)
        self.static_indicator = QLabel("Static Collision (Shared)")
        self.static_indicator.setObjectName("StaticIndicator")
        self.static_indicator.hide()

        row_1.addWidget(self.state_label)
        row_1.addWidget(self.state_combo, stretch=1)
        row_1.addWidget(self.frame_spin)
        row_1.addWidget(self.static_indicator)
        row_1.addStretch()
        row_1.addWidget(self.copy_btn)
        row_1.addWidget(self.paste_btn)

        row_2 = QHBoxLayout()
        self.overlay_hitbox_check = QCheckBox("Hitbox")
        self.overlay_hitbox_check.setChecked(True)
        self.overlay_anchor_check = QCheckBox("Anchor")
        self.overlay_anchor_check.setChecked(True)
        self.overlay_attack_check = QCheckBox("Attack Box")
        self.overlay_attack_check.setChecked(True)
        self.overlay_hold_check = QCheckBox("Hold Point")
        self.overlay_hold_check.setChecked(True)
        self.overlay_extra_check = QCheckBox("Extra Boxes")
        self.overlay_extra_check.setChecked(True)

        row_2.addWidget(QLabel("Overlays:"))
        row_2.addWidget(self.overlay_hitbox_check)
        row_2.addWidget(self.overlay_anchor_check)
        row_2.addWidget(self.overlay_attack_check)
        row_2.addWidget(self.overlay_hold_check)
        row_2.addWidget(self.overlay_extra_check)
        row_2.addStretch()

        top_layout.addLayout(row_1)
        top_layout.addLayout(row_2)


class AnchorGroup(QGroupBox):
    """Animation anchor X/Y controls."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__("Anchor", parent)
        self.setToolTip("Animation anchor point.")
        grid: QGridLayout = make_grid_layout(self)
        self.ax_spin: QSpinBox = make_spinbox(0, 999)
        self.ay_spin: QSpinBox = make_spinbox(0, 999)
        grid.addWidget(create_info_label("X:", "Anchor horizontal position in frame."), 0, 0)
        grid.addWidget(self.ax_spin, 0, 1)
        grid.addWidget(create_info_label("Y:", "Anchor vertical position in frame."), 0, 2)
        grid.addWidget(self.ay_spin, 0, 3)


class CollisionHitboxGroup(QGroupBox):
    """Primary collision hitbox X/Y/Width/Height and shape controls."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__("Collision Hitbox", parent)
        self.setToolTip("Used for physics and collision detection.")
        grid: QGridLayout = make_grid_layout(self)
        self.hx_spin: QSpinBox = make_spinbox(-999, 999)
        self.hy_spin: QSpinBox = make_spinbox(-999, 999)
        self.hw_spin: QSpinBox = make_spinbox(1, 999)
        self.hh_spin: QSpinBox = make_spinbox(1, 999)
        self.shape_combo = QComboBox()
        self.shape_combo.addItem("Rectangle", HitboxShapeKind.RECT)
        self.shape_combo.addItem("Circle / Ellipse", HitboxShapeKind.ELLIPSE)
        self.shape_combo.setToolTip(
            "Use Circle / Ellipse for round objects and rolling ball physics."
        )
        grid.addWidget(create_info_label("X:", "Hitbox left offset in frame."), 0, 0)
        grid.addWidget(self.hx_spin, 0, 1)
        grid.addWidget(create_info_label("Y:", "Hitbox top offset in frame."), 0, 2)
        grid.addWidget(self.hy_spin, 0, 3)
        grid.addWidget(create_info_label("Width:", "Hitbox width in pixels."), 1, 0)
        grid.addWidget(self.hw_spin, 1, 1)
        grid.addWidget(create_info_label("Height:", "Hitbox height in pixels."), 1, 2)
        grid.addWidget(self.hh_spin, 1, 3)
        grid.addWidget(
            create_info_label(
                "Shape:", "Geometric collision shape (equal width and height = exact circle)."
            ),
            2, 0,
        )
        grid.addWidget(self.shape_combo, 2, 1, 1, 3)


class HoldAnchorGroup(QGroupBox):
    """Item hold anchor controls for living entities."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__("Item Hold Anchor", parent)
        self.setToolTip(
            "Custom point where this entity holds items.\n"
            "If unchecked, default top-of-head holding is used."
        )
        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(10, 10, 10, 10)
        vbox.setSpacing(6)

        self.hold_check = QCheckBox("Enable Custom Hold Point")
        self.hold_check.setObjectName("HoldCheck")
        vbox.addWidget(self.hold_check)

        self.hold_fields_widget = QWidget()
        grid: QGridLayout = make_grid_layout(self.hold_fields_widget, margins=(0, 2, 0, 0))
        self.hold_x_spin: QSpinBox = make_spinbox(-999, 999)
        self.hold_y_spin: QSpinBox = make_spinbox(-999, 999)
        grid.addWidget(QLabel("Hold X:"), 0, 0)
        grid.addWidget(self.hold_x_spin, 0, 1)
        grid.addWidget(QLabel("Hold Y:"), 0, 2)
        grid.addWidget(self.hold_y_spin, 0, 3)
        vbox.addWidget(self.hold_fields_widget)

    def update_visibility(self, is_living: bool) -> None:
        self.setVisible(is_living)
        self.hold_fields_widget.setVisible(is_living and self.hold_check.isChecked())


class CombatHitboxGroup(QGroupBox):
    """Attack frame toggle, aggro range preview toggle, and attack hitbox controls."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__("Combat and Attack Hitbox", parent)
        self.setToolTip("Attack frame timing and damage hitbox.")
        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(10, 10, 10, 10)
        vbox.setSpacing(6)

        flags_row = QHBoxLayout()
        self.attack_frame_check = QCheckBox("Is Attack Frame")
        self.attack_frame_check.setObjectName("AttackFrameCheck")
        self.attack_frame_check.setToolTip("If checked, deals damage on this frame.")
        self.show_range_check = QCheckBox("Show Aggro Range (Red Circle)")
        flags_row.addWidget(self.attack_frame_check)
        flags_row.addWidget(self.show_range_check)
        flags_row.addStretch()
        vbox.addLayout(flags_row)

        self.attack_fields_widget = QWidget()
        grid: QGridLayout = make_grid_layout(self.attack_fields_widget, margins=(0, 2, 0, 0))
        self.atkx_spin: QSpinBox = make_spinbox(-999, 999)
        self.atky_spin: QSpinBox = make_spinbox(-999, 999)
        self.atkw_spin: QSpinBox = make_spinbox(0, 999)
        self.atkh_spin: QSpinBox = make_spinbox(0, 999)
        grid.addWidget(create_info_label("X:", "Attack hitbox left offset."), 0, 0)
        grid.addWidget(self.atkx_spin, 0, 1)
        grid.addWidget(create_info_label("Y:", "Attack hitbox top offset."), 0, 2)
        grid.addWidget(self.atky_spin, 0, 3)
        grid.addWidget(create_info_label("Width:", "Attack hitbox width in pixels."), 1, 0)
        grid.addWidget(self.atkw_spin, 1, 1)
        grid.addWidget(create_info_label("Height:", "Attack hitbox height in pixels."), 1, 2)
        grid.addWidget(self.atkh_spin, 1, 3)
        vbox.addWidget(self.attack_fields_widget)

    def update_visibility(self, is_living: bool) -> None:
        self.setVisible(is_living)
        self.attack_fields_widget.setVisible(is_living and self.attack_frame_check.isChecked())


class TriggersGroup(QGroupBox):
    """Per-frame comma-separated animation trigger event input."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__("Animation Triggers", parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 10, 10, 10)
        row.addWidget(
            create_info_label(
                "Events:",
                "Comma-separated event names fired when this frame plays (e.g. footstep, spark).\n"
                "Handled via on_animation_trigger() or entity.bind_animation_trigger().",
            )
        )
        self.triggers_input = QLineEdit()
        self.triggers_input.setPlaceholderText("e.g. footstep, spark")
        row.addWidget(self.triggers_input, stretch=1)


class BatchActionsGroup(QGroupBox):
    """Animation-wide physics batch actions."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__("Batch Actions", parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 10, 10, 10)

        self.apply_base_btn = QPushButton("Apply to Entire Animation")
        self.magic_btn = QPushButton("Magic Propagate Hitbox")
        self.magic_btn.setObjectName("MagicPropagateBtn")
        self.magic_btn.setToolTip(
            "Applies the current Hitbox's Width and Height to all frames, "
            "keeping them bottom-centered on each frame's Anchor."
        )
        row.addWidget(self.apply_base_btn, stretch=1)
        row.addWidget(self.magic_btn, stretch=1)
