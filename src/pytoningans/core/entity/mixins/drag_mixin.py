from __future__ import annotations

import math, time
from typing import TYPE_CHECKING, Optional, cast
from PySide6.QtCore import Qt

from .base_mixin import BaseEntityMixin
from ..physics.helpers import get_compound_body_bounds
from ...api import Pos2D
from ...audio import ModSoundEvent
from ...constants import EntityState, EntityType

if TYPE_CHECKING:
    from PySide6.QtCore import QPointF, QRectF, QPoint, QRect
    from PySide6.QtWidgets import (
        QGraphicsSceneMouseEvent, QGraphicsSceneContextMenuEvent
    )
    from ...constants import SystemLocks
    from ...mod_manager import ModManager
    from ...world import WorldOverlay
    from ...entity import AnimationSystem, PhysicsSystem, BaseEntity, Entity


_MAX_DRAG_TILT_DEG: float = 22.0
_DRAG_TILT_SETTLE_DELAY_SEC: float = 0.05
_DRAG_TILT_DECAY_PER_TICK: float = 0.78
_DRAG_TILT_SNAP_EPS: float = 0.4
_FLING_THRESHOLD: float = 3.5
_MAX_FLING_SPEED: float = 72.0
_DRAG_WINDOW_SEC: float = 0.10
_PEAK_FLING_WINDOW_SEC: float = 0.065
_RELEASE_STILL_CUTOFF_SEC: float = 0.09
_RECENCY_TAU_SEC: float = 0.035


class EntityDragMixin(BaseEntityMixin):
    """Encapsulates mouse dragging, positioning bounds clamping,
    and context menu events.
    """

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
    _last_drag_move_time: float
    _drag_grab_rel_y: float
    _setup_drag_done: bool = False

    def _setup_drag(self) -> None:
        self.is_dragged = False
        self._drag_samples = []
        self._last_drag_move_time = 0.0
        self._drag_grab_rel_y = -1.0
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
                entity._play_sound_event(ModSoundEvent.CLICK)
                event.accept()
                return
            
            if entity._is_living_entity:
                living_entity: Entity = cast("Entity", entity)
                living_entity.release_cursor()
            self.is_dragged = True
            entity._play_sound_event(ModSoundEvent.DRAG)
            entity.bring_to_front()
            hb: QRect = get_compound_body_bounds(entity)
            if hb.isNull() or hb.height() <= 0:
                rect: QRectF = entity.boundingRect()
                center_y: float = float(rect.y()) + float(rect.height()) * 0.5
                half_h: float = max(1.0, float(rect.height()) * 0.5)
            else:
                center_y = float(hb.y()) + float(hb.height()) * 0.5
                half_h = max(1.0, float(hb.height()) * 0.5)
            self._drag_grab_rel_y = max(
                -1.0, min(1.0, (float(event.pos().y()) - center_y) / half_h)
            )
            if self.physics_sys is not None:
                self.physics_sys.rolling_timer_ms = 0.0
                self.physics_sys.fall_distance = 0.0
                if self.physics_sys.is_climbing:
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
            now: float = time.perf_counter()
            self._last_drag_move_time = now
            screen_pos = event.screenPos()
            self._drag_samples.append(
                (now, float(screen_pos.x()), float(screen_pos.y()))
            )
            event.accept()

    def _compute_drag_velocity(self, *, for_release: bool = False) -> tuple[float, float]:
        """
        Computes recent drag velocity in pixels per 16ms frame tick from raw
        cursor screen positions using recency weighting and short-window peak
        flick retention so fast flicks aren't diluted by release latency.
        """
        now: float = time.perf_counter()
        cutoff: float = now - _DRAG_WINDOW_SEC
        recent: list[tuple[float, float, float]] = [
            s for s in self._drag_samples if s[0] >= cutoff
        ]
        if len(recent) < 2 and len(self._drag_samples) >= 2:
            # Keep the sample immediately preceding the window boundary if needed
            older: list[tuple[float, float, float]] = [
                s for s in self._drag_samples if s[0] < cutoff
            ]
            if older:
                recent = [older[-1], *recent]
        self._drag_samples = recent
        if len(recent) < 2:
            return 0.0, 0.0

        if for_release and (now - recent[-1][0]) > _RELEASE_STILL_CUTOFF_SEC:
            return 0.0, 0.0

        segments: list[tuple[float, float, float]] = []
        acc_dx: float = 0.0
        acc_dy: float = 0.0
        acc_dt: float = 0.0
        for prev, curr in zip(recent, recent[1:]):
            dt: float = curr[0] - prev[0]
            if dt < 0.0:
                continue
            acc_dx += curr[1] - prev[1]
            acc_dy += curr[2] - prev[2]
            acc_dt += dt
            if acc_dt >= 0.002:
                scale: float = 0.016 / acc_dt
                segments.append((curr[0], acc_dx * scale, acc_dy * scale))
                acc_dx = 0.0
                acc_dy = 0.0
                acc_dt = 0.0

        if not segments:
            return 0.0, 0.0

        weight_sum: float = 0.0
        weighted_vx: float = 0.0
        weighted_vy: float = 0.0
        for t_end, svx, svy in segments:
            w: float = math.exp(-max(0.0, now - t_end) / _RECENCY_TAU_SEC)
            weighted_vx += svx * w
            weighted_vy += svy * w
            weight_sum += w

        if weight_sum <= 0.0:
            return 0.0, 0.0

        vx: float = weighted_vx / weight_sum
        vy: float = weighted_vy / weight_sum
        avg_speed: float = math.hypot(vx, vy)

        if for_release and avg_speed > 0.5:
            ux: float = vx / avg_speed
            uy: float = vy / avg_speed
            peak_cutoff: float = now - _PEAK_FLING_WINDOW_SEC
            peak_speed: float = avg_speed
            for t_end, svx, svy in segments:
                if t_end < peak_cutoff:
                    continue
                seg_speed: float = math.hypot(svx, svy)
                if seg_speed <= peak_speed:
                    continue
                dot: float = (svx * ux + svy * uy) / max(seg_speed, 1e-6)
                if dot > 0.35:
                    peak_speed = seg_speed
            if peak_speed > avg_speed:
                target_speed: float = (avg_speed * 0.35) + (peak_speed * 0.65)
                vx = ux * target_speed
                vy = uy * target_speed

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
            new_x = max(
                bounds.left(),
                min(new_x, bounds.right() - entity.width())
            )
            new_y = max(
                bounds.top(),
                min(new_y, bounds.bottom() - entity.height())
            )

        screen_pos: QPoint = event.screenPos()
        now: float = time.perf_counter()
        self._last_drag_move_time = now
        self._drag_samples.append(
            (now, float(screen_pos.x()), float(screen_pos.y()))
        )
        rotate_on_drag: bool = (
            self.mod_manager.rotate_on_drag
            if self.mod_manager is not None else True
        )
        max_tilt: float = (
            self.mod_manager.drag_rotation_angle
            if self.mod_manager is not None
            else _MAX_DRAG_TILT_DEG
        )
        if rotate_on_drag and max_tilt > 0.0:
            vx_tick, _ = self._compute_drag_velocity(for_release=False)
            facing_sign: float = -1.0 if entity.facing_left else 1.0
            lever: float = -self._drag_grab_rel_y
            target_tilt: float = max(
                -max_tilt,
                min(max_tilt, vx_tick * 1.15 * lever * facing_sign),
            )
            self.sprite_rotation = (self.sprite_rotation * 0.6) + (target_tilt * 0.4)
        else:
            self.sprite_rotation = 0.0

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
            screen_pos = event.screenPos()
            gx: float = float(screen_pos.x())
            gy: float = float(screen_pos.y())
            if self._drag_samples:
                _, last_gx, last_gy = self._drag_samples[-1]
                if math.hypot(gx - last_gx, gy - last_gy) > 0.5:
                    self._drag_samples.append((time.perf_counter(), gx, gy))
            vx, vy = self._compute_drag_velocity(for_release=True)
            self._drag_samples.clear()
            fling_speed: float = math.hypot(vx, vy)
            is_living: bool = (
                self.anim_sys is not None and
                self.mod_manager is not None and
                self.mod_manager.entity_type == EntityType.ENTITY
            )
            is_dead: bool = getattr(entity, "is_dead", False)
            can_fly: bool = (
                self.mod_manager.can_fly if self.mod_manager is not None else False
            )

            self.locks.physics = self.is_physics_enabled
            if not self.is_physics_enabled:
                self.velocity_x = 0.0
                self.velocity_y = 0.0
                self.sprite_rotation = 0.0
                if self.anim_sys is not None:
                    self.anim_sys.refresh_frame()
                if is_living:
                    entity.state = EntityState.IDLE
            elif fling_speed >= _FLING_THRESHOLD and not is_dead:
                self.velocity_x = vx
                self.velocity_y = vy
                if is_living:
                    entity.state = EntityState.FALLING
                entity._on_flung(Pos2D(vx, vy))
            else:
                self.velocity_x = 0.0
                self.velocity_y = 0.0
                self.sprite_rotation = 0.0
                if self.anim_sys is not None:
                    self.anim_sys.refresh_frame()
                if is_living:
                    entity.state = EntityState.IDLE
                if not can_fly:
                    entity._check_window_drop_seat()
            event.accept()

        if entity.is_hovered:
            entity._show_hover_tooltip(event.screenPos())

    def _update_drag_rotation(self, dt: int) -> None:
        """Smoothly decays drag tilt back to upright once the cursor stops moving."""
        if not self.is_dragged:
            return
        if abs(self.sprite_rotation) <= 1e-4:
            self.sprite_rotation = 0.0
            return
        rotate_on_drag: bool = (
            self.mod_manager.rotate_on_drag
            if self.mod_manager is not None else True
        )
        max_tilt: float = (
            self.mod_manager.drag_rotation_angle
            if self.mod_manager is not None
            else _MAX_DRAG_TILT_DEG
        )
        if not rotate_on_drag or max_tilt <= 0.0:
            self.sprite_rotation = 0.0
            if self.anim_sys is not None:
                self.anim_sys.refresh_frame()
            return
        elapsed_since_move: float = time.perf_counter() - self._last_drag_move_time
        if elapsed_since_move < _DRAG_TILT_SETTLE_DELAY_SEC:
            return
        self.sprite_rotation *= _DRAG_TILT_DECAY_PER_TICK ** max(0.0, dt / 16.0)
        if abs(self.sprite_rotation) < _DRAG_TILT_SNAP_EPS:
            self.sprite_rotation = 0.0
        if self.anim_sys is not None:
            self.anim_sys.refresh_frame()

    def on_moved(self) -> None:
        """Hook for subclasses to update attached items (like speech bubbles)
        when dragged.
        """
        entity: BaseEntity = self._entity()
        if not entity._is_living_entity: return
        
        living_entity: Entity = cast("Entity", entity)
        if living_entity.is_cursor_grabbed:
            living_entity._sync_grabbed_cursor()

    def contextMenuEvent(self, event: QGraphicsSceneContextMenuEvent) -> None:
        from pytoningans.ui.context_menu import EntityContextMenu
        EntityContextMenu.show_for_entity(self._entity(), event.screenPos())
        event.accept()
