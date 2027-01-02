"""Engine 2D fluid simulation package (solver, renderer, and per-world controller)."""
from __future__ import annotations

from .manager import FluidSimulation
from .renderer import FluidFieldItem
from .solver import FluidSolver, release_shared_fluid_gpu_backend

__all__ = [
    "FluidFieldItem",
    "FluidSimulation",
    "FluidSolver",
    "release_shared_fluid_gpu_backend",
]
