"""Entity-sandbox reactions and cross-material chemistry engine."""
from __future__ import annotations

import random
from typing import TYPE_CHECKING, Optional, Sequence

from ..api.sandbox import SandboxMaterialPhase

if TYPE_CHECKING:
    from ..api.sandbox import SandboxContactDTO, SandboxMaterialDTO
    from ..entity import BaseEntity
    from ..world import WorldOverlay
    from .solver import SandboxSolver

__all__ = ["SandboxReactionEngine"]

_CHEM_INTERVAL_SEC: float = 0.06
_CHEM_MIN_SEP_SQ: float = 42.0 * 42.0
_CHEM_MAX_CHECK: int = 64
_STEAM_MAX_EMIT: int = 5
_BLAST_MAX_PER_TICK: int = 4
_DECAY_SCAN_LIMIT: int = 96
_HAZARD_HOP_COOLDOWN_SEC: float = 0.45
_SLIME_BOUNCE_COOLDOWN_SEC: float = 0.18
_WATER_SPLASH_COOLDOWN_SEC: float = 0.22


def _spawn_fx(
    world: WorldOverlay,
    x: float,
    y: float,
    count: int,
    *,
    color: int,
    vx_spread: float,
    vy_min: float,
    vy_max: float,
    radius: float,
    lifetime: float,
    gravity: float,
) -> None:
    bf = getattr(world, "batched_field", None)
    if bf is None:
        return
    for _ in range(count):
        bf.add_particle(
            x + random.uniform(-12.0, 12.0),
            y + random.uniform(-6.0, 6.0),
            random.uniform(-vx_spread, vx_spread),
            random.uniform(vy_min, vy_max),
            radius=radius,
            lifetime=lifetime,
            gravity=gravity,
            color=color,
            fade_out=True,
            collide_windows=False,
        )


def _invoke_behavior_hook(obj: BaseEntity, contact: SandboxContactDTO) -> bool:
    behavior = getattr(obj, "behavior", None)
    hook = (
        getattr(behavior, "on_sandbox_contact", None)
        if behavior is not None
        else None
    )
    if not callable(hook):
        return False
    try:
        return bool(hook(obj, contact))
    except Exception:
        return False


def _set_particle_slot(solver: SandboxSolver, idx: int, slot: int) -> None:
    was_solid: bool = (
        solver._materials[solver.type_slots[idx]].phase == SandboxMaterialPhase.SOLID
    )
    is_solid: bool = solver._materials[slot].phase == SandboxMaterialPhase.SOLID
    solver.type_slots[idx] = slot
    if is_solid:
        solver.vxs[idx] = 0.0
        solver.vys[idx] = 0.0
    if was_solid or is_solid:
        solver.invalidate_solid_hitboxes()


class SandboxReactionEngine:
    """Handles entity-material contacts, gas decay, and cross-material chemistry."""

    def __init__(self) -> None:
        self._burn_accum: dict[int, float] = {}
        self._bounce_cd: dict[int, float] = {}
        self._splash_cd: dict[int, float] = {}
        self._chem_accum: float = 0.0
        self._chem_cursor: int = 0
        self._decay_cursor: int = 0

    def clear(self) -> None:
        self._burn_accum.clear()
        self._bounce_cd.clear()
        self._splash_cd.clear()
        self._chem_accum = 0.0
        self._chem_cursor = 0
        self._decay_cursor = 0

    def _tick_cooldowns(self, dt: float, alive_ids: set[int]) -> None:
        for table in (self._bounce_cd, self._splash_cd):
            stale: list[int] = [
                eid for eid in table if eid not in alive_ids or table[eid] - dt <= 0.0
            ]
            for eid in stale:
                table.pop(eid, None)
            for eid in table:
                table[eid] -= dt
        for eid in [eid for eid in self._burn_accum if eid not in alive_ids]:
            self._burn_accum.pop(eid, None)

    def _apply_hazard_reaction(
        self,
        obj: BaseEntity,
        eid: int,
        dt: float,
        contact: SandboxContactDTO,
        hazards_enabled: bool,
        world: WorldOverlay,
    ) -> None:
        mat = contact.material
        cx: float = float(obj.x()) + 20.0
        cy: float = float(obj.y()) + 20.0
        if mat.bounce_boost > 0.0 and eid not in self._bounce_cd:
            self._bounce_cd[eid] = _HAZARD_HOP_COOLDOWN_SEC
            hop: float = max(4.0, 4.5 + mat.bounce_boost * 3.5)
            obj.velocity_y = min(obj.velocity_y, -hop)
            if obj.physics_sys is not None:
                obj.physics_sys.is_grounded = False
            fx_color: int = 0xFFA3E635 if mat.corrosive else 0xFFF97316
            _spawn_fx(
                world, cx, cy, 2,
                color=fx_color, vx_spread=45.0, vy_min=-110.0, vy_max=-45.0,
                radius=2.5, lifetime=0.38, gravity=160.0,
            )

        if not hazards_enabled or getattr(obj, "is_dead", False):
            return
        take_dmg = getattr(obj, "take_damage", None)
        if not callable(take_dmg):
            return
        tick_threshold: float = max(1.0, float(mat.damage_per_sec) * 0.5)
        accum: float = self._burn_accum.get(eid, 0.0) + float(mat.damage_per_sec) * dt
        if accum >= tick_threshold:
            dmg: int = max(1, int(accum))
            self._burn_accum[eid] = accum - float(dmg)
            take_dmg(dmg)
            return
        self._burn_accum[eid] = accum

    def _apply_slime_reaction(
        self,
        obj: BaseEntity,
        eid: int,
        contact: SandboxContactDTO,
        world: WorldOverlay,
    ) -> None:
        mat = contact.material
        if (
            obj.velocity_y > 1.8 and
            contact.submerged_fraction >= 0.15 and
            eid not in self._bounce_cd
        ):
            self._bounce_cd[eid] = _SLIME_BOUNCE_COOLDOWN_SEC
            obj.velocity_y = -min(
                12.0, max(4.5, obj.velocity_y * (0.65 + mat.bounce_boost * 0.5))
            )
            if obj.physics_sys is not None:
                obj.physics_sys.is_grounded = False
            _spawn_fx(
                world, float(obj.x()) + 20.0, float(obj.y()) + 20.0, 3,
                color=0xFF4ADE80, vx_spread=55.0, vy_min=-95.0, vy_max=-35.0,
                radius=2.5, lifetime=0.4, gravity=240.0,
            )

    def _apply_zero_g_reaction(
        self, obj: BaseEntity, dt: float, contact: SandboxContactDTO
    ) -> None:
        lift: float = 0.42 * contact.submerged_fraction * (dt * 62.5)
        obj.velocity_y = max(-3.5, obj.velocity_y - lift)
        if contact.submerged_fraction >= 0.25 and obj.physics_sys is not None:
            obj.physics_sys.is_grounded = False

    def _apply_water_splash(
        self, obj: BaseEntity, eid: int, world: WorldOverlay
    ) -> None:
        if obj.velocity_y > 3.5 and eid not in self._splash_cd:
            self._splash_cd[eid] = _WATER_SPLASH_COOLDOWN_SEC
            _spawn_fx(
                world, float(obj.x()) + 20.0, float(obj.y()) + 16.0, 3,
                color=0xFF38BDF8, vx_spread=65.0, vy_min=-100.0, vy_max=-40.0,
                radius=2.2, lifetime=0.35, gravity=280.0,
            )

    def process_contacts(
        self,
        dt: float,
        contacts: Sequence[tuple[BaseEntity, SandboxContactDTO]],
        *,
        hazards_enabled: bool,
        world: WorldOverlay,
    ) -> None:
        alive_ids: set[int] = {id(obj) for obj, _ in contacts}
        self._tick_cooldowns(dt, alive_ids)
        for obj, contact in contacts:
            if _invoke_behavior_hook(obj, contact):
                continue
            eid: int = id(obj)
            mat: SandboxMaterialDTO = contact.material
            if mat.damage_per_sec > 0.0:
                self._apply_hazard_reaction(obj, eid, dt, contact, hazards_enabled, world)
            elif mat.bounce_boost > 0.0:
                self._apply_slime_reaction(obj, eid, contact, world)
            elif mat.gravity <= 50.0 and mat.phase == SandboxMaterialPhase.LIQUID:
                self._apply_zero_g_reaction(obj, dt, contact)
            elif mat.id == "water":
                self._apply_water_splash(obj, eid, world)

    def _decay_gases(
        self,
        step_dt: float,
        solver: SandboxSolver,
        world: WorldOverlay
    ) -> None:
        n: int = len(solver.type_slots)
        if n == 0:
            return
        mats: list[SandboxMaterialDTO] = solver._materials
        slots: list[int] = solver.type_slots
        ys: list[float] = solver.ys
        xs: list[float] = solver.xs
        start: int = self._decay_cursor % n
        scan_count: int = min(n, _DECAY_SCAN_LIMIT)
        remove_indices: list[int] = []
        last_idx: int = start
        for offset in range(scan_count):
            idx: int = (start + offset) % n
            last_idx = idx
            mat = mats[slots[idx]]
            if mat.decay_rate <= 0.0:
                continue
            rate: float = float(mat.decay_rate)
            if ys[idx] < 48.0:
                rate *= 2.5
            # Compensate for rolling scan stride so average lifetime matches decay_rate
            eff_prob: float = min(0.95, rate * step_dt * (float(n) / float(scan_count)))
            if random.random() < eff_prob:
                remove_indices.append(idx)
                if mat.id == "fire":
                    _spawn_fx(
                        world, xs[idx], ys[idx] - 4.0, 1,
                        color=0x8894A3B8, vx_spread=16.0, vy_min=-55.0, vy_max=-25.0,
                        radius=3.5, lifetime=0.45, gravity=-30.0,
                    )
        self._decay_cursor = (last_idx + 1) % n
        if remove_indices:
            for idx in sorted(remove_indices, reverse=True):
                solver._swap_remove(idx)

    def _react_lava_contact(
        self,
        idx: int,
        neighbors: list[int],
        solver: SandboxSolver,
        world: WorldOverlay,
        steam_pts: list[tuple[float, float]],
        slots_by_id: dict[str, int],
    ) -> bool:
        slots: list[int] = solver.type_slots
        mats: list[SandboxMaterialDTO] = solver._materials
        water_slot: Optional[int] = slots_by_id.get("water")
        stone_slot: Optional[int] = slots_by_id.get("stone")
        steam_slot: Optional[int] = slots_by_id.get("steam")
        fire_slot: Optional[int] = slots_by_id.get("fire")
        lx: float = solver.xs[idx]
        ly: float = solver.ys[idx]
        for j in neighbors:
            if j == idx:
                continue
            mj: SandboxMaterialDTO = mats[slots[j]]
            if water_slot is not None and slots[j] == water_slot:
                if (
                    len(steam_pts) < _STEAM_MAX_EMIT
                    and not any(
                        (lx - ex) * (lx - ex) + (ly - ey) * (ly - ey) < _CHEM_MIN_SEP_SQ
                        for ex, ey in steam_pts
                    )
                ):
                    _spawn_fx(
                        world, lx, ly - 6.0, 1,
                        color=0xB8E2E8F0, vx_spread=20.0, vy_min=-70.0, vy_max=-32.0,
                        radius=random.uniform(3.5, 5.5), lifetime=0.72, gravity=-38.0,
                    )
                    steam_pts.append((lx, ly))
                if stone_slot is not None and random.random() < 0.25:
                    _set_particle_slot(solver, idx, stone_slot)
                if steam_slot is not None and random.random() < 0.45:
                    _set_particle_slot(solver, j, steam_slot)
                    solver.vys[j] = min(solver.vys[j], -50.0)
                return True
            if mj.melts_to and mj.melts_to in slots_by_id:
                _set_particle_slot(solver, j, slots_by_id[mj.melts_to])
                _spawn_fx(
                    world, solver.xs[j], solver.ys[j] - 4.0, 1,
                    color=0x90E2E8F0, vx_spread=16.0, vy_min=-50.0, vy_max=-20.0,
                    radius=3.0, lifetime=0.45, gravity=-28.0,
                )
                return True
            if (
                mj.flammable and
                not mj.explosive and
                fire_slot is not None and
                random.random() < 0.35
            ):
                _set_particle_slot(solver, j, fire_slot)
                solver.vys[j] = -60.0
                return True
        return False

    def _react_heat_with_powder_or_fuel(
        self,
        idx: int,
        neighbors: list[int],
        solver: SandboxSolver,
        world: WorldOverlay,
        blasts: list[tuple[float, float]],
        to_remove: set[int],
        slots_by_id: dict[str, int],
    ) -> bool:
        slots: list[int] = solver.type_slots
        mats: list[SandboxMaterialDTO] = solver._materials
        fire_slot: Optional[int] = slots_by_id.get("fire")
        water_slot: Optional[int] = slots_by_id.get("water")
        steam_slot: Optional[int] = slots_by_id.get("steam")
        self_mat: SandboxMaterialDTO = mats[slots[idx]]
        for j in neighbors:
            if j == idx or j in to_remove:
                continue
            mj: SandboxMaterialDTO = mats[slots[j]]
            if mj.explosive and len(blasts) < _BLAST_MAX_PER_TICK:
                bx, by = solver.xs[j], solver.ys[j]
                blasts.append((bx, by))
                if fire_slot is not None:
                    _set_particle_slot(solver, j, fire_slot)
                else:
                    to_remove.add(j)
                _spawn_fx(
                    world, bx, by, 6,
                    color=0xFFFBBF24, vx_spread=160.0, vy_min=-160.0, vy_max=80.0,
                    radius=3.5, lifetime=0.42, gravity=120.0,
                )
                return True
            if self_mat.id == "fire":
                if (
                    water_slot is not None and
                    slots[j] == water_slot and
                    steam_slot is not None
                ):
                    _set_particle_slot(solver, idx, steam_slot)
                    solver.vys[idx] = -55.0
                    _spawn_fx(
                        world, solver.xs[idx], solver.ys[idx] - 4.0, 1,
                        color=0xB8E2E8F0, vx_spread=18.0, vy_min=-65.0, vy_max=-30.0,
                        radius=4.0, lifetime=0.60, gravity=-34.0,
                    )
                    return True
                if mj.melts_to and mj.melts_to in slots_by_id:
                    _set_particle_slot(solver, j, slots_by_id[mj.melts_to])
                    return True
                if mj.flammable and fire_slot is not None:
                    chance: float = 0.35 if mj.id == "oil" else 0.20
                    if random.random() < chance:
                        _set_particle_slot(solver, j, fire_slot)
                        solver.vys[j] = -55.0
                        return True
        return False

    def _react_acid_contact(
        self,
        idx: int,
        neighbors: list[int],
        solver: SandboxSolver,
        world: WorldOverlay,
        to_remove: set[int],
    ) -> None:
        slots: list[int] = solver.type_slots
        mats: list[SandboxMaterialDTO] = solver._materials
        for j in neighbors:
            if j == idx or j in to_remove:
                continue
            if mats[slots[j]].dissolvable and random.random() < 0.22:
                _spawn_fx(
                    world, solver.xs[j], solver.ys[j] - 4.0, 2,
                    color=0xFFA3E635, vx_spread=35.0, vy_min=-70.0, vy_max=-25.0,
                    radius=2.5, lifetime=0.38, gravity=40.0,
                )
                to_remove.add(j)
                if random.random() < 0.50:
                    to_remove.add(idx)
                return

    def step_material_chemistry(
        self,
        dt: float,
        solver: SandboxSolver,
        world: WorldOverlay,
        *,
        reactions_enabled: bool = True,
    ) -> None:
        self._chem_accum += dt
        if self._chem_accum < _CHEM_INTERVAL_SEC:
            return
        step_dt: float = self._chem_accum
        self._chem_accum = 0.0

        self._decay_gases(step_dt, solver, world)
        if not reactions_enabled:
            return

        n: int = len(solver.type_slots)
        if n < 2:
            return
        if solver._grid_count != n and solver._grid_cols > 0:
            solver._rebuild_mobile_grid()

        slots: list[int] = solver.type_slots
        mats: list[SandboxMaterialDTO] = solver._materials
        slots_by_id: dict[str, int] = solver._type_id_to_slot
        start: int = self._chem_cursor % n
        checked: int = 0
        last_idx: int = start
        steam_pts: list[tuple[float, float]] = []
        blasts: list[tuple[float, float]] = []
        to_remove: set[int] = set()

        for offset in range(n):
            idx: int = (start + offset) % n
            last_idx = idx
            if idx in to_remove:
                continue
            mat: SandboxMaterialDTO = mats[slots[idx]]
            if not (mat.steam_on_water or mat.id == "fire" or mat.corrosive):
                continue
            checked += 1
            if checked > _CHEM_MAX_CHECK:
                break
            neighbors = solver._collect_in_circle(solver.xs[idx], solver.ys[idx], 24.0)
            if mat.steam_on_water:
                if not self._react_heat_with_powder_or_fuel(
                    idx, neighbors, solver, world, blasts, to_remove, slots_by_id
                ):
                    self._react_lava_contact(
                        idx, neighbors, solver, world, steam_pts, slots_by_id
                    )
            elif mat.id == "fire":
                self._react_heat_with_powder_or_fuel(
                    idx, neighbors, solver, world, blasts, to_remove, slots_by_id
                )
            elif mat.corrosive:
                self._react_acid_contact(idx, neighbors, solver, world, to_remove)

        self._chem_cursor = (last_idx + 1) % n
        for bx, by in blasts:
            solver.apply_radial_impulse(bx, by, radius=95.0, strength=460.0)
        if to_remove:
            for ridx in sorted(to_remove, reverse=True):
                solver._swap_remove(ridx)
