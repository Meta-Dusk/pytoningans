"""Integration, taskbar edge clamping, obstacle guards, and screen bounds."""
from __future__ import annotations

import math
from typing import TYPE_CHECKING, Sequence

from .base import FluidSolverBase
from .constants import FRAME_TO_SEC, MAX_SPEED, MAX_SPEED_SQ

if TYPE_CHECKING:
    from ...api.fluid import FluidMaterialDTO
    from .constants import RectBounds


def _resolve_single_taskbar(
    px: float,
    py: float,
    vx: float,
    vy: float,
    r: float,
    bounds_w: float,
    bounds_h: float,
    restitution: float,
    rect: RectBounds,
) -> tuple[float, float, float, float]:
    tl, tt, tr, tb = rect
    if tb >= bounds_h - 10.0 and tl - r <= px <= tr + r and py > tt - r:
        return (
            px,
            tt - r,
            vx * 0.96,
            -vy * restitution if vy > 0.0 else vy,
        )
    if tt <= 10.0 and tl - r <= px <= tr + r and py < tb + r:
        return (
            px,
            tb + r,
            vx * 0.96,
            -vy * restitution if vy < 0.0 else vy,
        )
    if tl <= 10.0 and tt - r <= py <= tb + r and px < tr + r:
        return (
            tr + r,
            py,
            -vx * restitution if vx < 0.0 else vx,
            vy * 0.96,
        )
    if tr >= bounds_w - 10.0 and tt - r <= py <= tb + r and px > tl - r:
        return (
            tl - r,
            py,
            -vx * restitution if vx > 0.0 else vx,
            vy * 0.96,
        )
    return px, py, vx, vy


def _resolve_single_obstacle(
    px: float,
    py: float,
    vx: float,
    vy: float,
    r: float,
    restitution: float,
    rect: RectBounds,
) -> tuple[float, float, float, float]:
    ol, ot, or_, ob = rect
    if px <= ol or px >= or_ or py <= ot or py >= ob:
        return px, py, vx, vy
    pen_top: float = py - ot
    pen_bottom: float = ob - py
    pen_left: float = px - ol
    pen_right: float = or_ - px
    min_pen: float = min(pen_top, pen_bottom, pen_left, pen_right)
    if min_pen == pen_top:
        return px, ot - r, vx * 0.96, -vy * restitution if vy > 0.0 else vy
    if min_pen == pen_bottom:
        return px, ob + r, vx * 0.96, -vy * restitution if vy < 0.0 else vy
    if min_pen == pen_left:
        return ol - r, py, -vx * restitution if vx > 0.0 else vx, vy * 0.96
    return or_ + r, py, -vx * restitution if vx < 0.0 else vx, vy * 0.96


def _resolve_screen_bounds(
    px: float,
    py: float,
    vx: float,
    vy: float,
    min_x: float,
    max_x: float,
    min_y: float,
    max_y: float,
    restitution: float,
) -> tuple[float, float, float, float]:
    if px < min_x:
        px = min_x
        if vx < 0.0:
            vx = -vx * restitution
    elif px > max_x:
        px = max_x
        if vx > 0.0:
            vx = -vx * restitution

    if py < min_y:
        py = min_y
        if vy < 0.0:
            vy = -vy * restitution
    elif py > max_y:
        py = max_y
        if vy > 0.0:
            vy = -vy * restitution
        vx *= 0.97
    return px, py, vx, vy


class BoundaryCollisionMixin(FluidSolverBase):
    """Integrates particle positions and resolves taskbars, windows, and screen walls."""

    def _integrate_and_collide(
        self,
        n: int,
        dt: float,
        bounds_w: float,
        bounds_h: float,
        r: float,
        obstacle_rects: Sequence[RectBounds],
        taskbar_rects: Sequence[RectBounds],
    ) -> RectBounds:
        slots: list[int] = self.type_slots
        xs: list[float] = self.xs
        ys: list[float] = self.ys
        vxs: list[float] = self.vxs
        vys: list[float] = self.vys
        mats: list[FluidMaterialDTO] = self._materials
        first_slot: int = slots[0] if slots else self._active_slot
        is_single_type: bool = all(s == first_slot for s in slots)
        time_scale: float = dt * FRAME_TO_SEC
        grav_tab: list[float] = [float(m.gravity) * dt for m in mats]
        damp_tab: list[float] = [float(m.damping) ** time_scale for m in mats]
        rest_tab: list[float] = [
            max(0.0, min(0.95, float(m.restitution))) for m in mats
        ]
        s_grav_dy: float = grav_tab[first_slot]
        s_damp: float = damp_tab[first_slot]
        s_rest: float = rest_tab[first_slot]
        min_x: float = r
        max_x: float = max(r, bounds_w - r)
        min_y: float = r
        max_y: float = max(r, bounds_h - r)
        sqrt_fn = math.sqrt
        has_taskbars: bool = bool(taskbar_rects)
        has_obstacles: bool = bool(obstacle_rects)

        bb_l: float = float("inf")
        bb_t: float = float("inf")
        bb_r: float = float("-inf")
        bb_b: float = float("-inf")

        for i in range(n):
            if is_single_type:
                grav_dy = s_grav_dy
                damp = s_damp
                restitution = s_rest
            else:
                ti: int = slots[i]
                grav_dy = grav_tab[ti]
                damp = damp_tab[ti]
                restitution = rest_tab[ti]

            vx: float = vxs[i] * damp
            vy: float = (vys[i] + grav_dy) * damp

            spd2: float = vx * vx + vy * vy
            if spd2 > MAX_SPEED_SQ:
                scale: float = MAX_SPEED / sqrt_fn(spd2)
                vx *= scale
                vy *= scale

            px: float = xs[i] + vx * dt
            py: float = ys[i] + vy * dt

            if has_taskbars:
                for rect in taskbar_rects:
                    px, py, vx, vy = _resolve_single_taskbar(
                        px, py, vx, vy, r, bounds_w, bounds_h, restitution, rect
                    )
            if has_obstacles:
                for rect in obstacle_rects:
                    px, py, vx, vy = _resolve_single_obstacle(
                        px, py, vx, vy, r, restitution, rect
                    )
            if px < min_x:
                px = min_x
                if vx < 0.0:
                    vx = -vx * restitution
            elif px > max_x:
                px = max_x
                if vx > 0.0:
                    vx = -vx * restitution

            if py < min_y:
                py = min_y
                if vy < 0.0:
                    vy = -vy * restitution
            elif py > max_y:
                py = max_y
                if vy > 0.0:
                    vy = -vy * restitution
                vx *= 0.97

            xs[i] = px
            ys[i] = py
            vxs[i] = vx
            vys[i] = vy

            if px < bb_l:
                bb_l = px
            if px > bb_r:
                bb_r = px
            if py < bb_t:
                bb_t = py
            if py > bb_b:
                bb_b = py

        return bb_l, bb_t, bb_r, bb_b
