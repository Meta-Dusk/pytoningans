"""
Smart hardware-acceleration capability probing and batched particle field groundwork.
"""
from __future__ import annotations

import array, math, random
import importlib.util
from dataclasses import dataclass
from enum import StrEnum, unique
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QGraphicsItem

from .settings import HardwareAccelerationMode, SettingsManager

if TYPE_CHECKING:
    from PySide6.QtWidgets import QStyleOptionGraphicsItem, QWidget
    from .settings import AppSettings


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


class BatchedParticleField:
    """
    Compact flat-array particle simulation buffer designed for high-density effects
    (e.g. fluids, rain, sparks) without per-particle QGraphicsItem overhead.
    """

    def __init__(self, *, max_particles: int = 8000) -> None:
        self.max_particles: int = max(1, int(max_particles))
        self.xs: array.array[float] = array.array("f")
        self.ys: array.array[float] = array.array("f")
        self.vxs: array.array[float] = array.array("f")
        self.vys: array.array[float] = array.array("f")
        self.radii: array.array[float] = array.array("f")
        self.lifetimes: array.array[float] = array.array("f")
        self.max_lifetimes: array.array[float] = array.array("f")
        self.colors_argb: array.array[int] = array.array("I")

    @property
    def count(self) -> int:
        return len(self.xs)

    def clear(self) -> None:
        del self.xs[:]
        del self.ys[:]
        del self.vxs[:]
        del self.vys[:]
        del self.radii[:]
        del self.lifetimes[:]
        del self.max_lifetimes[:]
        del self.colors_argb[:]

    def add_particle(
        self,
        x: float,
        y: float,
        vx: float,
        vy: float,
        *,
        radius: float = 3.0,
        lifetime: float = 2.0,
        color: QColor | int = 0xFF60A5FA,
    ) -> bool:
        """Appends one particle if capacity allows."""
        if len(self.xs) >= self.max_particles:
            return False
        argb: int = (
            int(color.rgba()) if isinstance(color, QColor)
            else (int(color) & 0xFFFFFFFF)
        )
        life: float = max(0.01, float(lifetime))
        self.xs.append(float(x))
        self.ys.append(float(y))
        self.vxs.append(float(vx))
        self.vys.append(float(vy))
        self.radii.append(max(0.5, float(radius)))
        self.lifetimes.append(life)
        self.max_lifetimes.append(life)
        self.colors_argb.append(argb)
        return True

    def spawn_burst(
        self,
        x: float,
        y: float,
        count: int,
        *,
        speed_min: float = 40.0,
        speed_max: float = 220.0,
        radius: float = 3.0,
        lifetime: float = 2.0,
        color: QColor | int = 0xFF60A5FA,
    ) -> int:
        """Spawns a radial burst of batched particles and returns how many were added."""
        added: int = 0
        for _ in range(max(0, int(count))):
            angle: float = random.uniform(0.0, math.tau)
            speed: float = random.uniform(speed_min, speed_max)
            if not self.add_particle(
                x,
                y,
                math.cos(angle) * speed,
                math.sin(angle) * speed,
                radius=radius,
                lifetime=lifetime,
                color=color,
            ):
                break
            added += 1
        return added

    def step(
        self,
        dt_sec: float,
        bounds_w: float,
        bounds_h: float,
        *,
        gravity: float = 420.0,
        damping: float = 0.995,
        restitution: float = 0.55,
        obstacle_rects: Optional[list[QRect]] = None,
    ) -> int:
        """Advances all batched particles in place with swap-remove expiration."""
        n: int = len(self.xs)
        if n == 0 or dt_sec <= 0.0:
            return n

        xs: array.array[float] = self.xs
        ys: array.array[float] = self.ys
        vxs: array.array[float] = self.vxs
        vys: array.array[float] = self.vys
        radii: array.array[float] = self.radii
        lifetimes: array.array[float] = self.lifetimes
        max_lifetimes: array.array[float] = self.max_lifetimes
        colors_argb: array.array[int] = self.colors_argb

        obs: list[tuple[float, float, float, float]] = [
            (float(r.x()), float(r.y()), float(r.right()), float(r.bottom()))
            for r in (obstacle_rects or [])
        ]

        i: int = 0
        while i < n:
            rem: float = lifetimes[i] - dt_sec
            if rem <= 0.0:
                last: int = n - 1
                if i != last:
                    xs[i] = xs[last]
                    ys[i] = ys[last]
                    vxs[i] = vxs[last]
                    vys[i] = vys[last]
                    radii[i] = radii[last]
                    lifetimes[i] = lifetimes[last]
                    max_lifetimes[i] = max_lifetimes[last]
                    colors_argb[i] = colors_argb[last]
                xs.pop()
                ys.pop()
                vxs.pop()
                vys.pop()
                radii.pop()
                lifetimes.pop()
                max_lifetimes.pop()
                colors_argb.pop()
                n = last
                continue

            lifetimes[i] = rem
            vx: float = vxs[i] * damping
            vy: float = (vys[i] + gravity * dt_sec) * damping
            x: float = xs[i] + vx * dt_sec
            y: float = ys[i] + vy * dt_sec
            rad: float = radii[i]

            if x < rad:
                x = rad
                vx = abs(vx) * restitution
            elif bounds_w > 0.0 and x > bounds_w - rad:
                x = bounds_w - rad
                vx = -abs(vx) * restitution

            if y < rad:
                y = rad
                vy = abs(vy) * restitution
            elif bounds_h > 0.0 and y > bounds_h - rad:
                y = bounds_h - rad
                vy = -abs(vy) * restitution

            if obs:
                for ox1, oy1, ox2, oy2 in obs:
                    if ox1 <= x <= ox2 and oy1 <= y + rad <= oy2 and vy > 0.0:
                        y = oy1 - rad
                        vy = -abs(vy) * restitution
                        break

            xs[i] = x
            ys[i] = y
            vxs[i] = vx
            vys[i] = vy
            i += 1

        return n


class BatchedFieldItem(QGraphicsItem):
    """Single-item painter rendering all particles in a `BatchedParticleField`."""

    def __init__(
        self,
        field: BatchedParticleField,
        parent: Optional[QGraphicsItem] = None,
    ) -> None:
        super().__init__(parent)
        self.field: BatchedParticleField = field
        self._bounds = QRectF(0.0, 0.0, 1.0, 1.0)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)

    def set_bounds(self, width: float, height: float) -> None:
        self.prepareGeometryChange()
        self._bounds = QRectF(0.0, 0.0, max(1.0, width), max(1.0, height))

    def boundingRect(self) -> QRectF:
        return self._bounds

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        /,
        widget: Optional[QWidget] = None,
    ) -> None:
        n: int = self.field.count
        if n == 0:
            return
        xs: array.array[float] = self.field.xs
        ys: array.array[float] = self.field.ys
        radii: array.array[float] = self.field.radii
        lifetimes: array.array[float] = self.field.lifetimes
        max_lifetimes: array.array[float] = self.field.max_lifetimes
        colors_argb: array.array[int] = self.field.colors_argb

        painter.setPen(Qt.PenStyle.NoPen)
        color = QColor()
        for i in range(n):
            color.setRgba(colors_argb[i])
            ratio: float = lifetimes[i] / max(0.01, max_lifetimes[i])
            if ratio < 0.35:
                color.setAlphaF(max(0.0, (ratio / 0.35) * color.alphaF()))
            r: float = radii[i]
            painter.setBrush(color)
            painter.drawEllipse(QRectF(xs[i] - r, ys[i] - r, r * 2.0, r * 2.0))


__all__ = [
    "AccelBackendKind",
    "BatchedFieldItem",
    "BatchedParticleField",
    "HardwareAccelCapabilities",
    "HardwareAccelStatus",
    "evaluate_accel_status",
    "probe_hardware_capabilities",
]
