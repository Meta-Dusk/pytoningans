"""Entity-fluid reaction effects (Lava damage, Slime bounce, Zero-G float, steam)."""
from __future__ import annotations

import random
from typing import TYPE_CHECKING, Optional, Sequence

if TYPE_CHECKING:
    from ..api.fluid import FluidContactDTO
    from ..entity import BaseEntity
    from ..world import WorldOverlay
    from .solver import FluidSolver

__all__ = ["FluidReactionEngine"]

_STEAM_INTERVAL_SEC: float = 0.08
_STEAM_MIN_SEP_SQ: float = 42.0 * 42.0
_STEAM_MAX_CHECK: int = 48
_STEAM_MAX_EMIT: int = 5
_LAVA_HOP_COOLDOWN_SEC: float = 0.45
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


def _invoke_behavior_hook(obj: BaseEntity, contact: FluidContactDTO) -> bool:
    behavior = getattr(obj, "behavior", None)
    hook = getattr(behavior, "on_fluid_contact", None) if behavior is not None else None
    if not callable(hook):
        return False
    try:
        return bool(hook(obj, contact))
    except Exception:
        return False


class FluidReactionEngine:
    """Dispatches `on_fluid_contact` hooks and applies built-in fluid reactions."""

    def __init__(self) -> None:
        self._burn_accum: dict[int, float] = {}
        self._bounce_cd: dict[int, float] = {}
        self._splash_cd: dict[int, float] = {}
        self._steam_accum: float = 0.0
        self._steam_cursor: int = 0

    def clear(self) -> None:
        self._burn_accum.clear()
        self._bounce_cd.clear()
        self._splash_cd.clear()
        self._steam_accum = 0.0
        self._steam_cursor = 0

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

    def _apply_lava_reaction(
        self,
        obj: BaseEntity,
        eid: int,
        dt: float,
        contact: FluidContactDTO,
        hazards_enabled: bool,
        world: WorldOverlay,
    ) -> None:
        mat = contact.material
        cx: float = float(obj.x()) + 20.0
        cy: float = float(obj.y()) + 20.0
        if mat.bounce_boost > 0.0 and eid not in self._bounce_cd:
            self._bounce_cd[eid] = _LAVA_HOP_COOLDOWN_SEC
            hop: float = max(4.0, 4.5 + mat.bounce_boost * 3.5)
            obj.velocity_y = min(obj.velocity_y, -hop)
            if obj.physics_sys is not None:
                obj.physics_sys.is_grounded = False
            _spawn_fx(
                world,
                cx,
                cy,
                2,
                color=0xFFF97316,
                vx_spread=45.0,
                vy_min=-110.0,
                vy_max=-45.0,
                radius=2.5,
                lifetime=0.38,
                gravity=160.0,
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
        contact: FluidContactDTO,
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
                world,
                float(obj.x()) + 20.0,
                float(obj.y()) + 20.0,
                3,
                color=0xFF4ADE80,
                vx_spread=55.0,
                vy_min=-95.0,
                vy_max=-35.0,
                radius=2.5,
                lifetime=0.4,
                gravity=240.0,
            )

    def _apply_zero_g_reaction(
        self, obj: BaseEntity, dt: float, contact: FluidContactDTO
    ) -> None:
        lift: float = 0.42 * contact.submerged_fraction * (dt * 62.5)
        obj.velocity_y = max(-3.5, obj.velocity_y - lift)
        if contact.submerged_fraction >= 0.25 and obj.physics_sys is not None:
            obj.physics_sys.is_grounded = False

    def _apply_water_splash(
        self,
        obj: BaseEntity,
        eid: int,
        world: WorldOverlay,
    ) -> None:
        if obj.velocity_y > 3.5 and eid not in self._splash_cd:
            self._splash_cd[eid] = _WATER_SPLASH_COOLDOWN_SEC
            _spawn_fx(
                world,
                float(obj.x()) + 20.0,
                float(obj.y()) + 16.0,
                3,
                color=0xFF38BDF8,
                vx_spread=65.0,
                vy_min=-100.0,
                vy_max=-40.0,
                radius=2.2,
                lifetime=0.35,
                gravity=280.0,
            )

    def process_contacts(
        self,
        dt: float,
        contacts: Sequence[tuple[BaseEntity, FluidContactDTO]],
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
            mat = contact.material
            if mat.damage_per_sec > 0.0:
                self._apply_lava_reaction(obj, eid, dt, contact, hazards_enabled, world)
            elif mat.bounce_boost > 0.0:
                self._apply_slime_reaction(obj, eid, contact, world)
            elif mat.gravity <= 50.0:
                self._apply_zero_g_reaction(obj, dt, contact)
            elif mat.id == "water":
                self._apply_water_splash(obj, eid, world)

    def emit_mixing_steam(
        self,
        dt: float,
        solver: FluidSolver,
        world: WorldOverlay,
    ) -> None:
        self._steam_accum += dt
        if self._steam_accum < _STEAM_INTERVAL_SEC:
            return
        self._steam_accum = 0.0

        water_slot: Optional[int] = solver._type_id_to_slot.get("water")
        if water_slot is None:
            return
        lava_slots: set[int] = {
            idx for idx, m in enumerate(solver._materials) if m.steam_on_water
        }
        if not lava_slots:
            return

        slots = solver.type_slots
        n: int = len(slots)
        if n == 0 or water_slot not in slots or not any(s in lava_slots for s in slots):
            return

        xs = solver.xs
        ys = solver.ys
        start: int = self._steam_cursor % n
        checked: int = 0
        emitted_pts: list[tuple[float, float]] = []
        last_idx: int = start

        for offset in range(n):
            idx: int = (start + offset) % n
            last_idx = idx
            if slots[idx] not in lava_slots:
                continue
            checked += 1
            if checked > _STEAM_MAX_CHECK or len(emitted_pts) >= _STEAM_MAX_EMIT:
                break
            lx: float = xs[idx]
            ly: float = ys[idx]
            if any(
                (lx - ex) * (lx - ex) + (ly - ey) * (ly - ey) < _STEAM_MIN_SEP_SQ
                for ex, ey in emitted_pts
            ):
                continue
            hits = solver._collect_in_circle(lx, ly, 24.0)
            if any(slots[j] == water_slot for j in hits):
                _spawn_fx(
                    world,
                    lx,
                    ly - 6.0,
                    1,
                    color=0xB8E2E8F0,
                    vx_spread=20.0,
                    vy_min=-70.0,
                    vy_max=-32.0,
                    radius=random.uniform(3.5, 5.5),
                    lifetime=0.72,
                    gravity=-38.0,
                )
                emitted_pts.append((lx, ly))

        self._steam_cursor = (last_idx + 1) % n
