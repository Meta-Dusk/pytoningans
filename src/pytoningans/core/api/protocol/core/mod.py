from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from ...types import AttackType, BehaviorType, DeathAnimation


@runtime_checkable
class IModInfo(Protocol):
    """Metadata and runtime configuration for a loaded mod."""
    current_mod_name: str
    current_mod_folder: str
    entity_type: str
    can_drag: bool
    rotate_on_drag: bool
    drag_rotation_angle: float
    rotate_hitboxes: bool
    rotate_flying_hitboxes: bool
    max_health: int
    attack_damage: int
    attack_range: int
    jump_height: int
    move_speed: float
    min_fall_distance: int
    regen_rate: float
    bounciness: float
    is_bouncy: bool
    can_roll: bool
    slipperiness: float
    solid_collision: bool
    allow_wall_climb: bool
    repeatable_use: bool
    can_fly: bool
    can_climb_walls: bool
    can_move_windows: bool
    window_move_mode: str
    ignore_window_physics: bool
    behavior_type: BehaviorType
    attack_type: AttackType
    plain_dialogue: list[str]
    death_dialogue: list[str]
    death_animation: DeathAnimation
    auto_close_on_death: bool
    fade_in_on_spawn: bool
    instance_names: list[str]

