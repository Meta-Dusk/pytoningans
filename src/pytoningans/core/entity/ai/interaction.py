from __future__ import annotations

from typing import TYPE_CHECKING, Optional, cast

from PySide6.QtCore import QPointF

from ...api import BaseEntityBehavior, InteractionType
from ...constants import BehaviorType, EntityState
from ..physics.helpers import get_compound_body_bounds
from .combat import get_distance

if TYPE_CHECKING:
    from ...api import BaseBehavior, IEntity
    from ...entity import Entity
    from .system import AISystem


def invoke_on_interact(
    entity: Entity,
    other: Entity,
    interaction_type: InteractionType,
) -> bool:
    """Invokes `on_interact(entity, other, interaction_type)` if defined on custom behavior."""
    behavior: Optional[BaseBehavior] = entity.behavior
    if not isinstance(behavior, BaseEntityBehavior):
        return False
    try:
        return bool(
            behavior.on_interact(
                cast("IEntity", entity),
                cast("IEntity", other),
                interaction_type,
            )
        )
    except Exception as e:
        print(f"Custom AI Error (Interact): {e}")
    return False


def check_interactions(
    ai: AISystem, centers: Optional[dict[Entity, QPointF]] = None
) -> None:
    """
    Checks proximity to other entities within `attack_range` to trigger
    friendly/social interactions for PASSIVE and NEUTRAL entities.
    """
    if (
        ai.entity is None or
        ai.entity.mod_manager is None or
        ai.entity.entity_manager is None or
        ai.retaliate_target is not None
    ):
        return

    if ai.entity.mod_manager.behavior_type not in (BehaviorType.PASSIVE, BehaviorType.NEUTRAL):
        return

    interact_range: int = ai.entity.mod_manager.attack_range
    if interact_range <= 0:
        return

    if ai.interaction_cooldown > 0:
        return

    if not ai.entity.is_interactable:
        return

    my_bounds = get_compound_body_bounds(ai.entity)
    fallback_center: QPointF = QPointF(
        ai.entity.x() + my_bounds.x() + my_bounds.width() / 2.0,
        ai.entity.y() + my_bounds.y() + my_bounds.height() / 2.0,
    )
    my_center: Optional[QPointF] = centers.get(ai.entity) if centers else fallback_center

    for other_entity in ai.entity.entity_manager.active_entities:
        if (
            other_entity.ai_sys is None or
            other_entity is ai.entity or
            not other_entity.is_interactable or
            other_entity.mod_manager is None
        ):
            continue

        if other_entity.mod_manager.behavior_type not in (
            BehaviorType.PASSIVE, BehaviorType.NEUTRAL
        ):
            continue

        other_bounds = get_compound_body_bounds(other_entity)
        other_fallback: QPointF = QPointF(
            other_entity.x() + other_bounds.x() + other_bounds.width() / 2.0,
            other_entity.y() + other_bounds.y() + other_bounds.height() / 2.0,
        )
        other_center: Optional[QPointF] = (
            centers.get(other_entity) if centers else other_fallback
        )
        if other_center is None or my_center is None:
            continue
        dist: float = get_distance(my_center, other_center)

        if dist > interact_range:
            continue

        cancel_self: bool = invoke_on_interact(
            ai.entity, other_entity, InteractionType.SOCIALIZING
        )
        cancel_other: bool = invoke_on_interact(
            other_entity, ai.entity, InteractionType.SOCIALIZING
        )
        if cancel_self or cancel_other:
            if ai.interaction_cooldown <= 0:
                ai.interaction_cooldown = 1000
            break

        ai.entity.facing_left = other_center.x() < my_center.x()
        other_entity.facing_left = my_center.x() < other_center.x()
        start_interaction(ai)
        other_entity.ai_sys.start_interaction()
        break


def start_interaction(ai: AISystem) -> None:
    """Puts entity into interaction state with cooldown."""
    if ai.entity is None or ai.entity.anim_sys is None:
        return
    ai.entity.target_pos = None
    ai.interact_time_left = 3000 
    ai.interaction_cooldown = 6000
    ai.entity.anim_sys.set_state(EntityState.INTERACT)

