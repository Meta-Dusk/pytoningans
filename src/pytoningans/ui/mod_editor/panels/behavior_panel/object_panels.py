"""Behavior panels for Structure and Item mods sharing common physics controls."""
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QCheckBox

from ..base_panel import BaseBehaviorPanel
from .shared import DragRotationControls, WorldPhysicsControls, make_group_box

if TYPE_CHECKING:
    from ...controller import ModEditorController


class _ObjectPhysicsBehaviorPanel(BaseBehaviorPanel):
    """Shared drag/rotation and world physics panel base for Structures and Items."""

    fade_in_check: QCheckBox

    def __init__(
        self,
        controller: ModEditorController,
        *,
        section_name: str,
        kind_label: str,
        boilerplate_script: str,
    ) -> None:
        super().__init__(
            controller,
            section_name=section_name,
            boilerplate_script=boilerplate_script,
        )
        self._is_updating_ui: bool = False
        self._kind_label: str = kind_label

    def _attach_shared_physics_groups(self) -> None:
        drag = DragRotationControls(include_flying_hitbox_toggle=False)
        self.can_drag_check = drag.can_drag_check
        self.rotate_on_drag_check = drag.rotate_on_drag_check
        self.drag_rotation_angle_spin = drag.drag_rotation_angle_spin
        self.rotate_hitboxes_check = drag.rotate_hitboxes_check

        phys = WorldPhysicsControls(
            kind_label=self._kind_label, include_floating_toggle=True
        )
        assert phys.can_fly_check is not None
        self.can_fly_check = phys.can_fly_check
        self.bounciness_spin = phys.bounciness_spin
        self.slipperiness_spin = phys.slipperiness_spin
        self.can_roll_check = phys.can_roll_check
        self.solid_collision_check = phys.solid_collision_check
        self.allow_wall_climb_check = phys.allow_wall_climb_check
        self.ignore_window_physics_check = phys.ignore_window_physics_check

        for toggle in (
            self.can_drag_check,
            self.rotate_on_drag_check,
            self.rotate_hitboxes_check,
            self.can_fly_check,
            self.can_roll_check,
            self.solid_collision_check,
            self.allow_wall_climb_check,
            self.ignore_window_physics_check,
        ):
            toggle.stateChanged.connect(self._on_physics_changed)

        for spin in (
            self.drag_rotation_angle_spin,
            self.bounciness_spin,
            self.slipperiness_spin,
        ):
            spin.valueChanged.connect(self._on_physics_changed)

        self.section.content_layout.addWidget(drag.group)
        self.section.content_layout.addWidget(phys.group)

    def _sync_controls_enabled(self) -> None:
        can_drag: bool = self.can_drag_check.isChecked()
        rotate_drag: bool = self.rotate_on_drag_check.isChecked()
        self.allow_wall_climb_check.setEnabled(self.solid_collision_check.isChecked())
        self.rotate_on_drag_check.setEnabled(can_drag)
        self.drag_rotation_angle_spin.setEnabled(can_drag and rotate_drag)

    def _on_physics_changed(self, *_) -> None:
        self._sync_controls_enabled()
        if self._is_updating_ui:
            return
        mm = self.controller.manager
        mm.fade_in_on_spawn = self.fade_in_check.isChecked()
        mm.can_fly = self.can_fly_check.isChecked()
        mm.bounciness = self.bounciness_spin.value()
        mm.slipperiness = self.slipperiness_spin.value()
        mm.can_roll = self.can_roll_check.isChecked()
        mm.solid_collision = self.solid_collision_check.isChecked()
        mm.allow_wall_climb = self.allow_wall_climb_check.isChecked()
        mm.ignore_window_physics = self.ignore_window_physics_check.isChecked()
        mm.can_drag = self.can_drag_check.isChecked()
        mm.rotate_on_drag = self.rotate_on_drag_check.isChecked()
        mm.drag_rotation_angle = self.drag_rotation_angle_spin.value()
        mm.rotate_hitboxes = self.rotate_hitboxes_check.isChecked()

    def load_data(self) -> None:
        super().load_data()
        self._is_updating_ui = True
        mm = self.controller.manager
        self.fade_in_check.setChecked(bool(mm.fade_in_on_spawn))
        self.can_fly_check.setChecked(bool(mm.can_fly))
        self.bounciness_spin.setValue(float(mm.bounciness))
        self.slipperiness_spin.setValue(float(mm.slipperiness))
        self.can_roll_check.setChecked(bool(mm.can_roll))
        self.solid_collision_check.setChecked(bool(mm.solid_collision))
        self.allow_wall_climb_check.setChecked(bool(mm.allow_wall_climb))
        self.ignore_window_physics_check.setChecked(bool(mm.ignore_window_physics))
        self.can_drag_check.setChecked(bool(mm.can_drag))
        self.rotate_on_drag_check.setChecked(bool(mm.rotate_on_drag))
        self.drag_rotation_angle_spin.setValue(float(mm.drag_rotation_angle))
        self.rotate_hitboxes_check.setChecked(bool(mm.rotate_hitboxes))
        self._sync_controls_enabled()
        self._is_updating_ui = False


class StructureBehaviorPanel(_ObjectPhysicsBehaviorPanel):
    """
    Behavior panel for Structure mods, managing custom structure scripts and physics.
    """

    def __init__(self, controller: ModEditorController) -> None:
        super().__init__(
            controller,
            section_name="Structure Custom Behavior",
            kind_label="structure",
            boilerplate_script=(
                "from typing import TYPE_CHECKING\n"
                "from api import BaseStructureBehavior\n"
                "if TYPE_CHECKING:\n"
                "    from api import IBaseEntity, IStructure\n\n"
                "class Behavior(BaseStructureBehavior):\n"
                "    def on_spawn(self, structure: IStructure) -> None:\n"
                "        # Attach teleportation or configure initial state\n"
                "        pass\n\n"
                "    def on_update(self, structure: IStructure, dt: int) -> None:\n"
                "        pass\n\n"
                "    def on_collision(self, structure: IStructure, other: IBaseEntity) -> bool:\n"
                "        # Triggered when another entity, item, or structure overlaps this hitbox\n"
                "        return False\n"
            ),
        )
        life_group, life_form = make_group_box("Lifecycle and Appearance")
        self.fade_in_check = QCheckBox("Fade In on Spawn")
        self.fade_in_check.stateChanged.connect(self._on_physics_changed)
        life_form.addRow("", self.fade_in_check)
        self.section.content_layout.addWidget(life_group)
        self._attach_shared_physics_groups()


class ItemBehaviorPanel(_ObjectPhysicsBehaviorPanel):
    """Behavior panel for Item mods, managing custom item scripts and physics."""

    def __init__(self, controller: ModEditorController) -> None:
        super().__init__(
            controller,
            section_name="Item Custom Behavior",
            kind_label="item",
            boilerplate_script=(
                "from typing import TYPE_CHECKING, Optional\n"
                "from api import BaseItemBehavior\n"
                "if TYPE_CHECKING:\n"
                "    from api import IBaseEntity, IEntity, IItem\n\n"
                "class Behavior(BaseItemBehavior):\n"
                "    def on_spawn(self, item: IItem) -> None:\n"
                "        pass\n\n"
                "    def on_update(self, item: IItem, dt: int) -> None:\n"
                "        pass\n\n"
                "    def on_pickup(self, item: IItem, entity: IEntity) -> bool:\n"
                "        # Return True to allow pickup, False to cancel\n"
                "        return True\n\n"
                "    def on_use(self, item: IItem, entity: Optional[IEntity]) -> bool:\n"
                "        # Return True if consumed/handled\n"
                "        return True\n\n"
                "    def on_drop(self, item: IItem, entity: Optional[IEntity]) -> None:\n"
                "        pass\n\n"
                "    def on_collision(self, item: IItem, other: IBaseEntity) -> bool:\n"
                "        # Triggered when another entity, item, or structure overlaps this hitbox\n"
                "        return False\n"
            ),
        )
        usage_group, usage_form = make_group_box("Item Usage and Appearance")
        self.repeatable_use_check = QCheckBox(
            "Repeatable Use (Can Be Used Multiple Times)"
        )
        self.repeatable_use_check.setToolTip(
            "When enabled, this item can be used repeatedly and returns to Held/Idle "
            "once its Used animation finishes."
        )
        self.fade_in_check = QCheckBox("Fade In on Spawn")
        self.repeatable_use_check.stateChanged.connect(self._on_physics_changed)
        self.fade_in_check.stateChanged.connect(self._on_physics_changed)
        usage_form.addRow("", self.repeatable_use_check)
        usage_form.addRow("", self.fade_in_check)
        self.section.content_layout.addWidget(usage_group)
        self._attach_shared_physics_groups()

    def _on_physics_changed(self, *_) -> None:
        super()._on_physics_changed()
        if not self._is_updating_ui:
            self.controller.manager.repeatable_use = self.repeatable_use_check.isChecked()

    def load_data(self) -> None:
        super().load_data()
        self._is_updating_ui = True
        self.repeatable_use_check.setChecked(
            bool(self.controller.manager.repeatable_use)
        )
        self._is_updating_ui = False
