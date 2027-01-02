"""Screen geometry, rising taskbar push, and desktop window motion mixin."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from ..constants import EntityState
from ..entity.physics.helpers import get_body_hitboxes_local
from ..settings import SettingsManager
from .base import WorldOverlayBase
from .win32_overlay import compute_overlay_geometry

if TYPE_CHECKING:
    from PySide6.QtCore import QRect
    from ..entity import BaseEntity
    from ..window_tracker import TrackedWindow

__all__ = ["WorldTaskbarMixin"]


def _is_taskbar_pushable(obj: BaseEntity) -> bool:
    return (
        not obj.is_dragged and
        obj.is_physics_enabled and
        obj.locks.physics and
        not getattr(obj, "is_dead", False) and
        not getattr(obj, "is_held", False)
    )


def _find_push_target_y(
    obj: BaseEntity,
    new_floor_y: float,
    horizontal_bounds: Optional[tuple[float, float]],
) -> Optional[float]:
    overlapping_hbs: list[QRect] = []
    for hb in get_body_hitboxes_local(obj):
        hb_left: float = obj.x() + hb.x()
        hb_right: float = hb_left + hb.width()
        if horizontal_bounds is not None and (
            hb_right <= horizontal_bounds[0] or hb_left >= horizontal_bounds[1]
        ):
            continue
        overlapping_hbs.append(hb)
    if not overlapping_hbs:
        return None

    can_fly: bool = obj.mod_manager.can_fly if obj.mod_manager is not None else False
    min_target_y: Optional[float] = None
    for hb in overlapping_hbs:
        hb_bottom: float = obj.y() + hb.y() + hb.height()
        if can_fly and hb_bottom <= new_floor_y:
            continue
        if hb_bottom >= new_floor_y - 4.0:
            cand_y: float = float(new_floor_y - hb.y() - hb.height())
            min_target_y = (
                cand_y if min_target_y is None else min(min_target_y, cand_y)
            )
    return min_target_y


def _push_single_body_for_taskbar(
    obj: BaseEntity,
    new_floor_y: float,
    kick: float,
    horizontal_bounds: Optional[tuple[float, float]],
) -> None:
    if not _is_taskbar_pushable(obj):
        return
    min_target_y: Optional[float] = _find_push_target_y(
        obj, new_floor_y, horizontal_bounds
    )
    if min_target_y is None:
        return
    if obj.y() > min_target_y:
        obj.setPos(obj.x(), min_target_y)
    obj.velocity_y = min(obj.velocity_y, -kick)
    obj._clear_target_pos()
    if obj.physics_sys is not None:
        if obj.physics_sys.is_climbing:
            obj.physics_sys.stop_climb()
        obj.physics_sys.is_grounded = False
        obj.physics_sys._ground_state_initialized = True
    if (
        obj.anim_sys is not None and
        obj.mod_manager is not None and
        obj.mod_manager.entity_type == "entity"
    ):
        obj.anim_sys.set_state(EntityState.JUMPING)


class WorldTaskbarMixin(WorldOverlayBase):
    """Handles screen bounds syncing, taskbar pushes, and moving desktop windows."""

    def _apply_screen_geometry(self) -> None:
        old_height: int = self._last_scene_height
        overlay_geom: QRect = compute_overlay_geometry(self.target_screen)
        self.scene.setSceneRect(0, 0, overlay_geom.width(), overlay_geom.height())
        self.capture_item.setRect(0, 0, overlay_geom.width(), overlay_geom.height())
        if self._batched_field_item is not None:
            self._batched_field_item.set_bounds(
                overlay_geom.width(), overlay_geom.height()
            )
        if self._sandbox is not None:
            self._sandbox.set_bounds(overlay_geom.width(), overlay_geom.height())
        self._overlay().setGeometry(overlay_geom)
        self._last_scene_height = overlay_geom.height()
        if (
            old_height > 0 and
            overlay_geom.height() < old_height - 2 and
            SettingsManager.get().settings.enable_taskbar_physics
        ):
            self.apply_taskbar_push(
                float(overlay_geom.height()),
                float(old_height - overlay_geom.height()),
                16,
            )

    def apply_taskbar_push(
        self,
        new_floor_y: float,
        rise_px: float,
        dt_ms: int,
        horizontal_bounds: Optional[tuple[float, float]] = None,
    ) -> None:
        """Lifts grounded/overlapping entities upward and applies an upward velocity kick."""
        dt_scale: float = max(1.0, dt_ms / 16.0)
        kick: float = min(18.0, max(5.5, (rise_px / dt_scale) * 1.4))

        if self._sandbox is not None:
            self._sandbox.push_from_rising_floor(
                new_floor_y, rise_px, horizontal_bounds=horizontal_bounds
            )
        for obj in (*self.active_entities, *self.active_items, *self.active_structures):
            _push_single_body_for_taskbar(obj, new_floor_y, kick, horizontal_bounds)

    def update_taskbar_rects(self, rects: list[QRect], dt_ms: int) -> None:
        """Updates raised taskbar bounds and pushes entities upward when the bar rises."""
        self.active_taskbar_rects = rects
        scene_bottom: int = int(self.scene.sceneRect().bottom())
        bottom_bars: list[QRect] = [
            r for r in rects if r.bottom() >= scene_bottom - 8 and r.height() >= 4
        ]
        curr_top: Optional[int] = min((r.top() for r in bottom_bars), default=None)
        if curr_top is None:
            self._prev_taskbar_top = None
            return

        prev_top: int = (
            self._prev_taskbar_top
            if self._prev_taskbar_top is not None
            else scene_bottom
        )
        rise_px: int = max(0, prev_top - curr_top)
        self._prev_taskbar_top = curr_top
        if rise_px > 0:
            min_left: float = float(min(r.left() for r in bottom_bars))
            max_right: float = float(max(r.right() for r in bottom_bars))
            self.apply_taskbar_push(
                float(curr_top),
                float(rise_px),
                dt_ms,
                horizontal_bounds=(min_left, max_right),
            )

    def _carry_entities_on_window(
        self,
        win_rect: QRect,
        lr: QRect,
        actual_dx: int,
        actual_dy: int,
    ) -> None:
        for entity in self.active_entities:
            if entity.physics_sys is None:
                continue
            current_platform_rect: Optional[QRect] = (
                entity.physics_sys.current_platform_rect
            )
            if current_platform_rect is None:
                continue
            if (
                current_platform_rect is win_rect or
                current_platform_rect is lr or
                current_platform_rect == win_rect
            ):
                entity.setPos(entity.x() + actual_dx, entity.y() + actual_dy)

    def move_window(self, win_rect: QRect, dx: int, dy: int) -> bool:
        """
        Moves the desktop window associated with win_rect by (dx, dy).
        Updates local collision rects immediately and carries any entities standing on it.
        """
        if self.entity_manager.window_tracker is None:
            return False

        target_entry: Optional[tuple[TrackedWindow, QRect]] = None
        for tw, lr in self.active_windows:
            if lr is win_rect or lr == win_rect or lr.intersects(win_rect):
                target_entry = (tw, lr)
                break
        if target_entry is None:
            return False

        tw, lr = target_entry
        move_res = self.entity_manager.window_tracker.move_window(tw.hwnd, dx, dy)
        if not (move_res.success and (move_res.dx != 0 or move_res.dy != 0)):
            return False

        actual_dx, actual_dy = move_res.dx, move_res.dy
        win_rect_updated: bool = False
        for entry_tw, entry_lr in self.active_windows:
            if entry_tw.hwnd == tw.hwnd:
                entry_lr.translate(actual_dx, actual_dy)
                if entry_lr is win_rect:
                    win_rect_updated = True
        if not win_rect_updated:
            win_rect.translate(actual_dx, actual_dy)

        self._carry_entities_on_window(win_rect, lr, actual_dx, actual_dy)
        return True
