from __future__ import annotations

import math
from typing import TYPE_CHECKING, Optional, cast

from PySide6.QtCore import QPointF, QRectF, QRect
from ...api import BaseEntityBehavior, InteractionType, Pos2D
from ...audio import ModSoundEvent
from ...constants import AttackType, BehaviorType, EntityState
from ..physics.helpers import get_compound_body_bounds, get_effective_hitbox
from ..physics.hitbox_geometry import (
    HitboxShape, hitbox_shape_intersects, hitbox_shape_intersects_rect
)

if TYPE_CHECKING:
    from ...entity import Entity
    from ...api import BaseBehavior, IEntity
    from .system import AISystem


def get_distance(p1: QPointF, p2: QPointF) -> float:
    """Calculates Euclidean distance between two 2D points."""
    return math.hypot(p1.x() - p2.x(), p1.y() - p2.y())


def check_combat(ai: AISystem) -> None:
    """
    Checks if any target is in attack range
    (hostile initiation or neutral retaliation).
    """
    if (
        ai.entity is None or
        ai.entity.mod_manager is None or
        ai.entity.entity_manager is None
    ):
        return

    behavior_type: BehaviorType = ai.entity.mod_manager.behavior_type
    if behavior_type is BehaviorType.PASSIVE:
        return

    if behavior_type is BehaviorType.NEUTRAL:
        _check_neutral_retaliation(ai)
        return

    if behavior_type not in (BehaviorType.HOSTILE, BehaviorType.BERSERK):
        return

    if ai.attack_cooldown > 0 or not ai.entity.is_interactable:
        return

    attack_range: float = float(ai.entity.mod_manager.attack_range)
    range_sq: float = attack_range * attack_range
    frame_centers = (
        ai.entity.world._frame_centers if ai.entity.world is not None else None
    )
    if frame_centers is not None and ai.entity in frame_centers:
        my_cx, my_cy = frame_centers[ai.entity]
    else:
        my_bounds: QRect = get_compound_body_bounds(ai.entity)
        my_cx: float = ai.entity.x() + my_bounds.x() + my_bounds.width() * 0.5
        my_cy: float = ai.entity.y() + my_bounds.y() + my_bounds.height() * 0.5

    for other_entity in ai.entity.entity_manager.active_entities:
        if (
            other_entity is ai.entity or
            not other_entity.is_interactable or
            other_entity is None or
            other_entity.mod_manager is None or
            other_entity.entity_manager is None
        ):
            continue
        
        if (
            behavior_type is BehaviorType.HOSTILE
            and other_entity.mod_manager.current_mod_name == ai.entity.mod_manager.current_mod_name
        ):
            continue
        
        if frame_centers is not None and other_entity in frame_centers:
            other_cx, other_cy = frame_centers[other_entity]
        else:
            other_bounds: QRect = get_compound_body_bounds(other_entity)
            other_cx: float = (
                other_entity.x() + other_bounds.x() + other_bounds.width() * 0.5
            )
            other_cy: float = (
                other_entity.y() + other_bounds.y() + other_bounds.height() * 0.5
            )

        dx: float = my_cx - other_cx
        dy: float = my_cy - other_cy
        if dx * dx + dy * dy > range_sq:
            continue

        if on_interact_check(ai, other_entity, InteractionType.ATTACKING):
            ai.attack_cooldown = max(ai.attack_cooldown, 500)
            break

        override_default: bool = on_combat_check(ai, other_entity)

        if not override_default:
            default_combat_logic(
                ai, QPointF(my_cx, my_cy), QPointF(other_cx, other_cy)
            )
                
        break


def _check_neutral_retaliation(ai: AISystem) -> None:
    """Allows a neutral entity to pursue and retaliate against its attacker."""
    if (
        ai.entity is None or
        ai.entity.mod_manager is None or
        ai.entity.entity_manager is None or
        ai.retaliate_target is None
    ):
        return

    target: Entity = ai.retaliate_target
    if (
        target.is_dead or
        target.mod_manager is None or
        target not in ai.entity.entity_manager.active_entities
    ):
        ai.retaliate_target = None
        ai.retaliate_time_left = 0
        return

    if not ai.entity.is_interactable or not target.is_interactable:
        return

    my_bounds: QRect = get_compound_body_bounds(ai.entity)
    my_center: QPointF = QPointF(
        ai.entity.x() + my_bounds.x() + my_bounds.width() / 2.0,
        ai.entity.y() + my_bounds.y() + my_bounds.height() / 2.0,
    )
    target_bounds: QRect = get_compound_body_bounds(target)
    other_center: QPointF = QPointF(
        target.x() + target_bounds.x() + target_bounds.width() / 2.0,
        target.y() + target_bounds.y() + target_bounds.height() / 2.0,
    )
    dist: float = get_distance(my_center, other_center)

    if dist <= ai.entity.mod_manager.attack_range:
        if ai.attack_cooldown <= 0:
            if on_interact_check(ai, target, InteractionType.RETALIATING):
                ai.attack_cooldown = max(ai.attack_cooldown, 500)
                return
            override_default: bool = on_combat_check(ai, target)
            if not override_default:
                default_combat_logic(ai, my_center, other_center)
    elif ai.entity.anim_sys is not None:
        dest_y: float = target.y() if ai.entity.mod_manager.can_fly else ai.entity.y()
        ai.entity.target_pos = Pos2D(target.x(), dest_y)
        if ai.entity.state != EntityState.MOVING:
            ai.entity.anim_sys.set_state(EntityState.MOVING)


def default_combat_logic(ai: AISystem, my_center: QPointF, other_center: QPointF) -> None:
    """Standard attack initiation: faces target, sets rotation (if flying), and enters ATTACK state."""
    if (
        ai.entity is None or
        ai.entity.mod_manager is None or
        ai.entity.anim_sys is None
    ):
        return
    
    dx: float = other_center.x() - my_center.x()
    dy: float = other_center.y() - my_center.y()
            
    ai.entity.facing_left = (dx < 0)
            
    if ai.entity.mod_manager.can_fly:
        pitch: float = math.degrees(math.atan2(dy, abs(dx) if dx != 0 else 0.1))
        ai.entity.sprite_rotation = pitch
            
    ai.entity.target_pos = None
    ai.attack_time_left = 800 
    ai.attack_cooldown = 2000 
    ai.entity.anim_sys.set_state(EntityState.ATTACK)


def on_interact_check(
    ai: AISystem, other_entity: Entity, interaction_type: InteractionType
) -> bool:
    """Invokes custom modder `on_interact` hook for combat/retaliation intents."""
    if ai.entity is None:
        return False
    behavior: Optional[BaseBehavior] = ai.entity.behavior
    if not isinstance(behavior, BaseEntityBehavior):
        return False
    try:
        return bool(
            behavior.on_interact(
                cast("IEntity", ai.entity),
                cast("IEntity", other_entity),
                interaction_type,
            )
        )
    except Exception as e:
        print(f"Custom AI Error (Interact): {e}")
    return False


def on_combat_check(ai: AISystem, other_entity: Entity) -> bool:
    """Invokes custom modder on_attack hook if defined."""
    if ai.entity is None:
        return False
    behavior: Optional[BaseBehavior] = ai.entity.behavior
    if not isinstance(behavior, BaseEntityBehavior):
        return False
    try:
        entity_api: IEntity = cast("IEntity", ai.entity)
        other_entity_api: IEntity = cast("IEntity", other_entity)
        return behavior.on_attack(entity_api, other_entity_api)
    except Exception as e:
        print(f"Custom AI Error (Attack): {e}")
    return False


def process_combat(ai: AISystem) -> None:
    """Processes attack frame impact, detecting targets in attack hitbox and dealing damage."""
    if (
        ai.entity is None or
        ai.entity.entity_manager is None or
        ai.entity.mod_manager is None or
        ai.entity.is_dead
    ):
        return

    attack_shapes: list[HitboxShape] = ai.entity.get_attack_hitbox_shapes(world=True)
    if not attack_shapes:
        base_hitbox: QRect = get_effective_hitbox(ai.entity)
        if not base_hitbox.isEmpty():
            range_px: int = ai.entity.mod_manager.attack_range
            if ai.entity.facing_left:
                atk_hitbox: QRect = QRect(
                    base_hitbox.x() - range_px, base_hitbox.y(),
                    range_px, base_hitbox.height()
                )
            else:
                atk_hitbox = QRect(
                    base_hitbox.x() + base_hitbox.width(),
                    base_hitbox.y(), range_px, base_hitbox.height()
                )
            attack_shapes = [
                (QRectF(atk_hitbox).translated(ai.entity.pos()), None, None)
            ]
        else:
            return

    ai.entity._play_sound_event(ModSoundEvent.ATTACK)

    # Check desktop window hits if entity is configured to move windows
    if (
        ai.entity.world is not None and
        ai.entity.mod_manager.can_move_windows and
        ai.entity.mod_manager.window_move_mode in ("attack", "both")
    ):
        knockback: int = max(20, min(60, ai.entity.mod_manager.attack_damage * 2))
        knock_dir: int = -knockback if ai.entity.facing_left else knockback

        for win in list(ai.entity.world.active_window_rects):
            win_rect = QRectF(win)
            hit_shape: Optional[HitboxShape] = next(
                (s for s in attack_shapes if hitbox_shape_intersects_rect(s, win_rect)), None
            )
            if hit_shape is None:
                continue
            if not ai.entity.world.move_window(win, knock_dir, 0):
                continue
            
            hit_rect: QRectF = hit_shape[0]
            damage: int = ai.entity.mod_manager.attack_damage or 10
            hit_x: float = hit_rect.center().x()
            hit_y: float = max(float(win.top()), min(hit_rect.center().y(), float(win.bottom())))
            ai.entity.world.spawn_damage_number(damage, QPointF(hit_x, hit_y))

    targets: list[tuple[float, Entity]] = []
    
    for other_entity in ai.entity.entity_manager.active_entities:
        if other_entity is ai.entity or other_entity.is_dead:
            continue
            
        other_shapes: list[HitboxShape] = other_entity.get_body_hitbox_shapes(world=True)
        min_dist: Optional[float] = None
        for a_shape in attack_shapes:
            a_center: QPointF = a_shape[0].center()
            for o_shape in other_shapes:
                if not hitbox_shape_intersects(a_shape, o_shape): continue
                o_center: QPointF = o_shape[0].center()
                dist: float = math.hypot(
                    a_center.x() - o_center.x(), a_center.y() - o_center.y()
                )
                if min_dist is None or dist < min_dist:
                    min_dist = dist
        if min_dist is not None:
            targets.append((min_dist, other_entity))

    if not targets:
        return

    targets.sort(key=lambda t: t[0])
    valid_targets: list[Entity] = []
    attack_type: AttackType = ai.entity.mod_manager.attack_type
    
    match attack_type:
        case AttackType.SINGLE:
            valid_targets.append(targets[0][1])
        case AttackType.AOE:
            valid_targets = [t[1] for t in targets]
        case AttackType.MULTI:
            max_t: int = ai.entity.mod_manager.max_targets
            valid_targets = [t[1] for t in targets[:max_t]]

    damage: int = ai.entity.mod_manager.attack_damage
    for target in valid_targets:
        target.take_damage(damage, attacker=ai.entity)

