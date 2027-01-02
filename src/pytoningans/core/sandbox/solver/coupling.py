"""Two-way sandbox/entity buoyancy, drag, splashing, and contact DTO coupling mixin."""
from __future__ import annotations

import math
from typing import TYPE_CHECKING, Optional, Sequence

from ...api.sandbox import SandboxContactDTO, SandboxMaterialPhase
from ...entity.physics.helpers import get_compound_body_bounds
from .base import SandboxSolverBase
from .constants import FRAME_TO_SEC, SEC_TO_FRAME
from .grid import _clamp_cell

if TYPE_CHECKING:
    from PySide6.QtCore import QRect, QRectF
    from ...api.sandbox import SandboxMaterialDTO
    from ...entity import BaseEntity


class EntityCouplingMixin(SandboxSolverBase):
    """Couples moving entities/items with local multi-phase sandbox cells."""

    def _is_couplable_body(self, obj: BaseEntity) -> bool:
        return (
            not obj.is_dragged
            and obj.is_physics_enabled
            and obj.locks.physics
            and not getattr(obj, "is_dead", False)
            and not getattr(obj, "is_held", False)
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
        n_particles: int,
        bounds: tuple[float, float, float, float],
        center: tuple[float, float],
        inner_r: tuple[float, float],
        kicks: tuple[float, float, float],
        dt: float,
        slot_counts: dict[int, int],
    ) -> tuple[int, int, float, float]:
        ex_l, ex_t, ex_r, ex_b = bounds
        ecx, ecy = center
        inner_rx, inner_ry = inner_r
        mv_kick_x, mv_kick_y, splash_up = kicks
        xs: list[float] = self.xs
        ys: list[float] = self.ys
        vxs: list[float] = self.vxs
        vys: list[float] = self.vys
        slots: list[int] = self.type_slots
        mats: list[SandboxMaterialDTO] = self._materials
        pnext: list[int] = self._particle_next

        submerged: int = 0
        mobile_count: int = 0
        sum_fvx: float = 0.0
        sum_fvy: float = 0.0
        i: int = self._cell_head[cell_idx]
        while i != -1:
            if i < n_particles and ex_l <= xs[i] <= ex_r and ex_t <= ys[i] <= ex_b:
                submerged += 1
                sl: int = slots[i]
                slot_counts[sl] = slot_counts.get(sl, 0) + 1
                if mats[sl].phase != SandboxMaterialPhase.SOLID:
                    mobile_count += 1
                    sum_fvx += vxs[i]
                    sum_fvy += vys[i]
                    self._interact_body_particle(
                        i, ecx, ecy, inner_rx, inner_ry,
                        mv_kick_x, mv_kick_y, splash_up, dt,
                    )
            i = pnext[i]
        return submerged, mobile_count, sum_fvx, sum_fvy

    def _build_contact_dto(
        self,
        submerged: int,
        mobile_count: int,
        sub_frac: float,
        avg_vx: float,
        avg_vy: float,
        slot_counts: dict[int, int],
    ) -> tuple[SandboxContactDTO, float, float]:
        mats: list[SandboxMaterialDTO] = self._materials
        dom_slot: int = max(slot_counts, key=lambda k: slot_counts[k])
        dom_mat: SandboxMaterialDTO = mats[dom_slot]
        buoy_sum: float = 0.0
        drag_sum: float = 0.0
        type_pairs: list[tuple[str, int]] = []
        for sl, cnt in sorted(slot_counts.items(), key=lambda kv: -kv[1]):
            m: SandboxMaterialDTO = mats[sl]
            if m.phase != SandboxMaterialPhase.SOLID:
                if m.phase != SandboxMaterialPhase.GAS:
                    buoy_sum += float(m.buoyancy) * cnt
                drag_sum += max(0.1, min(1.0, float(m.drag))) * cnt
            type_pairs.append((m.id, cnt))
        contact = SandboxContactDTO(
            dominant_type=dom_mat.id,
            material=dom_mat,
            submerged_count=submerged,
            submerged_fraction=sub_frac,
            flow_vx=avg_vx,
            flow_vy=avg_vy,
            type_counts=tuple(type_pairs),
        )
        if mobile_count <= 0:
            return contact, 0.0, 1.0
        return contact, buoy_sum / mobile_count, drag_sum / mobile_count

    def _couple_single_body(
        self,
        obj: BaseEntity,
        dt: float,
        time_scale: float,
        n_particles: int,
        r: float,
    ) -> Optional[SandboxContactDTO]:
        hb = get_compound_body_bounds(obj)
        if hb.width() <= 0 or hb.height() <= 0:
            return None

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
        mobile_count: int = 0
        sum_fvx: float = 0.0
        sum_fvy: float = 0.0
        slot_counts: dict[int, int] = {}
        for ny_cell in range(y0, y1 + 1):
            row_off: int = ny_cell * cols
            for nx_cell in range(x0, x1 + 1):
                c_sub, c_mob, c_vx, c_vy = self._scan_body_cell(
                    row_off + nx_cell,
                    n_particles,
                    bounds,
                    center,
                    inner_r,
                    kicks,
                    dt,
                    slot_counts,
                )
                submerged += c_sub
                mobile_count += c_mob
                sum_fvx += c_vx
                sum_fvy += c_vy

        if submerged == 0:
            return None

        box_area: float = max(400.0, (er - el) * (eb - et))
        denom: float = max(3.0, box_area / (r * r * 6.5))
        sub_frac: float = min(1.0, submerged / denom)
        avg_vx: float = sum_fvx / mobile_count if mobile_count > 0 else 0.0
        avg_vy: float = sum_fvy / mobile_count if mobile_count > 0 else 0.0
        contact, buoyancy, drag_base = self._build_contact_dto(
            submerged, mobile_count, sub_frac, avg_vx, avg_vy, slot_counts
        )

        if mobile_count <= 0:
            return contact

        mobile_frac: float = min(1.0, mobile_count / denom)
        if buoyancy > 0.0:
            obj.velocity_y -= buoyancy * mobile_frac * 0.52 * time_scale
            if obj.velocity_y < -5.0:
                obj.velocity_y = -5.0

        cur_vx: float = max(-1.8, min(1.8, avg_vx * SEC_TO_FRAME)) * 0.22
        cur_vy: float = max(-2.2, min(2.2, avg_vy * SEC_TO_FRAME)) * 0.25
        drag_k: float = drag_base ** (mobile_frac * time_scale)
        obj.velocity_x = cur_vx + (obj.velocity_x - cur_vx) * drag_k
        obj.velocity_y = cur_vy + (obj.velocity_y - cur_vy) * drag_k

        if (
            buoyancy >= 0.8 and
            mobile_frac >= 0.35 and
            obj.velocity_y < -0.25 and
            obj.physics_sys is not None
        ):
            obj.physics_sys.is_grounded = False
        return contact

    def _collect_overlapping_bodies(
        self,
        entities: Sequence[BaseEntity],
        items: Sequence[BaseEntity],
        r: float,
    ) -> list[BaseEntity]:
        active_bb = self._last_active_bounds
        overlapping: list[BaseEntity] = []
        for group in (entities, items):
            for obj in group:
                if not self._is_couplable_body(obj):
                    continue
                if active_bb is not None and not _overlaps_bounds(obj, active_bb, r):
                    continue
                overlapping.append(obj)
        return overlapping

    def couple_entities(
        self,
        dt_sec: float,
        entities: Sequence[BaseEntity],
        items: Sequence[BaseEntity],
    ) -> list[tuple[BaseEntity, SandboxContactDTO]]:
        """
        Applies calm 2-way buoyancy/drag (sandbox -> entity) and splashing
        (entity -> mobile particles), returning per-body `SandboxContactDTO` records.
        """
        n_particles: int = len(self.xs)
        if n_particles == 0 or (not entities and not items) or self._grid_cols <= 0:
            return []

        r: float = max(3.0, float(self.material.particle_radius))
        overlapping = self._collect_overlapping_bodies(entities, items, r)
        if not overlapping:
            return []
        if self._grid_count != n_particles:
            self._rebuild_mobile_grid()

        dt: float = min(0.025, max(0.001, float(dt_sec)))
        time_scale: float = dt * FRAME_TO_SEC
        contacts: list[tuple[BaseEntity, SandboxContactDTO]] = []
        for obj in overlapping:
            contact = self._couple_single_body(obj, dt, time_scale, n_particles, r)
            if contact is not None:
                contacts.append((obj, contact))
        return contacts


def _overlaps_bounds(obj: BaseEntity, active_bb: QRectF, r: float) -> bool:
    hb: QRect = get_compound_body_bounds(obj)
    if hb.width() <= 0 or hb.height() <= 0:
        return False
    el: float = obj.x() + hb.x() - r
    et: float = obj.y() + hb.y() - r
    er: float = el + hb.width() + r * 2.0
    eb: float = et + hb.height() + r * 2.0
    return not (
        er < active_bb.left() or
        el > active_bb.right() or
        eb < active_bb.top() or
        et > active_bb.bottom()
    )
