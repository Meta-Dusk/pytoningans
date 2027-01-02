"""Headless-safe hardware capability probing and smart acceleration evaluation."""
from __future__ import annotations

import importlib.util
from dataclasses import dataclass
from enum import StrEnum, unique
from typing import TYPE_CHECKING, Optional

from ..settings import HardwareAccelerationMode, SettingsManager

if TYPE_CHECKING:
    from ..settings import AppSettings


@unique
class AccelBackendKind(StrEnum):
    """Simulation/rendering backend selected for the current desktop load."""

    CPU_SCALAR = "cpu_scalar"
    CPU_BATCHED = "cpu_batched"
    GPU_OPENGL = "gpu_opengl"


@dataclass(frozen=True, slots=True, kw_only=True)
class HardwareAccelCapabilities:
    """Headless-safe summary of optional acceleration libraries present on the system."""

    opengl_available: bool
    numpy_available: bool
    preferred_high_load_backend: AccelBackendKind
    summary: str


@dataclass(frozen=True, slots=True, kw_only=True)
class HardwareAccelStatus:
    """Live snapshot of whether high-load acceleration is engaged."""

    mode: HardwareAccelerationMode
    threshold: int
    active_load: int
    engaged: bool
    active_backend: AccelBackendKind


_CACHED_CAPS: Optional[HardwareAccelCapabilities] = None


def probe_hardware_capabilities(
    *, force_refresh: bool = False
) -> HardwareAccelCapabilities:
    """
    Checks for optional QtOpenGL / NumPy acceleration modules without creating
    a hidden GL window or flashing a graphics context.
    """
    global _CACHED_CAPS
    if _CACHED_CAPS is not None and not force_refresh:
        return _CACHED_CAPS

    opengl_available: bool = (
        importlib.util.find_spec("PySide6.QtOpenGL") is not None and
        importlib.util.find_spec("PySide6.QtOpenGLWidgets") is not None
    )
    numpy_available: bool = importlib.util.find_spec("numpy") is not None

    if opengl_available:
        backend = AccelBackendKind.GPU_OPENGL
        parts: list[str] = ["QtOpenGL ready"]
    else:
        backend = AccelBackendKind.CPU_BATCHED
        parts = ["CPU batched pipeline"]

    if numpy_available:
        parts.append("NumPy SIMD available")

    _CACHED_CAPS = HardwareAccelCapabilities(
        opengl_available=opengl_available,
        numpy_available=numpy_available,
        preferred_high_load_backend=backend,
        summary=" | ".join(parts),
    )
    return _CACHED_CAPS


def evaluate_accel_status(
    active_load: int,
    settings: Optional[AppSettings] = None,
) -> HardwareAccelStatus:
    """Evaluates whether smart hardware acceleration should engage for `active_load`."""
    cfg: AppSettings = (
        settings if settings is not None else SettingsManager.get().settings
    )
    try:
        mode = HardwareAccelerationMode(cfg.hardware_acceleration_mode)
    except ValueError:
        mode = HardwareAccelerationMode.AUTO

    threshold: int = max(50, int(cfg.hardware_accel_threshold))
    load: int = max(0, int(active_load))
    engaged: bool = (
        mode == HardwareAccelerationMode.ALWAYS
        or (mode == HardwareAccelerationMode.AUTO and load >= threshold)
    )
    caps: HardwareAccelCapabilities = probe_hardware_capabilities()
    active_backend: AccelBackendKind = (
        caps.preferred_high_load_backend if engaged else AccelBackendKind.CPU_SCALAR
    )
    return HardwareAccelStatus(
        mode=mode,
        threshold=threshold,
        active_load=load,
        engaged=engaged,
        active_backend=active_backend,
    )
