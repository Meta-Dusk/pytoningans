"""3-rule SPH density accumulation, pair caching, and force application mixin."""
from __future__ import annotations

import math
from typing import TYPE_CHECKING, Callable

from .base import FluidSolverBase
from .constants import REST_DENSITY, WALL_BASE_DENSITY

if TYPE_CHECKING:
    from ...api.fluid import FluidMaterialDTO


def _nonempty_forward_cells(
    cell_idx: int,
    cx: int,
    cy: int,
    cols: int,
    rows: int,
    head: list[int],
) -> list[int]:
    """Returns non-empty forward neighbor cells (E, SW, S, SE)."""
    fwd: list[int] = []
    if cx + 1 < cols and head[cell_idx + 1] != -1:
        fwd.append(cell_idx + 1)
    if cy + 1 < rows:
        south: int = cell_idx + cols
        if cx > 0 and head[south - 1] != -1:
            fwd.append(south - 1)
        if head[south] != -1:
            fwd.append(south)
        if cx + 1 < cols and head[south + 1] != -1:
            fwd.append(south + 1)
    return fwd


def _nonempty_wall_cells(
    cx: int,
    cy: int,
    cols: int,
    rows: int,
    whead: list[int],
) -> list[int]:
    """Returns non-empty 3x3 wall cells around `(cx, cy)`."""
    wx0: int = cx - 1 if cx > 0 else 0
    wx1: int = cx + 1 if cx < cols - 1 else cols - 1
    wy0: int = cy - 1 if cy > 0 else 0
    wy1: int = cy + 1 if cy < rows - 1 else rows - 1
    found: list[int] = []
    for wy in range(wy0, wy1 + 1):
        wrow: int = wy * cols
        for wx in range(wx0, wx1 + 1):
            wc: int = wrow + wx
            if whead[wc] != -1:
                found.append(wc)
    return found


def _pair_chain_mobile(
    i: int,
    xi: float,
    yi: float,
    j: int,
    xs: list[float],
    ys: list[float],
    pnext: list[int],
    dens: list[float],
    h2: float,
    inv_h: float,
    pi_app: Callable[[int], None],
    pj_app: Callable[[int], None],
    pnx_app: Callable[[float], None],
    pny_app: Callable[[float], None],
    pq_app: Callable[[float], None],
    sqrt_fn: Callable[[float], float],
    cos_fn: Callable[[float], float],
    sin_fn: Callable[[float], float],
) -> float:
    """Pairs particle `i` against a mobile cell linked list, returning density delta."""
    di_add: float = 0.0
    while j != -1:
        dx: float = xs[j] - xi
        dy: float = ys[j] - yi
        d2: float = dx * dx + dy * dy
        if d2 < h2:
            if d2 < 1e-6:
                ang: float = float((i * 73 + j * 37) & 63) * 0.09817477
                nx: float = cos_fn(ang)
                ny: float = sin_fn(ang)
                q: float = 1.0
            else:
                d: float = sqrt_fn(d2)
                inv_d: float = 1.0 / d
                nx = dx * inv_d
                ny = dy * inv_d
                q = 1.0 - d * inv_h
            w: float = q * q
            di_add += w
            dens[j] += w
            pi_app(i)
            pj_app(j)
            pnx_app(nx)
            pny_app(ny)
            pq_app(q)
        j = pnext[j]
    return di_add


def _pair_chain_wall(
    i: int,
    xi: float,
    yi: float,
    wj: int,
    wxs: list[float],
    wys: list[float],
    wnext: list[int],
    h2: float,
    inv_h: float,
    wi_app: Callable[[int], None],
    wnx_app: Callable[[float], None],
    wny_app: Callable[[float], None],
    wq_app: Callable[[float], None],
    sqrt_fn: Callable[[float], float],
) -> float:
    """Pairs particle `i` against a static wall linked list, returning density delta."""
    di_add: float = 0.0
    while wj != -1:
        dx: float = wxs[wj] - xi
        dy: float = wys[wj] - yi
        d2: float = dx * dx + dy * dy
        if d2 < h2:
            if d2 < 1e-6:
                nx: float = 0.0
                ny: float = 1.0
                q: float = 1.0
            else:
                d: float = sqrt_fn(d2)
                inv_d: float = 1.0 / d
                nx = dx * inv_d
                ny = dy * inv_d
                q = 1.0 - d * inv_h
            di_add += q * q * 1.5
            wi_app(i)
            wnx_app(nx)
            wny_app(ny)
            wq_app(q)
        wj = wnext[wj]
    return di_add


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

    def _build_pairs_and_densities(self, n: int, h2: float, inv_h: float) -> None:
        """
        Single-walk Pass 1 using 5-cell half-neighborhood traversal
        (`center + E, SW, S, SE`) with empty-cell filtering and pre-bound loops.
        """
        if len(self.densities) < n:
            self.densities.extend([1.0] * (n - len(self.densities)))
        dens: list[float] = self.densities
        for idx in range(n):
            dens[idx] = 1.0

        self._clear_pairs()
        xs: list[float] = self.xs
        ys: list[float] = self.ys
        has_walls: bool = bool(self._wall_xs)
        cols: int = self._grid_cols
        rows: int = self._grid_rows
        head: list[int] = self._cell_head
        pnext: list[int] = self._particle_next
        wxs: list[float] = self._wall_xs
        wys: list[float] = self._wall_ys
        whead: list[int] = self._wall_head
        wnext: list[int] = self._wall_next

        pi_app = self._pair_i.append
        pj_app = self._pair_j.append
        pnx_app = self._pair_nx.append
        pny_app = self._pair_ny.append
        pq_app = self._pair_q.append
        wi_app = self._wpair_i.append
        wnx_app = self._wpair_nx.append
        wny_app = self._wpair_ny.append
        wq_app = self._wpair_q.append
        sqrt_fn = math.sqrt
        cos_fn = math.cos
        sin_fn = math.sin

        for cell_idx in self._used_cells:
            cy: int = cell_idx // cols
            cx: int = cell_idx - cy * cols
            fwd_cells: list[int] = _nonempty_forward_cells(
                cell_idx, cx, cy, cols, rows, head
            )
            wall_cells: list[int] = (
                _nonempty_wall_cells(cx, cy, cols, rows, whead)
                if has_walls
                else []
            )
            i: int = head[cell_idx]
            while i != -1:
                xi: float = xs[i]
                yi: float = ys[i]
                d_add: float = _pair_chain_mobile(
                    i, xi, yi, pnext[i], xs, ys, pnext, dens, h2, inv_h,
                    pi_app, pj_app, pnx_app, pny_app, pq_app,
                    sqrt_fn, cos_fn, sin_fn,
                )
                for fc in fwd_cells:
                    d_add += _pair_chain_mobile(
                        i, xi, yi, head[fc], xs, ys, pnext, dens, h2, inv_h,
                        pi_app, pj_app, pnx_app, pny_app, pq_app,
                        sqrt_fn, cos_fn, sin_fn,
                    )
                for wc in wall_cells:
                    d_add += _pair_chain_wall(
                        i, xi, yi, whead[wc], wxs, wys, wnext, h2, inv_h,
                        wi_app, wnx_app, wny_app, wq_app, sqrt_fn,
                    )
                dens[i] += d_add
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
        use_visc: bool = visc_k > 0.0

        for i, j, nx, ny, q in zip(
            self._pair_i, self._pair_j, self._pair_nx, self._pair_ny, self._pair_q
        ):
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

            if use_visc:
                vblend: float = visc_k * q
                if vblend > 0.40:
                    vblend = 0.40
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

        for i, wnx, wny, q in zip(
            self._wpair_i, self._wpair_nx, self._wpair_ny, self._wpair_q
        ):
            w_sum: float = dens[i] + WALL_BASE_DENSITY
            norm_w: float = (w_sum - two_rest) / w_sum
            if norm_w > 0.0:
                wf: float = wall_pressure_k * norm_w * q
                vxs[i] -= wnx * wf
                vys[i] -= wny * wf
            drag_w: float = wall_visc_k * q
            if drag_w > 0.25:
                drag_w = 0.25
            keep: float = 1.0 - drag_w
            vxs[i] *= keep
            vys[i] *= keep

    def _apply_mobile_forces_multitype(
        self,
        dt: float,
        two_rest: float,
    ) -> None:
        vxs: list[float] = self.vxs
        vys: list[float] = self.vys
        dens: list[float] = self.densities
        slots: list[int] = self.type_slots
        mats: list[FluidMaterialDTO] = self._materials

        p_tab: list[float] = [float(m.pressure) * 2.2 * dt for m in mats]
        c_tab: list[float] = [float(m.cohesion) * 1.8 * dt for m in mats]
        v_tab: list[float] = [float(m.viscosity) * 0.40 for m in mats]
        m_tab: list[float] = [max(0.1, float(m.density_mass)) for m in mats]
        strat_k: float = 260.0 * dt

        for i, j, nx, ny, q in zip(
            self._pair_i, self._pair_j, self._pair_nx, self._pair_ny, self._pair_q
        ):
            ti: int = slots[i]
            tj: int = slots[j]
            d_sum: float = dens[i] + dens[j]
            norm_p: float = (d_sum - two_rest) / d_sum
            if ti == tj:
                pair_p: float = p_tab[ti]
                pair_c: float = c_tab[ti]
                pair_v: float = v_tab[ti]
                strat_dy: float = 0.0
                force: float = (
                    pair_p * norm_p * q if norm_p > 0.0 else pair_c * norm_p * q
                )
            else:
                pair_p = 0.5 * (p_tab[ti] + p_tab[tj]) * 1.35
                pair_v = 0.5 * (v_tab[ti] + v_tab[tj])
                mi: float = m_tab[ti]
                mj: float = m_tab[tj]
                strat_dy = ((mi - mj) / (mi + mj)) * strat_k * q
                eff_p: float = norm_p if norm_p > 0.55 else 0.55
                force = pair_p * eff_p * q
            fx: float = nx * force
            fy: float = ny * force
            vxi: float = vxs[i]
            vyi: float = vys[i]
            vxj: float = vxs[j]
            vyj: float = vys[j]

            if pair_v > 0.0:
                vblend: float = pair_v * q
                if vblend > 0.40:
                    vblend = 0.40
                dvx: float = (vxj - vxi) * vblend
                dvy: float = (vyj - vyi) * vblend
                vxs[i] = vxi - fx + dvx
                vys[i] = vyi - fy + dvy + strat_dy
                vxs[j] = vxj + fx - dvx
                vys[j] = vyj + fy - dvy - strat_dy
            else:
                vxs[i] = vxi - fx
                vys[i] = vyi - fy + strat_dy
                vxs[j] = vxj + fx
                vys[j] = vyj + fy - strat_dy

    def _apply_wall_forces_multitype(self, dt: float, two_rest: float) -> None:
        vxs: list[float] = self.vxs
        vys: list[float] = self.vys
        dens: list[float] = self.densities
        slots: list[int] = self.type_slots
        mats: list[FluidMaterialDTO] = self._materials
        wp_tab: list[float] = [max(float(m.pressure), 140.0) * 2.0 * dt for m in mats]
        wv_tab: list[float] = [max(0.04, float(m.viscosity) * 0.30) for m in mats]

        for i, wnx, wny, q in zip(
            self._wpair_i, self._wpair_nx, self._wpair_ny, self._wpair_q
        ):
            ti: int = slots[i]
            w_sum: float = dens[i] + WALL_BASE_DENSITY
            norm_w: float = (w_sum - two_rest) / w_sum
            if norm_w > 0.0:
                wf: float = wp_tab[ti] * norm_w * q
                vxs[i] -= wnx * wf
                vys[i] -= wny * wf
            drag_w: float = wv_tab[ti] * q
            if drag_w > 0.25:
                drag_w = 0.25
            keep: float = 1.0 - drag_w
            vxs[i] *= keep
            vys[i] *= keep

    def _apply_cached_sph_forces(self, dt: float) -> None:
        """
        Pass 2 (Rules 2 & 3): pure flat-list pass over cached pairs with zero
        grid lookups or `sqrt()` calls. Uses single-material fast path when
        all active particles share one fluid type.
        """
        two_rest: float = 2.0 * REST_DENSITY
        slots: list[int] = self.type_slots
        first_slot: int = slots[0] if slots else self._active_slot
        is_single_type: bool = all(s == first_slot for s in slots)
        if not is_single_type:
            self._apply_mobile_forces_multitype(dt, two_rest)
            self._apply_wall_forces_multitype(dt, two_rest)
            return

        mat: FluidMaterialDTO = self._materials[first_slot]
        pressure_k: float = float(mat.pressure) * 2.2 * dt
        wall_pressure_k: float = max(float(mat.pressure), 140.0) * 2.0 * dt
        cohesion_k: float = float(mat.cohesion) * 1.8 * dt
        visc_k: float = float(mat.viscosity) * 0.40
        wall_visc_k: float = max(0.04, float(mat.viscosity) * 0.30)

        self._apply_mobile_forces(pressure_k, cohesion_k, visc_k, two_rest)
        self._apply_wall_forces(wall_pressure_k, wall_visc_k, two_rest)
