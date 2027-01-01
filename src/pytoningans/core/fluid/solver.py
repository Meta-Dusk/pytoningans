"""Pure-Python 2D 3-rule SPH fluid solver with static boundary particles."""
from __future__ import annotations

import math, random
from typing import TYPE_CHECKING, Optional, Sequence

from PySide6.QtCore import QRectF

from ..api.fluid import (
    FLUID_PRESETS,
    FluidMaterialDTO,
    FluidPresetId,
    FluidSampleDTO,
)
from ..entity.physics.helpers import get_compound_body_bounds

if TYPE_CHECKING:
    from ..entity import BaseEntity


_MAX_SPEED: float = 1150.0
_MAX_SPEED_SQ: float = _MAX_SPEED * _MAX_SPEED
_FRAME_TO_SEC: float = 62.5
_SEC_TO_FRAME: float = 1.0 / _FRAME_TO_SEC
_WALL_BASE_DENSITY: float = 9.0
_REST_DENSITY: float = 3.0
_MAX_WALL_PARTICLES: int = 1200


class FluidSolver:
    """
    Compact flat-list 2D 3-rule SPH fluid solver (inspired by Yusuke Endoh /
    a3kino's ASCII Fluid) using:
      1. Local density accumulation (with high preset density on static wall particles).
      2. Density-based pressure repulsion & low-density cohesion.
      3. Viscosity blending (fluid-fluid smoothing & boundary drag).

    Desktop windows and solid structures are sampled as cached static boundary
    particles inside the same flat spatial hash grid, while edge taskbars apply
    directional edge-clamping so fluid can never tunnel behind the taskbar.
    """

    def __init__(
        self,
        *,
        material: Optional[FluidMaterialDTO] = None,
        max_particles: int = 1000,
    ) -> None:
        self.xs: list[float] = []
        self.ys: list[float] = []
        self.vxs: list[float] = []
        self.vys: list[float] = []
        self.densities: list[float] = []
        self.material: FluidMaterialDTO = (
            material if material is not None else FLUID_PRESETS[FluidPresetId.WATER]
        )
        self.max_particles: int = max(1, int(max_particles))
        self._recycle_cursor: int = 0

        # Cached static boundary particles sampled along obstacle perimeters
        self._wall_xs: list[float] = []
        self._wall_ys: list[float] = []
        self._wall_cache_key: Optional[tuple[tuple[int, int, int, int], ...]] = None
        self._wall_step_key: int = 0

        # Flat spatial hash grid buffers (reused across ticks)
        self._cell_head: list[int] = []
        self._particle_next: list[int] = []
        self._used_cells: list[int] = []
        self._grid_cols: int = 0
        self._grid_rows: int = 0
        self._cell_size: float = 20.0
        self._last_active_bounds: Optional[QRectF] = None

    @property
    def count(self) -> int:
        return len(self.xs)

    @property
    def wall_particle_count(self) -> int:
        return len(self._wall_xs)

    @property
    def active_bounds(self) -> Optional[QRectF]:
        return self._last_active_bounds

    def clear(self) -> None:
        self.xs.clear()
        self.ys.clear()
        self.vxs.clear()
        self.vys.clear()
        self.densities.clear()
        self._recycle_cursor = 0
        self._clear_grid()
        self._last_active_bounds = None

    def set_max_particles(self, value: int) -> None:
        self.max_particles = max(1, int(value))
        if len(self.xs) > self.max_particles:
            del self.xs[self.max_particles :]
            del self.ys[self.max_particles :]
            del self.vxs[self.max_particles :]
            del self.vys[self.max_particles :]
            del self.densities[self.max_particles :]
        if self._recycle_cursor >= len(self.xs):
            self._recycle_cursor = 0

    def _clear_grid(self) -> None:
        head: list[int] = self._cell_head
        used: list[int] = self._used_cells
        if used:
            for cell_idx in used:
                head[cell_idx] = -1
            used.clear()

    def _sync_wall_particles(
        self,
        rects: Sequence[tuple[float, float, float, float]],
        wall_step: float,
    ) -> None:
        step_i: int = max(8, int(round(wall_step)))
        key: tuple[tuple[int, int, int, int], ...] = tuple(
            (int(round(ol)), int(round(ot)), int(round(or_)), int(round(ob)))
            for ol, ot, or_, ob in rects
            if or_ > ol and ob > ot
        )
        if key == self._wall_cache_key and step_i == self._wall_step_key:
            return
        self._wall_cache_key = key
        self._wall_step_key = step_i

        wxs: list[float] = []
        wys: list[float] = []
        if not key:
            self._wall_xs = wxs
            self._wall_ys = wys
            return

        total_perim: float = sum(
            2.0 * ((or_ - ol) + (ob - ot)) for ol, ot, or_, ob in key
        )
        step: float = float(step_i)
        if total_perim / step > _MAX_WALL_PARTICLES:
            step = total_perim / float(_MAX_WALL_PARTICLES)

        for ol, ot, or_, ob in key:
            fl: float = float(ol)
            ft: float = float(ot)
            fr: float = float(or_)
            fb: float = float(ob)
            nx_count: int = max(1, int(round((fr - fl) / step)))
            ny_count: int = max(1, int(round((fb - ft) / step)))
            dx: float = (fr - fl) / float(nx_count)
            dy: float = (fb - ft) / float(ny_count)

            for k in range(nx_count + 1):
                px: float = fl + k * dx
                wxs.append(px)
                wys.append(ft)
                wxs.append(px)
                wys.append(fb)
            for k in range(1, ny_count):
                py: float = ft + k * dy
                wxs.append(fl)
                wys.append(py)
                wxs.append(fr)
                wys.append(py)

        self._wall_xs = wxs
        self._wall_ys = wys

    def _rebuild_grid(self, bounds_w: float, bounds_h: float, cell_size: float) -> None:
        self._clear_grid()
        self._cell_size = cell_size
        cols: int = max(1, int(math.ceil(max(1.0, bounds_w) / cell_size)) + 2)
        rows: int = max(1, int(math.ceil(max(1.0, bounds_h) / cell_size)) + 2)
        needed: int = cols * rows
        if (
            cols != self._grid_cols or
            rows != self._grid_rows or
            len(self._cell_head) < needed
        ):
            self._grid_cols = cols
            self._grid_rows = rows
            self._cell_head = [-1] * needed
            self._used_cells.clear()

        n_fluid: int = len(self.xs)
        n_wall: int = len(self._wall_xs)
        total: int = n_fluid + n_wall
        if len(self._particle_next) < total:
            self._particle_next.extend([-1] * (total - len(self._particle_next)))

        inv_cs: float = 1.0 / cell_size
        head: list[int] = self._cell_head
        pnext: list[int] = self._particle_next
        used: list[int] = self._used_cells
        max_cx: int = cols - 1
        max_cy: int = rows - 1

        xs: list[float] = self.xs
        ys: list[float] = self.ys
        for i in range(n_fluid):
            cx: int = int(xs[i] * inv_cs)
            cy: int = int(ys[i] * inv_cs)
            if cx < 0:
                cx = 0
            elif cx > max_cx:
                cx = max_cx
            if cy < 0:
                cy = 0
            elif cy > max_cy:
                cy = max_cy
            cell_idx: int = cy * cols + cx
            prev: int = head[cell_idx]
            if prev == -1:
                used.append(cell_idx)
            pnext[i] = prev
            head[cell_idx] = i

        wxs: list[float] = self._wall_xs
        wys: list[float] = self._wall_ys
        for wi in range(n_wall):
            cx = int(wxs[wi] * inv_cs)
            cy = int(wys[wi] * inv_cs)
            if cx < 0:
                cx = 0
            elif cx > max_cx:
                cx = max_cx
            if cy < 0:
                cy = 0
            elif cy > max_cy:
                cy = max_cy
            cell_idx = cy * cols + cx
            prev = head[cell_idx]
            if prev == -1:
                used.append(cell_idx)
            node_idx: int = n_fluid + wi
            pnext[node_idx] = prev
            head[cell_idx] = node_idx

    def _swap_remove(self, idx: int) -> None:
        last: int = len(self.xs) - 1
        if idx != last:
            self.xs[idx] = self.xs[last]
            self.ys[idx] = self.ys[last]
            self.vxs[idx] = self.vxs[last]
            self.vys[idx] = self.vys[last]
            if idx < len(self.densities) and last < len(self.densities):
                self.densities[idx] = self.densities[last]
        self.xs.pop()
        self.ys.pop()
        self.vxs.pop()
        self.vys.pop()
        if self.densities:
            self.densities.pop()
        if self._recycle_cursor >= len(self.xs):
            self._recycle_cursor = 0

    def spawn_particle(
        self,
        x: float,
        y: float,
        vx: float = 0.0,
        vy: float = 0.0,
        *,
        recycle: bool = False,
    ) -> bool:
        n: int = len(self.xs)
        if n >= self.max_particles:
            if not recycle or n == 0:
                return False
            idx: int = self._recycle_cursor % n
            self.xs[idx] = float(x)
            self.ys[idx] = float(y)
            self.vxs[idx] = float(vx)
            self.vys[idx] = float(vy)
            if idx < len(self.densities):
                self.densities[idx] = 1.0
            self._recycle_cursor = (idx + 1) % n
            return True
        self.xs.append(float(x))
        self.ys.append(float(y))
        self.vxs.append(float(vx))
        self.vys.append(float(vy))
        self.densities.append(1.0)
        return True

    def spawn_burst(
        self,
        x: float,
        y: float,
        count: int = 24,
        *,
        radius: float = 28.0,
        vx: float = 0.0,
        vy: float = 0.0,
        speed_spread: float = 90.0,
        recycle: bool = False,
    ) -> int:
        spawned: int = 0
        rad: float = max(0.0, float(radius))
        spread: float = max(0.0, float(speed_spread))
        for _ in range(max(0, int(count))):
            ang: float = random.uniform(0.0, math.tau)
            dist: float = math.sqrt(random.random()) * rad
            px: float = x + math.cos(ang) * dist
            py: float = y + math.sin(ang) * dist
            spd: float = random.uniform(0.0, spread)
            sang: float = random.uniform(0.0, math.tau)
            if self.spawn_particle(
                px, py,
                vx + math.cos(sang) * spd,
                vy + math.sin(sang) * spd,
                recycle=recycle,
            ):
                spawned += 1
            elif not recycle:
                break
        return spawned

    def drain_circle(self, x: float, y: float, radius: float) -> int:
        if not self.xs or radius <= 0.0:
            return 0
        r2: float = radius * radius
        removed: int = 0
        xs = self.xs
        ys = self.ys
        i: int = len(xs) - 1
        while i >= 0:
            dx: float = xs[i] - x
            dy: float = ys[i] - y
            if dx * dx + dy * dy <= r2:
                self._swap_remove(i)
                removed += 1
            i -= 1
        if not xs:
            self._last_active_bounds = None
        return removed

    def apply_radial_impulse(
        self,
        x: float,
        y: float,
        radius: float,
        strength: float,
        *,
        swirl: float = 0.0,
    ) -> int:
        n: int = len(self.xs)
        if n == 0 or radius <= 0.0:
            return 0
        r2: float = radius * radius
        inv_r: float = 1.0 / radius
        affected: int = 0
        xs: list[float] = self.xs
        ys: list[float] = self.ys
        vxs: list[float] = self.vxs
        vys: list[float] = self.vys
        for i in range(n):
            dx: float = xs[i] - x
            dy: float = ys[i] - y
            d2: float = dx * dx + dy * dy
            if d2 >= r2:
                continue
            d: float = math.sqrt(d2) if d2 > 1e-6 else 1.0
            nx: float = dx / d if d2 > 1e-6 else 1.0
            ny: float = dy / d if d2 > 1e-6 else 0.0
            falloff: float = 1.0 - (d * inv_r)
            vxs[i] += (nx * strength - ny * swirl) * falloff
            vys[i] += (ny * strength + nx * swirl) * falloff
            affected += 1
        return affected

    def push_from_rising_floor(
        self,
        new_floor_y: float,
        rise_px: float,
        *,
        horizontal_bounds: Optional[tuple[float, float]] = None,
    ) -> int:
        """Lifts fluid particles upward when an auto-hide taskbar rises."""
        n: int = len(self.xs)
        if n == 0:
            return 0
        r: float = max(3.0, float(self.material.particle_radius))
        target_y: float = float(new_floor_y) - r
        kick: float = min(460.0, max(120.0, float(rise_px) * 14.0))
        lifted: int = 0
        xs: list[float] = self.xs
        ys: list[float] = self.ys
        vys: list[float] = self.vys
        for i in range(n):
            px: float = xs[i]
            if horizontal_bounds is not None and (
                px < horizontal_bounds[0] - r or px > horizontal_bounds[1] + r
            ):
                continue
            if ys[i] > target_y:
                ys[i] = target_y
                if vys[i] > -kick:
                    vys[i] = -kick
                lifted += 1
        return lifted

    def sample_at(self, x: float, y: float, radius: float = 40.0) -> FluidSampleDTO:
        n: int = len(self.xs)
        if n == 0 or radius <= 0.0:
            return FluidSampleDTO(count=0, vx=0.0, vy=0.0, density=0.0)
        r2: float = radius * radius
        xs: list[float] = self.xs
        ys: list[float] = self.ys
        vxs: list[float] = self.vxs
        vys: list[float] = self.vys
        count: int = 0
        sum_vx: float = 0.0
        sum_vy: float = 0.0
        for i in range(n):
            dx: float = xs[i] - x
            dy: float = ys[i] - y
            if dx * dx + dy * dy <= r2:
                count += 1
                sum_vx += vxs[i]
                sum_vy += vys[i]
        if count == 0:
            return FluidSampleDTO(count=0, vx=0.0, vy=0.0, density=0.0)
        pr: float = max(3.0, self.material.particle_radius)
        capacity: float = max(1.0, (math.pi * r2) / (pr * pr * 3.2))
        return FluidSampleDTO(
            count=count,
            vx=sum_vx / count,
            vy=sum_vy / count,
            density=min(1.0, count / capacity),
        )

    def _compute_densities(self, n: int, h2: float, inv_h: float) -> None:
        if len(self.densities) < n:
            self.densities.extend([1.0] * (n - len(self.densities)))
        dens: list[float] = self.densities
        for i in range(n):
            dens[i] = 1.0

        xs: list[float] = self.xs
        ys: list[float] = self.ys
        wxs: list[float] = self._wall_xs
        wys: list[float] = self._wall_ys
        cols: int = self._grid_cols
        max_cx: int = cols - 1
        max_cy: int = self._grid_rows - 1
        head: list[int] = self._cell_head
        pnext: list[int] = self._particle_next
        inv_cs: float = 1.0 / self._cell_size

        for i in range(n):
            xi: float = xs[i]
            yi: float = ys[i]
            cx: int = max(0, min(max_cx, int(xi * inv_cs)))
            cy: int = max(0, min(max_cy, int(yi * inv_cs)))
            x0: int = cx - 1 if cx > 0 else 0
            x1: int = cx + 1 if cx < max_cx else max_cx
            y0: int = cy - 1 if cy > 0 else 0
            y1: int = cy + 1 if cy < max_cy else max_cy

            for ny_cell in range(y0, y1 + 1):
                row_off: int = ny_cell * cols
                for nx_cell in range(x0, x1 + 1):
                    j: int = head[row_off + nx_cell]
                    while j != -1:
                        if j < n:
                            if j > i:
                                dx: float = xs[j] - xi
                                dy: float = ys[j] - yi
                                d2: float = dx * dx + dy * dy
                                if d2 < h2:
                                    q: float = 1.0 - math.sqrt(d2) * inv_h
                                    w: float = q * q
                                    dens[i] += w
                                    dens[j] += w
                        else:
                            wi: int = j - n
                            dx = wxs[wi] - xi
                            dy = wys[wi] - yi
                            d2 = dx * dx + dy * dy
                            if d2 < h2:
                                q = 1.0 - math.sqrt(d2) * inv_h
                                dens[i] += q * q * 1.5
                        j = pnext[j]

    def _apply_sph_forces(
        self, n: int, h2: float, inv_h: float, dt: float
    ) -> None:
        mat: FluidMaterialDTO = self.material
        xs = self.xs
        ys = self.ys
        vxs = self.vxs
        vys = self.vys
        dens = self.densities
        wxs = self._wall_xs
        wys = self._wall_ys
        cols: int = self._grid_cols
        max_cx: int = cols - 1
        max_cy: int = self._grid_rows - 1
        head = self._cell_head
        pnext = self._particle_next
        inv_cs: float = 1.0 / self._cell_size

        pressure_k: float = float(mat.pressure) * 6.5 * dt
        wall_pressure_k: float = max(float(mat.pressure), 140.0) * 5.2 * dt
        cohesion_k: float = float(mat.cohesion) * 5.0 * dt
        visc_k: float = float(mat.viscosity) * 0.45
        wall_visc_k: float = max(0.04, float(mat.viscosity) * 0.35)

        for i in range(n):
            xi: float = xs[i]
            yi: float = ys[i]
            di: float = dens[i]
            cx: int = max(0, min(max_cx, int(xi * inv_cs)))
            cy: int = max(0, min(max_cy, int(yi * inv_cs)))
            x0: int = cx - 1 if cx > 0 else 0
            x1: int = cx + 1 if cx < max_cx else max_cx
            y0: int = cy - 1 if cy > 0 else 0
            y1: int = cy + 1 if cy < max_cy else max_cy

            for ny_cell in range(y0, y1 + 1):
                row_off: int = ny_cell * cols
                for nx_cell in range(x0, x1 + 1):
                    j: int = head[row_off + nx_cell]
                    while j != -1:
                        if j < n:
                            if j > i:
                                dx: float = xs[j] - xi
                                dy: float = ys[j] - yi
                                d2: float = dx * dx + dy * dy
                                if d2 < h2:
                                    if d2 < 1e-6:
                                        ang_j: float = float((i * 73 + j * 37) & 63) * 0.09817477
                                        nx: float = math.cos(ang_j)
                                        ny: float = math.sin(ang_j)
                                        q: float = 1.0
                                    else:
                                        d: float = math.sqrt(d2)
                                        inv_d: float = 1.0 / d
                                        nx = dx * inv_d
                                        ny = dy * inv_d
                                        q = 1.0 - d * inv_h

                                    p_ij: float = di + dens[j] - 2.0 * _REST_DENSITY
                                    if p_ij > 0.0:
                                        force: float = pressure_k * p_ij * q
                                    else:
                                        force = cohesion_k * p_ij * q

                                    fx: float = nx * force
                                    fy: float = ny * force
                                    vxi: float = vxs[i]
                                    vyi: float = vys[i]
                                    vxj: float = vxs[j]
                                    vyj: float = vys[j]

                                    if visc_k > 0.0:
                                        vblend: float = visc_k * q
                                        if vblend > 0.45:
                                            vblend = 0.45
                                        dvx: float = (vxj - vxi) * vblend
                                        dvy: float = (vyj - vyi) * vblend
                                        vxs[i] = vxi - fx + dvx
                                        vys[i] = vyi - fy + dvy
                                        vxs[j] = vxj + fx - dvx
                                        vys[j] = vyj + fy - dvy
                                    else:
                                        vxs[i] = vxi - fx
                                        vys[i] = vyi - fy
                                        vxs[j] = vxj + fx
                                        vys[j] = vyj + fy
                        else:
                            # Static boundary particle (preset high density, zero velocity)
                            wi: int = j - n
                            dx = wxs[wi] - xi
                            dy = wys[wi] - yi
                            d2 = dx * dx + dy * dy
                            if d2 < h2:
                                if d2 < 1e-6:
                                    nx, ny, q = 0.0, 1.0, 1.0
                                else:
                                    d = math.sqrt(d2)
                                    inv_d = 1.0 / d
                                    nx = dx * inv_d
                                    ny = dy * inv_d
                                    q = 1.0 - d * inv_h
                                p_wall: float = di + _WALL_BASE_DENSITY - 2.0 * _REST_DENSITY
                                if p_wall > 0.0:
                                    wf: float = wall_pressure_k * p_wall * q
                                    vxs[i] -= nx * wf
                                    vys[i] -= ny * wf
                                drag_w: float = wall_visc_k * q
                                if drag_w > 0.25:
                                    drag_w = 0.25
                                keep: float = 1.0 - drag_w
                                vxs[i] *= keep
                                vys[i] *= keep
                        j = pnext[j]

    def step(
        self,
        dt_sec: float,
        bounds_w: float,
        bounds_h: float,
        *,
        obstacle_rects: Sequence[tuple[float, float, float, float]] = (),
        taskbar_rects: Sequence[tuple[float, float, float, float]] = (),
    ) -> int:
        n: int = len(self.xs)
        if n == 0:
            self._last_active_bounds = None
            return 0

        dt: float = min(0.025, max(0.001, float(dt_sec)))
        mat: FluidMaterialDTO = self.material
        r: float = max(3.0, float(mat.particle_radius))
        h: float = max(16.0, r * 2.8)
        h2: float = h * h
        inv_h: float = 1.0 / h

        all_walls: Sequence[tuple[float, float, float, float]]
        if obstacle_rects and taskbar_rects:
            all_walls = (*obstacle_rects, *taskbar_rects)
        elif obstacle_rects:
            all_walls = obstacle_rects
        else:
            all_walls = taskbar_rects

        self._sync_wall_particles(all_walls, max(10.0, h * 0.65))
        self._rebuild_grid(bounds_w, bounds_h, h)

        # 3-Rule SPH: (1) Density, (2) Pressure/Cohesion, (3) Viscosity & boundary drag
        self._compute_densities(n, h2, inv_h)
        self._apply_sph_forces(n, h2, inv_h, dt)

        # Integration, damping, edge-aware taskbar clamping & anti-tunneling guard
        xs = self.xs
        ys = self.ys
        vxs = self.vxs
        vys = self.vys
        grav_dy: float = float(mat.gravity) * dt
        damp: float = float(mat.damping) ** (dt * _FRAME_TO_SEC)
        restitution: float = max(0.0, min(0.95, float(mat.restitution)))
        min_x: float = r
        max_x: float = max(r, bounds_w - r)
        min_y: float = r
        max_y: float = max(r, bounds_h - r)
        has_obs: bool = bool(obstacle_rects)
        has_taskbars: bool = bool(taskbar_rects)

        bb_l: float = float("inf")
        bb_t: float = float("inf")
        bb_r: float = float("-inf")
        bb_b: float = float("-inf")

        for i in range(n):
            vx: float = vxs[i] * damp
            vy: float = (vys[i] + grav_dy) * damp

            spd2: float = vx * vx + vy * vy
            if spd2 > _MAX_SPEED_SQ:
                scale: float = _MAX_SPEED / math.sqrt(spd2)
                vx *= scale
                vy *= scale

            px: float = xs[i] + vx * dt
            py: float = ys[i] + vy * dt

            # Directional taskbar clamping so fluid can never tunnel behind taskbars
            if has_taskbars:
                for tl, tt, tr, tb in taskbar_rects:
                    if tb >= bounds_h - 10.0:
                        if tl - r <= px <= tr + r and py > tt - r:
                            py = tt - r
                            if vy > 0.0:
                                vy = -vy * restitution
                            vx *= 0.96
                    elif tt <= 10.0:
                        if tl - r <= px <= tr + r and py < tb + r:
                            py = tb + r
                            if vy < 0.0:
                                vy = -vy * restitution
                            vx *= 0.96
                    elif tl <= 10.0:
                        if tt - r <= py <= tb + r and px < tr + r:
                            px = tr + r
                            if vx < 0.0:
                                vx = -vx * restitution
                            vy *= 0.96
                    elif tr >= bounds_w - 10.0:
                        if tt - r <= py <= tb + r and px > tl - r:
                            px = tl - r
                            if vx > 0.0:
                                vx = -vx * restitution
                            vy *= 0.96

            # Thin interior safety guard preventing fast-dragged windows from swallowing fluid
            if has_obs:
                for ol, ot, or_, ob in obstacle_rects:
                    if px <= ol or px >= or_ or py <= ot or py >= ob:
                        continue
                    pen_top: float = py - ot
                    pen_bottom: float = ob - py
                    pen_left: float = px - ol
                    pen_right: float = or_ - px
                    min_pen: float = min(pen_top, pen_bottom, pen_left, pen_right)
                    if min_pen == pen_top:
                        py = ot - r
                        if vy > 0.0:
                            vy = -vy * restitution
                        vx *= 0.96
                    elif min_pen == pen_bottom:
                        py = ob + r
                        if vy < 0.0:
                            vy = -vy * restitution
                        vx *= 0.96
                    elif min_pen == pen_left:
                        px = ol - r
                        if vx > 0.0:
                            vx = -vx * restitution
                        vy *= 0.96
                    else:
                        px = or_ + r
                        if vx < 0.0:
                            vx = -vx * restitution
                        vy *= 0.96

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

        pad: float = h + 12.0
        self._last_active_bounds = QRectF(
            bb_l - pad, bb_t - pad, (bb_r - bb_l) + pad * 2.0, (bb_b - bb_t) + pad * 2.0
        )
        return n

    def _is_couplable_body(self, obj: BaseEntity) -> bool:
        return (
            not obj.is_dragged
            and obj.is_physics_enabled
            and obj.locks.physics
            and not getattr(obj, "is_dead", False)
            and not getattr(obj, "is_held", False)
        )

    def _couple_single_body(
        self,
        obj: BaseEntity,
        dt: float,
        time_scale: float,
        n_fluid: int,
        r: float,
        buoyancy: float,
        drag_base: float,
    ) -> None:
        hb = get_compound_body_bounds(obj)
        if hb.width() <= 0 or hb.height() <= 0:
            return

        el: float = obj.x() + hb.x()
        et: float = obj.y() + hb.y()
        er: float = el + hb.width()
        eb: float = et + hb.height()
        ecx: float = (el + er) * 0.5
        ecy: float = (et + eb) * 0.5
        evx: float = float(obj.velocity_x) * _FRAME_TO_SEC
        evy: float = float(obj.velocity_y) * _FRAME_TO_SEC
        ex_l, ex_r, ex_t, ex_b = el - r, er + r, et - r, eb + r

        inv_cs: float = 1.0 / self._cell_size
        cols: int = self._grid_cols
        max_cx: int = cols - 1
        max_cy: int = self._grid_rows - 1
        x0: int = max(0, min(max_cx, int(ex_l * inv_cs)))
        x1: int = max(0, min(max_cx, int(ex_r * inv_cs)))
        y0: int = max(0, min(max_cy, int(ex_t * inv_cs)))
        y1: int = max(0, min(max_cy, int(ex_b * inv_cs)))

        head = self._cell_head
        pnext = self._particle_next
        xs, ys, vxs, vys = self.xs, self.ys, self.vxs, self.vys

        submerged: int = 0
        sum_fvx: float = 0.0
        sum_fvy: float = 0.0
        mv_kick_x: float = max(-180.0, min(180.0, evx * 0.22))
        mv_kick_y: float = max(-180.0, min(180.0, evy * 0.22))
        splash_up: float = min(190.0, (evy - 140.0) * 0.4) if evy > 140.0 else 0.0
        inner_rx: float = max(4.0, (er - el) * 0.35)
        inner_ry: float = max(4.0, (eb - et) * 0.35)

        for ny_cell in range(y0, y1 + 1):
            row_off: int = ny_cell * cols
            for nx_cell in range(x0, x1 + 1):
                i: int = head[row_off + nx_cell]
                while i != -1:
                    if i < n_fluid:
                        px: float = xs[i]
                        py: float = ys[i]
                        if ex_l <= px <= ex_r and ex_t <= py <= ex_b:
                            submerged += 1
                            sum_fvx += vxs[i]
                            sum_fvy += vys[i]

                            dx: float = px - ecx
                            dy: float = py - ecy
                            kick_x: float = mv_kick_x
                            kick_y: float = mv_kick_y

                            # Gentle outward push only when deep inside body core
                            if abs(dx) < inner_rx and abs(dy) < inner_ry:
                                d: float = math.hypot(dx, dy)
                                if d > 1e-4:
                                    core_push: float = 55.0 * dt
                                    kick_x += (dx / d) * core_push
                                    kick_y += (dy / d) * core_push

                            if splash_up > 0.0:
                                side: float = 1.0 if dx >= 0.0 else -1.0
                                kick_y -= splash_up
                                kick_x += side * min(120.0, splash_up * 0.7)

                            vxs[i] += kick_x
                            vys[i] += kick_y
                    i = pnext[i]

        if submerged == 0:
            return

        # Fluid -> Entity: calm buoyancy & heavily damped current drag (no ping-pong)
        box_area: float = max(400.0, (er - el) * (eb - et))
        sub_frac: float = min(1.0, submerged / max(3.0, box_area / (r * r * 6.5)))

        if buoyancy > 0.0:
            obj.velocity_y -= buoyancy * sub_frac * 0.52 * time_scale
            if obj.velocity_y < -5.0:
                obj.velocity_y = -5.0

        cur_vx: float = max(-1.8, min(1.8, (sum_fvx / submerged) * _SEC_TO_FRAME)) * 0.22
        cur_vy: float = max(-2.2, min(2.2, (sum_fvy / submerged) * _SEC_TO_FRAME)) * 0.25
        drag_k: float = drag_base ** (sub_frac * time_scale)
        obj.velocity_x = cur_vx + (obj.velocity_x - cur_vx) * drag_k
        obj.velocity_y = cur_vy + (obj.velocity_y - cur_vy) * drag_k

        if (
            buoyancy >= 0.8
            and sub_frac >= 0.35
            and obj.velocity_y < -0.25
            and obj.physics_sys is not None
        ):
            obj.physics_sys.is_grounded = False

    def couple_entities(
        self,
        dt_sec: float,
        entities: Sequence[BaseEntity],
        items: Sequence[BaseEntity],
    ) -> None:
        """Applies calm 2-way buoyancy/drag (fluid -> entity) and splashing (entity -> fluid)."""
        n_fluid: int = len(self.xs)
        if n_fluid == 0 or (not entities and not items) or self._grid_cols <= 0:
            return

        dt: float = min(0.025, max(0.001, float(dt_sec)))
        time_scale: float = dt * _FRAME_TO_SEC
        mat: FluidMaterialDTO = self.material
        r: float = max(3.0, float(mat.particle_radius))
        buoyancy: float = float(mat.buoyancy)
        drag_base: float = max(0.1, min(1.0, float(mat.drag)))

        for group in (entities, items):
            for obj in group:
                if not self._is_couplable_body(obj):
                    continue
                self._couple_single_body(
                    obj, dt, time_scale, n_fluid, r, buoyancy, drag_base
                )
