"""
Composite Behavior Dispatchers for Cross-Modpack Integrations
=============================================================
Allows multiple `BaseBehavior` instances (an entity's primary `behavior.py`
plus any integrations attached by modpacks or other mods) to coexist safely
on a single entity, structure, or item.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional, cast

from ..api.behaviors import (
    BaseBehavior,
    BaseEntityBehavior,
    BaseItemBehavior,
    BaseStructureBehavior,
)
from ..constants import EntityType

if TYPE_CHECKING:
    from ..api.protocol import IBaseEntity, IEntity, IItem, IStructure
    from ..api.types import InteractionType, Pos2D, SeekTarget


def _safe_void(behavior: Any, hook_name: str, *args: Any) -> None:
    try:
        getattr(behavior, hook_name)(*args)
    except Exception as e:
        print(f"Custom Behavior {hook_name} Error: {e}")


def _safe_bool_or(behaviors: list[Any], hook_name: str, *args: Any) -> bool:
    for b in list(behaviors):
        try:
            if getattr(b, hook_name)(*args):
                return True
        except Exception as e:
            print(f"Custom Behavior {hook_name} Error: {e}")
    return False


class CompositeEntityBehavior(BaseEntityBehavior):
    """Composes multiple `BaseEntityBehavior` instances in priority order."""

    def __init__(self, initial: Optional[list[BaseEntityBehavior]] = None) -> None:
        self.behaviors: list[BaseEntityBehavior] = list(initial or [])

    def add(self, behavior: BaseEntityBehavior) -> bool:
        if any(existing is behavior for existing in self.behaviors):
            return False
        self.behaviors.append(behavior)
        return True

    def remove(self, behavior: BaseEntityBehavior) -> bool:
        for idx, existing in enumerate(self.behaviors):
            if existing is behavior:
                self.behaviors.pop(idx)
                return True
        return False

    def on_spawn(self, entity: IEntity) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_spawn", entity)

    def on_update(self, entity: IEntity, dt: int) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_update", entity, dt)

    def on_decision_tick(self, entity: IEntity) -> bool:
        return _safe_bool_or(self.behaviors, "on_decision_tick", entity)

    def on_collision(self, entity: IEntity, other: IBaseEntity) -> bool:
        return _safe_bool_or(self.behaviors, "on_collision", entity, other)

    def on_interact(
        self, entity: IEntity, other: IEntity, interaction_type: InteractionType
    ) -> bool:
        return _safe_bool_or(
            self.behaviors, "on_interact", entity, other, interaction_type
        )

    def on_seek(
        self, entity: IEntity
    ) -> Optional[IBaseEntity | Pos2D | SeekTarget] | bool:
        for b in list(self.behaviors):
            try:
                res = b.on_seek(entity)
                if res is not None and res is not False:
                    return res
            except Exception as e:
                print(f"Custom Behavior on_seek Error: {e}")
        return None

    def on_seek_item(
        self, entity: IEntity, available_items: list[IItem]
    ) -> Optional[IItem | SeekTarget] | bool:
        for b in list(self.behaviors):
            try:
                res = b.on_seek_item(entity, available_items)
                if res is not None and res is not False:
                    return res
            except Exception as e:
                print(f"Custom Behavior on_seek_item Error: {e}")
        return None

    def on_speak(self, entity: IEntity, text: str) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_speak", entity, text)

    def on_damage(self, entity: IEntity, amount: int) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_damage", entity, amount)

    def on_death(self, entity: IEntity) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_death", entity)

    def on_revive(self, entity: IEntity) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_revive", entity)

    def on_attack(self, entity: IEntity, target: IEntity) -> bool:
        return _safe_bool_or(self.behaviors, "on_attack", entity, target)

    def on_state_change(self, entity: IEntity, old_state: str, new_state: str) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_state_change", entity, old_state, new_state)

    def on_animation_trigger(
        self, entity: IEntity, trigger: str, animation: str, frame: int
    ) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_animation_trigger", entity, trigger, animation, frame)

    def on_hover_enter(self, entity: IEntity) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_hover_enter", entity)

    def on_hover_leave(self, entity: IEntity) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_hover_leave", entity)

    def on_cursor_grabbed(self, entity: IEntity) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_cursor_grabbed", entity)

    def on_cursor_released(self, entity: IEntity) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_cursor_released", entity)

    def on_flung(self, entity: IEntity, velocity: Pos2D) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_flung", entity, velocity)

    def on_land(self, entity: IEntity) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_land", entity)

    def on_bounce(self, entity: IEntity) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_bounce", entity)

    def on_settle(self, entity: IEntity) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_settle", entity)

    def on_destroy(self, entity: IEntity) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_destroy", entity)


class CompositeStructureBehavior(BaseStructureBehavior):
    """Composes multiple `BaseStructureBehavior` instances in priority order."""

    def __init__(self, initial: Optional[list[BaseStructureBehavior]] = None) -> None:
        self.behaviors: list[BaseStructureBehavior] = list(initial or [])

    def add(self, behavior: BaseStructureBehavior) -> bool:
        if any(existing is behavior for existing in self.behaviors):
            return False
        self.behaviors.append(behavior)
        return True

    def remove(self, behavior: BaseStructureBehavior) -> bool:
        for idx, existing in enumerate(self.behaviors):
            if existing is behavior:
                self.behaviors.pop(idx)
                return True
        return False

    def on_spawn(self, structure: IStructure) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_spawn", structure)

    def on_update(self, structure: IStructure, dt: int) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_update", structure, dt)

    def on_collision(self, structure: IStructure, other: IBaseEntity) -> bool:
        return _safe_bool_or(self.behaviors, "on_collision", structure, other)

    def on_hover_enter(self, structure: IStructure) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_hover_enter", structure)

    def on_hover_leave(self, structure: IStructure) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_hover_leave", structure)

    def on_state_change(
        self, structure: IStructure, old_state: str, new_state: str
    ) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_state_change", structure, old_state, new_state)

    def on_animation_trigger(
        self, structure: IStructure, trigger: str, animation: str, frame: int
    ) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_animation_trigger", structure, trigger, animation, frame)

    def on_land(self, structure: IStructure) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_land", structure)

    def on_bounce(self, structure: IStructure) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_bounce", structure)

    def on_settle(self, structure: IStructure) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_settle", structure)

    def on_destroy(self, structure: IStructure) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_destroy", structure)


class CompositeItemBehavior(BaseItemBehavior):
    """Composes multiple `BaseItemBehavior` instances in priority order."""

    def __init__(self, initial: Optional[list[BaseItemBehavior]] = None) -> None:
        self.behaviors: list[BaseItemBehavior] = list(initial or [])

    def add(self, behavior: BaseItemBehavior) -> bool:
        if any(existing is behavior for existing in self.behaviors):
            return False
        self.behaviors.append(behavior)
        return True

    def remove(self, behavior: BaseItemBehavior) -> bool:
        for idx, existing in enumerate(self.behaviors):
            if existing is behavior:
                self.behaviors.pop(idx)
                return True
        return False

    def on_spawn(self, item: IItem) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_spawn", item)

    def on_update(self, item: IItem, dt: int) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_update", item, dt)

    def on_pickup(self, item: IItem, entity: IEntity) -> bool:
        for b in list(self.behaviors):
            try:
                if not b.on_pickup(item, entity):
                    return False
            except Exception as e:
                print(f"Custom Behavior on_pickup Error: {e}")
        return True

    def on_use(self, item: IItem, entity: Optional[IEntity]) -> bool:
        for b in list(self.behaviors):
            try:
                if not b.on_use(item, entity):
                    return False
            except Exception as e:
                print(f"Custom Behavior on_use Error: {e}")
        return True

    def on_drop(self, item: IItem, entity: Optional[IEntity]) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_drop", item, entity)

    def on_collision(self, item: IItem, other: IBaseEntity) -> bool:
        return _safe_bool_or(self.behaviors, "on_collision", item, other)

    def on_state_change(self, item: IItem, old_state: str, new_state: str) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_state_change", item, old_state, new_state)

    def on_animation_trigger(
        self, item: IItem, trigger: str, animation: str, frame: int
    ) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_animation_trigger", item, trigger, animation, frame)

    def on_land(self, item: IItem) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_land", item)

    def on_bounce(self, item: IItem) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_bounce", item)

    def on_settle(self, item: IItem) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_settle", item)

    def on_hover_enter(self, item: IItem) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_hover_enter", item)

    def on_hover_leave(self, item: IItem) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_hover_leave", item)

    def on_destroy(self, item: IItem) -> None:
        for b in list(self.behaviors):
            _safe_void(b, "on_destroy", item)


def attach_behavior_to(
    current: Optional[BaseBehavior],
    extra: BaseBehavior,
    entity_type: str,
) -> tuple[Optional[BaseBehavior], bool]:
    """
    Attaches `extra` to `current` after checking entity-type compatibility.
    Returns `(updated_behavior, was_attached)`.
    """
    if entity_type == EntityType.STRUCTURE:
        if not isinstance(extra, BaseStructureBehavior):
            return current, False
        if current is None:
            return extra, True
        if current is extra:
            return current, False
        if isinstance(current, CompositeStructureBehavior):
            return current, current.add(extra)
        if isinstance(current, BaseStructureBehavior):
            return CompositeStructureBehavior([current, extra]), True
        return current, False

    if entity_type == EntityType.ITEM:
        if not isinstance(extra, BaseItemBehavior):
            return current, False
        if current is None:
            return extra, True
        if current is extra:
            return current, False
        if isinstance(current, CompositeItemBehavior):
            return current, current.add(extra)
        if isinstance(current, BaseItemBehavior):
            return CompositeItemBehavior([current, extra]), True
        return current, False

    # Default: living entity
    if not isinstance(extra, BaseEntityBehavior):
        return current, False
    if current is None:
        return extra, True
    if current is extra:
        return current, False
    if isinstance(current, CompositeEntityBehavior):
        return current, current.add(extra)
    if isinstance(current, BaseEntityBehavior):
        return CompositeEntityBehavior([current, extra]), True
    return current, False


def detach_behavior_from(
    current: Optional[BaseBehavior],
    target: BaseBehavior,
) -> tuple[Optional[BaseBehavior], bool]:
    """Detaches `target` from `current`, unwrapping single-item composites."""
    if current is None:
        return None, False
    if current is target:
        return None, True
    if isinstance(
        current,
        (CompositeEntityBehavior, CompositeStructureBehavior, CompositeItemBehavior),
    ):
        removed: bool = current.remove(cast(Any, target))
        if not removed:
            return current, False
        if not current.behaviors:
            return None, True
        if len(current.behaviors) == 1:
            return current.behaviors[0], True
        return current, True
    return current, False
