from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Protocol, runtime_checkable, Callable

from .base_entity import IBaseEntity

if TYPE_CHECKING:
    from ...types import AnimationName, BehaviorType, Pos2D
    from ..core import IEntityManager
    from .base_item import IItem

type OptionalActionCallback = Optional[Callable[[], None]]


@runtime_checkable
class IEntity(IBaseEntity, Protocol):
    """Living desktop entity with health, AI, combat, and dialogue."""
    is_dead: bool
    current_health: int
    regen_rate: float
    behavior_type: BehaviorType
    entity_manager: Optional[IEntityManager]
    held_item: Optional[IItem]
    is_cursor_grabbed: bool
    is_following_cursor: bool

    def grab_cursor(
        self,
        offset_x: Optional[int] = None,
        offset_y: Optional[int] = None,
        duration_ms: Optional[int] = None,
    ) -> None:
        """Grabs the OS mouse cursor, locking it to the entity's position (+ offset)
        as it moves.
        """
        ...

    def release_cursor(self) -> None:
        """Releases the OS mouse cursor if currently grabbed by this entity."""
        ...

    def follow_cursor(self, enabled: bool = True, min_distance: float = 30.0) -> None:
        """Configures the entity to automatically follow / pathfind towards the
        mouse cursor.
        """
        ...

    @property
    def target_pos(self) -> Optional[Pos2D]:
        """Destination point the entity is currently moving towards, or None."""
        ...

    @target_pos.setter
    def target_pos(self, pos: Optional[Pos2D]) -> None:
        """Sets the entity's target position."""
        ...

    @property
    def is_seeking(self) -> bool:
        """Returns True if the entity is actively seeking a target."""
        ...

    @property
    def ai_override(self) -> bool:
        """When True, suppresses default desktop wandering/idling, environment
        dialogue, and socializing.
        """
        ...

    @ai_override.setter
    def ai_override(self, enabled: bool) -> None:
        ...

    @property
    def ai_decision_interval_ms(self) -> int:
        """Milliseconds between `on_decision_tick` and seeking evaluations
        (default 2500, min 100).
        """
        ...

    @ai_decision_interval_ms.setter
    def ai_decision_interval_ms(self, interval_ms: int) -> None:
        ...

    def seek(
        self,
        target: IBaseEntity | Pos2D,
        *,
        offset: Optional[Pos2D] = None,
        stop_distance: float = 0.0,
        follow: bool = True,
        on_arrived: OptionalActionCallback = None,
    ) -> None:
        """Pathfinds toward an entity or world point, aligning effective body hitbox
        centers.
        """
        ...

    def stop_seeking(self) -> None:
        """Cancels any active seek target and clears `target_pos`."""
        ...

    def get_nearby_entities(
        self,
        radius: Optional[float] = None,
        *,
        include_items: bool = False,
        include_structures: bool = False,
    ) -> list[IBaseEntity]:
        """Returns active objects within `radius` (defaults to `attack_range`),
        sorted nearest-first.
        """
        ...

    def jump(self) -> None:
        """Causes the entity to jump upwards if grounded."""
        ...

    def take_damage(self, amount: int) -> None:
        """Inflicts damage on the entity, flashing tint effect and triggering death
        if depleted.
        """
        ...

    def heal(self, amount: int) -> None:
        """Restores health up to max health, updating health indicators and visuals."""
        ...

    def die(self) -> None:
        """Triggers the entity's death sequence and animations."""
        ...

    def revive(self) -> None:
        """Restores health to max and revives the entity to an idle state."""
        ...

    def force_talk(self) -> None:
        """Displays a random line from the mod's plain dialogue pool."""
        ...

    def say(
        self,
        text: str,
        /,
        duration_ms: int = 4000,
        is_death: bool = False,
        *,
        animation: Optional[AnimationName] = None,
        on_finished: OptionalActionCallback = None
    ) -> None:
        """Displays a speech bubble with the given text for `duration_ms` milliseconds."""
        ...

    def pick_up(self, item: IItem) -> bool:
        """Picks up an item if one is not already held."""
        ...

    def drop_item(self) -> Optional[IItem]:
        """Drops the currently held item."""
        ...

    def use_item(self) -> bool:
        """Uses the currently held item."""
        ...
