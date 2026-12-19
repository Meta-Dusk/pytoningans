from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QVBoxLayout, QComboBox, QCheckBox, QPushButton, QFormLayout, QSpacerItem
)

from pytoningans.core.constants import BehaviorType, AttackType, DeathAnimation
from ..controller import ModEditorController
from ..components import (
    CollapsibleSection, create_spinbox, create_double_spinbox, create_info_label
)
from .base_panel import BasePanel, BaseBehaviorPanel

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
        form = QFormLayout()
        
        self.can_drag_check = QCheckBox("Allow Dragging (Left-Click and Drag)")
        self.can_drag_check.setChecked(True)
        self.rotate_on_drag_check = QCheckBox("Rotate While Dragging (Tilt With Cursor Motion)")
        self.rotate_on_drag_check.setChecked(True)
        self.drag_rotation_angle_spin = create_double_spinbox(0.0, 90.0, step=1.0, decimals=1)
        self.drag_rotation_angle_spin.setValue(22.0)
        self.bounciness_spin = create_double_spinbox(0.0, 1.0, step=0.05, decimals=2)
        self.solid_collision_check = QCheckBox("Solid Collision (Blocks and Supports Other Entities)")
        self.can_fly_check = QCheckBox("Enable Flight (Ignores Gravity)")
        self.rotate_hitboxes_check = QCheckBox("Rotate Hitboxes With Sprite (Accurate OBB Collisions)")
        self.rotate_hitboxes_check.setToolTip(
            "When enabled, hitboxes tilt with sprite rotation using oriented bounding box "
            "(OBB) collision checks and rotated debug outlines."
        )
        self.rotate_flying_hitboxes_check = QCheckBox("Rotate Hitboxes While Flying (Pitch Tilt)")
        self.rotate_flying_hitboxes_check.setToolTip(
            "When both Flight and Rotate Hitboxes are enabled, flying pitch rotation also "
            "rotates the entity's hitboxes around its center."
        )
        self.ignore_window_physics_check = QCheckBox("Ignore Window Physics (Ghost Through Windows)")
        self.can_climb_walls_check = QCheckBox("Allow Wall Climbing (Runs up Window Sides)")
        self.can_move_windows_check = QCheckBox("Allow Moving Windows (Pushes / Attacks Windows)")
        self.window_move_mode_combo = QComboBox()
        self.window_move_mode_combo.addItem("Attack (Knock back on strike)", "attack")
        self.window_move_mode_combo.addItem("Push (Shove while walking)", "push")
        self.window_move_mode_combo.addItem("Both (Push and attack)", "both")

        self.max_health_spin = create_spinbox(1, 9999)
        self.atk_dmg_spin = create_spinbox(0, 9999)
        self.atk_range_spin = create_spinbox(0, 2000)
        self.jump_height_spin = create_spinbox(0, 100)
        self.move_speed_spin = create_double_spinbox(0.1, 50.0, step=0.5, decimals=1)
        self.regen_rate_spin = create_double_spinbox(0.0, 1000.0, step=0.5, decimals=1)
        
        self.atk_type_combo = QComboBox()
        for atk_type in AttackType:
            item_name: str = atk_type.value.capitalize()
            if item_name == "Aoe":
                item_name = "AoE"
            self.atk_type_combo.addItem(item_name, userData=atk_type)
        
        self.behavior_type_combo = QComboBox()
        for b_type in BehaviorType:
            self.behavior_type_combo.addItem(b_type.value.capitalize(), userData=b_type)
            
        form.addRow(
            create_info_label(
                "Behavior Type:",
                "AI disposition: Passive (social only), Neutral (social, retaliates if hit), "
                "Hostile (attacks other mods), Berserk (attacks all entities including same mod)."
            ),
            self.behavior_type_combo
        )
        form.addRow("", self.can_drag_check)
        form.addRow("", self.rotate_on_drag_check)
        form.addRow(
            create_info_label(
                "Max Drag Rotation (°):",
                "Maximum tilt angle in degrees while dragging (0-90°)."
            ),
            self.drag_rotation_angle_spin
        )
        form.addRow(
            create_info_label("Bounciness:", "Restitution factor (0.0 = none, 1.0 = full bounce)."),
            self.bounciness_spin
        )
        form.addRow("", self.solid_collision_check)
        form.addRow("", self.can_fly_check)
        form.addRow("", self.rotate_hitboxes_check)
        form.addRow("", self.rotate_flying_hitboxes_check)
        form.addRow("", self.ignore_window_physics_check)
        form.addRow("", self.can_climb_walls_check)
        form.addRow("", self.can_move_windows_check)
        form.addRow(
            create_info_label("Window Move Mode:", "How the entity moves desktop windows."),
            self.window_move_mode_combo
        )
        form.addRow(
            create_info_label("Max Health:", "Total health points."),
            self.max_health_spin
        )
        form.addRow(
            create_info_label("Attack Damage:", "Damage dealt per hit."),
            self.atk_dmg_spin
        )
        form.addRow(
            create_info_label(
                "Attack / Interact Range (px):",
                "Combat range for Hostile/Berserk/retaliating entities, and social "
                "interaction range for Passive/Neutral entities."
            ),
            self.atk_range_spin
        )
        form.addRow(
            create_info_label("Attack Type:", "How many entities can be damaged."),
            self.atk_type_combo
        )
        form.addRow(
            create_info_label("Jump Height:", "Initial vertical velocity."),
            self.jump_height_spin
        )
        form.addRow(
            create_info_label("Move Speed (px):", "Base movement speed in pixels per tick."),
            self.move_speed_spin
        )
        form.addRow(
            create_info_label(
                "Passive Regen (HP/s):",
                "Passive health regeneration rate per second. 0 to disable."
            ), self.regen_rate_spin
        )
        
        self.section.content_layout.addLayout(form)
        layout.addWidget(self.section)

    def _connect_signals(self) -> None:
        self.behavior_type_combo.currentIndexChanged.connect(self._on_edited)
        self.can_drag_check.stateChanged.connect(self._on_can_drag_toggled)
        self.rotate_on_drag_check.stateChanged.connect(self._on_rotate_on_drag_toggled)
        self.drag_rotation_angle_spin.valueChanged.connect(self._on_edited)
        self.bounciness_spin.valueChanged.connect(self._on_edited)
        self.solid_collision_check.stateChanged.connect(self._on_edited)
        self.can_fly_check.stateChanged.connect(self._on_can_fly_toggled)
        self.rotate_hitboxes_check.stateChanged.connect(self._on_rotate_hitboxes_toggled)
        self.rotate_flying_hitboxes_check.stateChanged.connect(self._on_edited)
        self.ignore_window_physics_check.stateChanged.connect(self._on_ignore_window_physics_toggled)
        self.can_climb_walls_check.stateChanged.connect(self._on_edited)
        self.can_move_windows_check.stateChanged.connect(self._on_can_move_windows_toggled)
        self.window_move_mode_combo.currentIndexChanged.connect(self._on_edited)
        for spin in (
            self.max_health_spin, self.atk_dmg_spin, self.atk_range_spin,
            self.jump_height_spin, self.move_speed_spin, self.regen_rate_spin
        ):
            spin.valueChanged.connect(self._on_edited)

    def _on_ignore_window_physics_toggled(self, *_) -> None:
        is_ignoring = self.ignore_window_physics_check.isChecked()
        self.can_climb_walls_check.setEnabled(not is_ignoring)
        self.can_move_windows_check.setEnabled(not is_ignoring)
        self.window_move_mode_combo.setEnabled(not is_ignoring and self.can_move_windows_check.isChecked())
        self._on_edited()

    def _on_can_move_windows_toggled(self, *_) -> None:
        self.window_move_mode_combo.setEnabled(self.can_move_windows_check.isChecked())
        self._on_edited()

    def _sync_rotation_controls_enabled(self) -> None:
        can_drag: bool = self.can_drag_check.isChecked()
        rotate_drag: bool = self.rotate_on_drag_check.isChecked()
        self.rotate_on_drag_check.setEnabled(can_drag)
        self.drag_rotation_angle_spin.setEnabled(can_drag and rotate_drag)
        self.rotate_flying_hitboxes_check.setEnabled(
            self.can_fly_check.isChecked() and self.rotate_hitboxes_check.isChecked()
        )

    def _on_can_fly_toggled(self, *_) -> None:
        self._sync_rotation_controls_enabled()
        self._on_edited()

    def _on_rotate_on_drag_toggled(self, *_) -> None:
        self._sync_rotation_controls_enabled()
        self._on_edited()

    def _on_rotate_hitboxes_toggled(self, *_) -> None:
        self._sync_rotation_controls_enabled()
        self._on_edited()

    def _on_can_drag_toggled(self, *_) -> None:
        self._sync_rotation_controls_enabled()
        self._on_edited()
        if not self._is_updating_ui:
            self.can_drag_changed.emit(self.can_drag_check.isChecked())

    def _on_edited(self, *_) -> None:
        if self._is_updating_ui: return
        stats: dict[str, Any] = {
            "type": self.behavior_type_combo.currentData(),
            "can_drag": self.can_drag_check.isChecked(),
            "rotate_on_drag": self.rotate_on_drag_check.isChecked(),
            "drag_rotation_angle": self.drag_rotation_angle_spin.value(),
            "rotate_hitboxes": self.rotate_hitboxes_check.isChecked(),
            "rotate_flying_hitboxes": self.rotate_flying_hitboxes_check.isChecked(),
            "bounciness": self.bounciness_spin.value(),
            "solid_collision": self.solid_collision_check.isChecked(),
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
        self.rotate_flying_hitboxes_check.setChecked(bool(stats.get("rotate_flying_hitboxes", False)))
        self.bounciness_spin.setValue(float(stats.get("bounciness", 0.0)))
        self.solid_collision_check.setChecked(bool(stats.get("solid_collision", False)))
        self.can_fly_check.setChecked(stats.get("can_fly", False))
        self._sync_rotation_controls_enabled()
        self.ignore_window_physics_check.setChecked(stats.get("ignore_window_physics", False))
        self.can_climb_walls_check.setChecked(stats.get("can_climb_walls", False))
        self.can_move_windows_check.setChecked(stats.get("can_move_windows", False))
        
        mode: str = stats.get("window_move_mode", "attack")
        mode_idx: int = self.window_move_mode_combo.findData(mode)
        if mode_idx >= 0:
            self.window_move_mode_combo.setCurrentIndex(mode_idx)
        
        is_ignoring = self.ignore_window_physics_check.isChecked()
        self.can_climb_walls_check.setEnabled(not is_ignoring)
        self.can_move_windows_check.setEnabled(not is_ignoring)
        self.window_move_mode_combo.setEnabled(not is_ignoring and self.can_move_windows_check.isChecked())

        self.max_health_spin.setValue(stats["max_health"])
        self.atk_dmg_spin.setValue(stats["attack_damage"])
        self.atk_range_spin.setValue(stats["attack_range"])
        self.jump_height_spin.setValue(stats["jump_height"])
        self.move_speed_spin.setValue(float(stats.get("move_speed", 2.0)))
        self.regen_rate_spin.setValue(float(stats.get("regen_rate", 0.0)))
        
        current_type: str = stats.get("type", BehaviorType.NEUTRAL)
        self.behavior_type_combo.setCurrentIndex(self.behavior_type_combo.findData(current_type))
        
        atk_type: str = stats.get("attack_type", AttackType.SINGLE)
        self.atk_type_combo.setCurrentIndex(self.atk_type_combo.findData(atk_type))
        
        self._is_updating_ui = False

class BehaviorScriptPanel(BaseBehaviorPanel):
    def __init__(self, controller: ModEditorController) -> None:
        super().__init__(
            controller, override=True, boilerplate_script=(
                "from typing import TYPE_CHECKING\n"
                "from api import BaseEntityBehavior\n"
                "if TYPE_CHECKING:\n"
                "    from api import IEntity\n\n"
                "class Behavior(BaseEntityBehavior):\n"
                "    def on_spawn(self, entity: IEntity) -> None:\n"
                "        pass\n\n"
                "    def on_update(self, entity: IEntity, dt: int) -> None:\n"
                "        pass\n\n"
                "    def on_decision_tick(self, entity: IEntity) -> bool:\n"
                "        # Return True to override default engine movement/AI\n"
                "        return False\n"
            )
        )
        self._build_ui()
        self._connect_signals()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.section = CollapsibleSection("Behavior AI Options")
        form = QFormLayout()
        
        self.add_btn = QPushButton("Create Custom AI")
        self.edit_btn = QPushButton("Open in VS Code")
        self.delete_btn = QPushButton("Delete Script")
        
        self.death_anim_combo = QComboBox()
        self.death_anim_combo.addItem("Sprite Sheet (Default)", DeathAnimation.SPRITE)
        self.death_anim_combo.addItem("Rotate Left 90°", DeathAnimation.ROTATE_LEFT)
        self.death_anim_combo.addItem("Rotate Right 90°", DeathAnimation.ROTATE_RIGHT)
        self.death_anim_combo.addItem("Rotate 90° or -90°", DeathAnimation.ROTATE_LEFT_OR_RIGHT)
        
        self.fade_in_check = QCheckBox("Fade In on Spawn")
        self.auto_close_check = QCheckBox("Fade Out and Close on Death")
        
        form.addWidget(self.add_btn)
        form.addWidget(self.edit_btn)
        form.addWidget(self.delete_btn)
        form.addItem(QSpacerItem(0, 16))
        
        form.addRow("Death Animation:", self.death_anim_combo)
        form.addRow(self.fade_in_check)
        form.addRow(self.auto_close_check)
        
        self.section.content_layout.addLayout(form)
        layout.addWidget(self.section)

    def _connect_signals(self) -> None:
        self.add_btn.clicked.connect(self._create_script)
        self.edit_btn.clicked.connect(self._open_script)
        self.delete_btn.clicked.connect(self._delete_script)
        self.death_anim_combo.currentIndexChanged.connect(self._on_death_anim_changed)
        self.fade_in_check.stateChanged.connect(self._on_fade_in_changed)
        self.auto_close_check.stateChanged.connect(self._on_auto_close_changed)

    def load_data(self) -> None:
        exists: bool = self._get_script_path().exists()
        self.add_btn.setEnabled(not exists)
        self.edit_btn.setEnabled(exists)
        self.delete_btn.setEnabled(exists)
        
        idx: int = self.death_anim_combo.findData(self.controller.manager.death_animation)
        if idx >= 0: self.death_anim_combo.setCurrentIndex(idx)
            
        self.fade_in_check.setChecked(self.controller.manager.fade_in_on_spawn)
        self.auto_close_check.setChecked(self.controller.manager.auto_close_on_death)
    
    def _on_death_anim_changed(self) -> None:
        self.controller.manager.death_animation = self.death_anim_combo.currentData()

    def _on_fade_in_changed(self, state: int) -> None:
        self.controller.manager.fade_in_on_spawn = bool(state)

    def _on_auto_close_changed(self, state: int) -> None:
        self.controller.manager.auto_close_on_death = bool(state)


class StructureBehaviorPanel(BaseBehaviorPanel):
    """Behavior panel for Structure mods, managing custom structure scripts."""
    def __init__(self, controller: ModEditorController) -> None:
        super().__init__(
            controller, section_name="Structure Custom Behavior",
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
            )
        )
        self._is_updating_ui: bool = False
        struct_form = QFormLayout()
        self.solid_collision_check = QCheckBox("Solid Collision (Blocks and Supports Other Entities)")
        self.allow_wall_climb_check = QCheckBox("Allow Wall Climbing on Sides")
        self.allow_wall_climb_check.setChecked(True)
        self.can_drag_check = QCheckBox("Allow Dragging (Left-Click and Drag)")
        self.can_drag_check.setChecked(True)
        self.rotate_on_drag_check = QCheckBox("Rotate While Dragging (Tilt With Cursor Motion)")
        self.rotate_on_drag_check.setChecked(True)
        self.drag_rotation_angle_spin = create_double_spinbox(0.0, 90.0, step=1.0, decimals=1)
        self.drag_rotation_angle_spin.setValue(22.0)
        self.rotate_hitboxes_check = QCheckBox("Rotate Hitboxes With Sprite (Accurate OBB Collisions)")
        self.rotate_hitboxes_check.setToolTip(
            "When enabled, hitboxes tilt with sprite rotation using oriented bounding box "
            "(OBB) collision checks and rotated debug outlines."
        )
        self.solid_collision_check.stateChanged.connect(self._on_structure_physics_changed)
        self.allow_wall_climb_check.stateChanged.connect(self._on_structure_physics_changed)
        self.can_drag_check.stateChanged.connect(self._on_structure_physics_changed)
        self.rotate_on_drag_check.stateChanged.connect(self._on_structure_physics_changed)
        self.drag_rotation_angle_spin.valueChanged.connect(self._on_structure_physics_changed)
        self.rotate_hitboxes_check.stateChanged.connect(self._on_structure_physics_changed)
        struct_form.addRow("", self.solid_collision_check)
        struct_form.addRow("", self.allow_wall_climb_check)
        struct_form.addRow("", self.can_drag_check)
        struct_form.addRow("", self.rotate_on_drag_check)
        struct_form.addRow(
            create_info_label(
                "Max Drag Rotation (°):",
                "Maximum tilt angle in degrees while dragging (0-90°)."
            ),
            self.drag_rotation_angle_spin
        )
        struct_form.addRow("", self.rotate_hitboxes_check)
        self.section.content_layout.addLayout(struct_form)

    def _sync_structure_controls_enabled(self) -> None:
        is_solid: bool = self.solid_collision_check.isChecked()
        can_drag: bool = self.can_drag_check.isChecked()
        rotate_drag: bool = self.rotate_on_drag_check.isChecked()
        self.allow_wall_climb_check.setEnabled(is_solid)
        self.rotate_on_drag_check.setEnabled(can_drag)
        self.drag_rotation_angle_spin.setEnabled(can_drag and rotate_drag)

    def _on_structure_physics_changed(self, *_) -> None:
        self._sync_structure_controls_enabled()
        if self._is_updating_ui: return
        self.controller.manager.solid_collision = self.solid_collision_check.isChecked()
        self.controller.manager.allow_wall_climb = self.allow_wall_climb_check.isChecked()
        self.controller.manager.can_drag = self.can_drag_check.isChecked()
        self.controller.manager.rotate_on_drag = self.rotate_on_drag_check.isChecked()
        self.controller.manager.drag_rotation_angle = self.drag_rotation_angle_spin.value()
        self.controller.manager.rotate_hitboxes = self.rotate_hitboxes_check.isChecked()

    def load_data(self) -> None:
        super().load_data()
        self._is_updating_ui = True
        self.solid_collision_check.setChecked(bool(self.controller.manager.solid_collision))
        self.allow_wall_climb_check.setChecked(bool(self.controller.manager.allow_wall_climb))
        self.can_drag_check.setChecked(bool(self.controller.manager.can_drag))
        self.rotate_on_drag_check.setChecked(bool(self.controller.manager.rotate_on_drag))
        self.drag_rotation_angle_spin.setValue(float(self.controller.manager.drag_rotation_angle))
        self.rotate_hitboxes_check.setChecked(bool(self.controller.manager.rotate_hitboxes))
        self._sync_structure_controls_enabled()
        self._is_updating_ui = False


class ItemBehaviorPanel(BaseBehaviorPanel):
    """Behavior panel for Item mods, managing custom item scripts."""
    def __init__(self, controller: ModEditorController) -> None:
        super().__init__(
            controller, section_name="Item Custom Behavior",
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
            )
        )
        self._is_updating_ui: bool = False
        item_form = QFormLayout()
        self.bounciness_spin = create_double_spinbox(0.0, 1.0, step=0.05, decimals=2)
        self.bounciness_spin.valueChanged.connect(self._on_item_physics_changed)
        self.solid_collision_check = QCheckBox("Solid Collision (Blocks and Supports Other Entities)")
        self.solid_collision_check.stateChanged.connect(self._on_item_physics_changed)
        self.repeatable_use_check = QCheckBox("Repeatable Use (Can Be Used Multiple Times)")
        self.repeatable_use_check.setToolTip(
            "When enabled, this item can be used repeatedly and returns to Held/Idle "
            "once its Used animation finishes."
        )
        self.repeatable_use_check.stateChanged.connect(self._on_item_physics_changed)
        self.can_drag_check = QCheckBox("Allow Dragging (Left-Click and Drag)")
        self.can_drag_check.setChecked(True)
        self.can_drag_check.stateChanged.connect(self._on_item_physics_changed)
        self.rotate_on_drag_check = QCheckBox("Rotate While Dragging (Tilt With Cursor Motion)")
        self.rotate_on_drag_check.setChecked(True)
        self.rotate_on_drag_check.stateChanged.connect(self._on_item_physics_changed)
        self.drag_rotation_angle_spin = create_double_spinbox(0.0, 90.0, step=1.0, decimals=1)
        self.drag_rotation_angle_spin.setValue(22.0)
        self.drag_rotation_angle_spin.valueChanged.connect(self._on_item_physics_changed)
        self.rotate_hitboxes_check = QCheckBox("Rotate Hitboxes With Sprite (Accurate OBB Collisions)")
        self.rotate_hitboxes_check.setToolTip(
            "When enabled, hitboxes tilt with sprite rotation using oriented bounding box "
            "(OBB) collision checks and rotated debug outlines."
        )
        self.rotate_hitboxes_check.stateChanged.connect(self._on_item_physics_changed)
        item_form.addRow(
            create_info_label("Bounciness:", "Restitution factor (0.0 = none, 1.0 = full bounce)."),
            self.bounciness_spin
        )
        item_form.addRow("", self.solid_collision_check)
        item_form.addRow("", self.repeatable_use_check)
        item_form.addRow("", self.can_drag_check)
        item_form.addRow("", self.rotate_on_drag_check)
        item_form.addRow(
            create_info_label(
                "Max Drag Rotation (°):",
                "Maximum tilt angle in degrees while dragging (0-90°)."
            ),
            self.drag_rotation_angle_spin
        )
        item_form.addRow("", self.rotate_hitboxes_check)
        self.section.content_layout.addLayout(item_form)

    def _sync_item_controls_enabled(self) -> None:
        can_drag: bool = self.can_drag_check.isChecked()
        rotate_drag: bool = self.rotate_on_drag_check.isChecked()
        self.rotate_on_drag_check.setEnabled(can_drag)
        self.drag_rotation_angle_spin.setEnabled(can_drag and rotate_drag)

    def _on_item_physics_changed(self, *_) -> None:
        self._sync_item_controls_enabled()
        if self._is_updating_ui: return
        self.controller.manager.bounciness = self.bounciness_spin.value()
        self.controller.manager.solid_collision = self.solid_collision_check.isChecked()
        self.controller.manager.repeatable_use = self.repeatable_use_check.isChecked()
        self.controller.manager.can_drag = self.can_drag_check.isChecked()
        self.controller.manager.rotate_on_drag = self.rotate_on_drag_check.isChecked()
        self.controller.manager.drag_rotation_angle = self.drag_rotation_angle_spin.value()
        self.controller.manager.rotate_hitboxes = self.rotate_hitboxes_check.isChecked()

    def load_data(self) -> None:
        super().load_data()
        self._is_updating_ui = True
        self.bounciness_spin.setValue(float(self.controller.manager.bounciness))
        self.solid_collision_check.setChecked(bool(self.controller.manager.solid_collision))
        self.repeatable_use_check.setChecked(bool(self.controller.manager.repeatable_use))
        self.can_drag_check.setChecked(bool(self.controller.manager.can_drag))
        self.rotate_on_drag_check.setChecked(bool(self.controller.manager.rotate_on_drag))
        self.drag_rotation_angle_spin.setValue(float(self.controller.manager.drag_rotation_angle))
        self.rotate_hitboxes_check.setChecked(bool(self.controller.manager.rotate_hitboxes))
        self._sync_item_controls_enabled()
        self._is_updating_ui = False
