"""Per-world fluid simulation controller implementing `IFluidSimulation`."""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Optional, Sequence

from PySide6.QtCore import QRect, Qt

from ..api.fluid import (
    FLUID_PRESETS,
    FluidEmitterInfo,
    FluidMaterialDTO,
    FluidPresetId,
    FluidRenderMode,
    FluidSampleDTO,
    FluidToolMode,
)
from ..settings import SettingsManager
from .reactions import FluidReactionEngine
from .renderer import FluidFieldItem
from .solver import FluidSolver

if TYPE_CHECKING:
    from PySide6.QtGui import QMouseEvent
    from ..entity import BaseEntity
    from ..world import WorldOverlay


@dataclass(slots=True, kw_only=True)
class _EmitterRecord:
    id: int
    x: float
    y: float
    vx: float
    vy: float
    rate: float
    spread: float
    radius: float
    fluid_type: str = "water"
    accumulator: float = 0.0


class FluidSimulation:
    """Manages fluid solver, emitters, mouse tools, cursor wake, and rendering."""

    def __init__(self, world: WorldOverlay) -> None:
        self._world: WorldOverlay = world
        self.solver = FluidSolver(
            material=FLUID_PRESETS[FluidPresetId.WATER], max_particles=1000
        )
        self.graphics_item = FluidFieldItem(self)
        self.graphics_item.setVisible(False)

        self._render_mode: FluidRenderMode = FluidRenderMode.METABALL
        self._active_tool: FluidToolMode = FluidToolMode.NONE
        self._collide_windows: bool = True
        self._entity_coupling: bool = True
        self._cursor_wake: bool = True
        self._fluid_hazards: bool = True
        self._reactions = FluidReactionEngine()
        self._brush_radius: float = 44.0
        self._brush_rate: float = 55.0

        self._emitters: list[_EmitterRecord] = []
        self._next_emitter_id: int = 1
        self._brush_down: bool = False
        self._brush_accum: float = 0.0
        self._cursor_pos: Optional[tuple[float, float]] = None
        self._prev_cursor_local: Optional[tuple[float, float]] = None

    # ------------------------------------------------------------------
    # IFluidSimulation properties
    # ------------------------------------------------------------------

    @property
    def count(self) -> int:
        return self.solver.count

    @property
    def max_particles(self) -> int:
        return self.solver.max_particles

    @property
    def active_backend(self) -> str:
        return self.solver.last_backend

    @property
    def render_mode(self) -> FluidRenderMode:
        return self._render_mode

    @property
    def material(self) -> FluidMaterialDTO:
        return self.solver.material

    @property
    def active_type_id(self) -> str:
        return self.solver.active_type_id

    @property
    def fluid_hazards(self) -> bool:
        return self._fluid_hazards

    @property
    def active_tool(self) -> FluidToolMode:
        return self._active_tool

    @property
    def is_tool_active(self) -> bool:
        return self._active_tool != FluidToolMode.NONE

    @property
    def collide_windows(self) -> bool:
        return self._collide_windows

    @property
    def entity_coupling(self) -> bool:
        return self._entity_coupling

    @property
    def cursor_wake(self) -> bool:
        return self._cursor_wake

    @property
    def brush_radius(self) -> float:
        return self._brush_radius

    @property
    def brush_rate(self) -> float:
        return self._brush_rate

    @property
    def cursor_pos(self) -> Optional[tuple[float, float]]:
        return self._cursor_pos

    @property
    def has_activity(self) -> bool:
        return self.solver.count > 0 or bool(self._emitters) or self.is_tool_active

    # ------------------------------------------------------------------
    # Configuration & material API
    # ------------------------------------------------------------------

    def set_bounds(self, width: float, height: float) -> None:
        self.graphics_item.set_bounds(width, height)

    def apply_preset(self, preset: FluidPresetId | str) -> None:
        self.set_active_fluid_type(preset)

    def set_material(self, material: FluidMaterialDTO) -> None:
        self.solver.material = material
        self.graphics_item.update_dirty_region()

    def register_fluid_type(self, type_id: str, material: FluidMaterialDTO) -> str:
        slot: int = self.solver.register_material(type_id, material)
        self.graphics_item.update_dirty_region()
        return self.solver.get_material_by_slot(slot).id

    def get_fluid_material(self, type_id: FluidPresetId | str) -> FluidMaterialDTO:
        return self.solver.get_material(type_id)

    def list_fluid_types(self) -> list[str]:
        return self.solver.list_type_ids()

    def get_type_counts(self) -> dict[str, int]:
        return self.solver.get_type_counts()

    def set_active_fluid_type(self, type_id: FluidPresetId | str) -> None:
        self.solver.set_active_type(type_id)
        self.graphics_item.update_dirty_region()

    def replace_all_fluid_type(self, type_id: FluidPresetId | str) -> None:
        self.solver.replace_all_type(type_id)
        self.graphics_item.update_dirty_region()

    def update_physics(
        self,
        *,
        gravity: Optional[float] = None,
        viscosity: Optional[float] = None,
        pressure: Optional[float] = None,
        cohesion: Optional[float] = None,
        restitution: Optional[float] = None,
        buoyancy: Optional[float] = None,
        drag: Optional[float] = None,
        damping: Optional[float] = None,
        particle_radius: Optional[float] = None,
        pixel_scale: Optional[int] = None,
        max_particles: Optional[int] = None,
    ) -> None:
        mat: FluidMaterialDTO = self.solver.material
        self.solver.material = replace(
            mat,
            gravity=float(gravity) if gravity is not None else mat.gravity,
            viscosity=(
                max(0.0, float(viscosity)) if viscosity is not None else mat.viscosity
            ),
            pressure=max(0.0, float(pressure)) if pressure is not None else mat.pressure,
            cohesion=max(0.0, float(cohesion)) if cohesion is not None else mat.cohesion,
            restitution=(
                max(0.0, min(0.95, float(restitution)))
                if restitution is not None
                else mat.restitution
            ),
            buoyancy=max(0.0, float(buoyancy)) if buoyancy is not None else mat.buoyancy,
            drag=max(0.1, min(1.0, float(drag))) if drag is not None else mat.drag,
            damping=(
                max(0.9, min(1.0, float(damping))) if damping is not None else mat.damping
            ),
            particle_radius=max(3.0, min(32.0, float(particle_radius)))
            if particle_radius is not None
            else mat.particle_radius,
            pixel_scale=max(2, min(16, int(pixel_scale)))
            if pixel_scale is not None
            else mat.pixel_scale,
        )
        if max_particles is not None:
            self.solver.set_max_particles(max_particles)
        self.graphics_item.update_dirty_region()

    def set_render_mode(self, mode: FluidRenderMode | str) -> None:
        if isinstance(mode, FluidRenderMode):
            self._render_mode = mode
        else:
            norm: str = str(mode).strip().lower()
            try:
                self._render_mode = FluidRenderMode(norm)
            except ValueError:
                self._render_mode = FluidRenderMode.METABALL
        self.graphics_item.update_dirty_region()

    def set_active_tool(
        self,
        tool: FluidToolMode | str,
        *,
        brush_radius: Optional[float] = None,
        brush_rate: Optional[float] = None,
    ) -> None:
        if brush_radius is not None:
            self._brush_radius = max(12.0, min(180.0, float(brush_radius)))
        if brush_rate is not None:
            self._brush_rate = max(5.0, min(240.0, float(brush_rate)))

        if isinstance(tool, FluidToolMode):
            new_tool = tool
        else:
            try:
                new_tool = FluidToolMode(str(tool).strip().lower())
            except ValueError:
                new_tool = FluidToolMode.NONE

        self._active_tool = new_tool
        if new_tool == FluidToolMode.NONE:
            self._brush_down = False
            self._brush_accum = 0.0
            if not self._world.entity_manager.spawning_system.is_active:
                self._world.view.viewport().unsetCursor()
        else:
            self._world.view.viewport().setCursor(Qt.CursorShape.CrossCursor)
            self.graphics_item.setVisible(True)

        self._world.sync_input_capture()
        self.graphics_item.update_dirty_region()

    def set_interaction_flags(
        self,
        *,
        collide_windows: Optional[bool] = None,
        entity_coupling: Optional[bool] = None,
        cursor_wake: Optional[bool] = None,
        fluid_hazards: Optional[bool] = None,
    ) -> None:
        if collide_windows is not None:
            self._collide_windows = bool(collide_windows)
        if entity_coupling is not None:
            self._entity_coupling = bool(entity_coupling)
        if cursor_wake is not None:
            self._cursor_wake = bool(cursor_wake)
        if fluid_hazards is not None:
            self._fluid_hazards = bool(fluid_hazards)

    # ------------------------------------------------------------------
    # Simulation operations
    # ------------------------------------------------------------------

    def spawn_particle(
        self,
        x: float,
        y: float,
        vx: float = 0.0,
        vy: float = 0.0,
        *,
        recycle: bool = False,
        fluid_type: Optional[FluidPresetId | str] = None,
    ) -> bool:
        ok: bool = self.solver.spawn_particle(
            x, y, vx, vy, recycle=recycle, fluid_type=fluid_type
        )
        if ok:
            self.graphics_item.setVisible(True)
        return ok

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
        fluid_type: Optional[FluidPresetId | str] = None,
    ) -> int:
        spawned: int = self.solver.spawn_burst(
            x,
            y,
            count,
            radius=radius,
            vx=vx,
            vy=vy,
            speed_spread=speed_spread,
            recycle=recycle,
            fluid_type=fluid_type,
        )
        if spawned > 0:
            self.graphics_item.setVisible(True)
            self.graphics_item.update_dirty_region()
        return spawned

    def push_from_rising_floor(
        self,
        new_floor_y: float,
        rise_px: float,
        *,
        horizontal_bounds: Optional[tuple[float, float]] = None,
    ) -> int:
        lifted: int = self.solver.push_from_rising_floor(
            new_floor_y, rise_px, horizontal_bounds=horizontal_bounds
        )
        if lifted > 0:
            self.graphics_item.update_dirty_region()
        return lifted

    def drain_circle(self, x: float, y: float, radius: float) -> int:
        removed: int = self.solver.drain_circle(x, y, radius)
        if removed > 0:
            self.graphics_item.update_dirty_region()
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
        return self.solver.apply_radial_impulse(
            x, y, radius, strength, swirl=swirl
        )

    def add_emitter(
        self,
        x: float,
        y: float,
        *,
        vx: float = 0.0,
        vy: float = 170.0,
        rate: float = 45.0,
        spread: float = 28.0,
        radius: float = 10.0,
        fluid_type: Optional[FluidPresetId | str] = None,
    ) -> int:
        eid: int = self._next_emitter_id
        self._next_emitter_id += 1
        resolved_type: str = self.solver.get_material_by_slot(
            self.solver.resolve_slot(fluid_type)
        ).id
        self._emitters.append(
            _EmitterRecord(
                id=eid,
                x=float(x),
                y=float(y),
                vx=float(vx),
                vy=float(vy),
                rate=max(1.0, float(rate)),
                spread=max(0.0, float(spread)),
                radius=max(0.0, float(radius)),
                fluid_type=resolved_type,
            )
        )
        self.graphics_item.setVisible(True)
        self.graphics_item.update_dirty_region()
        return eid

    def remove_emitter(self, emitter_id: int) -> bool:
        for idx, em in enumerate(self._emitters):
            if em.id == emitter_id:
                self._emitters.pop(idx)
                self.graphics_item.update_dirty_region()
                return True
        return False

    def clear_emitters(self) -> None:
        if self._emitters:
            self._emitters.clear()
            self.graphics_item.update_dirty_region()

    def list_emitters(self) -> list[FluidEmitterInfo]:
        return [
            FluidEmitterInfo(
                id=em.id,
                x=em.x,
                y=em.y,
                vx=em.vx,
                vy=em.vy,
                rate=em.rate,
                spread=em.spread,
                radius=em.radius,
                fluid_type=em.fluid_type,
            )
            for em in self._emitters
        ]

    def sample_at(self, x: float, y: float, radius: float = 40.0) -> FluidSampleDTO:
        return self.solver.sample_at(x, y, radius)

    def clear(self) -> None:
        self._emitters.clear()
        self._reactions.clear()
        self.solver.clear()
        self.graphics_item.update_dirty_region()
        if not self.is_tool_active:
            self.graphics_item.setVisible(False)

    def cleanup(self) -> None:
        self._brush_down = False
        self._brush_accum = 0.0
        self._cursor_pos = None
        self._prev_cursor_local = None
        if self._active_tool != FluidToolMode.NONE:
            self._active_tool = FluidToolMode.NONE
            if not self._world.entity_manager.spawning_system.is_active:
                self._world.view.viewport().unsetCursor()
            self._world.sync_input_capture()
        self._emitters.clear()
        self._reactions.clear()
        self.solver.clear()
        self.graphics_item.update_dirty_region()
        self.graphics_item.setVisible(False)

    # ------------------------------------------------------------------
    # Mouse tool handlers (active only when is_tool_active is True)
    # ------------------------------------------------------------------

    def _remove_nearest_emitter(
        self, x: float, y: float, max_dist: float = 48.0
    ) -> bool:
        best_idx: int = -1
        best_d2: float = max_dist * max_dist
        for idx, em in enumerate(self._emitters):
            dx: float = em.x - x
            dy: float = em.y - y
            d2: float = dx * dx + dy * dy
            if d2 <= best_d2:
                best_d2 = d2
                best_idx = idx
        if best_idx >= 0:
            self._emitters.pop(best_idx)
            self.graphics_item.update_dirty_region()
            return True
        return False

    def handle_mouse_press(self, event: QMouseEvent) -> bool:
        if not self.is_tool_active:
            return False
        pt = self._world.view.mapToScene(event.position().toPoint())
        x: float = float(pt.x())
        y: float = float(pt.y())
        self._cursor_pos = (x, y)

        if event.button() == Qt.MouseButton.RightButton:
            self.set_active_tool(FluidToolMode.NONE)
            return True

        if (
            event.button() == Qt.MouseButton.MiddleButton
            and self._active_tool == FluidToolMode.FAUCET
        ):
            self._remove_nearest_emitter(x, y, max_dist=40.0)
            return True

        if event.button() == Qt.MouseButton.LeftButton:
            if self._active_tool == FluidToolMode.FAUCET:
                # Toggle off if clicking directly on an existing faucet
                if not self._remove_nearest_emitter(x, y, max_dist=20.0):
                    self.add_emitter(x, y, vx=0.0, vy=170.0, rate=self._brush_rate)
            else:
                self._brush_down = True
                if self._active_tool == FluidToolMode.POUR:
                    self.spawn_burst(
                        x, y, count=10,
                        radius=self._brush_radius * 0.45, speed_spread=55.0
                    )
                elif self._active_tool == FluidToolMode.DRAIN:
                    self.drain_circle(x, y, self._brush_radius)
                elif self._active_tool == FluidToolMode.VORTEX:
                    self.apply_radial_impulse(
                        x, y, self._brush_radius * 1.6, strength=340.0, swirl=520.0
                    )
            self.graphics_item.update_dirty_region()
            return True
        return False

    def handle_mouse_move(self, event: QMouseEvent) -> bool:
        if not self.is_tool_active:
            return False
        pt = self._world.view.mapToScene(event.position().toPoint())
        self._cursor_pos = (float(pt.x()), float(pt.y()))
        self.graphics_item.update_dirty_region()
        return self._brush_down

    def handle_mouse_release(self, event: QMouseEvent) -> bool:
        if not self.is_tool_active:
            return False
        if event.button() == Qt.MouseButton.LeftButton and self._brush_down:
            self._brush_down = False
            self._brush_accum = 0.0
            return True
        return False

    # ------------------------------------------------------------------
    # Per-frame tick
    # ------------------------------------------------------------------

    def _step_emitters(self, dt: float) -> None:
        for em in self._emitters:
            em.accumulator += em.rate * dt
            to_spawn: int = int(em.accumulator)
            if to_spawn <= 0:
                continue
            em.accumulator -= float(to_spawn)
            self.solver.spawn_burst(
                em.x,
                em.y,
                to_spawn,
                radius=em.radius,
                vx=em.vx,
                vy=em.vy,
                speed_spread=em.spread,
                recycle=True,
                fluid_type=em.fluid_type,
            )

    def _step_active_brush(
        self, dt: float, cursor_local: Optional[tuple[float, float]]
    ) -> None:
        if not self._brush_down or not self.is_tool_active:
            return
        pos: Optional[tuple[float, float]] = (
            cursor_local if cursor_local is not None else self._cursor_pos
        )
        if pos is None:
            return
        self._cursor_pos = pos
        x, y = pos
        if self._active_tool == FluidToolMode.POUR:
            self._brush_accum += self._brush_rate * dt
            to_spawn: int = int(self._brush_accum)
            if to_spawn > 0:
                self._brush_accum -= float(to_spawn)
                dvx: float = 0.0
                dvy: float = 0.0
                if self._prev_cursor_local is not None:
                    dvx = max(-240.0, min(240.0, (x - self._prev_cursor_local[0]) * 8.0))
                    dvy = max(-240.0, min(240.0, (y - self._prev_cursor_local[1]) * 8.0))
                self.solver.spawn_burst(
                    x, y,
                    to_spawn,
                    radius=self._brush_radius * 0.5,
                    vx=dvx,
                    vy=dvy + 35.0,
                    speed_spread=55.0,
                    recycle=True,
                )
        elif self._active_tool == FluidToolMode.DRAIN:
            self.drain_circle(x, y, self._brush_radius)
        elif self._active_tool == FluidToolMode.VORTEX:
            self.apply_radial_impulse(
                x, y, self._brush_radius * 1.6, strength=340.0, swirl=520.0
            )

    def _apply_cursor_wake(self, cursor_local: Optional[tuple[float, float]]) -> None:
        prev: Optional[tuple[float, float]] = self._prev_cursor_local
        self._prev_cursor_local = cursor_local
        if (
            not self._cursor_wake or
            self._brush_down or
            self.solver.count == 0 or
            cursor_local is None or
            prev is None
        ):
            return
        cdx: float = cursor_local[0] - prev[0]
        cdy: float = cursor_local[1] - prev[1]
        spd: float = math.hypot(cdx, cdy)
        if spd <= 2.0 or spd >= 260.0:
            return
        self.solver.apply_cursor_wake(
            cursor_local[0], cursor_local[1], cdx, cdy, radius=38.0
        )

    def update(
        self,
        dt_sec: float,
        bounds_w: float,
        bounds_h: float,
        *,
        window_rects: Sequence[QRect] = (),
        taskbar_rects: Sequence[QRect] = (),
        solid_colliders: Optional[Sequence[tuple[BaseEntity, QRect]]] = None,
        entities: Sequence[BaseEntity] = (),
        items: Sequence[BaseEntity] = (),
        cursor_local: Optional[tuple[float, float]] = None,
        use_gpu: bool = False,
    ) -> int:
        if cursor_local is not None and self.is_tool_active:
            self._cursor_pos = cursor_local

        dt: float = min(0.025, max(0.001, float(dt_sec)))
        if self._emitters:
            self._step_emitters(dt)
        self._step_active_brush(dt, cursor_local)
        self._apply_cursor_wake(cursor_local)

        obstacles: list[tuple[float, float, float, float]] = []
        if self._collide_windows:
            for r in window_rects:
                if r.width() > 0 and r.height() > 0:
                    obstacles.append(
                        (
                            float(r.left()),
                            float(r.top()),
                            float(r.right()),
                            float(r.bottom())
                        )
                    )
        if solid_colliders:
            for _obj, sr in solid_colliders:
                if sr.width() > 0 and sr.height() > 0:
                    obstacles.append(
                        (
                            float(sr.left()),
                            float(sr.top()),
                            float(sr.right()),
                            float(sr.bottom())
                        )
                    )

        taskbar_obs: list[tuple[float, float, float, float]] = []
        if taskbar_rects and SettingsManager.get().settings.enable_taskbar_physics:
            for r in taskbar_rects:
                if r.width() > 0 and r.height() > 0:
                    taskbar_obs.append(
                        (
                            float(r.left()),
                            float(r.top()),
                            float(r.right()),
                            float(r.bottom())
                        )
                    )

        surviving: int = self.solver.step(
            dt,
            bounds_w,
            bounds_h,
            obstacle_rects=obstacles,
            taskbar_rects=taskbar_obs,
            use_gpu=use_gpu,
        )
        if surviving > 0 and self._entity_coupling:
            contacts = self.solver.couple_entities(dt, entities, items)
            self._reactions.process_contacts(
                dt,
                contacts,
                hazards_enabled=self._fluid_hazards,
                world=self._world,
            )
        if surviving > 1:
            self._reactions.emit_mixing_steam(dt, self.solver, self._world)

        if self.has_activity:
            if not self.graphics_item.isVisible():
                self.graphics_item.setVisible(True)
            self.graphics_item.update_dirty_region()
        elif self.graphics_item.isVisible():
            self.graphics_item.update_dirty_region()
            self.graphics_item.setVisible(False)
        return surviving
