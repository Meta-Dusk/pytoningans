from __future__ import annotations

from typing import TYPE_CHECKING, Optional, cast
from PySide6.QtCore import Qt

from ..api import BaseItemBehavior, BaseEntityBehavior
from ..constants import ItemState
from ..entity import BaseEntity

if TYPE_CHECKING:
    from PySide6.QtCore import QPoint, QRectF, QPointF
    from PySide6.QtWidgets import QGraphicsSceneMouseEvent
    from ..api import BaseBehavior, IEntity, IItem
    from ..mod_manager import ModManager
    from ..world import WorldOverlay
    from ..entity import Entity


class BaseItem(BaseEntity):
    """
    Interactable item object in the desktop game world.
    Inherits physics, dragging, hitboxes, and components from BaseEntity,
    and supports pickup, drop, use mechanics, and holder tracking.
    """
    def __init__(
        self, start_x: float, start_y: float,
        mod_manager: Optional[ModManager] = None,
        world: Optional[WorldOverlay] = None
    ) -> None:
        super().__init__(start_x, start_y, mod_manager, world)

        can_fly: bool = mod_manager.can_fly if mod_manager else False
        self.is_physics_enabled = not can_fly
        self.locks.physics = self.is_physics_enabled

        self._state: str = ItemState.IDLE
        self.holder: Optional[Entity] = None
        self._pickup_cooldown: int = 0
        self._last_holder: Optional[Entity] = None
        self._is_used: bool = False
        self._pending_static_use_reset: bool = False
        if self.anim_sys is not None:
            self.anim_sys.animation_finished.connect(self._on_animation_finished)

    @property
    def is_interactable(self) -> bool:
        """Returns True if the item can be interacted with by entities in the world."""
        return super().is_interactable and not self.is_held

    @property
    def is_held(self) -> bool:
        """Returns True if the item is currently held by an entity."""
        return self.holder is not None

    @property
    def is_static(self) -> bool:
        """Returns True if the item is a stateless / single-sprite item."""
        return self.mod_manager.is_static if self.mod_manager is not None else False

    @property
    def repeatable_use(self) -> bool:
        """Returns True if this item can be used repeatedly without locking in USED state."""
        return bool(self.mod_manager.repeatable_use) if self.mod_manager is not None else False

    @property
    def is_used(self) -> bool:
        """Returns True if this single-use item has already been consumed/used."""
        return self._is_used

    def reset_use(self) -> None:
        """Clears the used flag and restores HELD/IDLE state if currently USED."""
        self._is_used = False
        self._pending_static_use_reset = False
        if self._state == ItemState.USED:
            self.state = ItemState.HELD if self.is_held else ItemState.IDLE

    @BaseEntity.state.setter
    def state(self, value: str) -> None:
        if self._state == value:
            return
        old_state: str = self._state
        if not self.is_static and self.anim_sys is not None:
            self.anim_sys.set_state(value)
        else:
            self._state = value
            self._on_state_change(old_state, value)

    def set_physics_enabled(self, enabled: bool) -> None:
        """Sets whether the item is affected by gravity when dropped on the ground."""
        self.is_physics_enabled = enabled
        if not self.is_held:
            self.locks.physics = enabled
        if not enabled:
            self.velocity_y = 0.0

    def toggle_physics(self) -> None:
        """Toggles whether the item is affected by gravity."""
        self.set_physics_enabled(not self.is_physics_enabled)

    def pick_up(self, entity: Entity) -> bool:
        """
        Causes the specified living entity to pick up this item.
        Returns True if successful, False if cancelled by mod behavior or already held.
        """
        if self.is_dragged:
            return False
        if entity is self._last_holder and self._pickup_cooldown > 0:
            return False
        if self.holder is entity:
            return True
        if self.holder is not None and self.holder != entity:
            return False

        # Custom behavior hook
        on_pick_up_hook: Optional[bool] = self._on_pick_up(entity)
        if on_pick_up_hook is not None:
            return on_pick_up_hook

        # If target entity is already holding another item, drop it first
        if entity.held_item is not None and entity.held_item is not self:
            entity.held_item.drop(entity)

        self.holder = entity
        self._last_holder = None
        self._pickup_cooldown = 0
        entity.held_item = self

        # Disable physics simulation while held
        self.locks.physics = False
        self.velocity_y = 0.0
        self.state = ItemState.HELD
        self._update_held_position()
        return True
    
    def _on_pick_up(self, entity: Entity) -> Optional[bool]:
        behavior: Optional[BaseBehavior] = self.behavior
        if not isinstance(behavior, BaseItemBehavior): return None
        try:
            allowed: bool = behavior.on_pickup(cast("IItem", self), cast("IEntity", entity))
            if not allowed: return False
        except Exception as e:
            print(f"Custom Item on_pickup Error: {e}")
            return False

    def _update_held_position(self) -> None:
        """Synchronizes the item position and z-stacking with its current holder."""
        if self.holder is None: return

        hx: float = self.holder.x()
        hy: float = self.holder.y()
        hw: int = self.holder.width()
        hh: int = self.holder.height()
        iw: int = self.width()
        ih: int = self.height()

        hold_offset: Optional[QPoint] = self.holder.current_hold_offset
        if hold_offset is not None:
            target_x: float = hx + hold_offset.x() - (iw / 2.0)
            target_y: float = hy + hold_offset.y() - (ih / 2.0)
        else:
            target_x: float = hx + (hw - iw) / 2.0
            target_y: float = hy - ih + (hh * 0.2)

        if self.world is not None:
            bounds: QRectF = self.world.scene.sceneRect()
            target_x = max(bounds.left(), min(target_x, bounds.right() - iw))
            target_y = max(bounds.top(), min(target_y, bounds.bottom() - ih))

        self.setPos(target_x, target_y)
        self.setZValue(self.holder.zValue() + 0.05)

        if self.facing_left != self.holder.facing_left:
            self.facing_left = self.holder.facing_left
            if self.anim_sys is not None:
                self.anim_sys.refresh_frame()

    def drop(self, entity: Optional[Entity] = None) -> None:
        """
        Drops the item from its current holder onto the ground/desktop.
        """
        if self.holder is None: return

        prev_holder: Entity = self.holder
        self.holder = None
        self._last_holder = prev_holder
        self._pickup_cooldown = 600

        if prev_holder.held_item is self:
            prev_holder.held_item = None

        self.locks.physics = self.is_physics_enabled
        self.state = ItemState.DROPPED

        behavior: Optional[BaseBehavior] = self.behavior
        if not isinstance(behavior, BaseItemBehavior): return
        try:
            behavior.on_drop(cast("IItem", self), cast(Optional["IEntity"], prev_holder))
        except Exception as e:
            print(f"Custom Item on_drop Error: {e}")

    def use(self, entity: Optional[Entity] = None) -> bool:
        """
        Activates or consumes this item.
        Calls modder on_use callback and transitions to USED state.
        Single-use items ignore further calls unless `reset_use()` is called.
        Repeatable items replay the USED animation and return to HELD/IDLE on completion.
        """
        if not self.repeatable_use and self._is_used:
            return False

        caller: Optional[Entity] = entity or self.holder
        handled: bool = True

        behavior: Optional[BaseBehavior] = self.behavior
        if isinstance(behavior, BaseItemBehavior):
            try:
                handled = behavior.on_use(cast("IItem", self), cast(Optional["IEntity"], caller))
            except Exception as e:
                print(f"Custom Item on_use Error: {e}")
                handled = False

        if handled:
            if self.repeatable_use:
                self._is_used = False
                if self.is_static:
                    self.state = ItemState.USED
                    self._pending_static_use_reset = True
                elif self.anim_sys is not None:
                    self.anim_sys.set_state(ItemState.USED, force_restart=True)
                else:
                    self.state = ItemState.USED
            else:
                self._is_used = True
                self.state = ItemState.USED
        return handled

    def _on_animation_finished(self, _anim_name: str) -> None:
        if self.repeatable_use and self._state == ItemState.USED:
            self.state = ItemState.HELD if self.is_held else ItemState.IDLE

    def update_systems(
        self, dt: int, centers: Optional[dict[BaseEntity, QPointF]] = None
    ) -> None:
        if self.is_paused: return

        if self._pickup_cooldown > 0:
            self._pickup_cooldown -= dt
            if self._pickup_cooldown <= 0:
                self._last_holder = None

        # If held, stick to the holder
        if self.holder is not None:
            if self.holder.is_dead or self.holder.scene() is None:
                self.drop()
            else:
                self._update_held_position()

        if self._pending_static_use_reset:
            self._pending_static_use_reset = False
            if self.repeatable_use and self._state == ItemState.USED:
                self.state = ItemState.HELD if self.is_held else ItemState.IDLE

        super().update_systems(dt, centers)
        self._update_intersect_check()

        # Tick custom behavior
        behavior: Optional[BaseBehavior] = self.behavior
        if not isinstance(behavior, BaseItemBehavior): return
        try:
            behavior.on_update(cast("IItem", self), dt)
        except Exception as e:
            print(f"Custom Item on_update Error: {e}")

    def _update_intersect_check(self) -> None:
        """Ground intersection checks when interactable (not held and not dragged)."""
        if not self.is_interactable or self.world is None: return
        item_rect: QRectF = self.sceneBoundingRect()
        for entity in list(self.world.active_entities):
            if entity.is_dead or not item_rect.intersects(entity.sceneBoundingRect()):
                continue

            if entity is self._last_holder and self._pickup_cooldown > 0:
                continue

            # Notify item custom behavior
            if self._on_interact(entity): break

            # Notify entity custom behavior
            if self._on_item_interact(entity): break

            # Default engine interaction if not intercepted by mod behaviors
            if self._default_item_interaction(entity): break
    
    def _on_interact(self, entity: Entity) -> bool:
        item_behavior: Optional[BaseBehavior] = self.behavior
        if isinstance(item_behavior, BaseItemBehavior):
            try:
                handled_item: bool = item_behavior.on_interact(
                    cast("IItem", self), cast("IEntity", entity)
                )
                if handled_item: return True
            except Exception as e:
                print(f"Custom Item on_interact Error: {e}")
        return False
    
    def _on_item_interact(self, entity: Entity) -> bool:
        entity_behavior: Optional[BaseBehavior] = entity.behavior
        if isinstance(entity_behavior, BaseEntityBehavior):
            try:
                handled_entity: bool = entity_behavior.on_item_interact(
                    cast("IEntity", entity), cast("IItem", self)
                )
                if handled_entity: return True
            except Exception as e:
                print(f"Custom Entity on_item_interact Error: {e}")
        return False
    
    def _default_item_interaction(self, entity: Entity) -> bool:
        if self.has_all_tags("consumable", "healing"):
            max_hp: int = entity.mod_manager.max_health if entity.mod_manager else 100
            if entity.current_health < max_hp:
                heal_amount: int = 25
                entity.heal(heal_amount)
                entity.say(f"Restored {heal_amount} HP!", duration_ms=2500)
                self.destroy()
                return True
        elif self.has_tag("consumable"):
            if self.use(entity): return True
        return False

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self.is_held:
                #? Dragging the item pulls it out of the holder's grasp
                self.drop()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        was_dragged: bool = self.is_dragged
        super().mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and was_dragged:
            if not self.is_held:
                self.state = ItemState.DROPPED

    def _on_destroy(self) -> None:
        behavior: Optional[BaseBehavior] = self.behavior
        if not isinstance(behavior, BaseItemBehavior): return
        try:
            behavior.on_destroy(cast("IItem", self))
        except Exception as e:
            print(f"Custom Item on_destroy Error: {e}")

    def destroy(self) -> None:
        self._on_destroy()
        if self.anim_sys is not None:
            try:
                self.anim_sys.animation_finished.disconnect(self._on_animation_finished)
            except (RuntimeError, TypeError):
                pass
        if self.is_held: self.drop()

        if self.world is not None and self.world.entity_manager is not None:
            self.world.entity_manager.remove_entity(self)
        elif self.world is not None:
            if self in self.world.active_items:
                self.world.active_items.remove(self)
            if self.scene():
                self.scene().removeItem(self)

        super().destroy()

