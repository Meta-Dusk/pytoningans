from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional, cast

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import QGraphicsColorizeEffect, QGraphicsPixmapItem

from ..api import (
    BaseEntityBehavior,
    BaseItemBehavior,
    BaseStructureBehavior,
    Pos2D,
)
from ..audio import AudioManager, ModSoundEvent, play_mod_sound_event
from ..constants import EntityState, EntityType, SystemLocks
from ..entity import AnimationSystem, PhysicsSystem
from ..entity.mixins import (
    EntityAnimationMixin,
    EntityComponentMixin,
    EntityCursorMixin,
    EntityDragMixin,
    EntityHitboxMixin,
    EntityTagMixin,
    EntityTooltipMixin,
    EntityVisualMixin,
    EntityWindowMixin,
)

if TYPE_CHECKING:
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QGraphicsScene, QStyleOptionGraphicsItem, QWidget
    from ..api import BaseBehavior, BaseModPack, IEntity, IItem, IStructure
    from ..entity import EntityContextMenu
    from ..mod_manager import ModManager
    from ..world import WorldOverlay


class BaseEntity(
    EntityAnimationMixin,
    EntityHitboxMixin,
    EntityVisualMixin,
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
        self,
        start_x: float,
        start_y: float,
        mod_manager: Optional[ModManager] = None,
        world: Optional[WorldOverlay] = None,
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

        self.is_paused: bool = False
        self._is_force_idle: bool = False
        self.is_physics_enabled: bool = True
        self.velocity_x: float = 0.0
        self.velocity_y: float = 0.0
        self.current_hold_offset: Optional[QPoint] = None
        self._is_destroyed: bool = False
        self._in_destroy: bool = False
        self._on_destroy_called: bool = False
        self.custom_data: dict[str, Any] = {}
        self.locks: SystemLocks = SystemLocks()
        self._active_context_menu: Optional[EntityContextMenu] = None

        # Initialize modular mixins before constructing systems that inspect entity state
        self._setup_animation()
        self._setup_hitboxes()
        self._setup_visuals()
        self._setup_tags()
        self._setup_components()
        self._setup_tooltip()
        self._setup_window_physics()
        self._setup_drag()
        self._verify_mixin_setups()

        self.anim_sys: Optional[AnimationSystem] = AnimationSystem(self)
        self.physics_sys: Optional[PhysicsSystem] = PhysicsSystem(self)

        self._setup_ui(start_x, start_y)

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
            self.y() + self.current_hold_offset.y(),
        )

    @property
    def is_force_idle(self) -> bool:
        return self._is_force_idle

    @is_force_idle.setter
    def is_force_idle(self, value: bool) -> None:
        self._is_force_idle = value
        if not value:
            return
        self.velocity_y = 0.0
        self._clear_target_pos()
        if not getattr(self, "is_dead", False) and self.anim_sys:
            self.anim_sys.set_state(EntityState.IDLE)

    def set_force_idle(self, enabled: bool) -> None:
        """
        Toggles force-idle state where the entity plays idle animations but disables AI and gravity.
        """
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

    def attach_behavior(self, behavior: BaseBehavior) -> bool:
        """
        Attaches an additional `BaseBehavior` integration onto this object,
        composing it after the primary `behavior.py` hook instance.
        """
        if self.mod_manager is None:
            return False
        from .composite_behavior import attach_behavior_to

        updated, attached = attach_behavior_to(
            self.mod_manager.custom_behavior, behavior, self.entity_type
        )
        if attached:
            self.mod_manager.custom_behavior = updated
        return attached

    def detach_behavior(self, behavior: BaseBehavior) -> bool:
        """Detaches a previously attached `BaseBehavior` integration."""
        if self.mod_manager is None:
            return False
        from .composite_behavior import detach_behavior_from

        updated, removed = detach_behavior_from(
            self.mod_manager.custom_behavior, behavior
        )
        if removed:
            self.mod_manager.custom_behavior = updated
        return removed

    def _on_land(self) -> None:
        self._dispatch_behavior_hook("on_land")

    def _on_bounce(self) -> None:
        self._dispatch_behavior_hook("on_bounce")

    def _on_settle(self) -> None:
        self._dispatch_behavior_hook("on_settle")

    def _setup_ui(self, x: float, y: float) -> None:
        self.setPos(x, y)
        self.tint_effect: Optional[QGraphicsColorizeEffect] = None
        if self.fade_in_on_spawn:
            self.fade_in()

    def _apply_damage_tint(self, strength: float) -> None:
        """Lazily attaches `QGraphicsColorizeEffect` only while flashing damage."""
        if self.tint_effect is None:
            self.tint_effect = QGraphicsColorizeEffect()
            self.tint_effect.setColor(QColor(255, 0, 0))
            self.setGraphicsEffect(self.tint_effect)
        self.tint_effect.setEnabled(True)
        self.tint_effect.setStrength(strength)

    def _clear_damage_tint(self) -> None:
        """
        Detaches `QGraphicsColorizeEffect` so normal painting has zero effect overhead.
        """
        if self.tint_effect is not None:
            self.setGraphicsEffect(cast(Any, None))
            self.tint_effect = None

    def boundingRect(self) -> QRectF:
        rect: QRectF = super().boundingRect()
        if self.render_scale != 1.0:
            return QRectF(
                0.0,
                0.0,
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
            self.anim_sys is not None and
            self.mod_manager is not None and
            self.mod_manager.entity_type == EntityType.ENTITY
        ):
            self.anim_sys.set_state(
                EntityState.JUMPING if up_speed > 0.0 else EntityState.FALLING
            )

        self._play_sound_event(ModSoundEvent.BOUNCE)
        self._on_bounce()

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
        """Plays a mapped mod sound event key or relative audio file inside this mod."""
        if self.mod_manager is None:
            return False
        return play_mod_sound_event(
            self.mod_manager.current_mod_path,
            self.mod_manager.sounds,
            name_or_path,
            sound_mappings=self.mod_manager.sound_mappings,
            volume=volume,
            cooldown_ms=cooldown_ms,
            loop=loop,
            allow_overlap=allow_overlap,
            playback_rate=playback_rate,
            owner_id=id(self),
        )

    def stop_sounds(self) -> None:
        """Stops any active looping or streamed audio owned by this entity."""
        AudioManager.get().stop_owned(id(self))

    def _play_sound_event(self, event: ModSoundEvent | str) -> None:
        """Fast O(1)-guarded hook for built-in mod sound lifecycle events."""
        mm: Optional[ModManager] = self.mod_manager
        if mm is None or not mm.sounds:
            return
        key: str = str(event)
        if key not in mm.sound_mappings and key not in mm.sounds:
            return
        self.play_sound(key)

    def position(self) -> Pos2D:
        """
        Returns the current position as Pos2D
        (constructed from `QGraphicsItem.x` and `QGraphicsItem.y`).
        """
        return Pos2D(self.x(), self.y())

    def setPosition(self, pos: Pos2D) -> None:
        """Calls `QGraphicsItem.setPos()` by constructing `QPointF` from `Pos2D`."""
        self.setPos(QPointF(*pos))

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

        if self.locks.animation and self.anim_sys is not None:
            self.anim_sys.update(dt)

        self._update_components(dt)
        self._check_collisions()

    def _invoke_on_destroy_once(self) -> None:
        if self._on_destroy_called:
            return
        self._on_destroy_called = True
        self._on_destroy()

    def _close_active_context_menu(self) -> None:
        if self._active_context_menu is None:
            return
        menu = self._active_context_menu
        self._active_context_menu = None
        try:
            menu.close()
        except RuntimeError:
            pass

    def destroy(self) -> None:
        if self._is_destroyed:
            return
        self._in_destroy = True
        self._is_destroyed = True

        world_ref: Optional[WorldOverlay] = self.world
        item_scene: Optional[QGraphicsScene] = self.scene()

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
            self._teardown_entity(world_ref, item_scene)

    def _teardown_entity(
        self,
        world_ref: Optional[WorldOverlay],
        item_scene: Optional[QGraphicsScene],
    ) -> None:
        if world_ref is not None:
            ui_mgr = getattr(world_ref, "ui", None)
            if ui_mgr is not None:
                ui_mgr.close_owned(self)

        self._animation_trigger_callbacks.clear()
        self.custom_data.clear()
        self._suppressed_default_collisions.clear()

        self.is_dragged = False
        self.stop_sounds()
        self._hide_hover_tooltip()
        self._destroy_components()
        self._cleanup_visuals()
        self._close_active_context_menu()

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
        if not isinstance(behavior, BaseEntityBehavior):
            return
        try:
            behavior.on_destroy(cast("IEntity", self))
        except Exception as e:
            print(f"Custom Entity on_destroy Error: {e}")

    def _on_flung(self, velocity: Pos2D) -> None:
        pass
