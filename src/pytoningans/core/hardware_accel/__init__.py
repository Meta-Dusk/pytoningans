"""
Smart hardware-acceleration capability probing, batched particle field,
cached shape renderer, and spatial hash grid package.
"""
from __future__ import annotations

from .batched_field import BatchedParticleField
from .batched_renderer import BatchedFieldItem
from .capabilities import (
    AccelBackendKind,
    HardwareAccelCapabilities,
    HardwareAccelStatus,
    evaluate_accel_status,
    probe_hardware_capabilities,
)
from .constants import (
    _FLAG_BOUNCE,
    _FLAG_COLLIDE_WINDOWS,
    _FLAG_DESTROY_ON_WINDOW,
    _FLAG_FADE_OUT,
    _SHAPE_DOT,
    _SHAPE_GLOW,
    _SHAPE_RING,
    _SHAPE_SQUARE,
)
from .spatial_grid import SpatialHashGrid

__all__ = [
    "AccelBackendKind",
    "BatchedFieldItem",
    "BatchedParticleField",
    "HardwareAccelCapabilities",
    "HardwareAccelStatus",
    "SpatialHashGrid",
    "evaluate_accel_status",
    "probe_hardware_capabilities",
    "_FLAG_BOUNCE",
    "_FLAG_COLLIDE_WINDOWS",
    "_FLAG_DESTROY_ON_WINDOW",
    "_FLAG_FADE_OUT",
    "_SHAPE_DOT",
    "_SHAPE_GLOW",
    "_SHAPE_RING",
    "_SHAPE_SQUARE",
]
