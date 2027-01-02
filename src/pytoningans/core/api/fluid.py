"""
PyToNingans Modding API - Fluid Simulation Protocols and Types
==============================================================
Qt-free interfaces for controlling the per-world 2D fluid simulation exposed
as `world.fluid`.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum, unique
from typing import Optional, Protocol, runtime_checkable


@unique
class FluidRenderMode(StrEnum):
    """Visual rendering mode for the world fluid simulation layer."""

    METABALL = "metaball"
    DROPLET = "droplet"
    PIXEL = "pixel"
    ASCII = "ascii"


@unique
class FluidToolMode(StrEnum):
    """Interactive desktop cursor tool for manipulating fluid."""

    NONE = "none"
    POUR = "pour"
    DRAIN = "drain"
    VORTEX = "vortex"
    FAUCET = "faucet"


@unique
class FluidPresetId(StrEnum):
    """Built-in fluid material preset identifiers."""

    WATER = "water"
    SLIME = "slime"
    LAVA = "lava"
    ZERO_G = "zero_g"


@dataclass(frozen=True, slots=True, kw_only=True)
class FluidMaterialDTO:
    """Visual and physical parameters describing a simulated fluid material."""

    name: str
    color: str
    highlight_color: str
    core_color: str
    gravity: float = 980.0
    viscosity: float = 0.08
    pressure: float = 180.0
    cohesion: float = 18.0
    restitution: float = 0.25
    buoyancy: float = 1.0
    drag: float = 0.88
    damping: float = 0.992
    particle_radius: float = 7.0
    pixel_scale: int = 6
    id: str = "water"
    density_mass: float = 1.0
    damage_per_sec: float = 0.0
    bounce_boost: float = 0.0
    steam_on_water: bool = False


FLUID_PRESETS: dict[FluidPresetId, FluidMaterialDTO] = {
    FluidPresetId.WATER: FluidMaterialDTO(
        id="water",
        name="Water",
        color="#38bdf8",
        highlight_color="#e0f2fe",
        core_color="#0284c7",
        gravity=980.0,
        viscosity=0.07,
        pressure=210.0,
        cohesion=16.0,
        restitution=0.20,
        buoyancy=1.15,
        drag=0.90,
        damping=0.993,
        particle_radius=7.0,
        density_mass=1.0,
        damage_per_sec=0.0,
        bounce_boost=0.0,
        steam_on_water=False,
    ),
    FluidPresetId.SLIME: FluidMaterialDTO(
        id="slime",
        name="Slime",
        color="#4ade80",
        highlight_color="#dcfce7",
        core_color="#15803d",
        gravity=760.0,
        viscosity=0.26,
        pressure=165.0,
        cohesion=58.0,
        restitution=0.55,
        buoyancy=0.85,
        drag=0.78,
        damping=0.990,
        particle_radius=8.5,
        density_mass=1.35,
        damage_per_sec=0.0,
        bounce_boost=0.85,
        steam_on_water=False,
    ),
    FluidPresetId.LAVA: FluidMaterialDTO(
        id="lava",
        name="Lava",
        color="#f97316",
        highlight_color="#fef08a",
        core_color="#b91c1c",
        gravity=640.0,
        viscosity=0.32,
        pressure=155.0,
        cohesion=36.0,
        restitution=0.12,
        buoyancy=0.65,
        drag=0.74,
        damping=0.988,
        particle_radius=8.0,
        density_mass=2.2,
        damage_per_sec=14.0,
        bounce_boost=0.45,
        steam_on_water=True,
    ),
    FluidPresetId.ZERO_G: FluidMaterialDTO(
        id="zero_g",
        name="Zero-G",
        color="#a855f7",
        highlight_color="#f0abfc",
        core_color="#4f46e5",
        gravity=0.0,
        viscosity=0.05,
        pressure=150.0,
        cohesion=48.0,
        restitution=0.72,
        buoyancy=0.0,
        drag=0.94,
        damping=0.995,
        particle_radius=7.5,
        density_mass=0.65,
        damage_per_sec=0.0,
        bounce_boost=0.0,
        steam_on_water=False,
    ),
}


def get_fluid_preset(preset: FluidPresetId | str) -> FluidMaterialDTO:
    """Resolves a built-in fluid material preset, defaulting to Water."""
    if isinstance(preset, FluidPresetId):
        return FLUID_PRESETS[preset]
    normalized: str = str(preset).strip().lower()
    for pid, dto in FLUID_PRESETS.items():
        if pid.value == normalized or dto.name.lower() == normalized:
            return dto
    return FLUID_PRESETS[FluidPresetId.WATER]


@dataclass(frozen=True, slots=True, kw_only=True)
class FluidEmitterInfo:
    """Snapshot describing an active continuous fluid faucet emitter."""

    id: int
    x: float
    y: float
    vx: float
    vy: float
    rate: float
    spread: float
    radius: float
    fluid_type: str = "water"


@dataclass(frozen=True, slots=True, kw_only=True)
class FluidSampleDTO:
    """Local fluid density and average velocity sample around a point."""

    count: int
    vx: float
    vy: float
    density: float
    dominant_type: str = ""
    type_counts: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class FluidContactDTO:
    """Snapshot describing fluid contact with an entity, item, or structure."""

    dominant_type: str
    material: FluidMaterialDTO
    submerged_count: int
    submerged_fraction: float
    flow_vx: float
    flow_vy: float
    type_counts: tuple[tuple[str, int], ...] = ()


@runtime_checkable
class IFluidSimulation(Protocol):
    """Per-world 2D fluid simulation controller exposed as `world.fluid`."""

    @property
    def count(self) -> int:
        ...

    @property
    def max_particles(self) -> int:
        ...

    @property
    def render_mode(self) -> FluidRenderMode:
        ...

    @property
    def material(self) -> FluidMaterialDTO:
        ...

    @property
    def active_type_id(self) -> str:
        ...

    @property
    def fluid_hazards(self) -> bool:
        ...

    @property
    def active_tool(self) -> FluidToolMode:
        ...

    @property
    def is_tool_active(self) -> bool:
        ...

    @property
    def collide_windows(self) -> bool:
        ...

    @property
    def entity_coupling(self) -> bool:
        ...

    @property
    def cursor_wake(self) -> bool:
        ...

    @property
    def brush_radius(self) -> float:
        ...

    @property
    def brush_rate(self) -> float:
        ...

    def apply_preset(self, preset: FluidPresetId | str) -> None:
        ...

    def set_material(self, material: FluidMaterialDTO) -> None:
        ...

    def register_fluid_type(self, type_id: str, material: FluidMaterialDTO) -> str:
        ...

    def get_fluid_material(self, type_id: FluidPresetId | str) -> FluidMaterialDTO:
        ...

    def list_fluid_types(self) -> list[str]:
        ...

    def get_type_counts(self) -> dict[str, int]:
        ...

    def set_active_fluid_type(self, type_id: FluidPresetId | str) -> None:
        ...

    def replace_all_fluid_type(self, type_id: FluidPresetId | str) -> None:
        ...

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
        ...

    def set_render_mode(self, mode: FluidRenderMode | str) -> None:
        ...

    def set_active_tool(
        self,
        tool: FluidToolMode | str,
        *,
        brush_radius: Optional[float] = None,
        brush_rate: Optional[float] = None,
    ) -> None:
        ...

    def set_interaction_flags(
        self,
        *,
        collide_windows: Optional[bool] = None,
        entity_coupling: Optional[bool] = None,
        cursor_wake: Optional[bool] = None,
        fluid_hazards: Optional[bool] = None,
    ) -> None:
        ...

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
        ...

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
        ...

    def drain_circle(self, x: float, y: float, radius: float) -> int:
        ...

    def apply_radial_impulse(
        self,
        x: float,
        y: float,
        radius: float,
        strength: float,
        *,
        swirl: float = 0.0,
    ) -> int:
        ...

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
        ...

    def remove_emitter(self, emitter_id: int) -> bool:
        ...

    def clear_emitters(self) -> None:
        ...

    def list_emitters(self) -> list[FluidEmitterInfo]:
        ...

    def sample_at(self, x: float, y: float, radius: float = 40.0) -> FluidSampleDTO:
        ...

    def clear(self) -> None:
        ...
