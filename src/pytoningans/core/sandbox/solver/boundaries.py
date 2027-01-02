"""Integration, static-solid pinning, taskbar edge clamping, and screen bounds."""
from __future__ import annotations

import math
from typing import TYPE_CHECKING, Sequence

from .base import SandboxSolverBase
from .constants import (
    FRAME_TO_SEC,
    MAX_SPEED,
    MAX_SPEED_SQ,
    PHASE_GAS,
    PHASE_LIQUID,
    PHASE_POWDER,
    PHASE_SOLID,
    phase_to_int,
)

if TYPE_CHECKING:
    from ...api.sandbox import SandboxMaterialDTO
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
    tang_keep: float,
    rect: RectBounds,
) -> tuple[float, float, float, float]:
    tl, tt, tr, tb = rect
    if tb >= bounds_h - 10.0 and tl - r <= px <= tr + r and py > tt - r:
        return (
            px,
            tt - r,
            vx * tang_keep,
            -vy * restitution if vy > 0.0 else vy,
        )
    if tt <= 10.0 and tl - r <= px <= tr + r and py < tb + r:
        return (
            px,
            tb + r,
            vx * tang_keep,
            -vy * restitution if vy < 0.0 else vy,
        )
    if tl <= 10.0 and tt - r <= py <= tb + r and px < tr + r:
        return (
            tr + r,
            py,
            -vx * restitution if vx < 0.0 else vx,
            vy * tang_keep,
        )
    if tr >= bounds_w - 10.0 and tt - r <= py <= tb + r and px > tl - r:
        return (
            tl - r,
            py,
            -vx * restitution if vx > 0.0 else vx,
            vy * tang_keep,
        )
    return px, py, vx, vy


def _resolve_single_obstacle(
    px: float,
    py: float,
    vx: float,
    vy: float,
    r: float,
    restitution: float,
    tang_keep: float,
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
        return px, ot - r, vx * tang_keep, -vy * restitution if vy > 0.0 else vy
    if min_pen == pen_bottom:
        return px, ob + r, vx * tang_keep, -vy * restitution if vy < 0.0 else vy
    if min_pen == pen_left:
        return ol - r, py, -vx * restitution if vx > 0.0 else vx, vy * tang_keep
    return or_ + r, py, -vx * restitution if vx < 0.0 else vx, vy * tang_keep


def _project_from_solid_neighbors(
    idx: int,
    prev_x: float,
    prev_y: float,
    px: float,
    py: float,
    vx: float,
    vy: float,
    min_d: float,
    tang_keep: float,
    restitution: float,
    xs: list[float],
    ys: list[float],
    slots: list[int],
    ph_tab: list[int],
    cols: int,
    rows: int,
    inv_cs: float,
    head: list[int],
    pnext: list[int],
) -> tuple[float, float, float, float]:
    """Prevents mobile particles from tunneling through thin drawn `SOLID` barriers."""
    if cols <= 0 or rows <= 0:
        return px, py, vx, vy
    min_d2: float = min_d * min_d
    max_cx: int = cols - 1
    max_cy: int = rows - 1
    cx: int = int(px * inv_cs)
    cx = 0 if cx < 0 else (max_cx if cx > max_cx else cx)
    cy: int = int(py * inv_cs)
    cy = 0 if cy < 0 else (max_cy if cy > max_cy else cy)
    x0: int = cx - 1 if cx > 0 else 0
    x1: int = cx + 1 if cx < max_cx else max_cx
    y0: int = cy - 1 if cy > 0 else 0
    y1: int = cy + 1 if cy < max_cy else max_cy

    for ny_c in range(y0, y1 + 1):
        row_off: int = ny_c * cols
        for nx_c in range(x0, x1 + 1):
            j: int = head[row_off + nx_c]
            while j != -1:
                if j != idx and ph_tab[slots[j]] == PHASE_SOLID:
                    sx: float = xs[j]
                    sy: float = ys[j]
                    dx: float = px - sx
                    dy: float = py - sy
                    d2: float = dx * dx + dy * dy
                    if d2 < min_d2:
                        if d2 < 1e-6:
                            nx_s: float = 0.0
                            ny_s: float = -1.0 if prev_y <= sy else 1.0
                            dist: float = 0.0
                        else:
                            dist = math.sqrt(d2)
                            inv_d: float = 1.0 / dist
                            nx_s = dx * inv_d
                            ny_s = dy * inv_d
                        # Keep particle on the side it came from so thin walls never eject through
                        if (prev_x - sx) * nx_s + (prev_y - sy) * ny_s < 0.0:
                            nx_s = -nx_s
                            ny_s = -ny_s
                            push: float = min_d + dist
                        else:
                            push = min_d - dist
                        px += nx_s * push
                        py += ny_s * push
                        vn: float = vx * nx_s + vy * ny_s
                        if vn < 0.0:
                            tx_s: float = -ny_s
                            ty_s: float = nx_s
                            vt: float = (vx * tx_s + vy * ty_s) * tang_keep
                            vn_out: float = -vn * restitution * 0.5
                            vx = tx_s * vt + nx_s * vn_out
                            vy = ty_s * vt + ny_s * vn_out
                j = pnext[j]
    return px, py, vx, vy


class BoundaryCollisionMixin(SandboxSolverBase):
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
        dens: list[float] = self.densities
        mats: list[SandboxMaterialDTO] = self._materials
        first_slot: int = slots[0] if slots else self._active_slot
        is_single_type: bool = all(s == first_slot for s in slots)
        time_scale: float = dt * FRAME_TO_SEC
        grav_tab: list[float] = [float(m.gravity) * dt for m in mats]
        damp_tab: list[float] = [float(m.damping) ** time_scale for m in mats]
        rest_tab: list[float] = [
            max(0.0, min(0.95, float(m.restitution))) for m in mats
        ]
        ph_tab: list[int] = [phase_to_int(m.phase) for m in mats]
        tang_tab: list[float] = [
            1.0 - min(0.82, max(0.0, float(m.friction)) * 0.85)
            if phase_to_int(m.phase) == PHASE_POWDER
            else 0.96
            for m in mats
        ]
        s_grav_dy: float = grav_tab[first_slot]
        s_damp: float = damp_tab[first_slot]
        s_rest: float = rest_tab[first_slot]
        s_phase: int = ph_tab[first_slot]
        s_tang: float = tang_tab[first_slot]
        min_x: float = r
        max_x: float = max(r, bounds_w - r)
        min_y: float = r
        max_y: float = max(r, bounds_h - r)
        sqrt_fn = math.sqrt
        sin_fn = math.sin
        has_taskbars: bool = bool(taskbar_rects)
        has_obstacles: bool = bool(obstacle_rects)
        has_solids: bool = (
            not is_single_type
            and any(ph_tab[s] == PHASE_SOLID for s in slots)
        )
        solid_min_d: float = max(r * 1.65, 10.5)
        inv_cs: float = 1.0 / self._cell_size if self._cell_size > 0.0 else 0.0
        g_cols: int = self._grid_cols
        g_rows: int = self._grid_rows
        g_head: list[int] = self._cell_head
        g_next: list[int] = self._particle_next

        bb_l: float = float("inf")
        bb_t: float = float("inf")
        bb_r: float = float("-inf")
        bb_b: float = float("-inf")

        for i in range(n):
            if is_single_type:
                phase = s_phase
                grav_dy = s_grav_dy
                damp = s_damp
                restitution = s_rest
                tang_keep = s_tang
            else:
                ti: int = slots[i]
                phase = ph_tab[ti]
                grav_dy = grav_tab[ti]
                damp = damp_tab[ti]
                restitution = rest_tab[ti]
                tang_keep = tang_tab[ti]

            if phase == PHASE_SOLID:
                vxs[i] = 0.0
                vys[i] = 0.0
                spx: float = xs[i]
                spy: float = ys[i]
                if spx < bb_l:
                    bb_l = spx
                if spx > bb_r:
                    bb_r = spx
                if spy < bb_t:
                    bb_t = spy
                if spy > bb_b:
                    bb_b = spy
                continue

            vx: float = vxs[i] * damp
            vy: float = (vys[i] + grav_dy) * damp
            if phase == PHASE_GAS:
                vx += sin_fn(float(i) * 2.13 + ys[i] * 0.075) * 42.0 * dt
            elif phase == PHASE_POWDER and i < len(dens) and dens[i] > 2.2 and abs(vx) < 22.0:
                vx *= 0.82

            spd2: float = vx * vx + vy * vy
            if spd2 > MAX_SPEED_SQ:
                scale: float = MAX_SPEED / sqrt_fn(spd2)
                vx *= scale
                vy *= scale

            prev_x: float = xs[i]
            prev_y: float = ys[i]
            px: float = prev_x + vx * dt
            py: float = prev_y + vy * dt

            if has_solids:
                px, py, vx, vy = _project_from_solid_neighbors(
                    i, prev_x, prev_y, px, py, vx, vy,
                    solid_min_d, tang_keep, restitution,
                    xs, ys, slots, ph_tab, g_cols, g_rows, inv_cs, g_head, g_next,
                )

            if has_taskbars:
                for rect in taskbar_rects:
                    px, py, vx, vy = _resolve_single_taskbar(
                        px, py, vx, vy, r, bounds_w, bounds_h, restitution, tang_keep, rect
                    )
            if has_obstacles:
                for rect in obstacle_rects:
                    px, py, vx, vy = _resolve_single_obstacle(
                        px, py, vx, vy, r, restitution, tang_keep, rect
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
                if phase == PHASE_GAS:
                    vy = 0.0
                    vx *= 0.94
                elif vy < 0.0:
                    vy = -vy * restitution
            elif py > max_y:
                py = max_y
                if vy > 0.0:
                    vy = -vy * restitution
                vx *= tang_keep if phase != PHASE_LIQUID else 0.97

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
