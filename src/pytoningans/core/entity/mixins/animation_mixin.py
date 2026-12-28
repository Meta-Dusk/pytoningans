from __future__ import annotations

import inspect
from typing import TYPE_CHECKING, Any, Callable, Optional, cast

from PySide6.QtCore import QRect
from PySide6.QtGui import QTransform

from .base_mixin import BaseEntityMixin
from ...api import BaseEntityBehavior, BaseItemBehavior, BaseStructureBehavior
from ...audio import ModSoundEvent
from ...constants import EntityState

if TYPE_CHECKING:
    from PySide6.QtGui import QPixmap, QPolygonF
    from ..animation import AnimationSystem
    from ..base_entity import BaseEntity
    from ..physics.hitbox_geometry import EllipseParams
    from ...api import BaseBehavior, IEntity, IItem, IStructure
    from ...mod_manager import ModManager
    from ...world import WorldOverlay


class EntityAnimationMixin(BaseEntityMixin):
    """Encapsulates logical state, animation overrides/locks, triggers, and sprite flipping."""

    mod_manager: Optional[ModManager]
    world: Optional[WorldOverlay]
    anim_sys: Optional[AnimationSystem]
    render_scale: float
    _state: str
    facing_left: bool
    sprite_rotation: float
    current_hitbox: QRect
    current_hitbox_poly: Optional[QPolygonF]
    current_hitbox_ellipse: Optional[EllipseParams]
    current_attack_hitbox_poly: Optional[QPolygonF]
    current_extra_hitboxes: list[tuple[str, QRect]]
    current_extra_hitbox_polys: list[Optional[QPolygonF]]
    current_extra_hitbox_ellipses: list[Optional[EllipseParams]]
    _animation_trigger_callbacks: dict[str, list[Callable[..., Any]]]
    _setup_animation_done: bool = False

    def _setup_animation(self) -> None:
        self._state = EntityState.IDLE
        self.facing_left = False
        self.sprite_rotation = 0.0
        self._animation_trigger_callbacks = {}
        self._setup_animation_done = True

    @property
    def state(self) -> str:
        return self._state

    @state.setter
    def state(self, value: str) -> None:
        if self._state == value:
            return
        old_state: str = self._state
        if self.anim_sys is not None:
            self.anim_sys.set_state(value)
        else:
            self._state = value
        self._on_state_change(old_state, value)

    @property
    def animation(self) -> Optional[str]:
        """
        Returns the active visual animation override, or None if using the state's default.
        """
        return self.anim_sys.animation_override if self.anim_sys is not None else None

    @property
    def is_animation_locked(self) -> bool:
        """Returns True if the active visual animation is locked against state transitions."""
        return self.anim_sys.animation_locked if self.anim_sys is not None else False

    def play_animation(
        self,
        anim_name: Optional[str],
        *,
        lock: bool = False,
        duration_ms: Optional[int] = None,
    ) -> None:
        """
        Plays a named visual animation without changing the entity's logical state.
        Pass `None` to clear and unlock.
        """
        if self.anim_sys is not None:
            self.anim_sys.play_animation(anim_name, lock=lock, duration_ms=duration_ms)

    def lock_animation(
        self,
        anim_name: Optional[str] = None,
        *,
        duration_ms: Optional[int] = None,
    ) -> None:
        """Locks the active (or specified) visual animation against automatic state changes."""
        if self.anim_sys is not None:
            self.anim_sys.lock_animation(anim_name, duration_ms=duration_ms)

    def unlock_animation(self) -> None:
        """Releases any active animation lock/override and syncs to the current logical state."""
        if self.anim_sys is not None:
            self.anim_sys.unlock_animation()

    def _on_state_change(self, old_state: str, new_state: str) -> None:
        entity: BaseEntity = self._entity()
        if new_state == EntityState.INTERACT:
            entity._play_sound_event(ModSoundEvent.INTERACT)
        behavior: Optional[BaseBehavior] = entity.behavior
        if behavior is None:
            return
        try:
            if isinstance(behavior, BaseEntityBehavior):
                behavior.on_state_change(cast("IEntity", entity), old_state, new_state)
            elif isinstance(behavior, BaseStructureBehavior):
                behavior.on_state_change(cast("IStructure", entity), old_state, new_state)
            elif isinstance(behavior, BaseItemBehavior):
                behavior.on_state_change(cast("IItem", entity), old_state, new_state)
        except Exception as e:
            print(f"Custom Behavior on_state_change Error: {e}")

    def bind_animation_trigger(self, trigger: str, callback: Callable[..., Any]) -> None:
        """Registers a callback to run whenever the named animation trigger fires."""
        key: str = str(trigger).strip()
        if not key:
            return
        callbacks: list[Callable[..., Any]] = self._animation_trigger_callbacks.setdefault(key, [])
        if callback not in callbacks:
            callbacks.append(callback)

    def unbind_animation_trigger(
        self, trigger: str, callback: Optional[Callable[..., Any]] = None
    ) -> None:
        """Removes a bound callback (or all callbacks) for the named animation trigger."""
        key: str = str(trigger).strip()
        if not key or key not in self._animation_trigger_callbacks:
            return
        if callback is None:
            self._animation_trigger_callbacks.pop(key, None)
            return
        callbacks: list[Callable[..., Any]] = self._animation_trigger_callbacks[key]
        if callback in callbacks:
            callbacks.remove(callback)
        if not callbacks:
            self._animation_trigger_callbacks.pop(key, None)

    def _invoke_trigger_callback(
        self, callback: Callable[..., Any], trigger: str, animation: str, frame: int
    ) -> None:
        try:
            sig = inspect.signature(callback)
            params = list(sig.parameters.values())
            positional = [
                p for p in params
                if p.kind in (
                    inspect.Parameter.POSITIONAL_ONLY,
                    inspect.Parameter.POSITIONAL_OR_KEYWORD,
                )
            ]
            has_varargs: bool = any(
                p.kind == inspect.Parameter.VAR_POSITIONAL for p in params
            )
            if has_varargs or len(positional) >= 4:
                callback(self, trigger, animation, frame)
            elif len(positional) == 3:
                callback(self, animation, frame)
            elif len(positional) == 1:
                callback(self)
            elif len(positional) == 0:
                callback()
            else:
                callback(self, trigger)
        except Exception as e:
            print(f"Animation Trigger Callback Error ({trigger}): {e}")

    def _on_animation_trigger(self, trigger: str, animation: str, frame: int) -> None:
        for callback in list(self._animation_trigger_callbacks.get(trigger, ())):
            self._invoke_trigger_callback(callback, trigger, animation, frame)
            if self.mod_manager is None and self.world is None:
                return

        entity: BaseEntity = self._entity()
        behavior: Optional[BaseBehavior] = entity.behavior
        if behavior is None:
            return
        try:
            if isinstance(behavior, BaseEntityBehavior):
                behavior.on_animation_trigger(cast("IEntity", entity), trigger, animation, frame)
            elif isinstance(behavior, BaseStructureBehavior):
                behavior.on_animation_trigger(cast("IStructure", entity), trigger, animation, frame)
            elif isinstance(behavior, BaseItemBehavior):
                behavior.on_animation_trigger(cast("IItem", entity), trigger, animation, frame)
        except Exception as e:
            print(f"Custom Behavior on_animation_trigger Error: {e}")

    def flip(self) -> None:
        """
        Toggles horizontal facing direction and horizontally mirrors collision hitboxes.
        """
        self.facing_left = not self.facing_left
        if self.anim_sys is not None:
            self.anim_sys.refresh_frame()
            return

        entity: BaseEntity = self._entity()
        pix: QPixmap = entity.pixmap()
        if pix.isNull():
            return

        transform: QTransform = QTransform().scale(-1, 1)
        entity.setPixmap(pix.transformed(transform))
        if self.current_hitbox.isNull():
            return

        w: int = int(round(pix.width() * self.render_scale))
        dx: int = w - (self.current_hitbox.x() + self.current_hitbox.width())
        self.current_hitbox = QRect(
            dx,
            self.current_hitbox.y(),
            self.current_hitbox.width(),
            self.current_hitbox.height(),
        )
        self.current_hitbox_poly = None
        if self.current_hitbox_ellipse is not None:
            cx, cy, rx, ry, angle_rad = self.current_hitbox_ellipse
            self.current_hitbox_ellipse = (w - cx, cy, rx, ry, -angle_rad)
        self.current_attack_hitbox_poly = None
        self.current_extra_hitbox_polys = []
        if self.current_extra_hitbox_ellipses:
            self.current_extra_hitbox_ellipses = [
                (w - e[0], e[1], e[2], e[3], -e[4]) if e is not None else None
                for e in self.current_extra_hitbox_ellipses
            ]
        if self.current_extra_hitboxes:
            self.current_extra_hitboxes = [
                (
                    tag,
                    QRect(
                        w - (r.x() + r.width()),
                        r.y(),
                        r.width(),
                        r.height(),
                    ),
                )
                for tag, r in self.current_extra_hitboxes
            ]
