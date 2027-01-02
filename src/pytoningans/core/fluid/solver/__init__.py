"""Modular 2D 3-rule SPH fluid solver package."""
from __future__ import annotations

from .gpu_backend import release_shared_fluid_gpu_backend
from .solver import FluidSolver

__all__ = [
    "FluidSolver",
    "release_shared_fluid_gpu_backend",
]
