"""
Public SandboxSolver facade composing grid, SPH/multi-phase, boundary, and coupling mixins.
"""
from __future__ import annotations

import math, random
from dataclasses import replace
from typing import TYPE_CHECKING, Optional, Sequence

from PySide6.QtCore import QRect, QRectF

from ...api.sandbox import (
    SANDBOX_PRESETS,
    SandboxMaterialDTO,
    SandboxMaterialPhase,
    SandboxPresetId,
    SandboxSampleDTO,
)
from .boundaries import BoundaryCollisionMixin
from .constants import MAX_SANDBOX_TYPES
from .coupling import EntityCouplingMixin
from .gpu_backend import get_shared_sandbox_gpu_backend
from .grid import SandboxGridMixin
from .solid_hitboxes import build_solid_hitbox_rects
from .sph_pass import SphPassMixin

if TYPE_CHECKING:
    from .constants import RectBounds


class SandboxSolver(
    SandboxGridMixin,
    SphPassMixin,
    BoundaryCollisionMixin,
    EntityCouplingMixin,
):
    """
    Compact flat-list 2D multi-phase sandbox solver (Liquid SPH, granular
    Powder with Coulomb friction, static Solid terrain, and buoyant Gas).
    """

    def __init__(
        self,
        *,
        material: Optional[SandboxMaterialDTO] = None,
        max_particles: int = 1000,
    ) -> None:
        self.xs: list[float] = []
        self.ys: list[float] = []
        self.vxs: list[float] = []
        self.vys: list[float] = []
        self.densities: list[float] = []
        self.type_slots: list[int] = []
        self._materials: list[SandboxMaterialDTO] = list(SANDBOX_PRESETS.values())
        self._type_id_to_slot: dict[str, int] = {
            pid.value: idx for idx, pid in enumerate(SANDBOX_PRESETS.keys())
        }
        self._active_slot: int = 0
        if material is not None:
            norm_id: str = str(material.id or "water").strip().lower()
            slot: int = self.register_material(norm_id, material)
            self._active_slot = slot
        self.max_particles: int = max(1, int(max_particles))
        self._recycle_cursor: int = 0

        self._wall_xs: list[float] = []
        self._wall_ys: list[float] = []
        self._wall_cache_key: Optional[tuple[tuple[int, int, int, int], ...]] = None
        self._wall_step_key: int = 0

        self._cell_head: list[int] = []
        self._particle_next: list[int] = []
        self._used_cells: list[int] = []
        self._wall_head: list[int] = []
        self._wall_next: list[int] = []
        self._used_wall_cells: list[int] = []
        self._grid_cols: int = 0
        self._grid_rows: int = 0
        self._cell_size: float = 20.0
        self._grid_count: int = 0
        self._wall_grid_dirty: bool = True
        self._wall_version: int = 0
        self._last_backend: str = "CPU"

        self._pair_i: list[int] = []
        self._pair_j: list[int] = []
        self._pair_nx: list[float] = []
        self._pair_ny: list[float] = []
        self._pair_q: list[float] = []

        self._wpair_i: list[int] = []
        self._wpair_nx: list[float] = []
        self._wpair_ny: list[float] = []
        self._wpair_q: list[float] = []

        self._last_active_bounds: Optional[QRectF] = None
        self._solid_hitbox_rects: list[QRect] = []
        self._solid_rects_dirty: bool = False
        self._solid_hitbox_radius_key: int = 0

    @property
    def material(self) -> SandboxMaterialDTO:
        return self._materials[self._active_slot]

    @material.setter
    def material(self, value: SandboxMaterialDTO) -> None:
        cur_id: str = self._materials[self._active_slot].id
        updated: SandboxMaterialDTO = (
            value if value.id == cur_id else replace(value, id=cur_id)
        )
        self._materials[self._active_slot] = updated
        self._solid_rects_dirty = True

    @property
    def active_type_id(self) -> str:
        return self._materials[self._active_slot].id

    @property
    def count(self) -> int:
        return len(self.xs)

    def register_material(self, type_id: str, material: SandboxMaterialDTO) -> int:
        norm: str = str(type_id).strip().lower() or "water"
        mat: SandboxMaterialDTO = (
            material if material.id == norm else replace(material, id=norm)
        )
        existing: Optional[int] = self._type_id_to_slot.get(norm)
        if existing is not None:
            self._materials[existing] = mat
            self._solid_rects_dirty = True
            return existing
        if len(self._materials) >= MAX_SANDBOX_TYPES:
            return self._active_slot
        slot: int = len(self._materials)
        self._materials.append(mat)
        self._type_id_to_slot[norm] = slot
        self._solid_rects_dirty = True
        return slot

    def resolve_slot(self, material_type: Optional[SandboxPresetId | str]) -> int:
        if material_type is None:
            return self._active_slot
        norm: str = (
            material_type.value
            if isinstance(material_type, SandboxPresetId)
            else str(material_type).strip().lower()
        )
        existing: Optional[int] = self._type_id_to_slot.get(norm)
        if existing is not None:
            return existing
        for pid, dto in SANDBOX_PRESETS.items():
            if pid.value == norm or dto.name.lower() == norm:
                return self._type_id_to_slot[pid.value]
        return self._active_slot

    def get_material(self, type_id: SandboxPresetId | str) -> SandboxMaterialDTO:
        return self._materials[self.resolve_slot(type_id)]

    def get_material_by_slot(self, slot: int) -> SandboxMaterialDTO:
        if 0 <= slot < len(self._materials):
            return self._materials[slot]
        return self._materials[0]

    def list_type_ids(self) -> list[str]:
        return [m.id for m in self._materials]

    def get_type_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        mats: list[SandboxMaterialDTO] = self._materials
        for sl in self.type_slots:
            tid: str = mats[sl].id
            counts[tid] = counts.get(tid, 0) + 1
        return counts

    def set_active_type(self, type_id: SandboxPresetId | str) -> int:
        self._active_slot = self.resolve_slot(type_id)
        return self._active_slot

    def replace_all_type(self, type_id: SandboxPresetId | str) -> None:
        slot: int = self.resolve_slot(type_id)
        self._active_slot = slot
        if self.type_slots:
            self.type_slots = [slot] * len(self.type_slots)
            if self._materials[slot].phase == SandboxMaterialPhase.SOLID:
                self.vxs = [0.0] * len(self.vxs)
                self.vys = [0.0] * len(self.vys)
        self._solid_rects_dirty = True

    @property
    def wall_particle_count(self) -> int:
        return len(self._wall_xs)

    @property
    def active_bounds(self) -> Optional[QRectF]:
        return self._last_active_bounds

    @property
    def last_backend(self) -> str:
        return self._last_backend

    def invalidate_solid_hitboxes(self) -> None:
        self._solid_rects_dirty = True

    def get_solid_hitbox_rects(self) -> list[QRect]:
        if not self.xs:
            self._solid_hitbox_rects.clear()
            self._solid_rects_dirty = False
            return self._solid_hitbox_rects
        r_key: int = int(round(max(3.0, float(self.material.particle_radius)) * 10.0))
        if self._solid_rects_dirty or r_key != self._solid_hitbox_radius_key:
            self._solid_hitbox_rects = build_solid_hitbox_rects(
                self.xs,
                self.ys,
                self.type_slots,
                self._materials,
                self.material.particle_radius,
            )
            self._solid_hitbox_radius_key = r_key
            self._solid_rects_dirty = False
        return self._solid_hitbox_rects

    @property
    def has_solid_hitboxes(self) -> bool:
        return bool(self.get_solid_hitbox_rects())

    def clear(self) -> None:
        self.xs.clear()
        self.ys.clear()
        self.vxs.clear()
        self.vys.clear()
        self.densities.clear()
        self.type_slots.clear()
        self._recycle_cursor = 0
        self._clear_mobile_grid()
        self._clear_pairs()
        self._grid_count = 0
        self._last_active_bounds = None
        self._solid_hitbox_rects.clear()
        self._solid_rects_dirty = False

    def set_max_particles(self, value: int) -> None:
        self.max_particles = max(1, int(value))
        if len(self.xs) > self.max_particles:
            del self.xs[self.max_particles :]
            del self.ys[self.max_particles :]
            del self.vxs[self.max_particles :]
            del self.vys[self.max_particles :]
            del self.densities[self.max_particles :]
            del self.type_slots[self.max_particles :]
            self._grid_count = 0
            self._solid_rects_dirty = True
        if self._recycle_cursor >= len(self.xs):
            self._recycle_cursor = 0

    def _swap_remove(self, idx: int) -> None:
        if self._materials[self.type_slots[idx]].phase == SandboxMaterialPhase.SOLID:
            self._solid_rects_dirty = True
        last: int = len(self.xs) - 1
        if idx != last:
            self.xs[idx] = self.xs[last]
            self.ys[idx] = self.ys[last]
            self.vxs[idx] = self.vxs[last]
            self.vys[idx] = self.vys[last]
            self.type_slots[idx] = self.type_slots[last]
            if idx < len(self.densities) and last < len(self.densities):
                self.densities[idx] = self.densities[last]
        self.xs.pop()
        self.ys.pop()
        self.vxs.pop()
        self.vys.pop()
        self.type_slots.pop()
        if self.densities:
            self.densities.pop()
        self._grid_count = 0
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
        material_type: Optional[SandboxPresetId | str] = None,
    ) -> bool:
        slot: int = self.resolve_slot(material_type)
        is_solid: bool = self._materials[slot].phase == SandboxMaterialPhase.SOLID
        p_vx: float = 0.0 if is_solid else float(vx)
        p_vy: float = 0.0 if is_solid else float(vy)
        n: int = len(self.xs)
        if n >= self.max_particles:
            if not recycle or n == 0:
                return False
            idx: int = self._recycle_cursor % n
            was_solid: bool = (
                self._materials[self.type_slots[idx]].phase
                == SandboxMaterialPhase.SOLID
            )
            self.xs[idx] = float(x)
            self.ys[idx] = float(y)
            self.vxs[idx] = p_vx
            self.vys[idx] = p_vy
            self.type_slots[idx] = slot
            if idx < len(self.densities):
                self.densities[idx] = 1.0
            self._recycle_cursor = (idx + 1) % n
            self._grid_count = 0
            if was_solid or is_solid:
                self._solid_rects_dirty = True
            return True
        self.xs.append(float(x))
        self.ys.append(float(y))
        self.vxs.append(p_vx)
        self.vys.append(p_vy)
        self.densities.append(1.0)
        self.type_slots.append(slot)
        self._grid_count = 0
        if is_solid:
            self._solid_rects_dirty = True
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
        material_type: Optional[SandboxPresetId | str] = None,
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
            ok: bool = self.spawn_particle(
                px, py,
                vx + math.cos(sang) * spd,
                vy + math.sin(sang) * spd,
                recycle=recycle,
                material_type=material_type,
            )
            if ok:
                spawned += 1
            elif not recycle:
                break
        return spawned

    def drain_circle(self, x: float, y: float, radius: float) -> int:
        hits: list[int] = self._collect_in_circle(x, y, radius)
        if not hits:
            return 0
        hits.sort(reverse=True)
        for idx in hits:
            self._swap_remove(idx)
        if not self.xs:
            self._last_active_bounds = None
        return len(hits)

    def apply_radial_impulse(
        self,
        x: float,
        y: float,
        radius: float,
        strength: float,
        *,
        swirl: float = 0.0,
    ) -> int:
        hits: list[int] = self._collect_in_circle(x, y, radius)
        if not hits:
            return 0
        inv_r: float = 1.0 / radius
        xs: list[float] = self.xs
        ys: list[float] = self.ys
        vxs: list[float] = self.vxs
        vys: list[float] = self.vys
        slots: list[int] = self.type_slots
        mats: list[SandboxMaterialDTO] = self._materials
        affected: int = 0
        for i in hits:
            if mats[slots[i]].phase == SandboxMaterialPhase.SOLID:
                continue
            dx: float = xs[i] - x
            dy: float = ys[i] - y
            d2: float = dx * dx + dy * dy
            d: float = math.sqrt(d2) if d2 > 1e-6 else 1.0
            nx: float = dx / d if d2 > 1e-6 else 1.0
            ny: float = dy / d if d2 > 1e-6 else 0.0
            falloff: float = 1.0 - min(1.0, d * inv_r)
            vxs[i] += (nx * strength - ny * swirl) * falloff
            vys[i] += (ny * strength + nx * swirl) * falloff
            affected += 1
        return affected

    def apply_cursor_wake(
        self,
        cx: float,
        cy: float,
        cdx: float,
        cdy: float,
        *,
        radius: float = 38.0,
    ) -> int:
        """Applies directional wake velocity to mobile particles near the moving cursor."""
        hits: list[int] = self._collect_in_circle(cx, cy, radius)
        if not hits:
            return 0
        inv_r: float = 1.0 / radius
        xs: list[float] = self.xs
        ys: list[float] = self.ys
        vxs: list[float] = self.vxs
        vys: list[float] = self.vys
        slots: list[int] = self.type_slots
        mats: list[SandboxMaterialDTO] = self._materials
        push_x: float = cdx * 16.0
        push_y: float = cdy * 16.0
        affected: int = 0
        for i in hits:
            if mats[slots[i]].phase == SandboxMaterialPhase.SOLID:
                continue
            d: float = math.hypot(xs[i] - cx, ys[i] - cy)
            falloff: float = 1.0 - min(1.0, d * inv_r)
            vxs[i] += push_x * falloff
            vys[i] += push_y * falloff
            affected += 1
        return affected

    def push_from_rising_floor(
        self,
        new_floor_y: float,
        rise_px: float,
        *,
        horizontal_bounds: Optional[tuple[float, float]] = None,
    ) -> int:
        """Lifts mobile particles upward when an auto-hide taskbar rises."""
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
        slots: list[int] = self.type_slots
        mats: list[SandboxMaterialDTO] = self._materials
        for i in range(n):
            if mats[slots[i]].phase == SandboxMaterialPhase.SOLID:
                continue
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

    def sample_at(self, x: float, y: float, radius: float = 40.0) -> SandboxSampleDTO:
        hits: list[int] = self._collect_in_circle(x, y, radius)
        count: int = len(hits)
        if count == 0:
            return SandboxSampleDTO(count=0, vx=0.0, vy=0.0, density=0.0)
        vxs: list[float] = self.vxs
        vys: list[float] = self.vys
        slots: list[int] = self.type_slots
        mats: list[SandboxMaterialDTO] = self._materials
        sum_vx: float = sum(vxs[i] for i in hits)
        sum_vy: float = sum(vys[i] for i in hits)
        tcounts: dict[str, int] = {}
        for i in hits:
            tid: str = mats[slots[i]].id
            tcounts[tid] = tcounts.get(tid, 0) + 1
        ordered: tuple[tuple[str, int], ...] = tuple(
            sorted(tcounts.items(), key=lambda kv: -kv[1])
        )
        dom_type: str = ordered[0][0] if ordered else ""
        pr: float = max(3.0, self.material.particle_radius)
        capacity: float = max(1.0, (math.pi * radius * radius) / (pr * pr * 3.2))
        return SandboxSampleDTO(
            count=count,
            vx=sum_vx / count,
            vy=sum_vy / count,
            density=min(1.0, count / capacity),
            dominant_type=dom_type,
            type_counts=ordered,
        )

    def _substep(
        self,
        n: int,
        dt: float,
        bounds_w: float,
        bounds_h: float,
        h2: float,
        inv_h: float,
        r: float,
        obstacle_rects: Sequence[RectBounds],
        taskbar_rects: Sequence[RectBounds],
    ) -> RectBounds:
        self._rebuild_mobile_grid()
        self._build_pairs_and_densities(n, h2, inv_h)
        self._apply_cached_sph_forces(dt)
        return self._integrate_and_collide(
            n, dt, bounds_w, bounds_h, r, obstacle_rects, taskbar_rects
        )

    def step(
        self,
        dt_sec: float,
        bounds_w: float,
        bounds_h: float,
        *,
        obstacle_rects: Sequence[RectBounds] = (),
        taskbar_rects: Sequence[RectBounds] = (),
        use_gpu: bool = False,
    ) -> int:
        n: int = len(self.xs)
        if n == 0:
            self._last_active_bounds = None
            return 0

        dt: float = min(0.025, max(0.001, float(dt_sec)))
        r: float = max(3.0, float(self.material.particle_radius))
        h: float = max(14.0, r * 2.4)
        h2: float = h * h
        inv_h: float = 1.0 / h

        all_walls: Sequence[RectBounds]
        if obstacle_rects and taskbar_rects:
            all_walls = (*obstacle_rects, *taskbar_rects)
        elif obstacle_rects:
            all_walls = obstacle_rects
        else:
            all_walls = taskbar_rects

        self._ensure_grid_dims(bounds_w, bounds_h, h)
        self._sync_wall_particles(all_walls, max(10.0, h * 0.65))
        self._rebuild_wall_grid_if_dirty()

        if use_gpu:
            gpu = get_shared_sandbox_gpu_backend()
            if gpu is not None:
                gpu_substeps: int = 2 if dt > 0.012 else 1
                ok: bool = gpu.step_particles(
                    self.xs,
                    self.ys,
                    self.vxs,
                    self.vys,
                    bounds_w=bounds_w,
                    bounds_h=bounds_h,
                    dt=dt,
                    substeps=gpu_substeps,
                    material=self.material,
                    type_slots=self.type_slots,
                    materials=self._materials,
                    h=h,
                    cols=self._grid_cols,
                    rows=self._grid_rows,
                    wall_xs=self._wall_xs,
                    wall_ys=self._wall_ys,
                    wall_head=self._wall_head,
                    wall_next=self._wall_next,
                    wall_version=self._wall_version,
                    obstacle_rects=obstacle_rects,
                    taskbar_rects=taskbar_rects,
                )
                if ok:
                    self._grid_count = 0
                    self._last_backend = "GPU (GL 4.3)"
                    bb_l: float = min(self.xs)
                    bb_r: float = max(self.xs)
                    bb_t: float = min(self.ys)
                    bb_b: float = max(self.ys)
                    pad_gpu: float = h + 12.0
                    self._last_active_bounds = QRectF(
                        bb_l - pad_gpu,
                        bb_t - pad_gpu,
                        (bb_r - bb_l) + pad_gpu * 2.0,
                        (bb_b - bb_t) + pad_gpu * 2.0,
                    )
                    return n

        self._last_backend = "CPU"
        substeps: int = 2 if dt > 0.020 else 1
        sub_dt: float = dt / float(substeps)
        bb_l = bb_t = bb_r = bb_b = 0.0
        for _ in range(substeps):
            bb_l, bb_t, bb_r, bb_b = self._substep(
                n,
                sub_dt,
                bounds_w,
                bounds_h,
                h2,
                inv_h,
                r,
                obstacle_rects,
                taskbar_rects,
            )

        pad: float = h + 12.0
        self._last_active_bounds = QRectF(
            bb_l - pad,
            bb_t - pad,
            (bb_r - bb_l) + pad * 2.0,
            (bb_b - bb_t) + pad * 2.0,
        )
        return n
