from dataclasses import dataclass, field
from enum import StrEnum, unique
from typing import Any, Union

class RenderLayer:
    """Deterministic Z-value bands for QGraphicsScene stacking order."""
    CAPTURE_BACKING: float = -1_000.0
    ENTITY_BASE: float = 0.0
    ENTITY_STEP: float = 0.1
    ENTITY_MAX: float = 9_000.0
    SANDBOX_LAYER: float = 9_500.0
    PARTICLE_BEHIND_UI: float = 10_000.0
    UI_SPEECH_BUBBLE: float = 20_000.0
    UI_HEALTH_BAR: float = 20_100.0
    UI_DAMAGE_NUMBER: float = 20_200.0
    PARTICLE_FRONT_UI: float = 30_000.0
    STATS_OVERLAY: float = 99_999.0
    SPAWN_PREVIEW: float = 999_998.0
    SPAWN_RETICLE: float = 999_999.0


@unique
class VerificationStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"

@unique
class EntityType(StrEnum):
    ENTITY = "entity"
    STRUCTURE = "structure"
    ITEM = "item"

@unique
class DeathAnimation(StrEnum):
    SPRITE = "sprite"
    ROTATE_LEFT = "rotate_left"
    ROTATE_RIGHT = "rotate_right"
    ROTATE_LEFT_OR_RIGHT = "rotate_left_or_right"

@unique
class AttackType(StrEnum):
    SINGLE = "single"
    AOE = "aoe"
    MULTI = "multi"

@unique
class EntityState(StrEnum):
    IDLE = "idle"
    DRAG = "drag"
    CLICKED = "clicked"
    INTERACT = "interact"
    MOVING = "moving"
    JUMPING = "jumping"
    FALLING = "falling"
    CLIMBING = "climbing"
    ROLLING = "rolling"
    DYING = "dying"
    REVIVING = "reviving"
    ATTACK = "attack"

@unique
class StructureState(StrEnum):
    IDLE = "idle"
    ACTIVE = "active"
    OPEN = "open"
    ROLLING = "rolling"

@unique
class ItemState(StrEnum):
    IDLE = "idle"
    HELD = "held"
    DROPPED = "dropped"
    USED = "used"
    ROLLING = "rolling"

@unique
class BehaviorType(StrEnum):
    PASSIVE = "passive"
    NEUTRAL = "neutral"
    HOSTILE = "hostile"
    BERSERK = "berserk"

@unique
class InteractionType(StrEnum):
    SOCIALIZING = "socializing"
    ATTACKING = "attacking"
    RETALIATING = "retaliating"

@unique
class HitboxType(StrEnum):
    BODY = "body"
    ATTACK = "attack"

@unique
class HitboxShapeKind(StrEnum):
    RECT = "rect"
    ELLIPSE = "ellipse"

type StateName = Union[str, EntityState, StructureState, ItemState]
type AnimationName = Union[str, StrEnum]

@dataclass(slots=True, kw_only=True)
class AnimationMeta:
    row: int
    start_frame: int = 0
    end_frame: int = 0
    loop: bool = True
    reverse: bool = False
    
    override_width: int = 0
    """0 means \"use cell/global grid width\""""
    
    override_height: int = 0
    """0 means \"use cell/global grid height\""""

    cell_width: int = 0
    """0 means \"use global grid width as horizontal stride\""""

    cell_height: int = 0
    """0 means \"use global grid height as vertical row stride\""""
    
    offset_x: int = 0
    offset_y: int = 0
    fps: int = 10
    
    # Engine runtime cache
    base_w: int = 0
    base_h: int = 0
    computed_stride_x: int = 0
    computed_stride_y: int = 0
    computed_w: int = 0
    computed_h: int = 0
    
    # Physics and Alignment
    anchor_x: int = 0
    anchor_y: int = 0
    hitbox_x: int = 0
    hitbox_y: int = 0
    hitbox_w: int = 0
    hitbox_h: int = 0
    hitbox_shape: str = HitboxShapeKind.RECT

    # Item Hold Anchor (2nd anchor for held items)
    has_hold_point: bool = False
    hold_x: int = 0
    hold_y: int = 0
    
    frame_overrides: dict[str, dict[str, Any]] = field(default_factory=dict)
    """Dictionary mapping string frame indices (for JSON) to override data dicts"""

    extra_hitboxes: list[dict[str, Any]] = field(default_factory=list)
    """
    Additional compound ('body'/'attack') or
    custom tagged hitboxes: `{tag, x, y, w, h}`
    """

@dataclass(slots=True, kw_only=True, frozen=True)
class AppConfig:
    name: str = "PyToNingans"

@dataclass(slots=True, kw_only=True)
class SystemLocks:
    ai: bool = True
    physics: bool = True
    animation: bool = True

APP_CONFIG = AppConfig()