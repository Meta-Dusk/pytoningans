"""Shared numerical constants and type aliases for the 2D SPH fluid solver."""
from __future__ import annotations

type RectBounds = tuple[float, float, float, float]

MAX_SPEED: float = 1150.0
MAX_SPEED_SQ: float = MAX_SPEED * MAX_SPEED
FRAME_TO_SEC: float = 62.5
SEC_TO_FRAME: float = 1.0 / FRAME_TO_SEC
WALL_BASE_DENSITY: float = 9.0
REST_DENSITY: float = 3.0
MAX_WALL_PARTICLES: int = 1200
MAX_FLUID_TYPES: int = 16
