from __future__ import annotations

import math
from typing import TYPE_CHECKING, Optional

from ...constants import EntityState, HitboxShapeKind, ItemState
from .helpers import (
    get_body_hitboxes_local,
    get_compound_body_bounds,
    get_effective_hitbox,
    get_world_horizontal_range,
)
from .window_collision import (
    resolve_window_depenetration,
    find_candidate_platforms,
    check_window_ceiling_collision,
    resolve_window_side_collisions, resolve_window_vertical_collisions,
)
from .solid_collision import (
    find_solid_platforms, check_solid_ceiling_collision,
    resolve_solid_side_collisions, resolve_solid_vertical_collisions,
)

if TYPE_CHECKING:
    from PySide6.QtCore import QRect, QRectF
    from ...entity import BaseEntity
    from ...mod_manager import ModManager
    from .system import PhysicsSystem

_BOUNCE_RESTITUTION: float = 0.55
_MIN_BOUNCE_SPEED: float = 3.5
_ROLL_START_SPEED: float = 0.55
_ROLL_KEEP_SPEED: float = 0.20
_ROLL_TIMER_HOLD_MS: float = 220.0
_ROLL_TIMER_MAX_MS: float = 450.0
_FLYING_AIR_DAMPING: float = 0.96
_NON_ROLLABLE_STATES: frozenset[str] = frozenset({
    EntityState.DRAG,
    EntityState.ATTACK,
    EntityState.DYING,
    EntityState.CLIMBING,
    ItemState.HELD,
    ItemState.USED,
})


def _get_bounciness(entity: BaseEntity) -> float:
    mm = entity.mod_manager
    if mm is None:
        return 0.0
    val = getattr(mm, "bounciness", None)
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return max(0.0, min(1.0, float(val)))
    return _BOUNCE_RESTITUTION if getattr(mm, "is_bouncy", False) else 0.0


def _get_slipperiness(entity: BaseEntity) -> float:
    mm: Optional[ModManager] = entity.mod_manager
    if mm is None:
        return 0.0
    sli: float = mm.slipperiness
    if isinstance(sli, (int, float)) and not isinstance(sli, bool):
        return max(0.0, min(1.0, float(sli)))
    return 0.0


def _get_min_fall_distance(entity: BaseEntity) -> float:
    mm: Optional[ModManager] = entity.mod_manager
    if entity._is_living_entity and mm is not None:
        return max(0.0, float(mm.min_fall_distance))
    return 4.0


def _can_entity_roll(entity: BaseEntity, is_dead: bool) -> bool:
    mm: Optional[ModManager] = entity.mod_manager
    if mm is None or is_dead or mm.can_fly or not mm.can_roll:
        return False
    if entity.current_hitbox_shape == HitboxShapeKind.ELLIPSE:
        return True
    return mm.get_frame_hitbox_shape(EntityState.IDLE, 0) == HitboxShapeKind.ELLIPSE


def _has_multiframe_rolling_animation(entity: BaseEntity) -> bool:
    if entity.is_static or entity.mod_manager is None:
        return False
    meta = entity.mod_manager.resolve_animation_meta(
        EntityState.ROLLING, fallback_first_frame=False
    )
    return meta is not None and (meta.end_frame - meta.start_frame) >= 1


def _set_entity_state_safe(entity: BaseEntity, new_state: str) -> None:
    if entity.state == new_state:
        return
    if not entity.is_static and entity.anim_sys is not None:
        entity.anim_sys.set_state(new_state)
        return
    old_state: str = entity._state
    entity._state = new_state
    entity._on_state_change(old_state, new_state)


def _advance_ball_rotation(entity: BaseEntity, dx: float) -> None:
    hb: QRect = get_effective_hitbox(entity)
    radius: float = max(4.0, (hb.width() + hb.height()) / 4.0)
    spin_sign: float = -1.0 if entity.facing_left else 1.0
    prev_q: int = int(round(entity.sprite_rotation / 2.0) * 2.0) % 360
    entity.sprite_rotation = (
        entity.sprite_rotation + spin_sign * (dx / radius) * (180.0 / math.pi)
    ) % 360.0
    new_q: int = int(round(entity.sprite_rotation / 2.0) * 2.0) % 360
    if new_q != prev_q and entity.is_static and entity.anim_sys is not None:
        entity.anim_sys.refresh_frame()


def _tick_horizontal_momentum(
    entity: BaseEntity,
    time_scale: float,
    is_airborne: bool,
    bounciness: float,
    air_damping: float = 0.985,
    *,
    slipperiness: float = 0.0,
    is_rolling_capable: bool = False,
) -> tuple[bool, float]:
    """
    Integrates fling horizontal velocity with window/solid/screen collisions and friction.
    Returns `(did_bounce, dx_moved)`.
    """
    if abs(entity.velocity_x) <= 0.01:
        entity.velocity_x = 0.0
        return False, 0.0

    did_bounce: bool = False
    is_bouncy: bool = bounciness > 0.0
    curr_x: float = entity.x()
    step_x: float = curr_x + (entity.velocity_x * time_scale)
    step_x, collided_side = resolve_window_side_collisions(
        entity, curr_x, step_x, entity.velocity_x
    )
    if not collided_side:
        step_x, collided_side = resolve_solid_side_collisions(
            entity,
            curr_x,
            step_x,
            entity.velocity_x,
            allow_climb=False,
            turn_on_block=False,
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
    dx_moved: float = step_x - curr_x

    if is_airborne:
        entity.velocity_x *= air_damping ** time_scale
        stop_threshold: float = (
            0.20 if (is_rolling_capable or slipperiness > 0.0) else 0.35
        )
        if abs(entity.velocity_x) < stop_threshold:
            entity.velocity_x = 0.0
    elif is_rolling_capable:
        roll_damp: float = (0.96 + 0.025 * slipperiness) ** time_scale
        roll_decel: float = (0.14 - 0.11 * slipperiness) * time_scale
        vx: float = entity.velocity_x * roll_damp
        if abs(vx) <= roll_decel + 0.15:
            vx = 0.0
        else:
            vx -= math.copysign(roll_decel, vx)
        entity.velocity_x = vx
    else:
        ground_damp: float = (0.72 + 0.25 * slipperiness) ** time_scale
        vx = entity.velocity_x * ground_damp
        if slipperiness > 0.0:
            slide_decel: float = (0.10 - 0.08 * slipperiness) * time_scale
            if abs(vx) <= slide_decel + 0.20:
                vx = 0.0
            else:
                vx -= math.copysign(slide_decel, vx)
        elif abs(vx) < 0.35:
            vx = 0.0
        entity.velocity_x = vx
    return did_bounce, dx_moved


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
    if now_grounded:
        system.fall_distance = 0.0

    if not was_initialized or is_dead:
        return
    if not was_grounded and now_grounded:
        if is_bouncy:
            entity._on_settle()
        else:
            entity._on_land()


def tick_gravity_and_collisions(
    system: PhysicsSystem,
    ground_y: float,
    current_gravity: float,
    time_scale: float = 1.0,
) -> None:
    """Performs vertical gravity accumulation, fling momentum, falling transitions,
    and landing.
    """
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
                        system,
                        entity,
                        now_grounded=True,
                        is_bouncy=is_bouncy,
                        is_dead=is_dead,
                    )
            return

    if entity.mod_manager.can_fly and not is_dead:
        bounced_h, _ = _tick_horizontal_momentum(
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
            facing_sign: float = -1.0 if entity.facing_left else 1.0
            target_tilt: float = max(
                -20.0, min(20.0, entity.velocity_x * 0.85 * facing_sign)
            )
            entity.sprite_rotation = (
                entity.sprite_rotation * 0.82
            ) + (target_tilt * 0.18)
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
                    bar_floor: float = float(bar.top()) + (
                        hitbox_bottom_offset - hb_bottom_offset
                    )
                    ground_y = min(ground_y, bar_floor)

    # Platform floor calculation (OS windows + solid-collision entities/structures)
    win_ground_y, matched_win = find_candidate_platforms(
        entity, ground_y, current_gravity
    )
    solid_ground_y, matched_solid = find_solid_platforms(
        entity, ground_y, current_gravity
    )
    if matched_solid is not None and solid_ground_y < win_ground_y:
        effective_ground_y = solid_ground_y
        system.current_platform_rect = None
    else:
        effective_ground_y = win_ground_y
        system.current_platform_rect = matched_win

    slipperiness: float = _get_slipperiness(entity)
    can_roll: bool = _can_entity_roll(entity, is_dead)
    dt_ms: float = time_scale * 16.0
    is_airborne: bool = entity_bottom < effective_ground_y or entity.velocity_y < 0
    bounced_h, dx_moved = _tick_horizontal_momentum(
        entity,
        time_scale,
        is_airborne=is_airborne,
        bounciness=bounciness,
        slipperiness=slipperiness,
        is_rolling_capable=can_roll,
    )

    if is_airborne:
        entity.velocity_y += current_gravity
        prev_y: float = entity.y()
        new_y: float = prev_y + entity.velocity_y
        new_y, bounced_c = _ceiling_collision_check(entity, new_y, bounciness)
        new_y, landed_grounded, bounced_f = _landing_collision_check(
            entity, is_dead, hitbox_bottom_offset, effective_ground_y, new_y, bounciness,
            can_roll=can_roll, slipperiness=slipperiness,
            rolling_timer_ms=system.rolling_timer_ms,
        )

        if landed_grounded or entity.velocity_y <= 0.0:
            system.fall_distance = 0.0
        elif new_y > prev_y:
            system.fall_distance += new_y - prev_y

        if not is_dead:
            min_fall_dist: float = _get_min_fall_distance(entity)
            if not landed_grounded and entity.velocity_y > 0.0:
                if (
                    entity.state == EntityState.JUMPING and
                    system.fall_distance >= min_fall_dist
                ):
                    entity.anim_sys.set_state(EntityState.FALLING)
                elif (
                    entity.state in (EntityState.IDLE, EntityState.MOVING) and
                    entity_bottom < effective_ground_y - 4 and
                    system.fall_distance >= min_fall_dist
                ):
                    entity._clear_target_pos()
                    entity.anim_sys.set_state(EntityState.FALLING)

            if can_roll:
                _update_rolling_timer_and_state(
                    system, entity, can_roll=True, is_airborne=True,
                    dx_moved=dx_moved, dt_ms=dt_ms,
                )
            elif (
                entity.state == EntityState.FALLING or
                abs(entity.velocity_x) > 0.01 or
                abs(entity.sprite_rotation) > 0.01
            ):
                if abs(entity.velocity_x) > 1.5:
                    facing_sign: float = -1.0 if entity.facing_left else 1.0
                    target_tilt: float = max(
                        -20.0, min(20.0, entity.velocity_x * 0.85 * facing_sign)
                    )
                    entity.sprite_rotation = (
                        entity.sprite_rotation * 0.82
                    ) + (target_tilt * 0.18)
                else:
                    entity.sprite_rotation *= 0.88 ** time_scale
                    if abs(entity.sprite_rotation) < 0.5:
                        entity.sprite_rotation = 0.0

        entity.setPos(entity.x(), new_y)
        if (bounced_h or bounced_c or bounced_f) and not is_dead:
            entity._on_bounce()
        _update_grounded_state(
            system,
            entity,
            now_grounded=landed_grounded,
            is_bouncy=is_bouncy,
            is_dead=is_dead,
        )
    else:
        entity.velocity_y = 0.0
        system.fall_distance = 0.0
        if entity_bottom > effective_ground_y and not is_dead:
            entity.setPos(entity.x(), effective_ground_y - hitbox_bottom_offset)
        if not is_dead:
            _update_rolling_timer_and_state(
                system, entity, can_roll=can_roll, is_airborne=False,
                dx_moved=dx_moved, dt_ms=dt_ms,
            )
        if bounced_h and not is_dead:
            entity._on_bounce()
        _update_grounded_state(
            system, entity, now_grounded=True, is_bouncy=is_bouncy, is_dead=is_dead
        )


def _update_rolling_timer_and_state(
    system: PhysicsSystem,
    entity: BaseEntity,
    *,
    can_roll: bool,
    is_airborne: bool,
    dx_moved: float,
    dt_ms: float,
) -> None:
    if not can_roll or entity.state in _NON_ROLLABLE_STATES:
        system.rolling_timer_ms = 0.0
        if not is_airborne:
            had_rotation: bool = abs(entity.sprite_rotation) > 0.01
            entity.sprite_rotation = 0.0
            if had_rotation and entity.is_static and entity.anim_sys is not None:
                entity.anim_sys.refresh_frame()
            if entity.state in (
                EntityState.JUMPING, EntityState.FALLING, EntityState.ROLLING
            ):
                _set_entity_state_safe(entity, EntityState.IDLE)
        return

    speed: float = abs(entity.velocity_x)
    has_multiframe: bool = _has_multiframe_rolling_animation(entity)

    if not is_airborne:
        if speed >= _ROLL_START_SPEED or (
            system.rolling_timer_ms > 0.0 and speed >= _ROLL_KEEP_SPEED
        ):
            system.rolling_timer_ms = min(
                _ROLL_TIMER_MAX_MS,
                max(system.rolling_timer_ms, _ROLL_TIMER_HOLD_MS + speed * 12.0),
            )
        else:
            system.rolling_timer_ms = max(0.0, system.rolling_timer_ms - dt_ms)
    else:
        if speed >= _ROLL_START_SPEED and (
            system.rolling_timer_ms > 0.0 or has_multiframe
        ):
            system.rolling_timer_ms = max(system.rolling_timer_ms, _ROLL_TIMER_HOLD_MS)
        else:
            system.rolling_timer_ms = max(0.0, system.rolling_timer_ms - dt_ms)

    if system.rolling_timer_ms > 0.0:
        if speed >= 0.25:
            new_facing: bool = entity.velocity_x < 0.0
            if entity.facing_left != new_facing:
                entity.facing_left = new_facing
                if entity.is_static and entity.anim_sys is not None:
                    entity.anim_sys.refresh_frame()
        entity._clear_target_pos()
        _set_entity_state_safe(entity, EntityState.ROLLING)
        if has_multiframe:
            entity.sprite_rotation = 0.0
        elif abs(dx_moved) > 0.01:
            _advance_ball_rotation(entity, dx_moved)
        return

    if not is_airborne:
        had_rotation = abs(entity.sprite_rotation) > 0.01
        entity.sprite_rotation = 0.0
        if had_rotation and entity.is_static and entity.anim_sys is not None:
            entity.anim_sys.refresh_frame()
        if entity.state in (
            EntityState.JUMPING, EntityState.FALLING, EntityState.ROLLING
        ):
            _set_entity_state_safe(entity, EntityState.IDLE)


def _landing_collision_check(
    entity: BaseEntity, is_dead: bool, hitbox_bottom_offset: int,
    effective_ground_y: float, new_y: float, bounciness: float = 0.0,
    *, can_roll: bool = False, slipperiness: float = 0.0,
    rolling_timer_ms: float = 0.0,
) -> tuple[float, bool, bool]:
    if new_y + hitbox_bottom_offset >= effective_ground_y:
        new_y = effective_ground_y - hitbox_bottom_offset
        if (
            bounciness > 0.0
            and abs(entity.velocity_y) >= _MIN_BOUNCE_SPEED
            and not is_dead
        ):
            entity.velocity_y = -abs(entity.velocity_y) * bounciness
            entity.velocity_x *= (0.86 + 0.12 * slipperiness)
            return new_y, False, True

        entity.velocity_y = 0.0
        if not is_dead:
            keep_rolling: bool = can_roll and (
                abs(entity.velocity_x) >= _ROLL_START_SPEED or rolling_timer_ms > 0.0
            )
            if keep_rolling:
                if entity.state not in _NON_ROLLABLE_STATES:
                    entity._clear_target_pos()
                    _set_entity_state_safe(entity, EntityState.ROLLING)
            else:
                entity.sprite_rotation = 0.0
                if entity.state in (
                    EntityState.JUMPING, EntityState.FALLING, EntityState.ROLLING
                ):
                    _set_entity_state_safe(entity, EntityState.IDLE)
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
