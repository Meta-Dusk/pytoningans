from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from ...constants import EntityState
from .helpers import (
    get_body_hitboxes_local,
    get_compound_body_bounds,
    get_world_horizontal_range,
)
from .window_collision import (
    resolve_window_depenetration, find_candidate_platforms, check_window_ceiling_collision,
    resolve_window_side_collisions, resolve_window_vertical_collisions,
)
from .solid_collision import (
    find_solid_platforms, check_solid_ceiling_collision,
    resolve_solid_side_collisions, resolve_solid_vertical_collisions,
)

if TYPE_CHECKING:
    from PySide6.QtCore import QRect, QRectF
    from ...entity import BaseEntity
    from .system import PhysicsSystem

_BOUNCE_RESTITUTION: float = 0.55
_MIN_BOUNCE_SPEED: float = 3.5
_FLYING_AIR_DAMPING: float = 0.96


def _get_bounciness(entity: BaseEntity) -> float:
    mm = entity.mod_manager
    if mm is None:
        return 0.0
    val = getattr(mm, "bounciness", None)
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return max(0.0, min(1.0, float(val)))
    return _BOUNCE_RESTITUTION if getattr(mm, "is_bouncy", False) else 0.0


def _tick_horizontal_momentum(
    entity: BaseEntity,
    time_scale: float,
    is_airborne: bool,
    bounciness: float,
    air_damping: float = 0.985,
) -> bool:
    """
    Integrates fling horizontal velocity with window/solid/screen collisions and friction.
    Returns True if a horizontal bounce occurred.
    """
    if abs(entity.velocity_x) <= 0.01:
        entity.velocity_x = 0.0
        return False

    did_bounce: bool = False
    is_bouncy: bool = bounciness > 0.0
    curr_x: float = entity.x()
    step_x: float = curr_x + (entity.velocity_x * time_scale)
    step_x, collided_side = resolve_window_side_collisions(
        entity, curr_x, step_x, entity.velocity_x
    )
    if not collided_side:
        step_x, collided_side = resolve_solid_side_collisions(
            entity, curr_x, step_x, entity.velocity_x, allow_climb=False, turn_on_block=False
        )
    if collided_side:
        if is_bouncy and abs(entity.velocity_x) >= _MIN_BOUNCE_SPEED:
            entity.velocity_x = -entity.velocity_x * bounciness
            did_bounce = True
        else:
            entity.velocity_x = 0.0

    x_range: Optional[tuple[float, float]] = get_world_horizontal_range(entity)
    if x_range is not None:
        min_x, max_x = x_range
        if step_x <= min_x:
            step_x = min_x
            if is_bouncy and abs(entity.velocity_x) >= _MIN_BOUNCE_SPEED:
                entity.velocity_x = abs(entity.velocity_x) * bounciness
                did_bounce = True
            else:
                entity.velocity_x = 0.0
        elif step_x >= max_x:
            step_x = max_x
            if is_bouncy and abs(entity.velocity_x) >= _MIN_BOUNCE_SPEED:
                entity.velocity_x = -abs(entity.velocity_x) * bounciness
                did_bounce = True
            else:
                entity.velocity_x = 0.0

    entity.setPos(step_x, entity.y())

    damping: float = (air_damping ** time_scale) if is_airborne else (0.72 ** time_scale)
    entity.velocity_x *= damping
    if abs(entity.velocity_x) < 0.35:
        entity.velocity_x = 0.0
    return did_bounce


def _tick_flying_vertical_momentum(
    entity: BaseEntity, time_scale: float, bounciness: float
) -> bool:
    """
    Integrates fling vertical velocity for flying entities with window/solid/screen
    collisions, optional bouncing, and aerial damping.
    Returns True if a vertical bounce occurred.
    """
    if abs(entity.velocity_y) <= 0.01:
        entity.velocity_y = 0.0
        return False

    did_bounce: bool = False
    is_bouncy: bool = bounciness > 0.0
    curr_y: float = entity.y()
    step_y: float = curr_y + (entity.velocity_y * time_scale)
    hitbox: QRect = get_compound_body_bounds(entity)

    step_y, collided_win = resolve_window_vertical_collisions(
        entity, curr_y, step_y, entity.velocity_y
    )
    if collided_win:
        if is_bouncy and abs(entity.velocity_y) >= _MIN_BOUNCE_SPEED:
            entity.velocity_y = -entity.velocity_y * bounciness
            did_bounce = True
        else:
            entity.velocity_y = 0.0
    else:
        step_y, collided_solid = resolve_solid_vertical_collisions(
            entity, curr_y, step_y, entity.velocity_y, stop_on_block=False
        )
        if collided_solid:
            if is_bouncy and abs(entity.velocity_y) >= _MIN_BOUNCE_SPEED:
                entity.velocity_y = -entity.velocity_y * bounciness
                did_bounce = True
            else:
                entity.velocity_y = 0.0

    if entity.world is not None:
        scene_rect: QRectF = entity.world.scene.sceneRect()
        min_y: float = float(scene_rect.top() - hitbox.y())
        max_y: float = float(scene_rect.bottom() - hitbox.y() - hitbox.height())
        if step_y <= min_y:
            step_y = min_y
            if is_bouncy and abs(entity.velocity_y) >= _MIN_BOUNCE_SPEED:
                entity.velocity_y = abs(entity.velocity_y) * bounciness
                did_bounce = True
            else:
                entity.velocity_y = 0.0
        elif step_y >= max_y:
            step_y = max_y
            if is_bouncy and abs(entity.velocity_y) >= _MIN_BOUNCE_SPEED:
                entity.velocity_y = -abs(entity.velocity_y) * bounciness
                did_bounce = True
            else:
                entity.velocity_y = 0.0

    entity.setPos(entity.x(), step_y)
    entity.velocity_y *= _FLYING_AIR_DAMPING ** time_scale
    if abs(entity.velocity_y) < 0.35:
        entity.velocity_y = 0.0
    return did_bounce


def _update_grounded_state(
    system: PhysicsSystem,
    entity: BaseEntity,
    now_grounded: bool,
    is_bouncy: bool,
    is_dead: bool,
) -> None:
    was_initialized: bool = system._ground_state_initialized
    was_grounded: bool = system.is_grounded
    system.is_grounded = now_grounded
    system._ground_state_initialized = True

    if not was_initialized or is_dead:
        return
    if not was_grounded and now_grounded:
        if is_bouncy:
            entity._on_settle()
        else:
            entity._on_land()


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
    bounciness: float = _get_bounciness(entity)
    is_bouncy: bool = bounciness > 0.0

    # Check window penetration and auto-scoop (runs for living entities)
    if not is_dead:
        was_handled, platform_rect = resolve_window_depenetration(entity, is_dead)
        if was_handled:
            if platform_rect is not None:
                system.current_platform_rect = platform_rect
                if not entity.mod_manager.can_fly:
                    _update_grounded_state(
                        system, entity, now_grounded=True, is_bouncy=is_bouncy, is_dead=is_dead
                    )
            return

    if entity.mod_manager.can_fly and not is_dead:
        bounced_h: bool = _tick_horizontal_momentum(
            entity,
            time_scale,
            is_airborne=True,
            bounciness=bounciness,
            air_damping=_FLYING_AIR_DAMPING,
        )
        bounced_v: bool = _tick_flying_vertical_momentum(
            entity, time_scale, bounciness=bounciness
        )
        system.is_grounded = False
        system._ground_state_initialized = True
        if bounced_h or bounced_v:
            entity._on_bounce()

        if abs(entity.velocity_x) > 1.5:
            target_tilt: float = max(-20.0, min(20.0, entity.velocity_x * 0.85))
            entity.sprite_rotation = (entity.sprite_rotation * 0.82) + (target_tilt * 0.18)
        elif abs(entity.sprite_rotation) > 0.01:
            entity.sprite_rotation *= 0.88 ** time_scale
            if abs(entity.sprite_rotation) < 0.5:
                entity.sprite_rotation = 0.0

        if (
            abs(entity.velocity_x) < 0.35
            and abs(entity.velocity_y) < 0.35
            and entity.state == EntityState.FALLING
        ):
            entity.sprite_rotation = 0.0
            entity.anim_sys.set_state(EntityState.IDLE)
        return

    hitbox: QRect = get_compound_body_bounds(entity)
    hitbox_bottom_offset: int = hitbox.y() + hitbox.height()
    entity_bottom: float = entity.y() + hitbox_bottom_offset

    # Raised taskbar floor clamp across all compound 'body' hitboxes
    if entity.world is not None and entity.world.active_taskbar_rects:
        for bar in entity.world.active_taskbar_rects:
            if bar.bottom() < int(ground_y) - 8:
                continue
            for hb in get_body_hitboxes_local(entity):
                hb_left: float = entity.x() + hb.x()
                hb_right: float = hb_left + hb.width()
                if hb_right > bar.left() and hb_left < bar.right():
                    hb_bottom_offset: int = hb.y() + hb.height()
                    bar_floor: float = float(bar.top()) + (hitbox_bottom_offset - hb_bottom_offset)
                    ground_y = min(ground_y, bar_floor)

    # Platform floor calculation (OS windows + solid-collision entities/structures)
    win_ground_y, matched_win = find_candidate_platforms(entity, ground_y, current_gravity)
    solid_ground_y, matched_solid = find_solid_platforms(entity, ground_y, current_gravity)
    if matched_solid is not None and solid_ground_y < win_ground_y:
        effective_ground_y = solid_ground_y
        system.current_platform_rect = None
    else:
        effective_ground_y = win_ground_y
        system.current_platform_rect = matched_win

    is_airborne: bool = entity_bottom < effective_ground_y or entity.velocity_y < 0
    bounced_h = _tick_horizontal_momentum(
        entity, time_scale, is_airborne=is_airborne, bounciness=bounciness
    )

    if is_airborne:
        entity.velocity_y += current_gravity

        if not is_dead:
            if entity.state == EntityState.JUMPING and entity.velocity_y > 0:
                entity.anim_sys.set_state(EntityState.FALLING)
            elif (
                entity.state in (EntityState.IDLE, EntityState.MOVING) and
                entity_bottom < effective_ground_y - 4
            ):
                entity._clear_target_pos()
                entity.anim_sys.set_state(EntityState.FALLING)

            if (
                entity.state == EntityState.FALLING or
                abs(entity.velocity_x) > 0.01 or
                abs(entity.sprite_rotation) > 0.01
            ):
                if abs(entity.velocity_x) > 1.5:
                    target_tilt: float = max(-20.0, min(20.0, entity.velocity_x * 0.85))
                    entity.sprite_rotation = (entity.sprite_rotation * 0.82) + (target_tilt * 0.18)
                else:
                    entity.sprite_rotation *= 0.88 ** time_scale
                    if abs(entity.sprite_rotation) < 0.5:
                        entity.sprite_rotation = 0.0

        new_y: float = entity.y() + entity.velocity_y
        new_y, bounced_c = _ceiling_collision_check(entity, new_y, bounciness)
        new_y, landed_grounded, bounced_f = _landing_collision_check(
            entity, is_dead, hitbox_bottom_offset, effective_ground_y, new_y, bounciness
        )

        entity.setPos(entity.x(), new_y)
        if (bounced_h or bounced_c or bounced_f) and not is_dead:
            entity._on_bounce()
        _update_grounded_state(
            system, entity, now_grounded=landed_grounded, is_bouncy=is_bouncy, is_dead=is_dead
        )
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
        if bounced_h and not is_dead:
            entity._on_bounce()
        _update_grounded_state(
            system, entity, now_grounded=True, is_bouncy=is_bouncy, is_dead=is_dead
        )

def _landing_collision_check(
    entity: BaseEntity, is_dead: bool, hitbox_bottom_offset: int,
    effective_ground_y: float, new_y: float, bounciness: float = 0.0
) -> tuple[float, bool, bool]:
    if new_y + hitbox_bottom_offset >= effective_ground_y:
        new_y = effective_ground_y - hitbox_bottom_offset
        if bounciness > 0.0 and abs(entity.velocity_y) >= _MIN_BOUNCE_SPEED and not is_dead:
            entity.velocity_y = -abs(entity.velocity_y) * bounciness
            return new_y, False, True
        
        else:
            entity.velocity_y = 0.0
            if not is_dead:
                entity.sprite_rotation = 0.0
                if (
                    entity.state in (EntityState.JUMPING, EntityState.FALLING) and
                    entity.anim_sys is not None
                ):
                    entity.anim_sys.set_state(EntityState.IDLE)
            return new_y, True, False
        
    return new_y, False, False

def _ceiling_collision_check(
    entity: BaseEntity, new_y: float, bounciness: float = 0.0
) -> tuple[float, bool]:
    if entity.velocity_y < 0:
        is_bouncy: bool = bounciness > 0.0
        if entity.world is not None:
            top_limit: float = float(entity.world.scene.sceneRect().top())
            hitbox: QRect = get_compound_body_bounds(entity)
            if new_y + hitbox.y() < top_limit:
                new_y = top_limit - hitbox.y()
                if is_bouncy and abs(entity.velocity_y) >= _MIN_BOUNCE_SPEED:
                    entity.velocity_y = abs(entity.velocity_y) * bounciness
                    return new_y, True
                else:
                    entity.velocity_y = 0.0
                return new_y, False
            
        adjusted_new_y, did_collide = check_window_ceiling_collision(entity, new_y)
        if not did_collide:
            adjusted_new_y, did_collide = check_solid_ceiling_collision(entity, new_y)
        if did_collide:
            new_y = adjusted_new_y
            if is_bouncy and abs(entity.velocity_y) >= _MIN_BOUNCE_SPEED:
                entity.velocity_y = abs(entity.velocity_y) * bounciness
                return new_y, True
            else:
                entity.velocity_y = 0.0
                
    return new_y, False
