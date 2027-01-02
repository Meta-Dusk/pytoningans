"""Multi-phase 2D sandbox solver package (CPU mixins + OpenGL 4.3 compute GPU backend)."""
from __future__ import annotations

from .gpu_backend import (
    SandboxGpuComputeBackend,
    get_shared_sandbox_gpu_backend,
    release_shared_sandbox_gpu_backend,
)
from .solver import SandboxSolver

__all__ = [
    "SandboxGpuComputeBackend",
    "SandboxSolver",
    "get_shared_sandbox_gpu_backend",
    "release_shared_sandbox_gpu_backend",
]
