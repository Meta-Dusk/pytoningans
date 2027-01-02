"""
PyToNingans Modding API - Sandbox Simulation Protocols and Types
================================================================
Qt-free interfaces for controlling the per-world 2D multi-material sandbox
simulation exposed as `world.sandbox`.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum, unique
from typing import Optional, Protocol, runtime_checkable


@unique
class SandboxMaterialPhase(StrEnum):
    """Physical phase determining particle dynamics and rendering style."""

    LIQUID = "liquid"
    POWDER = "powder"
    SOLID = "solid"
    GAS = "gas"


@unique
class SandboxRenderMode(StrEnum):
    """Visual rendering mode for the world sandbox simulation layer."""

    METABALL = "metaball"
    DROPLET = "droplet"
    PIXEL = "pixel"
    ASCII = "ascii"


@unique
class SandboxToolMode(StrEnum):
    """Interactive desktop cursor tool for manipulating sandbox materials."""

    NONE = "none"
    POUR = "pour"
    DRAIN = "drain"
    VORTEX = "vortex"
    FAUCET = "faucet"


@unique
class SandboxPresetId(StrEnum):
    """Built-in sandbox material preset identifiers across all 4 phases."""

    # Liquids
    WATER = "water"
    OIL = "oil"
    SLIME = "slime"
    LAVA = "lava"
    ACID = "acid"
    ZERO_G = "zero_g"

    # Powders
    SAND = "sand"
    SNOW = "snow"
    GUNPOWDER = "gunpowder"

    # Solids
    STONE = "stone"
    WOOD = "wood"
    ICE = "ice"

    # Gases
    FIRE = "fire"
    STEAM = "steam"


@dataclass(frozen=True, slots=True, kw_only=True)
class SandboxMaterialDTO:
    """Visual, physical, and chemical parameters describing a sandbox material."""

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
    phase: SandboxMaterialPhase = SandboxMaterialPhase.LIQUID
    density_mass: float = 1.0
    friction: float = 0.0
    damage_per_sec: float = 0.0
    bounce_boost: float = 0.0
    steam_on_water: bool = False
    flammable: bool = False
    explosive: bool = False
    corrosive: bool = False
    dissolvable: bool = False
    melts_to: str = ""
    decay_rate: float = 0.0
    description: str = ""


SANDBOX_PRESETS: dict[SandboxPresetId, SandboxMaterialDTO] = {
    SandboxPresetId.WATER: SandboxMaterialDTO(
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
        phase=SandboxMaterialPhase.LIQUID,
        density_mass=1.0,
        description="Liquid · Classic flowing water. Cools lava into stone and puts out fire.",
    ),
    SandboxPresetId.OIL: SandboxMaterialDTO(
        id="oil",
        name="Oil",
        color="#854d0e",
        highlight_color="#eab308",
        core_color="#3f2305",
        gravity=920.0,
        viscosity=0.16,
        pressure=195.0,
        cohesion=10.0,
        restitution=0.18,
        buoyancy=0.95,
        drag=0.86,
        damping=0.992,
        particle_radius=7.0,
        phase=SandboxMaterialPhase.LIQUID,
        density_mass=0.72,
        flammable=True,
        description="Liquid · Light & flammable. Floats above water and ignites near fire or lava.",
    ),
    SandboxPresetId.SLIME: SandboxMaterialDTO(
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
        phase=SandboxMaterialPhase.LIQUID,
        density_mass=1.35,
        bounce_boost=0.85,
        description="Liquid · Thick & elastic. Sinks beneath water and bounces falling entities.",
    ),
    SandboxPresetId.LAVA: SandboxMaterialDTO(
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
        phase=SandboxMaterialPhase.LIQUID,
        density_mass=2.2,
        damage_per_sec=14.0,
        bounce_boost=0.45,
        steam_on_water=True,
        description="Liquid · Heavy molten rock. Burns entities, cools in water, and ignites fuel.",
    ),
    SandboxPresetId.ACID: SandboxMaterialDTO(
        id="acid",
        name="Acid",
        color="#a3e635",
        highlight_color="#ecfccb",
        core_color="#4d7c0f",
        gravity=940.0,
        viscosity=0.09,
        pressure=205.0,
        cohesion=14.0,
        restitution=0.20,
        buoyancy=1.0,
        drag=0.88,
        damping=0.992,
        particle_radius=7.0,
        phase=SandboxMaterialPhase.LIQUID,
        density_mass=1.18,
        damage_per_sec=10.0,
        corrosive=True,
        description="Liquid · Corrosive hazard. Dissolves stone, sand, wood, and ice on contact.",
    ),
    SandboxPresetId.ZERO_G: SandboxMaterialDTO(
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
        phase=SandboxMaterialPhase.LIQUID,
        density_mass=0.65,
        description="Liquid · Weightless plasma. Floats freely and gently lifts entities.",
    ),
    SandboxPresetId.SAND: SandboxMaterialDTO(
        id="sand",
        name="Sand",
        color="#eab308",
        highlight_color="#fef08a",
        core_color="#a16207",
        gravity=1080.0,
        viscosity=0.12,
        pressure=190.0,
        cohesion=0.0,
        restitution=0.04,
        buoyancy=0.25,
        drag=0.72,
        damping=0.985,
        particle_radius=7.0,
        phase=SandboxMaterialPhase.POWDER,
        density_mass=2.6,
        friction=0.82,
        dissolvable=True,
        description="Powder · Heavy grains that form sloped piles and sink through water.",
    ),
    SandboxPresetId.SNOW: SandboxMaterialDTO(
        id="snow",
        name="Snow",
        color="#e0f2fe",
        highlight_color="#ffffff",
        core_color="#93c5fd",
        gravity=440.0,
        viscosity=0.10,
        pressure=165.0,
        cohesion=0.0,
        restitution=0.05,
        buoyancy=0.35,
        drag=0.85,
        damping=0.975,
        particle_radius=7.0,
        phase=SandboxMaterialPhase.POWDER,
        density_mass=0.72,
        friction=0.68,
        melts_to="water",
        dissolvable=True,
        description="Powder · Soft falling flakes. Piles gently and melts into water near heat.",
    ),
    SandboxPresetId.GUNPOWDER: SandboxMaterialDTO(
        id="gunpowder",
        name="Gunpowder",
        color="#52525b",
        highlight_color="#a1a1aa",
        core_color="#18181b",
        gravity=1020.0,
        viscosity=0.10,
        pressure=185.0,
        cohesion=0.0,
        restitution=0.04,
        buoyancy=0.20,
        drag=0.76,
        damping=0.985,
        particle_radius=7.0,
        phase=SandboxMaterialPhase.POWDER,
        density_mass=1.75,
        friction=0.76,
        flammable=True,
        explosive=True,
        dissolvable=True,
        description="Powder · Volatile dust. Chain-detonates with shockwaves on fire or lava.",
    ),
    SandboxPresetId.STONE: SandboxMaterialDTO(
        id="stone",
        name="Stone",
        color="#64748b",
        highlight_color="#cbd5e1",
        core_color="#334155",
        gravity=0.0,
        viscosity=0.0,
        pressure=220.0,
        cohesion=0.0,
        restitution=0.10,
        buoyancy=0.0,
        drag=0.90,
        damping=1.0,
        particle_radius=7.0,
        phase=SandboxMaterialPhase.SOLID,
        density_mass=5.0,
        friction=0.85,
        dissolvable=True,
        description="Solid · Static barrier for bowls, ramps, and walls. Dissolved by acid.",
    ),
    SandboxPresetId.WOOD: SandboxMaterialDTO(
        id="wood",
        name="Wood",
        color="#92400e",
        highlight_color="#d97706",
        core_color="#451a03",
        gravity=0.0,
        viscosity=0.0,
        pressure=220.0,
        cohesion=0.0,
        restitution=0.15,
        buoyancy=0.0,
        drag=0.90,
        damping=1.0,
        particle_radius=7.0,
        phase=SandboxMaterialPhase.SOLID,
        density_mass=3.5,
        friction=0.80,
        flammable=True,
        dissolvable=True,
        description="Solid · Flammable static barrier. Ignites on contact with fire or lava.",
    ),
    SandboxPresetId.ICE: SandboxMaterialDTO(
        id="ice",
        name="Ice",
        color="#67e8f9",
        highlight_color="#ecfeff",
        core_color="#0891b2",
        gravity=0.0,
        viscosity=0.0,
        pressure=220.0,
        cohesion=0.0,
        restitution=0.15,
        buoyancy=0.0,
        drag=0.98,
        damping=1.0,
        particle_radius=7.0,
        phase=SandboxMaterialPhase.SOLID,
        density_mass=3.0,
        friction=0.08,
        melts_to="water",
        dissolvable=True,
        description="Solid · Slippery static barrier. Melts into water near fire or lava.",
    ),
    SandboxPresetId.FIRE: SandboxMaterialDTO(
        id="fire",
        name="Fire",
        color="#fb923c",
        highlight_color="#fef08a",
        core_color="#dc2626",
        gravity=-340.0,
        viscosity=0.04,
        pressure=115.0,
        cohesion=0.0,
        restitution=0.10,
        buoyancy=0.0,
        drag=0.96,
        damping=0.968,
        particle_radius=7.0,
        phase=SandboxMaterialPhase.GAS,
        density_mass=0.15,
        damage_per_sec=10.0,
        decay_rate=0.65,
        description="Gas · Rising flames. Ignites oil/wood, detonates gunpowder, and burns out.",
    ),
    SandboxPresetId.STEAM: SandboxMaterialDTO(
        id="steam",
        name="Steam",
        color="#cbd5e1",
        highlight_color="#f8fafc",
        core_color="#94a3b8",
        gravity=-210.0,
        viscosity=0.05,
        pressure=110.0,
        cohesion=0.0,
        restitution=0.10,
        buoyancy=0.0,
        drag=0.98,
        damping=0.975,
        particle_radius=7.0,
        phase=SandboxMaterialPhase.GAS,
        density_mass=0.12,
        decay_rate=0.30,
        description="Gas · Light rising mist that drifts upward and dissipates naturally.",
    ),
}


def get_sandbox_preset(preset: SandboxPresetId | str) -> SandboxMaterialDTO:
    """Resolves a built-in sandbox material preset, defaulting to Water."""
    if isinstance(preset, SandboxPresetId):
        return SANDBOX_PRESETS[preset]
    normalized: str = str(preset).strip().lower()
    for pid, dto in SANDBOX_PRESETS.items():
        if pid.value == normalized or dto.name.lower() == normalized:
            return dto
    return SANDBOX_PRESETS[SandboxPresetId.WATER]


@dataclass(frozen=True, slots=True, kw_only=True)
class SandboxEmitterInfo:
    """Snapshot describing an active continuous sandbox emitter."""

    id: int
    x: float
    y: float
    vx: float
    vy: float
    rate: float
    spread: float
    radius: float
    material_type: str = "water"


@dataclass(frozen=True, slots=True, kw_only=True)
class SandboxSampleDTO:
    """Local particle density and average velocity sample around a point."""

    count: int
    vx: float
    vy: float
    density: float
    dominant_type: str = ""
    type_counts: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class SandboxContactDTO:
    """Snapshot describing sandbox material contact with an entity, item, or structure."""

    dominant_type: str
    material: SandboxMaterialDTO
    submerged_count: int
    submerged_fraction: float
    flow_vx: float
    flow_vy: float
    type_counts: tuple[tuple[str, int], ...] = ()


@runtime_checkable
class ISandboxSimulation(Protocol):
    """Per-world 2D multi-material sandbox simulation exposed as `world.sandbox`."""

    @property
    def count(self) -> int:
        ...

    @property
    def max_particles(self) -> int:
        ...

    @property
    def render_mode(self) -> SandboxRenderMode:
        ...

    @property
    def material(self) -> SandboxMaterialDTO:
        ...

    @property
    def active_type_id(self) -> str:
        ...

    @property
    def sandbox_hazards(self) -> bool:
        ...

    @property
    def material_reactions(self) -> bool:
        ...

    @property
    def active_tool(self) -> SandboxToolMode:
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

    def apply_preset(self, preset: SandboxPresetId | str) -> None:
        ...

    def set_material(self, material: SandboxMaterialDTO) -> None:
        ...

    def register_material(self, type_id: str, material: SandboxMaterialDTO) -> str:
        ...

    def get_material(self, type_id: SandboxPresetId | str) -> SandboxMaterialDTO:
        ...

    def list_material_types(self) -> list[str]:
        ...

    def get_type_counts(self) -> dict[str, int]:
        ...

    def set_active_material(self, type_id: SandboxPresetId | str) -> None:
        ...

    def replace_all_material(self, type_id: SandboxPresetId | str) -> None:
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
        friction: Optional[float] = None,
        particle_radius: Optional[float] = None,
        pixel_scale: Optional[int] = None,
        max_particles: Optional[int] = None,
    ) -> None:
        ...

    def set_render_mode(self, mode: SandboxRenderMode | str) -> None:
        ...

    def set_active_tool(
        self,
        tool: SandboxToolMode | str,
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
        sandbox_hazards: Optional[bool] = None,
        material_reactions: Optional[bool] = None,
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
        material_type: Optional[SandboxPresetId | str] = None,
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
        material_type: Optional[SandboxPresetId | str] = None,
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
        material_type: Optional[SandboxPresetId | str] = None,
    ) -> int:
        ...

    def remove_emitter(self, emitter_id: int) -> bool:
        ...

    def clear_emitters(self) -> None:
        ...

    def list_emitters(self) -> list[SandboxEmitterInfo]:
        ...

    def sample_at(self, x: float, y: float, radius: float = 40.0) -> SandboxSampleDTO:
        ...

    def clear(self) -> None:
        ...
