from __future__ import annotations

import math
from collections import OrderedDict
from typing import TYPE_CHECKING, Any, Optional
from PySide6.QtGui import QPolygonF, QTransform
from PySide6.QtCore import Qt, QPoint, QPointF, QObject, Signal, QRect

from ..constants import AnimationMeta, EntityState, HitboxShapeKind
from ..mod_manager.config_io import normalize_frame_triggers

if TYPE_CHECKING:
    from PySide6.QtGui import QPixmap
    from ..entity import BaseEntity, BaseItem
    from ..entity.indicators import DebugHitboxOverlayItem
    from ..mod_manager import ModManager
    from .physics.hitbox_geometry import EllipseParams

type _EntityTransforms = tuple[int, bool, int]


def _map_rect_to_rotated_shape(
    transform: QTransform,
    raw_rect: QRect,
    mapped_rect: QRect,
    scale: float,
) -> tuple[QRect, QPolygonF]:
    """
    Maps a raw frame-local QRect through `transform` into a
    scaled enclosing QRect and 4-corner QPolygonF.
    """
    x0: float = float(raw_rect.x())
    y0: float = float(raw_rect.y())
    x1: float = float(raw_rect.x() + raw_rect.width())
    y1: float = float(raw_rect.y() + raw_rect.height())
    ox: float = float(mapped_rect.x())
    oy: float = float(mapped_rect.y())

    corners: list[QPointF] = []
    min_x: float = math.inf
    min_y: float = math.inf
    max_x: float = -math.inf
    max_y: float = -math.inf
    for cx, cy in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
        mapped: QPointF = transform.map(QPointF(cx, cy))
        lx: float = (mapped.x() - ox) * scale
        ly: float = (mapped.y() - oy) * scale
        corners.append(QPointF(lx, ly))
        if lx < min_x:
            min_x = lx
        if lx > max_x:
            max_x = lx
        if ly < min_y:
            min_y = ly
        if ly > max_y:
            max_y = ly

    aabb_x: int = math.floor(min_x)
    aabb_y: int = math.floor(min_y)
    aabb_w: int = max(1, math.ceil(max_x) - aabb_x)
    aabb_h: int = max(1, math.ceil(max_y) - aabb_y)
    return QRect(aabb_x, aabb_y, aabb_w, aabb_h), QPolygonF(corners)


def _map_ellipse_to_transformed_shape(
    transform: QTransform,
    raw_rect: QRect,
    mapped_rect: QRect,
    scale: float,
    *,
    rotate: bool,
) -> tuple[QRect, EllipseParams]:
    """
    Maps a raw frame-local ellipse bounding QRect through `transform` into a
    tight enclosing QRect and `EllipseParams` tuple `(cx, cy, rx, ry, angle_rad)`.
    """
    cx_raw: float = raw_rect.x() + raw_rect.width() / 2.0
    cy_raw: float = raw_rect.y() + raw_rect.height() / 2.0
    mapped_c: QPointF = transform.map(QPointF(cx_raw, cy_raw))
    cx: float = (mapped_c.x() - mapped_rect.x()) * scale
    cy: float = (mapped_c.y() - mapped_rect.y()) * scale
    rx: float = max(0.5, (raw_rect.width() / 2.0) * scale)
    ry: float = max(0.5, (raw_rect.height() / 2.0) * scale)

    angle_rad: float = 0.0
    if rotate and abs(rx - ry) > 1e-6:
        mapped_x: QPointF = transform.map(QPointF(cx_raw + 1.0, cy_raw))
        angle_rad = math.atan2(mapped_x.y() - mapped_c.y(), mapped_x.x() - mapped_c.x())

    if angle_rad == 0.0:
        half_w: float = rx
        half_h: float = ry
    else:
        cos_a: float = math.cos(angle_rad)
        sin_a: float = math.sin(angle_rad)
        half_w = math.hypot(rx * cos_a, ry * sin_a)
        half_h = math.hypot(rx * sin_a, ry * cos_a)

    aabb_x: int = math.floor(cx - half_w)
    aabb_y: int = math.floor(cy - half_h)
    aabb_w: int = max(1, math.ceil(cx + half_w) - aabb_x)
    aabb_h: int = max(1, math.ceil(cy + half_h) - aabb_y)
    return QRect(aabb_x, aabb_y, aabb_w, aabb_h), (cx, cy, rx, ry, angle_rad)


class AnimationSystem(QObject):
    attack_frame_hit = Signal()
    animation_trigger = Signal(str, str, int)
    animation_finished = Signal(str)
    
    # Class-level bounded LRU cache shared by EVERY entity instance
    _shared_transform_cache: OrderedDict[_EntityTransforms, QPixmap] = OrderedDict()
    _MAX_TRANSFORM_CACHE_SIZE: int = 512

    @classmethod
    def clear_shared_cache(cls) -> None:
        """Flushes the C++ image buffers from memory."""
        cls._shared_transform_cache.clear()
        
    def __init__(self, entity: Optional[BaseEntity] = None) -> None:
        super().__init__()
        self.entity: Optional[BaseEntity] = entity
        self.animation_override: Optional[str] = None
        self.current_frame: int = 0
        self.time_since_last_frame: int = 0
        self._last_anchor: Optional[QPoint] = None
        self._last_rot_offset: QPoint = QPoint(0, 0)
        self._finished_emitted: bool = False
        self.animation_locked: bool = False
        self._animation_lock_remaining_ms: Optional[int] = None
        
        self._update_frame(advance=False, fire_triggers=False)

    def play_animation(
        self,
        anim_name: Optional[str],
        *,
        lock: bool = False,
        duration_ms: Optional[int] = None,
    ) -> None:
        """
        Plays a named visual animation independently of the entity's logical state.
        Pass `None` to clear and unlock.
        When `lock=True` (or `duration_ms` is given), state transitions will not
        interrupt this animation until `unlock_animation()` or timer expiry.
        """
        normalized: Optional[str] = str(anim_name) if anim_name else None
        if normalized is None:
            self.unlock_animation()
            return
        self.animation_locked = bool(lock or duration_ms is not None)
        self._animation_lock_remaining_ms = (
            max(1, int(duration_ms)) if duration_ms is not None else None
        )
        if self.animation_override == normalized:
            return
        self.animation_override = normalized
        self.current_frame = 0
        self.time_since_last_frame = 0
        self._finished_emitted = False
        self._update_frame(advance=False, fire_triggers=True)

    def lock_animation(
        self,
        anim_name: Optional[str] = None,
        *,
        duration_ms: Optional[int] = None,
    ) -> None:
        """
        Locks the visual animation so state changes do not override it.
        If `anim_name` is provided, switches to and locks that animation.
        """
        if anim_name is not None:
            self.play_animation(anim_name, lock=True, duration_ms=duration_ms)
            return
        if (
            self.animation_override is None and
            self.entity is not None and
            self.entity.mod_manager is not None
        ):
            mm: ModManager = self.entity.mod_manager
            self.animation_override = mm.resolve_animation_name(
                self.entity.state
            )
        self.animation_locked = True
        self._animation_lock_remaining_ms = (
            max(1, int(duration_ms)) if duration_ms is not None else None
        )

    def unlock_animation(self) -> None:
        """
        Clears any manual animation lock/override and
        resumes the current state's animation.
        """
        was_active: bool = (
            self.animation_locked or
            (self.animation_override is not None)
        )
        self.animation_locked = False
        self._animation_lock_remaining_ms = None
        self.animation_override = None
        if was_active:
            self.current_frame = 0
            self.time_since_last_frame = 0
            self._finished_emitted = False
            self._update_frame(advance=False, fire_triggers=True)

    def refresh_frame(self) -> None:
        """
        Re-applies transforms (facing_left, rotation)
        to the current frame without advancing.
        """
        self._update_frame(advance=False, fire_triggers=False)

    def update(self, dt: int) -> None:
        if self.entity is not None and self.entity.is_static:
            return

        if (
            self.animation_locked and
            self._animation_lock_remaining_ms is not None
        ):
            self._animation_lock_remaining_ms -= dt
            if self._animation_lock_remaining_ms <= 0:
                self.unlock_animation()
                return

        self.time_since_last_frame += dt
        
        meta: Optional[AnimationMeta]
        if self.entity is None or self.entity.mod_manager is None:
            meta = None
        else:
            meta = self.entity.mod_manager.resolve_animation_meta(
                self.entity.state, anim_override=self.animation_override
            )
        if meta is None:
            return

        if (
            self.entity is not None
            and self.entity.state == EntityState.ROLLING
            and (meta.end_frame - meta.start_frame) >= 1
        ):
            speed: float = abs(self.entity.velocity_x)
            if speed < 0.15:
                return
            effective_fps: float = max(1.0, meta.fps * max(0.25, min(2.5, speed / 6.0)))
            frame_duration: int = max(16, int(1000.0 / effective_fps))
        else:
            frame_duration = 1000 // max(1, meta.fps)
        
        if self.time_since_last_frame >= frame_duration:
            # Keep leftover time for perfectly smooth animations
            self.time_since_last_frame -= frame_duration 
            self._update_frame(advance=True)

    def has_state(self, state: str) -> bool:
        """
        Returns True if the entity's mod defines or maps an animation for the given state.
        """
        if self.entity is None or self.entity.mod_manager is None:
            return False
        mm: ModManager = self.entity.mod_manager
        return state in mm.state_animations or state in mm.animations

    def set_state(self, new_state: str, *, force_restart: bool = False) -> None:
        if self.entity is None: return
        if self.entity.state == new_state and not force_restart: return
        
        old_state: str = self.entity._state
        self.entity._state = new_state
        if old_state != new_state:
            self.entity._on_state_change(old_state, new_state)
        if self.animation_locked and not force_restart:
            return
        if force_restart:
            self.animation_locked = False
            self._animation_lock_remaining_ms = None
        self.animation_override = None
        self.current_frame = 0
        self.time_since_last_frame = 0
        self._finished_emitted = False
        self._update_frame(advance=False, fire_triggers=True)

    def _update_frame(
        self, advance: bool = True, *, fire_triggers: Optional[bool] = None
    ) -> None:
        if self.entity is None or self.entity.mod_manager is None: return
        meta: Optional[AnimationMeta] = self.entity.mod_manager.resolve_animation_meta(
            self.entity.state, anim_override=self.animation_override
        )
        if meta is None: return
        
        total_play_frames: int = max(1, (meta.end_frame - meta.start_frame) + 1)
        prev_frame: int = self.current_frame
        
        if advance:
            if meta.loop:
                self.current_frame = (self.current_frame + 1) % total_play_frames
            else:
                self.current_frame = min(self.current_frame + 1, total_play_frames - 1)
            frame_changed: bool = (
                (self.current_frame != prev_frame) or
                (meta.loop and total_play_frames == 1)
            )
            reached_end: bool = bool(
                not meta.loop and
                self.current_frame == total_play_frames - 1 and
                prev_frame == self.current_frame and
                not self._finished_emitted
            )
        else:
            if meta.loop:
                self.current_frame = self.current_frame % total_play_frames
            else:
                self.current_frame = min(self.current_frame, total_play_frames - 1)
            frame_changed = False
            reached_end = False

        should_fire_triggers: bool = (
            frame_changed if fire_triggers is None else fire_triggers
        )

        frame: Optional[QPixmap] = self.entity.mod_manager.get_frame(
            self.entity.state, self.current_frame, anim_override=self.animation_override
        )
        if frame is None: return

        # Physics Extraction
        raw_anchor, raw_hitbox = self.entity.mod_manager.get_frame_physics(
            self.entity.state, self.current_frame, anim_override=self.animation_override
        )
        ax, ay = raw_anchor.x(), raw_anchor.y()
        hw, hh = raw_hitbox.width(), raw_hitbox.height()
        hb_cx: float = raw_hitbox.x() + hw / 2.0
        hb_cy: float = raw_hitbox.y() + hh / 2.0
        
        # Attack Hitbox Extraction
        mapped_index: int = (
            self.current_frame % total_play_frames
            if meta.loop else
            min(self.current_frame, total_play_frames - 1)
        )
        if meta.reverse: mapped_index = (total_play_frames - 1) - mapped_index
        frame_key: str = str(mapped_index)
        
        atk_rect = QRect(0, 0, 0, 0)
        is_attack: bool = False
        frame_triggers: list[str] = []
        if frame_key in meta.frame_overrides:
            overrides: dict[str, Any] = meta.frame_overrides[frame_key]
            is_attack = overrides.get("is_attack_frame", False)
            atk_rect = QRect(
                overrides.get("attack_x", 0), overrides.get("attack_y", 0), 
                overrides.get("attack_w", 0), overrides.get("attack_h", 0)
            )
            frame_triggers = normalize_frame_triggers(overrides.get("triggers"))

        # Enforce that rotation is only allowed during
        # active movement, drag, falling, rolling, interact, attack, climbing, or dying
        mm: ModManager = self.entity.mod_manager
        primary_shape: HitboxShapeKind = mm.get_frame_hitbox_shape(
            self.entity.state, self.current_frame, anim_override=self.animation_override
        )
        self.entity.current_hitbox_shape = primary_shape

        is_moving_or_dragged: bool = (
            self.entity.is_dragged or
            abs(self.entity.velocity_x) > 0.01 or
            abs(self.entity.velocity_y) > 0.01
        )
        if not is_moving_or_dragged and self.entity.state not in (
            EntityState.MOVING,
            EntityState.DRAG,
            EntityState.FALLING,
            EntityState.ROLLING,
            EntityState.INTERACT,
            EntityState.ATTACK,
            EntityState.CLIMBING,
            EntityState.DYING,
        ) and not getattr(self.entity, "is_dead", False):
            self.entity.sprite_rotation = 0.0

        raw_angle: int = int(round(self.entity.sprite_rotation / 2.0) * 2.0) % 360

        # Base transform (horizontal flip if facing left, upright)
        t_base = QTransform()
        if self.entity.facing_left:
            t_base.scale(-1, 1)

        base_m_rect: QRect = t_base.mapRect(frame.rect())
        base_center: QPointF = t_base.map(QPointF(hb_cx, hb_cy))
        base_anchor_pt: QPoint = t_base.map(QPoint(ax, ay))

        base_final_ax: int = base_anchor_pt.x() - base_m_rect.x()
        base_final_ay: int = base_anchor_pt.y() - base_m_rect.y()

        base_final_cx: float = base_center.x() - base_m_rect.x()
        base_final_cy: float = base_center.y() - base_m_rect.y()

        # Determine rotation pivot:
        #? Default pivot is the frame anchor (e.g. feet for ground/death animations).
        #? When flying in MOVING state or rolling as a ball, pivot around hitbox center.
        is_dead: bool = bool(getattr(self.entity, "is_dead", False))
        is_flying_pitch: bool = (
            mm.can_fly and
            self.entity.state == EntityState.MOVING and
            not is_dead
        )
        is_rolling_pivot: bool = (
            not is_dead and (
                self.entity.state == EntityState.ROLLING or
                (mm.can_roll and primary_shape == HitboxShapeKind.ELLIPSE)
            )
        )
        pivot_around_center: bool = is_flying_pitch or is_rolling_pivot

        # Rotated transform
        transform = QTransform(t_base)
        if raw_angle != 0:
            if pivot_around_center:
                cur_px: float = float(base_center.x())
                cur_py: float = float(base_center.y())
            else:
                cur_px = float(base_anchor_pt.x())
                cur_py = float(base_anchor_pt.y())
            transform.translate(cur_px, cur_py)
            transform.rotate(raw_angle)
            transform.translate(-cur_px, -cur_py)

        mapped_rect: QRect = transform.mapRect(frame.rect())
        mapped_center: QPointF = transform.map(QPointF(hb_cx, hb_cy))

        final_cx: float = mapped_center.x() - mapped_rect.x()
        final_cy: float = mapped_center.y() - mapped_rect.y()

        # Determine whether rotated OBB/ellipse hitboxes should be computed for this frame
        should_rotate_hitboxes: bool = (
            raw_angle != 0
            and mm.rotate_hitboxes
            and (not is_flying_pitch or mm.rotate_flying_hitboxes)
        )
        scale: float = self.entity.render_scale

        # Primary Body Hitbox transformation
        if primary_shape == HitboxShapeKind.ELLIPSE and hw > 0 and hh > 0:
            self.entity.current_hitbox, self.entity.current_hitbox_ellipse = (
                _map_ellipse_to_transformed_shape(
                    transform, raw_hitbox, mapped_rect, scale, rotate=should_rotate_hitboxes
                )
            )
            self.entity.current_hitbox_poly = None
        elif should_rotate_hitboxes and hw > 0 and hh > 0:
            self.entity.current_hitbox, self.entity.current_hitbox_poly = (
                _map_rect_to_rotated_shape(transform, raw_hitbox, mapped_rect, scale)
            )
            self.entity.current_hitbox_ellipse = None
        else:
            current_hitbox = QRect(
                int(round(final_cx - hw / 2.0)),
                int(round(final_cy - hh / 2.0)),
                hw, hh,
            )
            if scale != 1.0:
                self.entity.current_hitbox = QRect(
                    int(round(current_hitbox.x() * scale)),
                    int(round(current_hitbox.y() * scale)),
                    int(round(current_hitbox.width() * scale)),
                    int(round(current_hitbox.height() * scale)),
                )
            else:
                self.entity.current_hitbox = current_hitbox
            self.entity.current_hitbox_poly = None
            self.entity.current_hitbox_ellipse = None

        # Attack Hitbox transformation
        if atk_rect.width() > 0 and atk_rect.height() > 0:
            if should_rotate_hitboxes:
                self.entity.current_attack_hitbox, self.entity.current_attack_hitbox_poly = (
                    _map_rect_to_rotated_shape(transform, atk_rect, mapped_rect, scale)
                )
            else:
                atk_cx: float = atk_rect.x() + atk_rect.width() / 2.0
                atk_cy: float = atk_rect.y() + atk_rect.height() / 2.0
                mapped_atk_c: QPointF = transform.map(QPointF(atk_cx, atk_cy))
                final_atk_cx: float = mapped_atk_c.x() - mapped_rect.x()
                final_atk_cy: float = mapped_atk_c.y() - mapped_rect.y()
                atk_rect = QRect(
                    int(round(final_atk_cx - atk_rect.width() / 2.0)),
                    int(round(final_atk_cy - atk_rect.height() / 2.0)),
                    atk_rect.width(), atk_rect.height(),
                )
                if scale != 1.0:
                    atk_rect = QRect(
                        int(round(atk_rect.x() * scale)),
                        int(round(atk_rect.y() * scale)),
                        int(round(atk_rect.width() * scale)),
                        int(round(atk_rect.height() * scale)),
                    )
                self.entity.current_attack_hitbox = atk_rect
                self.entity.current_attack_hitbox_poly = None
        else:
            self.entity.current_attack_hitbox = QRect(0, 0, 0, 0)
            self.entity.current_attack_hitbox_poly = None

        # Additional / Tagged Hitboxes transformation
        raw_extra_specs: list[tuple[str, QRect, HitboxShapeKind]] = (
            mm.get_frame_extra_hitbox_specs(
                self.entity.state, self.current_frame,
                anim_override=self.animation_override
            )
        )
        transformed_extras: list[tuple[str, QRect]] = []
        transformed_extra_polys: list[Optional[QPolygonF]] = []
        transformed_extra_shapes: list[HitboxShapeKind] = []
        transformed_extra_ellipses: list[Optional[EllipseParams]] = []
        for ex_tag, ex_rect, ex_shape in raw_extra_specs:
            if ex_rect.width() <= 0 or ex_rect.height() <= 0:
                continue
            if ex_shape == HitboxShapeKind.ELLIPSE:
                out_rect, out_ellipse = _map_ellipse_to_transformed_shape(
                    transform, ex_rect, mapped_rect, scale, rotate=should_rotate_hitboxes
                )
                transformed_extras.append((ex_tag, out_rect))
                transformed_extra_polys.append(None)
                transformed_extra_shapes.append(HitboxShapeKind.ELLIPSE)
                transformed_extra_ellipses.append(out_ellipse)
            elif should_rotate_hitboxes:
                out_rect, out_poly = _map_rect_to_rotated_shape(
                    transform, ex_rect, mapped_rect, scale
                )
                transformed_extras.append((ex_tag, out_rect))
                transformed_extra_polys.append(out_poly)
                transformed_extra_shapes.append(HitboxShapeKind.RECT)
                transformed_extra_ellipses.append(None)
            else:
                ex_cx: float = ex_rect.x() + ex_rect.width() / 2.0
                ex_cy: float = ex_rect.y() + ex_rect.height() / 2.0
                mapped_ex_c: QPointF = transform.map(QPointF(ex_cx, ex_cy))
                final_ex_cx: float = mapped_ex_c.x() - mapped_rect.x()
                final_ex_cy: float = mapped_ex_c.y() - mapped_rect.y()
                out_rect = QRect(
                    int(round(final_ex_cx - ex_rect.width() / 2.0)),
                    int(round(final_ex_cy - ex_rect.height() / 2.0)),
                    ex_rect.width(),
                    ex_rect.height(),
                )
                if scale != 1.0:
                    out_rect = QRect(
                        int(round(out_rect.x() * scale)),
                        int(round(out_rect.y() * scale)),
                        int(round(out_rect.width() * scale)),
                        int(round(out_rect.height() * scale)),
                    )
                transformed_extras.append((ex_tag, out_rect))
                transformed_extra_polys.append(None)
                transformed_extra_shapes.append(HitboxShapeKind.RECT)
                transformed_extra_ellipses.append(None)
        self.entity.current_extra_hitboxes = transformed_extras
        self.entity.current_extra_hitbox_polys = transformed_extra_polys
        self.entity.current_extra_hitbox_shapes = transformed_extra_shapes
        self.entity.current_extra_hitbox_ellipses = transformed_extra_ellipses

        # Item Hold Anchor Extraction and Transformation
        raw_hold: Optional[QPoint] = self.entity.mod_manager.get_frame_hold_point(
            self.entity.state, self.current_frame, anim_override=self.animation_override
        )
        if raw_hold is not None:
            final_hold_pt: QPoint = transform.map(raw_hold)
            final_hx: int = final_hold_pt.x() - mapped_rect.x()
            final_hy: int = final_hold_pt.y() - mapped_rect.y()
            if scale != 1.0:
                self.entity.current_hold_offset = QPoint(
                    int(round(final_hx * scale)),
                    int(round(final_hy * scale)),
                )
            else:
                self.entity.current_hold_offset = QPoint(final_hx, final_hy)
        else:
            self.entity.current_hold_offset = None

        # Calculate New Item Position (Returns float in QGraphicsItem)
        new_x: float = self.entity.x()
        new_y: float = self.entity.y()

        # Step A: Anchor shift compensation (for walk cycle sprite offsets and facing flips)
        if self._last_anchor is not None:
            dx: int = base_final_ax - self._last_anchor.x()
            dy: int = base_final_ay - self._last_anchor.y()
            new_x -= dx * scale
            new_y -= dy * scale
        self._last_anchor = QPoint(base_final_ax, base_final_ay)

        # Step B: Rotation compensation (keeps pivot stationary in scene coordinates)
        if pivot_around_center:
            rot_off_x: float = float(round(final_cx - base_final_cx))
            rot_off_y: float = float(round(final_cy - base_final_cy))
        else:
            final_anchor_pt: QPoint = transform.map(QPoint(ax, ay))
            final_ax: int = final_anchor_pt.x() - mapped_rect.x()
            final_ay: int = final_anchor_pt.y() - mapped_rect.y()
            rot_off_x = float(final_ax - base_final_ax)
            rot_off_y = float(final_ay - base_final_ay)

        new_x += (float(self._last_rot_offset.x()) - rot_off_x) * scale
        new_y += (float(self._last_rot_offset.y()) - rot_off_y) * scale
        self._last_rot_offset = QPoint(int(rot_off_x), int(rot_off_y))

        # Apply Transform and LRU Cache
        if self.entity.facing_left or raw_angle != 0:
            cache_key: _EntityTransforms = (
                frame.cacheKey(), self.entity.facing_left, raw_angle
            )
            cached_frame: Optional[QPixmap] = self._shared_transform_cache.get(cache_key)
            if cached_frame is not None:
                self._shared_transform_cache.move_to_end(cache_key)
                frame = cached_frame
            else:
                frame = frame.transformed(
                    transform, Qt.TransformationMode.SmoothTransformation
                )
                self._shared_transform_cache[cache_key] = frame
                while len(self._shared_transform_cache) > self._MAX_TRANSFORM_CACHE_SIZE:
                    self._shared_transform_cache.popitem(last=False)

        # Apply Position and Pixmap to the Item only when changed
        if abs(new_x - self.entity.x()) > 1e-4 or abs(new_y - self.entity.y()) > 1e-4:
            self.entity.setPos(new_x, new_y)
        if frame.cacheKey() != self.entity.pixmap().cacheKey():
            self.entity.setPixmap(frame)

        held_item: Optional[BaseItem] = getattr(self.entity, "held_item", None)
        if held_item is not None:
            held_item._update_held_position()

        # Notify visual debug overlay if visible
        debug_overlay: Optional[DebugHitboxOverlayItem] = self.entity._debug_overlay
        if debug_overlay is not None and debug_overlay.isVisible():
            debug_overlay.update_overlay()

        if is_attack and advance: self.attack_frame_hit.emit()

        if should_fire_triggers and frame_triggers and self.entity is not None:
            anim_name: str = self.entity.mod_manager.resolve_animation_name(
                self.entity.state, anim_override=self.animation_override
            )
            fired_frame: int = self.current_frame
            for trigger_name in frame_triggers:
                if self.entity is None:
                    break
                self.animation_trigger.emit(trigger_name, anim_name, fired_frame)
                if self.entity is None:
                    continue
                self.entity._on_animation_trigger(trigger_name, anim_name, fired_frame)

        if reached_end and self.entity is not None:
            self._finished_emitted = True
            finished_anim: str = self.entity.mod_manager.resolve_animation_name(
                self.entity.state, anim_override=self.animation_override
            )
            self.animation_finished.emit(finished_anim)
