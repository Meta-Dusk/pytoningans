from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, Optional, Protocol, runtime_checkable
from ...types import IGraphicsItem

if TYPE_CHECKING:
    from ...behaviors import BaseBehavior
    from ...components import IComponent
    from ...modpack import BaseModPack
    from ..core import IWorld, IModInfo
    from ...types import AnimationName, ColorType, EntityType, IRect, Pos2D, Rect2D, StateName


@runtime_checkable
class IBaseEntity(IGraphicsItem, Protocol):
    """Foundational interface for all entities and structures rendered on desktop."""
    mod_manager: Optional[IModInfo]
    world: Optional[IWorld]
    pack: Optional[BaseModPack]
    pack_id: Optional[str]
    entity_type: EntityType
    facing_left: bool
    sprite_rotation: float
    velocity_x: float
    velocity_y: float
    move_speed: float
    fade_in_on_spawn: bool
    can_climb_walls: bool
    can_move_windows: bool
    ignore_window_physics: bool
    should_use_window_physics: bool
    is_climbing: bool
    components: dict[str, IComponent]
    custom_data: dict[str, Any]

    @property
    def state(self) -> str:
        """Returns the current state string of the entity."""
        ...

    @state.setter
    def state(self, value: StateName) -> None:
        """Transitions the entity to a new state, updating animation and callbacks."""
        ...

    @property
    def animation(self) -> Optional[str]:
        """Returns the active visual animation override, or None if using the state's mapped animation."""
        ...

    @property
    def is_animation_locked(self) -> bool:
        """Returns True if the active visual animation is locked against state transitions."""
        ...

    def play_animation(
        self,
        anim_name: Optional[AnimationName],
        *,
        lock: bool = False,
        duration_ms: Optional[int] = None,
    ) -> None:
        """Plays a named visual animation independently of the entity's logical state. Pass None to clear."""
        ...

    def lock_animation(
        self,
        anim_name: Optional[AnimationName] = None,
        *,
        duration_ms: Optional[int] = None,
    ) -> None:
        """Locks the active (or specified) visual animation against automatic state changes."""
        ...

    def unlock_animation(self) -> None:
        """Releases any active animation lock/override and resumes the current state's animation."""
        ...

    def bind_animation_trigger(self, trigger: str, callback: Callable[..., Any]) -> None:
        """Registers a callback to run whenever the named animation trigger fires."""
        ...

    def unbind_animation_trigger(
        self, trigger: str, callback: Optional[Callable[..., Any]] = None
    ) -> None:
        """Removes a bound callback (or all callbacks) for the named animation trigger."""
        ...

    def attach_behavior(self, behavior: BaseBehavior) -> bool:
        """
        Attaches an additional `BaseBehavior` integration onto this entity,
        item, or structure alongside its primary `behavior.py`.
        """
        ...

    def detach_behavior(self, behavior: BaseBehavior) -> bool:
        """Detaches a previously attached `BaseBehavior` integration."""
        ...

    def position(self) -> Pos2D:
        """Current position in world scene space."""
        ...
    
    def setPosition(self, pos: Pos2D) -> None:
        """
        Directly positions the entity in world scene space.
        Works exactly the same as `setPos()`.
        """
        ...

    def spawn_floating_text(
        self,
        text: str,
        *,
        offset: Optional[Pos2D] = None,
        color: ColorType = "#ffffff",
        outline_color: Optional[ColorType] = (12, 12, 12, 240),
        outline_width: float = 2.6,
        font_size: int = 11,
        font_family: str = "Pixel Code",
        bold: bool = True,
        duration_ms: int = 1000,
        rise_distance: float = 38.0,
        drift_x: float = 0.0,
        random_drift_x: float = 0.0,
        scale_pop: bool = True,
        fade_start: float = 0.6,
    ) -> None:
        """Spawns customizable floating text above this entity (shifted by optional `offset`)."""
        ...

    def setPos(self, x: float, y: float) -> None:
        """Directly positions the entity in world scene space."""
        ...

    def width(self) -> int:
        """Current pixel width of the entity's visual bounding box."""
        ...

    def height(self) -> int:
        """Current pixel height of the entity's visual bounding box."""
        ...

    def toFront(self) -> None:
        """Brings the entity forward in the scene visual stacking order."""
        ...

    def bring_to_front(self) -> None:
        """Brings the entity in front of all other entities in the world."""
        ...

    def bounce(
        self,
        force: float = 15.0,
        *,
        velocity_x: Optional[float] = None,
        restitution: Optional[float] = None,
    ) -> None:
        """Applies an upward bounce impulse and triggers `on_bounce()`."""
        ...

    def play_sound(
        self,
        name_or_path: str,
        *,
        volume: float = 1.0,
        cooldown_ms: Optional[int] = None,
        loop: Optional[bool] = None,
        allow_overlap: Optional[bool] = None,
        playback_rate: Optional[float] = None,
    ) -> bool:
        """
        Plays a mapped mod sound event key (e.g. `'hurt'`) or a relative audio
        file inside the mod folder (e.g. `'sounds/custom.wav'`, `.ogg`, `.mp3`, `.flac`).
        """
        ...

    def stop_sounds(self) -> None:
        """Stops any active looping or streamed sounds started by this entity."""
        ...

    def destroy(self) -> None:
        """Removes the entity from the world, detaches components, and cleans up memory."""
        ...

    def fade_in(self, duration_ms: int = 1000) -> None:
        """Smoothly fades in the entity from current opacity to 1.0."""
        ...

    def fade_out(self, duration_ms: int = 1000, destroy_on_complete: bool = False) -> None:
        """Smoothly fades out the entity from current opacity to 0.0."""
        ...

    def flip(self) -> None:
        """Toggles horizontal facing direction and horizontally mirrors collision hitboxes."""
        ...

    def sceneBoundingRect(self) -> IRect:
        """Returns the absolute scene bounding box of the entity."""
        ...

    def get_hitboxes(
        self, tag: Optional[str] = None, *, world: bool = True
    ) -> list[Rect2D]:
        """Returns hitboxes matching `tag` ('body', 'attack', or custom tag), or all when None."""
        ...

    def get_hitbox_tags(self) -> set[str]:
        """Returns all active hitbox tags on this entity."""
        ...

    def check_hitbox_collision(
        self,
        other: IBaseEntity,
        *,
        my_tag: Optional[str] = "body",
        other_tag: Optional[str] = "body",
    ) -> bool:
        """Checks whether any hitbox of `my_tag` overlaps any hitbox of `other_tag` on `other`."""
        ...

    def get_colliding_hitbox_tags(self, other: IBaseEntity) -> list[tuple[str, str]]:
        """Returns deduplicated `(my_tag, other_tag)` pairs currently overlapping."""
        ...

    def move_window(self, win: IRect, dx: int, dy: int) -> bool:
        """Moves the specified desktop window by (dx, dy) pixels."""
        ...

    #? Cursor Interaction API
    def get_cursor_pos(self) -> tuple[float, float]:
        """Returns the current OS mouse cursor position mapped into this entity's world scene coordinates."""
        ...

    def get_global_cursor_pos(self) -> tuple[int, int]:
        """Returns the current OS mouse cursor coordinates in virtual desktop space."""
        ...

    def set_cursor_pos(self, scene_x: float, scene_y: float) -> None:
        """Moves the OS mouse cursor to the given position in world scene coordinates."""
        ...

    #? Component Management
    def add_component(self, component: IComponent) -> IComponent:
        """Attaches and registers a component to this entity."""
        ...

    def get_component(self, name: str) -> Optional[IComponent]:
        """Retrieves an attached component by name, or None if not present."""
        ...

    def has_component(self, name: str) -> bool:
        """Checks if a component with the specified name is attached."""
        ...

    def remove_component(self, name: str) -> Optional[IComponent]:
        """Detaches and returns the component with the given name, or None."""
        ...

    is_force_idle: bool
    is_physics_enabled: bool
    is_grounded: bool
    is_hovered: bool
    is_dragged: bool
    is_interactable: bool
    instance_name: Optional[str]
    display_name: str
    identification: str

    def set_force_idle(self, enabled: bool) -> None:
        """Toggles force-idle state where the entity plays idle animations but disables AI and gravity."""
        ...

    def set_instance_name(self, name: Optional[str]) -> None:
        """Sets a unique instance name for this entity."""
        ...

    def update_tooltip(self) -> None:
        """Updates the item tooltip to match its entity identification."""
        ...

    #? Entity Tags
    tags: set[str]

    def has_tag(self, tag: str) -> bool:
        """Returns True if the entity has the specified tag (case-insensitive)."""
        ...

    def has_all_tags(self, *tags: str) -> bool:
        """Returns True if the entity contains every specified tag."""
        ...

    def has_any_tag(self, *tags: str) -> bool:
        """Returns True if the entity contains at least one of the specified tags."""
        ...

    def add_tag(self, tag: str) -> None:
        """Dynamically adds a tag to the entity at runtime."""
        ...

    def remove_tag(self, tag: str) -> None:
        """Removes a tag from the entity at runtime."""
        ...
