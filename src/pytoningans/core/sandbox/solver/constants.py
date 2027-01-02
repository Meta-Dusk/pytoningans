"""Shared numerical constants, phase codes, and type aliases for the 2D sandbox solver."""
from __future__ import annotations

from ...api.sandbox import SandboxMaterialPhase

type RectBounds = tuple[float, float, float, float]

MAX_SPEED: float = 1150.0
MAX_SPEED_SQ: float = MAX_SPEED * MAX_SPEED
FRAME_TO_SEC: float = 62.5
SEC_TO_FRAME: float = 1.0 / FRAME_TO_SEC
WALL_BASE_DENSITY: float = 9.0
REST_DENSITY: float = 3.0
MAX_WALL_PARTICLES: int = 1200
MAX_SANDBOX_TYPES: int = 32

PHASE_LIQUID: int = 0
PHASE_POWDER: int = 1
PHASE_SOLID: int = 2
PHASE_GAS: int = 3

_PHASE_TO_INT: dict[SandboxMaterialPhase, int] = {
    SandboxMaterialPhase.LIQUID: PHASE_LIQUID,
    SandboxMaterialPhase.POWDER: PHASE_POWDER,
    SandboxMaterialPhase.SOLID: PHASE_SOLID,
    SandboxMaterialPhase.GAS: PHASE_GAS,
}


def phase_to_int(phase: SandboxMaterialPhase) -> int:
    """Maps a `SandboxMaterialPhase` enum value to its compact integer code."""
    return _PHASE_TO_INT.get(phase, PHASE_LIQUID)
