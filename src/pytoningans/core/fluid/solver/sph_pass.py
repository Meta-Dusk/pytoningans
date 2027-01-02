"""3-rule SPH density accumulation, pair caching, and force application mixin."""
from __future__ import annotations

import math
from typing import TYPE_CHECKING

from .base import FluidSolverBase
from .constants import REST_DENSITY, WALL_BASE_DENSITY

if TYPE_CHECKING:
    from ...api.fluid import FluidMaterialDTO


def _forward_neighbor_cells(
    cell_idx: int, cx: int, cy: int, cols: int, rows: int
) -> list[int]:
    """Returns forward neighbor cells (E, SW, S, SE) for half-neighborhood traversal."""
    fwd: list[int] = []
    if cx + 1 < cols:
        fwd.append(cell_idx + 1)
    if cy + 1 < rows:
        south: int = cell_idx + cols
        if cx > 0:
            fwd.append(south - 1)
        fwd.append(south)
        if cx + 1 < cols:
            fwd.append(south + 1)
    return fwd


class SphPassMixin(FluidSolverBase):
    """Implements single-walk Pass 1 pair caching and flat-list Pass 2 SPH forces."""

    def _clear_pairs(self) -> None:
        self._pair_i.clear()
        self._pair_j.clear()
        self._pair_nx.clear()
        self._pair_ny.clear()
        self._pair_q.clear()
        self._wpair_i.clear()
        self._wpair_nx.clear()
        self._wpair_ny.clear()
        self._wpair_q.clear()

    def _record_mobile_pair(
        self,
        i: int,
        j: int,
        dx: float,
        dy: float,
        d2: float,
        inv_h: float,
    ) -> None:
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
        w: float = q * q
        self.densities[i] += w
        self.densities[j] += w
        self._pair_i.append(i)
        self._pair_j.append(j)
        self._pair_nx.append(nx)
        self._pair_ny.append(ny)
        self._pair_q.append(q)

    def _record_wall_pair(
        self,
        i: int,
        dx: float,
        dy: float,
        d2: float,
        inv_h: float,
    ) -> None:
        if d2 < 1e-6:
            nx, ny, q = 0.0, 1.0, 1.0
        else:
            d: float = math.sqrt(d2)
            inv_d: float = 1.0 / d
            nx: float = dx * inv_d
            ny: float = dy * inv_d
            q: float = 1.0 - d * inv_h
        self.densities[i] += q * q * 1.5
        self._wpair_i.append(i)
        self._wpair_nx.append(nx)
        self._wpair_ny.append(ny)
        self._wpair_q.append(q)

    def _pair_same_cell(
        self, i: int, xi: float, yi: float, h2: float, inv_h: float
    ) -> None:
        xs: list[float] = self.xs
        ys: list[float] = self.ys
        pnext: list[int] = self._particle_next
        j: int = pnext[i]
        while j != -1:
            dx: float = xs[j] - xi
            dy: float = ys[j] - yi
            d2: float = dx * dx + dy * dy
            if d2 < h2:
                self._record_mobile_pair(i, j, dx, dy, d2, inv_h)
            j = pnext[j]

    def _pair_neighbor_cell(
        self,
        i: int,
        xi: float,
        yi: float,
        cell_idx: int,
        h2: float,
        inv_h: float,
    ) -> None:
        xs: list[float] = self.xs
        ys: list[float] = self.ys
        pnext: list[int] = self._particle_next
        j: int = self._cell_head[cell_idx]
        while j != -1:
            dx: float = xs[j] - xi
            dy: float = ys[j] - yi
            d2: float = dx * dx + dy * dy
            if d2 < h2:
                self._record_mobile_pair(i, j, dx, dy, d2, inv_h)
            j = pnext[j]

    def _pair_single_wall_cell(
        self,
        i: int,
        xi: float,
        yi: float,
        cell_idx: int,
        h2: float,
        inv_h: float,
    ) -> None:
        wxs: list[float] = self._wall_xs
        wys: list[float] = self._wall_ys
        wnext: list[int] = self._wall_next
        wj: int = self._wall_head[cell_idx]
        while wj != -1:
            dx: float = wxs[wj] - xi
            dy: float = wys[wj] - yi
            d2: float = dx * dx + dy * dy
            if d2 < h2:
                self._record_wall_pair(i, dx, dy, d2, inv_h)
            wj = wnext[wj]

    def _pair_wall_cells(
        self,
        i: int,
        xi: float,
        yi: float,
        cx: int,
        cy: int,
        h2: float,
        inv_h: float,
    ) -> None:
        cols: int = self._grid_cols
        max_cx: int = cols - 1
        max_cy: int = self._grid_rows - 1
        wx0: int = cx - 1 if cx > 0 else 0
        wx1: int = cx + 1 if cx < max_cx else max_cx
        wy0: int = cy - 1 if cy > 0 else 0
        wy1: int = cy + 1 if cy < max_cy else max_cy
        for wy_cell in range(wy0, wy1 + 1):
            wrow: int = wy_cell * cols
            for wx_cell in range(wx0, wx1 + 1):
                self._pair_single_wall_cell(i, xi, yi, wrow + wx_cell, h2, inv_h)

    def _build_pairs_and_densities(self, n: int, h2: float, inv_h: float) -> None:
        """
        Single-walk Pass 1 using 5-cell half-neighborhood traversal
        (`center + E, SW, S, SE`) so every mobile pair is visited once.
        """
        if len(self.densities) < n:
            self.densities.extend([1.0] * (n - len(self.densities)))
        dens: list[float] = self.densities
        for i in range(n):
            dens[i] = 1.0

        self._clear_pairs()
        xs: list[float] = self.xs
        ys: list[float] = self.ys
        has_walls: bool = bool(self._wall_xs)
        cols: int = self._grid_cols
        rows: int = self._grid_rows
        head: list[int] = self._cell_head
        pnext: list[int] = self._particle_next

        for cell_idx in self._used_cells:
            cy: int = cell_idx // cols
            cx: int = cell_idx - cy * cols
            fwd_cells: list[int] = _forward_neighbor_cells(
                cell_idx, cx, cy, cols, rows
            )
            i: int = head[cell_idx]
            while i != -1:
                xi: float = xs[i]
                yi: float = ys[i]
                self._pair_same_cell(i, xi, yi, h2, inv_h)
                for fc in fwd_cells:
                    self._pair_neighbor_cell(i, xi, yi, fc, h2, inv_h)
                if has_walls:
                    self._pair_wall_cells(i, xi, yi, cx, cy, h2, inv_h)
                i = pnext[i]

    def _apply_mobile_forces(
        self,
        pressure_k: float,
        cohesion_k: float,
        visc_k: float,
        two_rest: float,
    ) -> None:
        vxs: list[float] = self.vxs
        vys: list[float] = self.vys
        dens: list[float] = self.densities
        pi_arr: list[int] = self._pair_i
        pj_arr: list[int] = self._pair_j
        pnx_arr: list[float] = self._pair_nx
        pny_arr: list[float] = self._pair_ny
        pq_arr: list[float] = self._pair_q

        for k in range(len(pi_arr)):
            i: int = pi_arr[k]
            j: int = pj_arr[k]
            nx: float = pnx_arr[k]
            ny: float = pny_arr[k]
            q: float = pq_arr[k]

            d_sum: float = dens[i] + dens[j]
            norm_p: float = (d_sum - two_rest) / d_sum
            force: float = (
                pressure_k * norm_p * q if norm_p > 0.0 else cohesion_k * norm_p * q
            )
            fx: float = nx * force
            fy: float = ny * force
            vxi: float = vxs[i]
            vyi: float = vys[i]
            vxj: float = vxs[j]
            vyj: float = vys[j]

            if visc_k > 0.0:
                vblend: float = min(0.40, visc_k * q)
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

    def _apply_wall_forces(
        self,
        wall_pressure_k: float,
        wall_visc_k: float,
        two_rest: float,
    ) -> None:
        vxs: list[float] = self.vxs
        vys: list[float] = self.vys
        dens: list[float] = self.densities
        wi_arr: list[int] = self._wpair_i
        wnx_arr: list[float] = self._wpair_nx
        wny_arr: list[float] = self._wpair_ny
        wq_arr: list[float] = self._wpair_q

        for k in range(len(wi_arr)):
            i: int = wi_arr[k]
            q: float = wq_arr[k]
            w_sum: float = dens[i] + WALL_BASE_DENSITY
            norm_w: float = (w_sum - two_rest) / w_sum
            if norm_w > 0.0:
                wf: float = wall_pressure_k * norm_w * q
                vxs[i] -= wnx_arr[k] * wf
                vys[i] -= wny_arr[k] * wf
            drag_w: float = min(0.25, wall_visc_k * q)
            keep: float = 1.0 - drag_w
            vxs[i] *= keep
            vys[i] *= keep

    def _apply_cached_sph_forces(self, dt: float) -> None:
        """
        Pass 2 (Rules 2 & 3): pure flat-list pass over cached pairs with zero
        grid lookups or `sqrt()` calls.
        """
        mat: FluidMaterialDTO = self.material
        pressure_k: float = float(mat.pressure) * 2.2 * dt
        wall_pressure_k: float = max(float(mat.pressure), 140.0) * 2.0 * dt
        cohesion_k: float = float(mat.cohesion) * 1.8 * dt
        visc_k: float = float(mat.viscosity) * 0.40
        wall_visc_k: float = max(0.04, float(mat.viscosity) * 0.30)
        two_rest: float = 2.0 * REST_DENSITY

        self._apply_mobile_forces(pressure_k, cohesion_k, visc_k, two_rest)
        self._apply_wall_forces(wall_pressure_k, wall_visc_k, two_rest)
