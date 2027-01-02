"""4-phase SPH/granular/solid/gas density accumulation and force application mixin."""
from __future__ import annotations

import math
from typing import TYPE_CHECKING, Callable

from .base import SandboxSolverBase
from .constants import (
    PHASE_GAS,
    PHASE_LIQUID,
    PHASE_POWDER,
    PHASE_SOLID,
    REST_DENSITY,
    WALL_BASE_DENSITY,
    phase_to_int,
)

if TYPE_CHECKING:
    from ...api.sandbox import SandboxMaterialDTO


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


def _density_weights(pi: int, pj: int, w: float) -> tuple[float, float]:
    """Returns asymmetric `(di_add, dj_add)` kernel weights for phase pair `(pi, pj)`."""
    if pi == PHASE_SOLID:
        return 0.0, w * 1.5
    if pj == PHASE_SOLID:
        return w * 1.5, 0.0
    if pi == PHASE_GAS and pj != PHASE_GAS:
        return w, w * 0.15
    if pj == PHASE_GAS and pi != PHASE_GAS:
        return w * 0.15, w
    return w, w


def _pair_chain_mobile(
    i: int,
    xi: float,
    yi: float,
    pi: int,
    j: int,
    xs: list[float],
    ys: list[float],
    slots: list[int],
    phases: list[int],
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
        pj: int = phases[slots[j]]
        if pi == PHASE_SOLID and pj == PHASE_SOLID:
            j = pnext[j]
            continue
        dx: float = xs[j] - xi
        dy: float = ys[j] - yi
        d2: float = dx * dx + dy * dy
        if d2 >= h2:
            j = pnext[j]
            continue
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
        wi, wj = _density_weights(pi, pj, q * q)
        di_add += wi
        dens[j] += wj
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


def _apply_solid_mobile_pair(
    mob: int,
    mob_phase: int,
    mob_fric: float,
    sol_fric: float,
    nx: float,
    ny: float,
    q: float,
    vxs: list[float],
    vys: list[float],
    dens: list[float],
    wp_tab: list[float],
    wv_tab: list[float],
    slots: list[int],
    two_rest: float,
) -> None:
    """Applies one-sided wall repulsion & phase-aware friction to a mobile particle."""
    tm: int = slots[mob]
    w_sum: float = dens[mob] + WALL_BASE_DENSITY
    norm_w: float = (w_sum - two_rest) / w_sum
    vx: float = vxs[mob]
    vy: float = vys[mob]
    if norm_w > 0.0:
        wf: float = wp_tab[tm] * norm_w * q * 1.15
        vx -= nx * wf
        vy -= ny * wf
    if mob_phase == PHASE_POWDER:
        eff_fric: float = mob_fric if mob_fric > sol_fric else sol_fric
        t_damp: float = eff_fric * q * 1.6
        if t_damp > 0.85:
            t_damp = 0.85
        tx: float = -ny
        ty: float = nx
        vt: float = vx * tx + vy * ty
        vx -= tx * vt * t_damp
        vy -= ty * vt * t_damp
        vn: float = vx * nx + vy * ny
        if vn > 0.0:
            vx -= nx * vn * min(0.55, q * 0.65)
            vy -= ny * vn * min(0.55, q * 0.65)
    elif mob_phase == PHASE_LIQUID:
        drag_w: float = wv_tab[tm] * (0.4 + sol_fric) * q
        if drag_w > 0.25:
            drag_w = 0.25
        keep: float = 1.0 - drag_w
        vx *= keep
        vy *= keep
    else:
        drag_g: float = min(0.18, 0.08 * q)
        vx *= 1.0 - drag_g
        vy *= 1.0 - drag_g
    vxs[mob] = vx
    vys[mob] = vy


def _apply_powder_pair(
    i: int,
    j: int,
    nx: float,
    ny: float,
    q: float,
    norm_p: float,
    pair_p: float,
    pair_fric: float,
    vxs: list[float],
    vys: list[float],
) -> None:
    """Short-range granular repulsion with Coulomb tangential friction and damping."""
    overlap: float = (q - 0.22) / 0.78 if q > 0.22 else 0.0
    pos_p: float = norm_p if norm_p > 0.0 else 0.0
    force: float = pair_p * (0.55 * pos_p + 0.65 * overlap) * q
    fx: float = nx * force
    fy: float = ny * force

    vxi: float = vxs[i]
    vyi: float = vys[i]
    vxj: float = vxs[j]
    vyj: float = vys[j]

    rvx: float = vxj - vxi
    rvy: float = vyj - vyi
    tx: float = -ny
    ty: float = nx
    rvt: float = rvx * tx + rvy * ty
    t_blend: float = pair_fric * q * 1.25
    if t_blend > 0.60:
        t_blend = 0.60
    dfx: float = tx * rvt * t_blend
    dfy: float = ty * rvt * t_blend

    rvn: float = rvx * nx + rvy * ny
    if rvn < 0.0:
        n_blend: float = q * 0.28
        if n_blend > 0.40:
            n_blend = 0.40
        dfx += nx * rvn * n_blend
        dfy += ny * rvn * n_blend

    vxs[i] = vxi - fx + dfx
    vys[i] = vyi - fy + dfy
    vxs[j] = vxj + fx - dfx
    vys[j] = vyj + fy - dfy


class SphPassMixin(SandboxSolverBase):
    """Implements single-walk Pass 1 pair caching and flat-list Pass 2 multi-phase forces."""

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
        slots: list[int] = self.type_slots
        phases: list[int] = [phase_to_int(m.phase) for m in self._materials]
        for idx in range(n):
            dens[idx] = (
                WALL_BASE_DENSITY
                if phases[slots[idx]] == PHASE_SOLID
                else 1.0
            )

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
                pi: int = phases[slots[i]]
                d_add: float = _pair_chain_mobile(
                    i, xi, yi, pi, pnext[i], xs, ys, slots, phases, pnext, dens,
                    h2, inv_h, pi_app, pj_app, pnx_app, pny_app, pq_app,
                    sqrt_fn, cos_fn, sin_fn,
                )
                for fc in fwd_cells:
                    d_add += _pair_chain_mobile(
                        i, xi, yi, pi, head[fc], xs, ys, slots, phases, pnext, dens,
                        h2, inv_h, pi_app, pj_app, pnx_app, pny_app, pq_app,
                        sqrt_fn, cos_fn, sin_fn,
                    )
                if pi != PHASE_SOLID:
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

    def _apply_gas_pair(
        self,
        i: int,
        j: int,
        pi: int,
        pj: int,
        nx: float,
        ny: float,
        q: float,
        norm_p: float,
        pair_p: float,
        dt: float,
        vxs: list[float],
        vys: list[float],
        ys: list[float],
    ) -> None:
        pos_p: float = norm_p if norm_p > 0.0 else 0.0
        force: float = 0.55 * pair_p * pos_p * q
        fx: float = nx * force
        fy: float = ny * force
        if pi == PHASE_GAS and pj == PHASE_GAS:
            flutter: float = math.sin(float(i) * 1.7 + ys[i] * 0.08) * 18.0 * dt
            vxs[i] += -fx + flutter
            vys[i] -= fy
            vxs[j] += fx - flutter
            vys[j] += fy
        elif pi == PHASE_GAS:
            vxs[i] -= fx
            vys[i] -= fy
            vxs[j] += fx * 0.12
            vys[j] += fy * 0.12
        else:
            vxs[i] -= fx * 0.12
            vys[i] -= fy * 0.12
            vxs[j] += fx
            vys[j] += fy

    def _apply_mobile_forces_multiphase(
        self,
        dt: float,
        two_rest: float,
    ) -> None:
        vxs: list[float] = self.vxs
        vys: list[float] = self.vys
        ys: list[float] = self.ys
        dens: list[float] = self.densities
        slots: list[int] = self.type_slots
        mats: list[SandboxMaterialDTO] = self._materials

        p_tab: list[float] = [float(m.pressure) * 2.2 * dt for m in mats]
        c_tab: list[float] = [float(m.cohesion) * 1.8 * dt for m in mats]
        v_tab: list[float] = [float(m.viscosity) * 0.40 for m in mats]
        m_tab: list[float] = [max(0.1, float(m.density_mass)) for m in mats]
        f_tab: list[float] = [max(0.0, min(0.98, float(m.friction))) for m in mats]
        ph_tab: list[int] = [phase_to_int(m.phase) for m in mats]
        wp_tab: list[float] = [max(float(m.pressure), 140.0) * 2.0 * dt for m in mats]
        wv_tab: list[float] = [max(0.04, float(m.viscosity) * 0.30) for m in mats]
        strat_k: float = 520.0 * dt

        for i, j, nx, ny, q in zip(
            self._pair_i, self._pair_j, self._pair_nx, self._pair_ny, self._pair_q
        ):
            ti: int = slots[i]
            tj: int = slots[j]
            pi: int = ph_tab[ti]
            pj: int = ph_tab[tj]

            if pi == PHASE_SOLID:
                _apply_solid_mobile_pair(
                    j, pj, f_tab[tj], f_tab[ti], -nx, -ny, q,
                    vxs, vys, dens, wp_tab, wv_tab, slots, two_rest,
                )
                continue
            if pj == PHASE_SOLID:
                _apply_solid_mobile_pair(
                    i, pi, f_tab[ti], f_tab[tj], nx, ny, q,
                    vxs, vys, dens, wp_tab, wv_tab, slots, two_rest,
                )
                continue

            d_sum: float = dens[i] + dens[j]
            norm_p: float = (d_sum - two_rest) / d_sum
            pair_p: float = 0.5 * (p_tab[ti] + p_tab[tj])
            if pi == PHASE_POWDER and pj == PHASE_POWDER:
                _apply_powder_pair(
                    i, j, nx, ny, q, norm_p, pair_p,
                    0.5 * (f_tab[ti] + f_tab[tj]), vxs, vys,
                )
                continue

            if pi == PHASE_GAS or pj == PHASE_GAS:
                self._apply_gas_pair(
                    i, j, pi, pj, nx, ny, q, norm_p, pair_p, dt, vxs, vys, ys
                )
                continue

            if ti == tj:
                pair_v: float = v_tab[ti]
                strat_dy: float = 0.0
                force: float = (
                    pair_p * norm_p * q if norm_p > 0.0 else c_tab[ti] * norm_p * q
                )
            else:
                mult: float = 1.25 if (pi == PHASE_POWDER or pj == PHASE_POWDER) else 1.35
                floor_p: float = 0.45 if (pi == PHASE_POWDER or pj == PHASE_POWDER) else 0.55
                pair_p *= mult
                pair_v = 0.5 * (v_tab[ti] + v_tab[tj])
                mi: float = m_tab[ti]
                mj: float = m_tab[tj]
                strat_dy = ((mi - mj) / (mi + mj)) * strat_k * q
                eff_p: float = norm_p if norm_p > floor_p else floor_p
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

    def _apply_wall_forces_multiphase(self, dt: float, two_rest: float) -> None:
        vxs: list[float] = self.vxs
        vys: list[float] = self.vys
        dens: list[float] = self.densities
        slots: list[int] = self.type_slots
        mats: list[SandboxMaterialDTO] = self._materials
        ph_tab: list[int] = [phase_to_int(m.phase) for m in mats]
        f_tab: list[float] = [max(0.0, min(0.98, float(m.friction))) for m in mats]
        wp_tab: list[float] = [max(float(m.pressure), 140.0) * 2.0 * dt for m in mats]
        wv_tab: list[float] = [max(0.04, float(m.viscosity) * 0.30) for m in mats]

        for i, wnx, wny, q in zip(
            self._wpair_i, self._wpair_nx, self._wpair_ny, self._wpair_q
        ):
            ti: int = slots[i]
            pi: int = ph_tab[ti]
            if pi == PHASE_SOLID:
                continue
            w_sum: float = dens[i] + WALL_BASE_DENSITY
            norm_w: float = (w_sum - two_rest) / w_sum
            if norm_w > 0.0:
                wf: float = wp_tab[ti] * norm_w * q
                vxs[i] -= wnx * wf
                vys[i] -= wny * wf
            if pi == PHASE_POWDER:
                tx: float = -wny
                ty: float = wnx
                vt: float = vxs[i] * tx + vys[i] * ty
                t_damp: float = min(0.80, f_tab[ti] * q * 1.4)
                vxs[i] -= tx * vt * t_damp
                vys[i] -= ty * vt * t_damp
                continue
            drag_w: float = wv_tab[ti] * q
            if drag_w > 0.25:
                drag_w = 0.25
            keep: float = 1.0 - drag_w
            vxs[i] *= keep
            vys[i] *= keep

    def _apply_cached_sph_forces(self, dt: float) -> None:
        """
        Pass 2: pure flat-list pass over cached pairs with zero grid lookups
        or `sqrt()` calls. Uses single-material fast path for pure liquid scenes.
        """
        two_rest: float = 2.0 * REST_DENSITY
        slots: list[int] = self.type_slots
        first_slot: int = slots[0] if slots else self._active_slot
        first_mat: SandboxMaterialDTO = self._materials[first_slot]
        is_single_liquid: bool = (
            phase_to_int(first_mat.phase) == PHASE_LIQUID
            and all(s == first_slot for s in slots)
        )
        if not is_single_liquid:
            self._apply_mobile_forces_multiphase(dt, two_rest)
            self._apply_wall_forces_multiphase(dt, two_rest)
            return

        pressure_k: float = float(first_mat.pressure) * 2.2 * dt
        wall_pressure_k: float = max(float(first_mat.pressure), 140.0) * 2.0 * dt
        cohesion_k: float = float(first_mat.cohesion) * 1.8 * dt
        visc_k: float = float(first_mat.viscosity) * 0.40
        wall_visc_k: float = max(0.04, float(first_mat.viscosity) * 0.30)

        self._apply_mobile_forces(pressure_k, cohesion_k, visc_k, two_rest)
        self._apply_wall_forces(wall_pressure_k, wall_visc_k, two_rest)
