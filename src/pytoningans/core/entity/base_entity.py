from __future__ import annotations

import inspect
from typing import TYPE_CHECKING, Callable, Optional, cast, Any

from PySide6.QtWidgets import QGraphicsPixmapItem, QGraphicsColorizeEffect
from PySide6.QtCore import Qt, QPoint, QPointF, QRect, QRectF, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPolygonF, QTransform

from ..constants import EntityState, EntityType, HitboxType, RenderLayer, SystemLocks
from ..entity import AnimationSystem, PhysicsSystem
from ..entity.indicators import HighlightOutlineItem, DebugHitboxOverlayItem
from ..api import (
    BaseEntityBehavior, BaseStructureBehavior, BaseItemBehavior, Pos2D, Rect2D
)
from ..entity.mixins import (
    EntityCursorMixin,
    EntityDragMixin,
    EntityWindowMixin,
    EntityTooltipMixin,
    EntityTagMixin,
    EntityComponentMixin,
)
from .physics.helpers import get_effective_hitbox
from .physics.hitbox_geometry import HitboxShape, hitbox_shapes_intersect

if TYPE_CHECKING:
    from PySide6.QtWidgets import QGraphicsScene, QWidget, QStyleOptionGraphicsItem
    from PySide6.QtGui import QPixmap
    from ..api import (
        BaseBehavior, IBaseEntity, IEntity, IItem, IStructure, BaseModPack
    )
    from ..mod_manager import ModManager
    from ..world import WorldOverlay
    from ..entity import EntityContextMenu


# TODO: Refactor other large features of BaseEntity into a mixin instead
class BaseEntity(
    EntityCursorMixin,
    EntityDragMixin,
    EntityWindowMixin,
    EntityTooltipMixin,
    EntityTagMixin,
    EntityComponentMixin,
    QGraphicsPixmapItem,
):
    """The foundational class for all rendered objects in the game world."""

    _is_living_entity: bool = False

    def __init__(
        self, start_x: float, start_y: float,
        mod_manager: Optional[ModManager] = None,
        world: Optional[WorldOverlay] = None
    ) -> None:
        super().__init__()
        self.mod_manager: Optional[ModManager] = mod_manager
        self.world: Optional[WorldOverlay] = world
        self.render_scale: float = (
            mod_manager.scale if mod_manager is not None else 1.0
        )
        self.smooth_scaling: bool = (
            mod_manager.smooth_scaling if mod_manager is not None else False
        )
        
        self._state: str = EntityState.IDLE
        self.facing_left: bool = False
        self.sprite_rotation: float = 0.0
        self.is_paused: bool = False
        self._is_force_idle: bool = False
        self.is_physics_enabled: bool = True
        self.velocity_x: float = 0.0
        self.velocity_y: float = 0.0
        self.current_hold_offset: Optional[QPoint] = None
        self._is_destroyed: bool = False
        self._in_destroy: bool = False
        self._on_destroy_called: bool = False
        
        self.current_hitbox: QRect = QRect()
        self.current_hitbox_poly: Optional[QPolygonF] = None
        self.current_attack_hitbox: QRect = QRect()
        self.current_attack_hitbox_poly: Optional[QPolygonF] = None
        self.current_extra_hitboxes: list[tuple[str, QRect]] = []
        self.current_extra_hitbox_polys: list[Optional[QPolygonF]] = []
        self.custom_data: dict[str, Any] = {}
        self._suppressed_default_collisions: set[int] = set()
        
        self.locks: SystemLocks = SystemLocks()
        self._animation_trigger_callbacks: dict[str, list[Callable[..., Any]]] = {}

        self.fade_in_on_spawn: bool = (
            mod_manager.fade_in_on_spawn if mod_manager is not None else False
        )
        self._fade_anim: Optional[QVariantAnimation] = None
        self._highlight_item: Optional[HighlightOutlineItem] = None
        self._debug_overlay: Optional[DebugHitboxOverlayItem] = None
        self._active_context_menu: Optional[EntityContextMenu] = None

        # Initialize modular mixins before constructing systems that inspect entity state
        self._setup_tags()
        self._setup_components()
        self._setup_tooltip()
        self._setup_window_physics()
        self._setup_drag()
        self._verify_mixin_setups()

        self.anim_sys: Optional[AnimationSystem] = AnimationSystem(self)
        self.physics_sys: Optional[PhysicsSystem] = PhysicsSystem(self)

        self._setup_ui(start_x, start_y)

    def pause_death_animations(self) -> None:
        """Pauses active fade/death animations while context menu is open."""
        if (
            self._fade_anim is not None and
            self._fade_anim.state() == QVariantAnimation.State.Running
        ):
            self._fade_anim.pause()

    def resume_death_animations(self) -> None:
        """Resumes active fade/death animations when context menu is closed."""
        if (
            self._fade_anim is not None and
            self._fade_anim.state() == QVariantAnimation.State.Paused
        ):
            self._fade_anim.resume()

    def set_highlighted(self, enabled: bool) -> None:
        """Toggles visual selection highlight outline around this entity."""
        if enabled:
            if self._highlight_item is None:
                self._highlight_item = HighlightOutlineItem(self)
            self._highlight_item.setVisible(True)
        elif self._highlight_item is not None:
            self._highlight_item.setVisible(False)
    
    @property
    def is_debug_hitbox_visible(self) -> bool:
        """Returns whether physics/attack hitboxes are visually displayed."""
        return self._debug_overlay is not None and self._debug_overlay.show_hitboxes

    @property
    def is_debug_attack_range_visible(self) -> bool:
        """Returns whether the aggro/attack range circle is visually displayed."""
        return self._debug_overlay is not None and self._debug_overlay.show_attack_range

    def toggle_debug_hitboxes(self) -> None:
        """Toggles visual debug display for physics collision and attack hitboxes."""
        if self._debug_overlay is None:
            self._debug_overlay = DebugHitboxOverlayItem(self)
        
        self._debug_overlay.show_hitboxes = not self._debug_overlay.show_hitboxes
        is_active: bool = (
            self._debug_overlay.show_hitboxes or
            self._debug_overlay.show_attack_range
        )
        self._debug_overlay.setVisible(is_active)
        if is_active:
            self._debug_overlay.update_overlay()

    def toggle_debug_attack_range(self) -> None:
        """Toggles visual debug display for attack/aggro range circle."""
        if self._debug_overlay is None:
            self._debug_overlay = DebugHitboxOverlayItem(self)
        
        self._debug_overlay.show_attack_range = not self._debug_overlay.show_attack_range
        is_active: bool = (
            self._debug_overlay.show_hitboxes or
            self._debug_overlay.show_attack_range
        )
        self._debug_overlay.setVisible(is_active)
        if is_active:
            self._debug_overlay.update_overlay()

    @property
    def is_static(self) -> bool:
        """Returns whether this entity is static (single-sprite / non-animated)."""
        return self.mod_manager.is_static if self.mod_manager is not None else False

    @property
    def behavior(self) -> Optional[BaseBehavior]:
        return self.mod_manager.custom_behavior if self.mod_manager is not None else None

    @property
    def pack(self) -> Optional[BaseModPack]:
        """Returns the parent ModPack controller if this entity belongs to a modpack, or None."""
        if self.mod_manager is not None and self.mod_manager.pack is not None:
            return self.mod_manager.pack.controller
        return None

    @property
    def entity_type(self) -> EntityType:
        """Returns the archetype of this object (entity, item, or structure)."""
        if self.mod_manager is not None:
            return EntityType(self.mod_manager.entity_type)
        return EntityType.ENTITY

    @property
    def pack_id(self) -> Optional[str]:
        """Returns the identifier of the parent modpack, or None if standalone."""
        return self.mod_manager.pack_id if self.mod_manager is not None else None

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

    def _clear_target_pos(self) -> None:
        """Clears pathfinding target on living entities (no-op for items/structures)."""
        pass

    def _on_movement_arrived(self) -> None:
        """Called by movement physics when reaching target_pos."""
        pass

    @property
    def current_hold_pos(self) -> Optional[QPointF]:
        """
        Returns the world scene coordinates where held items should be positioned, or None.
        """
        if self.current_hold_offset is None:
            return None
        return QPointF(
            self.x() + self.current_hold_offset.x(),
            self.y() + self.current_hold_offset.y()
        )

    @property
    def is_force_idle(self) -> bool:
        return self._is_force_idle

    @is_force_idle.setter
    def is_force_idle(self, value: bool) -> None:
        self._is_force_idle = value
        if not value: return
        self.velocity_y = 0.0
        self._clear_target_pos()
        if not getattr(self, "is_dead", False) and self.anim_sys:
            self.anim_sys.set_state(EntityState.IDLE)

    def set_force_idle(self, enabled: bool) -> None:
        """Toggles force-idle state where the entity plays idle animations but disables AI and gravity."""
        self.is_force_idle = bool(enabled)

    @property
    def move_speed(self) -> float:
        """Entity movement speed in pixels per frame."""
        if self.physics_sys is not None:
            return self.physics_sys.move_speed
        if self.mod_manager is not None:
            return self.mod_manager.move_speed
        return 2.0

    @move_speed.setter
    def move_speed(self, value: float) -> None:
        if self.physics_sys is not None:
            self.physics_sys.move_speed = value

    @property
    def is_interactable(self) -> bool:
        """Returns True if the entity is currently eligible for interactions."""
        return not self.is_dragged and not self.is_force_idle and not self.is_paused

    @property
    def is_grounded(self) -> bool:
        """Returns True if the entity is currently resting on a floor or window platform."""
        return self.physics_sys.is_grounded if self.physics_sys is not None else False

    def _dispatch_behavior_hook(self, hook_name: str) -> None:
        behavior: Optional[BaseBehavior] = self.behavior
        if behavior is None:
            return
        try:
            if isinstance(behavior, BaseEntityBehavior):
                getattr(behavior, hook_name)(cast("IEntity", self))
            elif isinstance(behavior, BaseStructureBehavior):
                getattr(behavior, hook_name)(cast("IStructure", self))
            elif isinstance(behavior, BaseItemBehavior):
                getattr(behavior, hook_name)(cast("IItem", self))
        except Exception as e:
            print(f"Custom Behavior {hook_name} Error: {e}")

    def _on_land(self) -> None:
        self._dispatch_behavior_hook("on_land")

    def _on_bounce(self) -> None:
        self._dispatch_behavior_hook("on_bounce")

    def _on_settle(self) -> None:
        self._dispatch_behavior_hook("on_settle")

    def get_world_hitbox(self) -> QRectF:
        """Returns the entity's primary effective physics hitbox in world scene coordinates."""
        return QRectF(get_effective_hitbox(self)).translated(self.pos())

    def get_body_hitboxes(self, *, world: bool = True) -> list[QRectF]:
        """Returns the primary hitbox plus any extra 'body' hitboxes as a compound shape."""
        pos: QPointF = self.pos()
        rects: list[QRectF] = [QRectF(get_effective_hitbox(self))]
        for tag, rect in self.current_extra_hitboxes:
            if tag == HitboxType.BODY and rect.width() > 0 and rect.height() > 0:
                rects.append(QRectF(rect))
        if world:
            return [r.translated(pos) for r in rects]
        return rects

    def get_attack_hitboxes(self, *, world: bool = True) -> list[QRectF]:
        """Returns the primary attack hitbox plus any extra 'attack' hitboxes."""
        pos: QPointF = self.pos()
        rects: list[QRectF] = []
        if self.current_attack_hitbox.width() > 0 and self.current_attack_hitbox.height() > 0:
            rects.append(QRectF(self.current_attack_hitbox))
        for tag, rect in self.current_extra_hitboxes:
            if tag == HitboxType.ATTACK and rect.width() > 0 and rect.height() > 0:
                rects.append(QRectF(rect))
        if world:
            return [r.translated(pos) for r in rects]
        return rects

    def _translate_shape(
        self, rect: QRectF, poly: Optional[QPolygonF], pos: QPointF, world: bool
    ) -> HitboxShape:
        if not world:
            return (rect, poly)
        return (
            rect.translated(pos), poly.translated(pos)
            if poly is not None else None
        )

    def _get_extra_poly(self, index: int) -> Optional[QPolygonF]:
        polys: list[Optional[QPolygonF]] = self.current_extra_hitbox_polys
        return polys[index] if index < len(polys) else None

    def get_body_hitbox_shapes(self, *, world: bool = True) -> list[HitboxShape]:
        """
        Returns compound 'body' hitbox shapes
        (AABB + optional rotated OBB polygon).
        """
        pos: QPointF = self.pos()
        shapes: list[HitboxShape] = [
            self._translate_shape(
                QRectF(get_effective_hitbox(self)),
                self.current_hitbox_poly, pos, world
            )
        ]
        for idx, (tag, rect) in enumerate(self.current_extra_hitboxes):
            if tag == HitboxType.BODY and rect.width() > 0 and rect.height() > 0:
                shapes.append(
                    self._translate_shape(QRectF(rect), self._get_extra_poly(idx), pos, world)
                )
        return shapes

    def get_attack_hitbox_shapes(self, *, world: bool = True) -> list[HitboxShape]:
        """
        Returns compound 'attack' hitbox shapes
        (AABB + optional rotated OBB polygon).
        """
        pos: QPointF = self.pos()
        shapes: list[HitboxShape] = []
        if (
            self.current_attack_hitbox.width() > 0 and
            self.current_attack_hitbox.height() > 0
        ):
            shapes.append(
                self._translate_shape(
                    QRectF(self.current_attack_hitbox),
                    self.current_attack_hitbox_poly, pos, world
                )
            )
        for idx, (tag, rect) in enumerate(self.current_extra_hitboxes):
            if (
                tag == HitboxType.ATTACK and
                rect.width() > 0 and rect.height() > 0
            ):
                shapes.append(
                    self._translate_shape(
                        QRectF(rect), self._get_extra_poly(idx), pos, world
                    )
                )
        return shapes

    def _get_hitbox_shapes(
        self, tag: Optional[str] = None, *, world: bool = True
    ) -> list[HitboxShape]:
        if tag is None:
            pos: QPointF = self.pos()
            shapes: list[HitboxShape] = self.get_body_hitbox_shapes(world=world)
            shapes.extend(self.get_attack_hitbox_shapes(world=world))
            for idx, (hb_tag, rect) in enumerate(self.current_extra_hitboxes):
                if (
                    hb_tag not in (
                        HitboxType.BODY, HitboxType.ATTACK
                    ) and
                    rect.width() > 0 and
                    rect.height() > 0
                ):
                    shapes.append(
                        self._translate_shape(
                            QRectF(rect), self._get_extra_poly(idx),
                            pos, world
                        )
                    )
            return shapes

        norm_tag: str = str(tag).strip().lower()
        if norm_tag == HitboxType.BODY:
            return self.get_body_hitbox_shapes(world=world)
        if norm_tag == HitboxType.ATTACK:
            return self.get_attack_hitbox_shapes(world=world)

        pos = self.pos()
        return [
            self._translate_shape(QRectF(rect), self._get_extra_poly(idx), pos, world)
            for idx, (hb_tag, rect) in enumerate(self.current_extra_hitboxes)
            if hb_tag == norm_tag and rect.width() > 0 and rect.height() > 0
        ]

    def _get_hitbox_qrects(
        self, tag: Optional[str] = None, *, world: bool = True
    ) -> list[QRectF]:
        if tag is None:
            pos: QPointF = self.pos()
            rects: list[QRectF] = self.get_body_hitboxes(world=False)
            rects.extend(self.get_attack_hitboxes(world=False))
            for hb_tag, rect in self.current_extra_hitboxes:
                if (
                    hb_tag not in (HitboxType.BODY, HitboxType.ATTACK)
                    and rect.width() > 0
                    and rect.height() > 0
                ):
                    rects.append(QRectF(rect))
            return [r.translated(pos) for r in rects] if world else rects

        norm_tag: str = str(tag).strip().lower()
        if norm_tag == HitboxType.BODY:
            return self.get_body_hitboxes(world=world)
        if norm_tag == HitboxType.ATTACK:
            return self.get_attack_hitboxes(world=world)

        pos: QPointF = self.pos()
        matched: list[QRectF] = [
            QRectF(rect)
            for hb_tag, rect in self.current_extra_hitboxes
            if hb_tag == norm_tag and rect.width() > 0 and rect.height() > 0
        ]
        return [r.translated(pos) for r in matched] if world else matched

    def get_hitboxes(
        self, tag: Optional[str] = None, *, world: bool = True
    ) -> list[Rect2D]:
        """
        Returns hitboxes matching `tag` ('body', 'attack', or any custom tag),
        or all hitboxes when `tag` is None.
        """
        return [
            Rect2D(r.x(), r.y(), r.width(), r.height())
            for r in self._get_hitbox_qrects(tag, world=world)
        ]

    def get_hitbox_tags(self) -> set[str]:
        """Returns all active hitbox tags on this entity."""
        tags: set[str] = {HitboxType.BODY.value}
        if self.current_attack_hitbox.width() > 0 and self.current_attack_hitbox.height() > 0:
            tags.add(HitboxType.ATTACK.value)
        for hb_tag, rect in self.current_extra_hitboxes:
            if rect.width() > 0 and rect.height() > 0:
                tags.add(hb_tag)
        return tags

    def check_hitbox_collision(
        self,
        other: BaseEntity,
        *,
        my_tag: Optional[str] = HitboxType.BODY,
        other_tag: Optional[str] = HitboxType.BODY,
    ) -> bool:
        """Checks whether any hitbox of `my_tag` overlaps any hitbox of `other_tag` on `other`."""
        my_shapes: list[HitboxShape] = self._get_hitbox_shapes(my_tag, world=True)
        other_shapes: list[HitboxShape] = other._get_hitbox_shapes(other_tag, world=True)
        if not my_shapes or not other_shapes:
            return False
        return hitbox_shapes_intersect(my_shapes, other_shapes)

    def get_colliding_hitbox_tags(self, other: BaseEntity) -> list[tuple[str, str]]:
        """Returns deduplicated `(my_tag, other_tag)` pairs that currently overlap."""
        my_tags: set[str] = self.get_hitbox_tags()
        other_tags: set[str] = other.get_hitbox_tags()
        pairs: list[tuple[str, str]] = []
        for my_t in sorted(my_tags):
            my_shapes: list[HitboxShape] = self._get_hitbox_shapes(my_t, world=True)
            if not my_shapes:
                continue
            for other_t in sorted(other_tags):
                other_shapes: list[HitboxShape] = other._get_hitbox_shapes(other_t, world=True)
                if other_shapes and hitbox_shapes_intersect(my_shapes, other_shapes):
                    pairs.append((my_t, other_t))
        return pairs

    def _can_collide(self) -> bool:
        return not self.is_paused and not self.is_dragged

    def _ignores_collision_with(self, other: BaseEntity) -> bool:
        return False

    def _should_collide_with(self, other: BaseEntity) -> bool:
        return (
            other is not self
            and other._can_collide()
            and not self._ignores_collision_with(other)
            and not other._ignores_collision_with(self)
        )

    def _on_collision(self, other: BaseEntity) -> bool:
        behavior: Optional[BaseBehavior] = self.behavior
        if behavior is None:
            return False
        try:
            other_api: IBaseEntity = cast("IBaseEntity", other)
            if isinstance(behavior, BaseEntityBehavior):
                return bool(behavior.on_collision(cast("IEntity", self), other_api))
            if isinstance(behavior, BaseStructureBehavior):
                return bool(behavior.on_collision(cast("IStructure", self), other_api))
            if isinstance(behavior, BaseItemBehavior):
                return bool(behavior.on_collision(cast("IItem", self), other_api))
        except Exception as e:
            print(f"Custom Behavior on_collision Error: {e}")
        return False

    def _handle_default_collision(self, other: BaseEntity) -> bool:
        return False

    def _check_collisions(self) -> None:
        self._suppressed_default_collisions.clear()
        if self.world is None or not self._can_collide():
            return
        my_shapes: list[HitboxShape] = self.get_body_hitbox_shapes(world=True)
        candidates: list[BaseEntity] = [
            *self.world.active_entities,
            *self.world.active_items,
            *self.world.active_structures,
        ]
        for other in candidates:
            if not self._should_collide_with(other):
                continue
            other_shapes: list[HitboxShape] = other.get_body_hitbox_shapes(world=True)
            if not hitbox_shapes_intersect(my_shapes, other_shapes):
                continue
            handled: bool = self._on_collision(other)
            if self.world is None:
                return
            if handled:
                self._suppressed_default_collisions.add(id(other))
                continue
            if id(self) in other._suppressed_default_collisions:
                continue
            if self._handle_default_collision(other):
                break

    def _on_state_change(self, old_state: str, new_state: str) -> None:
        behavior: Optional[BaseBehavior] = self.behavior
        if behavior is None: return
        try:
            if isinstance(behavior, BaseEntityBehavior):
                behavior.on_state_change(cast("IEntity", self), old_state, new_state)
            elif isinstance(behavior, BaseStructureBehavior):
                behavior.on_state_change(cast("IStructure", self), old_state, new_state)
            elif isinstance(behavior, BaseItemBehavior):
                behavior.on_state_change(cast("IItem", self), old_state, new_state)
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

        behavior: Optional[BaseBehavior] = self.behavior
        if behavior is None:
            return
        try:
            if isinstance(behavior, BaseEntityBehavior):
                behavior.on_animation_trigger(cast("IEntity", self), trigger, animation, frame)
            elif isinstance(behavior, BaseStructureBehavior):
                behavior.on_animation_trigger(cast("IStructure", self), trigger, animation, frame)
            elif isinstance(behavior, BaseItemBehavior):
                behavior.on_animation_trigger(cast("IItem", self), trigger, animation, frame)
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
        
        pix: QPixmap = self.pixmap()
        if pix.isNull(): return
        
        transform: QTransform = QTransform().scale(-1, 1)
        self.setPixmap(pix.transformed(transform))
        if self.current_hitbox.isNull(): return
        
        w: int = int(round(pix.width() * self.render_scale))
        dx: int = w - (self.current_hitbox.x() + self.current_hitbox.width())
        self.current_hitbox = QRect(
            dx, self.current_hitbox.y(),
            self.current_hitbox.width(), self.current_hitbox.height()
        )
        self.current_hitbox_poly = None
        self.current_attack_hitbox_poly = None
        self.current_extra_hitbox_polys = []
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

    def _setup_ui(self, x: float, y: float) -> None:
        self.setPos(x, y)
        self.tint_effect = QGraphicsColorizeEffect()
        self.tint_effect.setColor(QColor(255, 0, 0)) 
        self.tint_effect.setEnabled(False)
        self.setGraphicsEffect(self.tint_effect)
        if self.fade_in_on_spawn:
            self.fade_in()
        
    def fade_in(self, duration_ms: int = 200) -> None:
        """Smoothly fades in the entity from current opacity (or 0.0) to 1.0."""
        if self._fade_anim is not None:
            self._fade_anim.stop()
            self._fade_anim = None

        start_val: float = self.opacity()
        if start_val >= 1.0:
            start_val = 0.0
            self.setOpacity(0.0)

        anim = QVariantAnimation(self.world if self.world is not None else None)
        anim.setDuration(duration_ms)
        anim.setStartValue(start_val)
        anim.setEndValue(1.0)
        anim.valueChanged.connect(self.setOpacity)

        def _on_finish() -> None:
            self.setOpacity(1.0)
            self._fade_anim = None

        anim.finished.connect(_on_finish)
        self._fade_anim = anim
        anim.start()

    def fade_out(
        self, duration_ms: int = 500, destroy_on_complete: bool = False
    ) -> None:
        """Smoothly fades out the entity from current opacity to 0.0."""
        if self._fade_anim is not None:
            self._fade_anim.stop()
            self._fade_anim = None

        start_val: float = self.opacity()
        anim = QVariantAnimation(self.world if self.world is not None else None)
        anim.setDuration(duration_ms)
        anim.setStartValue(start_val)
        anim.setEndValue(0.0)
        anim.valueChanged.connect(self.setOpacity)

        def _on_finish() -> None:
            self.setOpacity(0.0)
            self._fade_anim = None
            if destroy_on_complete:
                self.destroy()

        anim.finished.connect(_on_finish)
        self._fade_anim = anim
        anim.start()

    def boundingRect(self) -> QRectF:
        rect: QRectF = super().boundingRect()
        if self.render_scale != 1.0:
            return QRectF(
                0.0, 0.0,
                rect.width() * self.render_scale,
                rect.height() * self.render_scale,
            )
        return rect

    def shape(self) -> QPainterPath:
        if self.render_scale != 1.0:
            path = QPainterPath()
            path.addRect(self.boundingRect())
            return path
        return super().shape()

    def paint(
        self, painter: QPainter, option: QStyleOptionGraphicsItem, widget: QWidget
    ) -> None:
        if self.render_scale == 1.0:
            super().paint(painter, option, widget)
            return
        pix: QPixmap = self.pixmap()
        if pix.isNull():
            return
        painter.save()
        painter.setRenderHint(
            QPainter.RenderHint.SmoothPixmapTransform,
            self.smooth_scaling,
        )
        painter.drawPixmap(self.boundingRect(), pix, QRectF(pix.rect()))
        painter.restore()

    def width(self) -> int:
        """Width from the boundingRect but in pixels."""
        return int(self.boundingRect().width())
        
    def height(self) -> int:
        """Height from the boundingRect but in pixels."""
        return int(self.boundingRect().height())
        
    def bring_to_front(self) -> None:
        """
        Brings this entity in front of all other entities, structures, and items
        in its world, staying strictly below the particle and UI render layers.
        """
        if self.world is None:
            new_z: float = min(
                self.zValue() + RenderLayer.ENTITY_STEP,
                RenderLayer.ENTITY_MAX - RenderLayer.ENTITY_STEP,
            )
            self.setZValue(new_z)
            return

        all_items: list[BaseEntity] = [
            *self.world.active_entities,
            *self.world.active_structures,
            *self.world.active_items,
        ]
        others: list[BaseEntity] = [item for item in all_items if item is not self]
        max_z: float = max(
            (item.zValue() for item in others),
            default=RenderLayer.ENTITY_BASE - RenderLayer.ENTITY_STEP,
        )

        if max_z + RenderLayer.ENTITY_STEP >= RenderLayer.ENTITY_MAX:
            sorted_others: list[BaseEntity] = sorted(others, key=lambda item: item.zValue())
            for idx, other in enumerate(sorted_others):
                repacked_z: float = RenderLayer.ENTITY_BASE + (idx * RenderLayer.ENTITY_STEP)
                other.setZValue(repacked_z)
                other_held = getattr(other, "held_item", None)
                if other_held is not None:
                    other_held.setZValue(repacked_z + 0.05)
            max_z = (
                RenderLayer.ENTITY_BASE + ((len(sorted_others) - 1) * RenderLayer.ENTITY_STEP)
                if sorted_others else
                RenderLayer.ENTITY_BASE - RenderLayer.ENTITY_STEP
            )

        if (
            self.zValue() > max_z and
            self.zValue() >= RenderLayer.ENTITY_BASE and
            self.zValue() < RenderLayer.ENTITY_MAX
        ):
            new_z = self.zValue()
        else:
            new_z = max(RenderLayer.ENTITY_BASE, max_z + RenderLayer.ENTITY_STEP)

        self.setZValue(new_z)
        held_item = getattr(self, "held_item", None)
        if held_item is not None:
            held_item.setZValue(new_z + 0.05)

    def toFront(self) -> None:
        """Brings this entity in front of other entities in the scene."""
        self.bring_to_front()

    def bounce(
        self,
        force: float = 15.0,
        *,
        velocity_x: Optional[float] = None,
        restitution: Optional[float] = None,
    ) -> None:
        """
        Applies an upward bounce impulse to the entity (e.g. from a trampoline),
        clearing grounded/climbing state and triggering `on_bounce()`.
        """
        if getattr(self, "is_dead", False) or self.is_dragged:
            return
        if self.physics_sys is not None:
            if self.physics_sys.is_climbing:
                self.physics_sys.stop_climb()
            self.physics_sys.is_grounded = False
            self.physics_sys._ground_state_initialized = True

        up_speed: float
        if restitution is not None:
            up_speed = max(abs(force), abs(self.velocity_y) * max(0.0, float(restitution)))
        else:
            up_speed = abs(force)

        self.velocity_y = -up_speed
        if velocity_x is not None:
            self.velocity_x = float(velocity_x)
        self._clear_target_pos()

        if (
            self.anim_sys is not None
            and self.mod_manager is not None
            and self.mod_manager.entity_type == EntityType.ENTITY
        ):
            self.anim_sys.set_state(
                EntityState.JUMPING if up_speed > 0.0 else EntityState.FALLING
            )

        self._on_bounce()
    
    def position(self) -> Pos2D:
        """
        Returns the current position as Pos2D
        (constructed from `QGraphicsItem.x` and `QGraphicsItem.y`).
        """
        return Pos2D(self.x(), self.y())
    
    def setPosition(self, pos: Pos2D) -> None:
        """Calls `QGraphicsItem.setPos()` by constructing `QPointF` from `Pos2D`."""
        self.setPos(QPointF(*pos))

    def spawn_floating_text(
        self,
        text: str,
        *,
        offset: Optional[Pos2D] = None,
        color: Any = "#ffffff",
        outline_color: Optional[Any] = (12, 12, 12, 240),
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
        if self.world is None:
            return
        rect: QRectF = self.sceneBoundingRect()
        anchor_x: float = rect.center().x()
        anchor_y: float = rect.top()
        if offset is not None:
            anchor_x += float(offset.x)
            anchor_y += float(offset.y)
        self.world.spawn_floating_text(
            text=text,
            pos=QPointF(anchor_x, anchor_y),
            color=color,
            outline_color=outline_color,
            outline_width=outline_width,
            font_size=font_size,
            font_family=font_family,
            bold=bold,
            duration_ms=duration_ms,
            rise_distance=rise_distance,
            drift_x=drift_x,
            random_drift_x=random_drift_x,
            scale_pop=scale_pop,
            fade_start=fade_start,
        )

    def update_systems(
        self, dt: int, centers: Optional[dict[BaseEntity, QPointF]] = None
    ) -> None:
        if self.is_paused:
            return

        if (
            self.locks.physics and
            not self.is_force_idle and
            self.physics_sys is not None
        ):
            self.physics_sys.update(dt, centers)

        self._update_drag_rotation(dt)

        if (
            self.locks.animation and
            self.anim_sys is not None
        ):
            self.anim_sys.update(dt)

        self._update_components(dt)
        self._check_collisions()

    def _invoke_on_destroy_once(self) -> None:
        if self._on_destroy_called:
            return
        self._on_destroy_called = True
        self._on_destroy()

    def destroy(self) -> None:
        if self._is_destroyed:
            return
        self._in_destroy = True
        self._is_destroyed = True

        world_ref: Optional[WorldOverlay] = self.world
        item_scene = self.scene()

        # Immediately hide and disable interaction so no ghost item can remain interactive
        self.setVisible(False)
        self.setEnabled(False)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.setAcceptHoverEvents(False)
        if item_scene is not None and item_scene.mouseGrabberItem() is self:
            try:
                self.ungrabMouse()
            except RuntimeError:
                pass

        try:
            self._invoke_on_destroy_once()
        finally:
            if world_ref is not None:
                ui_mgr = getattr(world_ref, "ui", None)
                if ui_mgr is not None:
                    ui_mgr.close_owned(self)

            self._animation_trigger_callbacks.clear()
            self.custom_data.clear()
            self._suppressed_default_collisions.clear()

            self.is_dragged = False
            self._hide_hover_tooltip()
            self._destroy_components()

            if self._fade_anim is not None:
                self._fade_anim.stop()
                self._fade_anim = None

            if self._highlight_item is not None:
                self._highlight_item.setVisible(False)
                hl_scene = self._highlight_item.scene()
                if hl_scene is not None:
                    hl_scene.removeItem(self._highlight_item)
                self._highlight_item = None

            if self._debug_overlay is not None:
                self._debug_overlay.setVisible(False)
                dbg_scene = self._debug_overlay.scene()
                if dbg_scene is not None:
                    dbg_scene.removeItem(self._debug_overlay)
                self._debug_overlay = None

            if self._active_context_menu is not None:
                menu = self._active_context_menu
                self._active_context_menu = None
                try:
                    menu.close()
                except RuntimeError:
                    pass

            current_scene: Optional[QGraphicsScene] = self.scene()
            if current_scene is not None:
                current_scene.removeItem(self)
            elif item_scene is not None and self in item_scene.items():
                item_scene.removeItem(self)

            if self.anim_sys is not None:
                self.anim_sys.entity = None
                self.anim_sys = None
            if self.physics_sys is not None:
                self.physics_sys.entity = None
                self.physics_sys = None

            self.setGraphicsEffect(cast(Any, None))
            self.tint_effect = None

            if world_ref is not None and world_ref.entity_manager is not None:
                world_ref.entity_manager.remove_entity(self)

            self.world = None
            self.mod_manager = None

            if item_scene is not None:
                item_scene.update()
            if world_ref is not None and getattr(world_ref, "view", None) is not None:
                viewport = world_ref.view.viewport()
                if viewport is not None:
                    viewport.update()
    
    def _on_destroy(self) -> None:
        if self.mod_manager is None or self.mod_manager.custom_behavior is None:
            return
        behavior: BaseBehavior = self.mod_manager.custom_behavior
        if not isinstance(behavior, BaseEntityBehavior): return
        try:
            behavior.on_destroy(cast("IEntity", self))
        except Exception as e:
            print(f"Custom Entity on_destroy Error: {e}")

    def _on_flung(self, velocity: Pos2D) -> None:
        pass
