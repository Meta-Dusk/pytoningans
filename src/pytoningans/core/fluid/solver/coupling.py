"""Two-way fluid/entity buoyancy, drag, and splashing coupling mixin."""
from __future__ import annotations

import math
from typing import TYPE_CHECKING, Sequence

from ...entity.physics.helpers import get_compound_body_bounds
from .base import FluidSolverBase
from .constants import FRAME_TO_SEC, SEC_TO_FRAME
from .grid import _clamp_cell

if TYPE_CHECKING:
    from ...api.fluid import FluidMaterialDTO
    from ...entity import BaseEntity


class EntityCouplingMixin(FluidSolverBase):
    """Couples moving entities/items with local SPH fluid cells."""

    def _is_couplable_body(self, obj: BaseEntity) -> bool:
        return (
            not obj.is_dragged and
            obj.is_physics_enabled and
            obj.locks.physics and
            not getattr(obj, "is_dead", False) and
            not getattr(obj, "is_held", False)
        )

    def _interact_body_particle(
        self,
        i: int,
        ecx: float,
        ecy: float,
        inner_rx: float,
        inner_ry: float,
        mv_kick_x: float,
        mv_kick_y: float,
        splash_up: float,
        dt: float,
    ) -> None:
        dx: float = self.xs[i] - ecx
        dy: float = self.ys[i] - ecy
        kick_x: float = mv_kick_x
        kick_y: float = mv_kick_y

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

        self.vxs[i] += kick_x
        self.vys[i] += kick_y

    def _scan_body_cell(
        self,
        cell_idx: int,
        n_fluid: int,
        bounds: tuple[float, float, float, float],
        center: tuple[float, float],
        inner_r: tuple[float, float],
        kicks: tuple[float, float, float],
        dt: float,
    ) -> tuple[int, float, float]:
        ex_l, ex_t, ex_r, ex_b = bounds
        ecx, ecy = center
        inner_rx, inner_ry = inner_r
        mv_kick_x, mv_kick_y, splash_up = kicks
        xs: list[float] = self.xs
        ys: list[float] = self.ys
        vxs: list[float] = self.vxs
        vys: list[float] = self.vys
        pnext: list[int] = self._particle_next

        submerged: int = 0
        sum_fvx: float = 0.0
        sum_fvy: float = 0.0
        i: int = self._cell_head[cell_idx]
        while i != -1:
            if i < n_fluid and ex_l <= xs[i] <= ex_r and ex_t <= ys[i] <= ex_b:
                submerged += 1
                sum_fvx += vxs[i]
                sum_fvy += vys[i]
                self._interact_body_particle(
                    i, ecx, ecy, inner_rx, inner_ry, mv_kick_x, mv_kick_y, splash_up, dt
                )
            i = pnext[i]
        return submerged, sum_fvx, sum_fvy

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
        bounds: tuple[float, float, float, float] = (el - r, et - r, er + r, eb + r)
        center: tuple[float, float] = ((el + er) * 0.5, (et + eb) * 0.5)
        inner_r: tuple[float, float] = (
            max(4.0, (er - el) * 0.35),
            max(4.0, (eb - et) * 0.35),
        )
        evx: float = float(obj.velocity_x) * FRAME_TO_SEC
        evy: float = float(obj.velocity_y) * FRAME_TO_SEC
        kicks: tuple[float, float, float] = (
            max(-180.0, min(180.0, evx * 0.22)),
            max(-180.0, min(180.0, evy * 0.22)),
            min(190.0, (evy - 140.0) * 0.4) if evy > 140.0 else 0.0,
        )

        inv_cs: float = 1.0 / self._cell_size
        cols: int = self._grid_cols
        max_cx: int = cols - 1
        max_cy: int = self._grid_rows - 1
        x0: int = _clamp_cell(bounds[0], inv_cs, max_cx)
        x1: int = _clamp_cell(bounds[2], inv_cs, max_cx)
        y0: int = _clamp_cell(bounds[1], inv_cs, max_cy)
        y1: int = _clamp_cell(bounds[3], inv_cs, max_cy)

        submerged: int = 0
        sum_fvx: float = 0.0
        sum_fvy: float = 0.0
        for ny_cell in range(y0, y1 + 1):
            row_off: int = ny_cell * cols
            for nx_cell in range(x0, x1 + 1):
                c_sub, c_vx, c_vy = self._scan_body_cell(
                    row_off + nx_cell, n_fluid, bounds, center, inner_r, kicks, dt
                )
                submerged += c_sub
                sum_fvx += c_vx
                sum_fvy += c_vy

        if submerged == 0:
            return

        box_area: float = max(400.0, (er - el) * (eb - et))
        sub_frac: float = min(1.0, submerged / max(3.0, box_area / (r * r * 6.5)))

        if buoyancy > 0.0:
            obj.velocity_y -= buoyancy * sub_frac * 0.52 * time_scale
            if obj.velocity_y < -5.0:
                obj.velocity_y = -5.0

        cur_vx: float = (
            max(-1.8, min(1.8, (sum_fvx / submerged) * SEC_TO_FRAME)) * 0.22
        )
        cur_vy: float = (
            max(-2.2, min(2.2, (sum_fvy / submerged) * SEC_TO_FRAME)) * 0.25
        )
        drag_k: float = drag_base ** (sub_frac * time_scale)
        obj.velocity_x = cur_vx + (obj.velocity_x - cur_vx) * drag_k
        obj.velocity_y = cur_vy + (obj.velocity_y - cur_vy) * drag_k

        if (
            buoyancy >= 0.8 and
            sub_frac >= 0.35 and
            obj.velocity_y < -0.25 and
            obj.physics_sys is not None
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

        mat: FluidMaterialDTO = self.material
        r: float = max(3.0, float(mat.particle_radius))
        active_bb = self._last_active_bounds
        overlapping: list[BaseEntity] = []
        for group in (entities, items):
            for obj in group:
                if not self._is_couplable_body(obj):
                    continue
                if active_bb is not None:
                    hb = get_compound_body_bounds(obj)
                    if hb.width() <= 0 or hb.height() <= 0:
                        continue
                    el: float = obj.x() + hb.x() - r
                    et: float = obj.y() + hb.y() - r
                    er: float = el + hb.width() + r * 2.0
                    eb: float = et + hb.height() + r * 2.0
                    if (
                        er < active_bb.left() or
                        el > active_bb.right() or
                        eb < active_bb.top() or
                        et > active_bb.bottom()
                    ):
                        continue
                overlapping.append(obj)

        if not overlapping:
            return
        if self._grid_count != n_fluid:
            self._rebuild_mobile_grid()

        dt: float = min(0.025, max(0.001, float(dt_sec)))
        time_scale: float = dt * FRAME_TO_SEC
        buoyancy: float = float(mat.buoyancy)
        drag_base: float = max(0.1, min(1.0, float(mat.drag)))
        for obj in overlapping:
            self._couple_single_body(
                obj, dt, time_scale, n_fluid, r, buoyancy, drag_base
            )
