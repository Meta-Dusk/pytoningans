from dataclasses import dataclass, field, asdict
from typing import Any

from .constants import (
    EntityState, BehaviorType, AnimationMeta, AttackType, DeathAnimation, EntityType
)

CURRENT_CONFIG_VERSION = 13


def _default_app_version() -> str:
    from ..utils.paths import get_app_version
    return get_app_version()

@dataclass(slots=True, kw_only=True)
class BehaviorConfig:
    type: str = BehaviorType.NEUTRAL
    can_drag: bool = True
    rotate_on_drag: bool = True
    drag_rotation_angle: float = 22.0
    rotate_hitboxes: bool = False
    rotate_flying_hitboxes: bool = False
    bounciness: float = 0.0
    can_roll: bool = False
    slipperiness: float = 0.0
    solid_collision: bool = False
    allow_wall_climb: bool = True
    repeatable_use: bool = False
    can_fly: bool = False
    can_climb_walls: bool = False
    can_move_windows: bool = False
    window_move_mode: str = "attack"
    ignore_window_physics: bool = False
    max_health: int = 100
    attack_damage: int = 10
    attack_range: int = 50
    jump_height: int = 15
    move_speed: float = 2.0
    min_fall_distance: int = 32
    regen_rate: float = 0.0
    attack_type: str = AttackType.SINGLE
    
    max_targets: int = 1
    """Used if `attack_type` is \"multi\""""
    
    death_animation: DeathAnimation = DeathAnimation.SPRITE
    auto_close_on_death: bool = False
    fade_in_on_spawn: bool = False
    instance_names: list[str] = field(default_factory=list)

@dataclass(slots=True, kw_only=True)
class DialogueConfig:
    plain_dialogue: list[str] = field(
        default_factory=lambda: ["Just hanging out.", "Lovely weather.", "Need a break?"]
    )
    death_dialogue: list[str] = field(
        default_factory=lambda: ["Ugh...", "I'll be back...", "Farewell..."]
    )
    window_triggers: list[dict[str, Any]] = field(default_factory=lambda: [
        {
            "title_matches": ["secret_diary.txt", "diary - notepad", "diary"], 
            "text": "Are you writing about me?", 
            "duration": 4000, 
            "chance": 0.5
        },
        {
            "title_matches": ["visual studio code", "vscode", "code.exe"], 
            "text": "Writing bugs or features today?", 
            "duration": 4000, 
            "chance": 0.1
        }
    ])

@dataclass(slots=True, kw_only=True)
class ModConfig:
    name: str
    entity_type: str = EntityType.ENTITY
    is_static: bool = False
    tags: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    optional_dependencies: list[str] = field(default_factory=list)
    version: int = CURRENT_CONFIG_VERSION
    app_version: str = field(default_factory=_default_app_version)
    columns: int = 4
    rows: int = len(EntityState)
    scale: float = 1.0
    smooth_scaling: bool = False
    behavior_script: str = ""
    behavior: BehaviorConfig = field(default_factory=BehaviorConfig)
    animations: dict[str, AnimationMeta] = field(
        default_factory=lambda: {
            "idle": AnimationMeta(row=0, start_frame=0, end_frame=3)
        }
    )
    state_animations: dict[str, str] = field(
        default_factory=lambda: {
            EntityState.IDLE.value: "idle"
        }
    )
    dialogue: DialogueConfig = field(default_factory=DialogueConfig)
    sounds: dict[str, Any] = field(default_factory=dict)
    sound_mappings: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
