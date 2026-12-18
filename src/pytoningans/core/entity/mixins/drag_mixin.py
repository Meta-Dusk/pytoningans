from __future__ import annotations

import math, time
from typing import TYPE_CHECKING, Optional
from PySide6.QtCore import Qt

from .base_mixin import BaseEntityMixin
from ...api import Pos2D
from ...constants import EntityState, EntityType

if TYPE_CHECKING:
    from PySide6.QtCore import QPointF, QRectF
    from PySide6.QtWidgets import (
        QGraphicsSceneMouseEvent, QGraphicsSceneContextMenuEvent
    )
    from ...constants import SystemLocks
    from ...mod_manager import ModManager
    from ...world import WorldOverlay
    from ...entity import AnimationSystem, PhysicsSystem, BaseEntity


_MAX_DRAG_TILT_DEG: float = 20.0
_FLING_THRESHOLD: float = 4.5
_MAX_FLING_SPEED: float = 38.0
_DRAG_WINDOW_SEC: float = 0.08


class EntityDragMixin(BaseEntityMixin):
    """Encapsulates mouse dragging, positioning bounds clamping, and context menu events."""

    is_dragged: bool
    sprite_rotation: float
    velocity_x: float
    velocity_y: float
    is_physics_enabled: bool
    locks: SystemLocks
    mod_manager: Optional[ModManager]
    world: Optional[WorldOverlay]
    anim_sys: Optional[AnimationSystem]
    physics_sys: Optional[PhysicsSystem]
    _drag_samples: list[tuple[float, float, float]]
    _setup_drag_done: bool = False

    def _setup_drag(self) -> None:
        self.is_dragged = False
        self._drag_samples = []
        self._setup_drag_done = True

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        self._entity()._hide_hover_tooltip()
        if event.button() == Qt.MouseButton.LeftButton:
            entity: BaseEntity = self._entity()
            can_drag: bool = (
                self.mod_manager.can_drag if self.mod_manager is not None else True
            )
            if not can_drag:
                if (
                    self.mod_manager is not None and
                    self.mod_manager.entity_type == EntityType.ENTITY and
                    not getattr(entity, "is_dead", False)
                ):
                    entity.state = EntityState.CLICKED
                event.accept()
                return

            entity.release_cursor()
            self.is_dragged = True
            entity.bring_to_front()
            if self.physics_sys is not None and self.physics_sys.is_climbing:
                self.physics_sys.stop_climb()
            self.sprite_rotation = 0.0
            if (
                self.anim_sys is not None and
                self.mod_manager is not None and
                self.mod_manager.entity_type == EntityType.ENTITY
            ):
                entity.state = EntityState.DRAG
            self.locks.physics = False
            self.velocity_x = 0.0
            self.velocity_y = 0.0
            self._drag_samples.clear()
            event.accept()

    def _compute_drag_velocity(self) -> tuple[float, float]:
        """Returns recent drag velocity in pixels per 16ms frame tick."""
        now: float = time.perf_counter()
        cutoff: float = now - _DRAG_WINDOW_SEC
        recent = [(t, dx, dy) for t, dx, dy in self._drag_samples if t >= cutoff]
        self._drag_samples = recent
        if not recent:
            return 0.0, 0.0

        elapsed: float = max(now - recent[0][0], 0.016)
        total_dx: float = sum(dx for _, dx, _ in recent)
        total_dy: float = sum(dy for _, _, dy in recent)

        scale: float = 0.016 / elapsed
        vx: float = total_dx * scale
        vy: float = total_dy * scale

        speed: float = math.hypot(vx, vy)
        if speed > _MAX_FLING_SPEED:
            clamp_ratio: float = _MAX_FLING_SPEED / speed
            vx *= clamp_ratio
            vy *= clamp_ratio
        return vx, vy

    def mouseMoveEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if not self.is_dragged:
            return
        entity: BaseEntity = self._entity()
        delta: QPointF = event.scenePos() - event.lastScenePos()
        new_x: float = entity.x() + delta.x()
        new_y: float = entity.y() + delta.y()

        if self.world is not None:
            bounds: QRectF = self.world.scene.sceneRect()
            new_x = max(bounds.left(), min(new_x, bounds.right() - entity.width()))
            new_y = max(bounds.top(), min(new_y, bounds.bottom() - entity.height()))

        self._drag_samples.append((time.perf_counter(), delta.x(), delta.y()))
        vx_tick, _ = self._compute_drag_velocity()
        target_tilt: float = max(
            -_MAX_DRAG_TILT_DEG,
            min(_MAX_DRAG_TILT_DEG, vx_tick * 1.15),
        )
        self.sprite_rotation = (self.sprite_rotation * 0.6) + (target_tilt * 0.4)

        entity.setPos(new_x, new_y)
        if self.physics_sys is not None:
            self.physics_sys.is_grounded = False
            self.physics_sys._ground_state_initialized = True
        if self.anim_sys is not None:
            self.anim_sys.refresh_frame()
        self.on_moved()
        event.accept()

    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        entity: BaseEntity = self._entity()
        if event.button() == Qt.MouseButton.LeftButton:
            if not self.is_dragged:
                if (
                    self.mod_manager is not None and
                    self.mod_manager.entity_type == EntityType.ENTITY and
                    entity.state == EntityState.CLICKED
                ):
                    entity.state = EntityState.IDLE
                event.accept()
                if entity.is_hovered:
                    entity._show_hover_tooltip(event.screenPos())
                return

            self.is_dragged = False
            vx, vy = self._compute_drag_velocity()
            self._drag_samples.clear()
            fling_speed: float = math.hypot(vx, vy)
            is_living: bool = (
                self.anim_sys is not None and
                self.mod_manager is not None and
                self.mod_manager.entity_type == EntityType.ENTITY
            )
            is_dead: bool = getattr(entity, "is_dead", False)
            can_fly: bool = self.mod_manager.can_fly if self.mod_manager is not None else False

            self.locks.physics = self.is_physics_enabled
            if not self.is_physics_enabled:
                self.velocity_x = 0.0
                self.velocity_y = 0.0
                self.sprite_rotation = 0.0
                if is_living:
                    entity.state = EntityState.IDLE
            elif fling_speed >= _FLING_THRESHOLD and not is_dead:
                self.velocity_x = vx
                self.velocity_y = vy
                if is_living:
                    entity.state = EntityState.FALLING
                entity._on_flung(Pos2D(vx, vy))
                if not can_fly:
                    entity._check_window_drop_seat()
            else:
                self.velocity_x = 0.0
                self.velocity_y = 0.0
                if is_living:
                    entity.state = EntityState.IDLE if can_fly else EntityState.FALLING
                if not can_fly:
                    entity._check_window_drop_seat()
            event.accept()

        if entity.is_hovered:
            entity._show_hover_tooltip(event.screenPos())

    def on_moved(self) -> None:
        """Hook for subclasses to update attached items (like speech bubbles) when dragged."""
        entity: BaseEntity = self._entity()
        if entity.is_cursor_grabbed:
            entity._sync_grabbed_cursor()

    def contextMenuEvent(self, event: QGraphicsSceneContextMenuEvent) -> None:
        from pytoningans.ui.context_menu import EntityContextMenu
        EntityContextMenu.show_for_entity(self._entity(), event.screenPos())
        event.accept()
