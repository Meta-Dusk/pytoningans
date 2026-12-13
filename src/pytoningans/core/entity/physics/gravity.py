from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from ...constants import EntityState
from .helpers import get_effective_hitbox, get_world_horizontal_range
from .window_collision import (
    resolve_window_depenetration, find_candidate_platforms, check_window_ceiling_collision,
    resolve_window_side_collisions,
)

if TYPE_CHECKING:
    from PySide6.QtCore import QRect
    from ...entity import BaseEntity
    from .system import PhysicsSystem

_BOUNCE_RESTITUTION: float = 0.55
_MIN_BOUNCE_SPEED: float = 3.5


def _tick_horizontal_momentum(
    entity: BaseEntity, time_scale: float, is_airborne: bool, is_bouncy: bool
) -> None:
    """Integrates fling horizontal velocity with window/screen collisions and friction."""
    if abs(entity.velocity_x) <= 0.01:
        entity.velocity_x = 0.0
        return

    curr_x: float = entity.x()
    step_x: float = curr_x + (entity.velocity_x * time_scale)
    step_x, collided_side = resolve_window_side_collisions(
        entity, curr_x, step_x, entity.velocity_x
    )
    if collided_side:
        if is_bouncy and abs(entity.velocity_x) >= _MIN_BOUNCE_SPEED:
            entity.velocity_x = -entity.velocity_x * _BOUNCE_RESTITUTION
        else:
            entity.velocity_x = 0.0

    x_range: Optional[tuple[float, float]] = get_world_horizontal_range(entity)
    if x_range is not None:
        min_x, max_x = x_range
        if step_x <= min_x:
            step_x = min_x
            if is_bouncy and abs(entity.velocity_x) >= _MIN_BOUNCE_SPEED:
                entity.velocity_x = abs(entity.velocity_x) * _BOUNCE_RESTITUTION
            else:
                entity.velocity_x = 0.0
        elif step_x >= max_x:
            step_x = max_x
            if is_bouncy and abs(entity.velocity_x) >= _MIN_BOUNCE_SPEED:
                entity.velocity_x = -abs(entity.velocity_x) * _BOUNCE_RESTITUTION
            else:
                entity.velocity_x = 0.0

    entity.setPos(step_x, entity.y())

    damping: float = (0.985 ** time_scale) if is_airborne else (0.72 ** time_scale)
    entity.velocity_x *= damping
    if abs(entity.velocity_x) < 0.35:
        entity.velocity_x = 0.0


def tick_gravity_and_collisions(
    system: PhysicsSystem, ground_y: float, current_gravity: float, time_scale: float = 1.0
) -> None:
    """Performs vertical gravity accumulation, fling momentum, falling transitions, and landing."""
    entity: Optional[BaseEntity] = system.entity
    if (
        entity is None or
        entity.mod_manager is None or
        entity.anim_sys is None
    ):
        return

    is_dead: bool = getattr(entity, "is_dead", False)
    is_bouncy: bool = bool(getattr(entity.mod_manager, "is_bouncy", False))

    # Check window penetration and auto-scoop (runs for living entities)
    if not is_dead:
        was_handled, platform_rect = resolve_window_depenetration(entity, is_dead)
        if was_handled:
            if platform_rect is not None:
                system.current_platform_rect = platform_rect
            return

    if entity.mod_manager.can_fly and not is_dead:
        _tick_horizontal_momentum(entity, time_scale, is_airborne=True, is_bouncy=is_bouncy)
        if abs(entity.velocity_x) < 0.35 and entity.state == EntityState.FALLING:
            entity.sprite_rotation = 0.0
            entity.anim_sys.set_state(EntityState.IDLE)
        return

    hitbox: QRect = get_effective_hitbox(entity)
    hitbox_bottom_offset: int = hitbox.y() + hitbox.height()
    entity_bottom: float = entity.y() + hitbox_bottom_offset

    # Platform floor calculation
    effective_ground_y, matched_win = find_candidate_platforms(entity, ground_y, current_gravity)
    system.current_platform_rect = matched_win

    is_airborne: bool = entity_bottom < effective_ground_y or entity.velocity_y < 0
    _tick_horizontal_momentum(entity, time_scale, is_airborne=is_airborne, is_bouncy=is_bouncy)

    if is_airborne:
        entity.velocity_y += current_gravity

        if not is_dead:
            if entity.state == EntityState.JUMPING and entity.velocity_y > 0:
                entity.anim_sys.set_state(EntityState.FALLING)
            elif (
                entity.state in (EntityState.IDLE, EntityState.MOVING)
                and entity_bottom < effective_ground_y - 4
            ):
                entity.target_pos = None
                entity.anim_sys.set_state(EntityState.FALLING)

            if (
                entity.state == EntityState.FALLING
                or abs(entity.velocity_x) > 0.01
                or abs(entity.sprite_rotation) > 0.01
            ):
                if abs(entity.velocity_x) > 1.5:
                    target_tilt: float = max(-20.0, min(20.0, entity.velocity_x * 0.85))
                    entity.sprite_rotation = (entity.sprite_rotation * 0.82) + (target_tilt * 0.18)
                else:
                    entity.sprite_rotation *= 0.88 ** time_scale
                    if abs(entity.sprite_rotation) < 0.5:
                        entity.sprite_rotation = 0.0

        new_y: float = entity.y() + entity.velocity_y
        new_y = _ceiling_collision_check(entity, new_y, is_bouncy)
        new_y = _landing_collision_check(
            entity, is_dead, hitbox_bottom_offset, effective_ground_y, new_y, is_bouncy
        )

        entity.setPos(entity.x(), new_y)
    else:
        entity.velocity_y = 0.0
        if entity_bottom > effective_ground_y and not is_dead:
            entity.setPos(entity.x(), effective_ground_y - hitbox_bottom_offset)
        if not is_dead:
            entity.sprite_rotation = 0.0
            if (
                entity.state in (EntityState.JUMPING, EntityState.FALLING)
                and entity.anim_sys is not None
            ):
                entity.anim_sys.set_state(EntityState.IDLE)

def _landing_collision_check(
    entity: BaseEntity, is_dead: bool, hitbox_bottom_offset: int,
    effective_ground_y: float, new_y: float, is_bouncy: bool = False
) -> float:
    if new_y + hitbox_bottom_offset >= effective_ground_y:
        new_y = effective_ground_y - hitbox_bottom_offset
        if is_bouncy and abs(entity.velocity_y) >= _MIN_BOUNCE_SPEED and not is_dead:
            entity.velocity_y = -abs(entity.velocity_y) * _BOUNCE_RESTITUTION
        else:
            entity.velocity_y = 0.0
            if not is_dead:
                entity.sprite_rotation = 0.0
                if (
                    entity.state in (EntityState.JUMPING, EntityState.FALLING) and
                    entity.anim_sys is not None
                ):
                    entity.anim_sys.set_state(EntityState.IDLE)
    return new_y

def _ceiling_collision_check(
    entity: BaseEntity, new_y: float, is_bouncy: bool = False
) -> float:
    if entity.velocity_y < 0:
        if entity.world is not None:
            top_limit: float = float(entity.world.scene.sceneRect().top())
            hitbox: QRect = get_effective_hitbox(entity)
            if new_y + hitbox.y() < top_limit:
                new_y = top_limit - hitbox.y()
                if is_bouncy and abs(entity.velocity_y) >= _MIN_BOUNCE_SPEED:
                    entity.velocity_y = abs(entity.velocity_y) * _BOUNCE_RESTITUTION
                else:
                    entity.velocity_y = 0.0
                return new_y
        adjusted_new_y, did_collide = check_window_ceiling_collision(entity, new_y)
        if did_collide:
            new_y = adjusted_new_y
            if is_bouncy and abs(entity.velocity_y) >= _MIN_BOUNCE_SPEED:
                entity.velocity_y = abs(entity.velocity_y) * _BOUNCE_RESTITUTION
            else:
                entity.velocity_y = 0.0
    return new_y
