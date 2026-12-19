from __future__ import annotations

import math, random
from typing import TYPE_CHECKING, Callable, Optional, cast

from ...api import BaseEntityBehavior, Pos2D, SeekTarget
from ...constants import EntityState
from ..physics.helpers import get_compound_body_bounds

if TYPE_CHECKING:
    from ...api import BaseBehavior, IBaseEntity, IEntity, IItem
    from ...entity import BaseEntity, BaseItem, Entity
    from .system import AISystem


def compute_seek_destination(
    entity: Entity,
    target: BaseEntity | Pos2D,
    *,
    offset: Optional[Pos2D] = None,
) -> Pos2D:
    """
    Computes the entity root `(x, y)` destination that aligns `entity`'s compound body
    hitbox center with `target`'s center (or the given `Pos2D`) plus optional `offset`.
    """
    my_bounds = get_compound_body_bounds(entity)
    my_cx_off: float = my_bounds.x() + my_bounds.width() / 2.0
    my_cy_off: float = my_bounds.y() + my_bounds.height() / 2.0

    off_x: float = float(offset.x) if offset is not None else 0.0
    off_y: float = float(offset.y) if offset is not None else 0.0

    if isinstance(target, Pos2D):
        goal_cx: float = float(target.x) + off_x
        goal_cy: float = float(target.y) + off_y
    else:
        t_bounds = get_compound_body_bounds(target)
        goal_cx = target.x() + t_bounds.x() + t_bounds.width() / 2.0 + off_x
        goal_cy = target.y() + t_bounds.y() + t_bounds.height() / 2.0 + off_y

    dest_x: float = goal_cx - my_cx_off
    can_fly: bool = entity.mod_manager is not None and entity.mod_manager.can_fly
    dest_y: float = (goal_cy - my_cy_off) if can_fly else entity.y()
    return Pos2D(dest_x, dest_y)


def check_custom_seeking(ai: AISystem) -> bool:
    """Invokes custom modder `on_seek` hook if defined on `BaseEntityBehavior`."""
    if ai.entity is None:
        return False

    behavior: Optional[BaseBehavior] = ai.entity.behavior
    if not isinstance(behavior, BaseEntityBehavior):
        return False

    try:
        custom_result = behavior.on_seek(cast("IEntity", ai.entity))
        if custom_result is True:
            return True
        if isinstance(custom_result, SeekTarget):
            navigate_towards_target(
                ai,
                cast("BaseEntity | Pos2D", custom_result.target),
                offset=custom_result.offset,
                stop_distance=custom_result.stop_distance,
                follow=custom_result.follow,
            )
            return True
        if custom_result is not None and custom_result is not False:
            navigate_towards_target(ai, cast("BaseEntity | Pos2D", custom_result))
            return True
    except Exception as e:
        print(f"Custom AI Error (Seek): {e}")
    return False


def check_item_seeking(ai: AISystem) -> bool:
    """Evaluates whether the entity should seek items or use held items."""
    if (
        ai.entity is None or
        ai.entity.world is None or
        ai.entity.mod_manager is None or
        ai.entity.anim_sys is None
    ):
        return False

    # Gather ground items available in the world (excluding held, dragged, or cooldown items)
    world_items: list[BaseItem] = ai.entity.world.active_items
    ground_items: list[IItem] = [
        cast("IItem", item) for item in world_items
        if item.is_interactable and not (
            item._last_holder is ai.entity and
            item._pickup_cooldown > 0
        )
    ]

    # Custom Modder Hook: on_seek_item
    behavior: Optional[BaseBehavior] = ai.entity.behavior
    if isinstance(behavior, BaseEntityBehavior):
        try:
            entity_api: IEntity = cast("IEntity", ai.entity)
            custom_result = behavior.on_seek_item(entity_api, ground_items)
            if custom_result is True:
                return True
            if isinstance(custom_result, SeekTarget):
                navigate_towards_target(
                    ai,
                    cast("BaseEntity | Pos2D", custom_result.target),
                    offset=custom_result.offset,
                    stop_distance=custom_result.stop_distance,
                    follow=custom_result.follow,
                )
                return True
            elif custom_result is not None and custom_result is not False:
                # Modder returned a specific IItem to seek towards
                navigate_towards_item(ai, custom_result)
                return True
        except Exception as e:
            print(f"Custom AI Error (Seek Item): {e}")

    # Engine Default Survival Seeking
    return default_survival_seeking(ai, ground_items)


def default_survival_seeking(ai: AISystem, ground_items: list[IItem]) -> bool:
    """Default survival behavior: seek or use healing items if HP < 50%."""
    if ai.entity is None or ai.entity.mod_manager is None or ai.entity.anim_sys is None:
        return False

    max_hp: int = ai.entity.mod_manager.max_health
    # Only seek survival items when injured (below 50% max HP)
    if ai.entity.current_health >= max_hp * 0.5:
        return False

    # A. Check if already holding a consumable healing item
    held: Optional[BaseItem] = ai.entity.held_item
    if held is not None and held.has_all_tags("consumable", "healing"):
        if random.random() < 0.35 and not (ai.entity.bubble and ai.entity.bubble.isVisible()):
            ai.entity.say("I need this!", duration_ms=2000)
        ai.entity.use_item()
        return True

    # B. Search for unheld ground items with "consumable" and "healing" tags
    healing_items: list[IItem] = [
        it for it in ground_items
        if it.has_all_tags("consumable", "healing")
    ]
    if not healing_items:
        return False

    # Find closest healing item using compound body hitbox centers
    my_bounds = get_compound_body_bounds(ai.entity)
    my_cx: float = ai.entity.x() + my_bounds.x() + my_bounds.width() / 2.0
    my_cy: float = ai.entity.y() + my_bounds.y() + my_bounds.height() / 2.0

    def _dist_to_item(it: IItem) -> float:
        it_entity = cast("BaseEntity", it)
        b = get_compound_body_bounds(it_entity)
        ix: float = it_entity.x() + b.x() + b.width() / 2.0
        iy: float = it_entity.y() + b.y() + b.height() / 2.0
        return math.hypot(ix - my_cx, iy - my_cy)

    nearest: IItem = min(healing_items, key=_dist_to_item)
    navigate_towards_item(ai, nearest)
    if random.random() < 0.25 and not (ai.entity.bubble and ai.entity.bubble.isVisible()):
        ai.entity.say("I need healing!", duration_ms=2000)
    return True


def navigate_towards_target(
    ai: AISystem,
    target: BaseEntity | IBaseEntity | Pos2D,
    *,
    offset: Optional[Pos2D] = None,
    stop_distance: float = 0.0,
    follow: bool = True,
    on_arrived: Optional[Callable[[], None]] = None,
) -> None:
    """Navigates `ai.entity` towards any entity or world point with hitbox-center alignment."""
    if ai.entity is None or ai.entity.anim_sys is None:
        return
    ai.entity.seek(
        cast("IBaseEntity | Pos2D", target),
        offset=offset,
        stop_distance=stop_distance,
        follow=follow,
        on_arrived=on_arrived,
    )
    if ai.entity.is_seeking and ai.entity.state not in (
        EntityState.DRAG,
        EntityState.DYING,
        EntityState.CLIMBING,
        EntityState.ATTACK,
        EntityState.FALLING,
        EntityState.JUMPING,
    ):
        ai.entity.anim_sys.set_state(EntityState.MOVING)


def navigate_towards_item(
    ai: AISystem,
    item: IItem,
    *,
    offset: Optional[Pos2D] = None,
    stop_distance: float = 0.0,
) -> None:
    """Sets hitbox-aligned movement target towards a specified item."""
    navigate_towards_target(ai, item, offset=offset, stop_distance=stop_distance)

