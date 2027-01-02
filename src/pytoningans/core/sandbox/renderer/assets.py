"""Pure procedural Qt asset builders for sandbox material rendering."""
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QPainter,
    QPen,
    QPixmap,
    QRadialGradient,
    qRgba,
)

from ...api.sandbox import SandboxMaterialPhase
from .types import PHASE_ASCII_RAMPS, ColorLUT

if TYPE_CHECKING:
    from ...api.sandbox import SandboxMaterialDTO

__all__ = [
    "build_metaball_lut",
    "build_field_stamp",
    "build_droplet_pixmap",
    "build_grain_pixmaps",
    "build_solid_pixmap",
    "build_gas_pixmap",
    "build_voxel_pixmaps",
    "build_ascii_glyphs",
]


def _lerp_channel(a: int, b: int, t: float) -> int:
    return max(0, min(255, int(round(a + (b - a) * t))))


def build_metaball_lut(
    material: SandboxMaterialDTO, *, opaque: bool = False
) -> ColorLUT:
    """Builds a 256-entry RGBA LUT converting summed density to shaded liquid color."""
    base = QColor(material.color)
    hi = QColor(material.highlight_color)
    core = QColor(material.core_color)
    lut: ColorLUT = [0] * 256
    for i in range(85, 256):
        if i <= 118:
            t: float = (i - 85) / 33.0
            lut[i] = qRgba(
                _lerp_channel(hi.red(), base.red(), t),
                _lerp_channel(hi.green(), base.green(), t),
                _lerp_channel(hi.blue(), base.blue(), t),
                255 if opaque else _lerp_channel(165, 212, t),
            )
        elif i <= 195:
            t = (i - 118) / 77.0
            lut[i] = qRgba(
                _lerp_channel(base.red(), core.red(), t * 0.45),
                _lerp_channel(base.green(), core.green(), t * 0.45),
                _lerp_channel(base.blue(), core.blue(), t * 0.45),
                255 if opaque else 210,
            )
        else:
            t = (i - 195) / 60.0
            lut[i] = qRgba(
                _lerp_channel(base.red(), core.red(), 0.45 + t * 0.55),
                _lerp_channel(base.green(), core.green(), 0.45 + t * 0.55),
                _lerp_channel(base.blue(), core.blue(), 0.45 + t * 0.55),
                255 if opaque else _lerp_channel(214, 238, t),
            )
    return lut


def build_field_stamp(particle_radius: float, field_scale: float) -> QImage:
    sr: int = max(3, int(round(particle_radius * 2.15 * field_scale)))
    diam: int = sr * 2
    img = QImage(diam, diam, QImage.Format.Format_Grayscale8)
    img.fill(0)
    p = QPainter(img)
    grad = QRadialGradient(float(sr), float(sr), float(sr))
    grad.setColorAt(0.0, QColor(175, 175, 175))
    grad.setColorAt(0.45, QColor(95, 95, 95))
    grad.setColorAt(1.0, QColor(0, 0, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawRect(0, 0, diam, diam)
    p.end()
    return img


def build_droplet_pixmap(material: SandboxMaterialDTO, particle_radius: float) -> QPixmap:
    rad: int = max(4, int(round(particle_radius * 1.35)))
    diam: int = rad * 2
    pix = QPixmap(diam, diam)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    base = QColor(material.color)
    base.setAlpha(220)
    core = QColor(material.core_color)
    core.setAlpha(240)
    hi = QColor(material.highlight_color)
    hi.setAlpha(235)
    grad = QRadialGradient(rad * 0.72, rad * 0.68, float(rad))
    grad.setColorAt(0.0, hi)
    grad.setColorAt(0.32, base)
    grad.setColorAt(1.0, core)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawEllipse(0, 0, diam, diam)
    p.end()
    return pix


def build_grain_pixmaps(material: SandboxMaterialDTO, particle_radius: float) -> list[QPixmap]:
    """Pre-bakes 3 speckled granular shade variants for crisp powder piles."""
    size: int = max(6, int(round(particle_radius * 1.55)))
    shades: tuple[QColor, QColor, QColor] = (
        QColor(material.color),
        QColor(material.highlight_color),
        QColor(material.core_color),
    )
    pixmaps: list[QPixmap] = []
    for idx, primary in enumerate(shades):
        pix = QPixmap(size, size)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setPen(Qt.PenStyle.NoPen)
        body = QColor(primary)
        body.setAlpha(248)
        p.setBrush(body)
        p.drawRoundedRect(0, 0, size, size, 1.5, 1.5)
        accent = QColor(shades[(idx + 1) % 3])
        accent.setAlpha(180)
        p.setBrush(accent)
        dot: int = max(1, size // 3)
        p.drawRect(1, 1, dot, dot)
        shadow = QColor(material.core_color)
        shadow.setAlpha(140)
        p.setBrush(shadow)
        p.drawRect(size - dot - 1, size - dot - 1, dot, dot)
        p.end()
        pixmaps.append(pix)
    return pixmaps


def build_solid_pixmap(material: SandboxMaterialDTO, particle_radius: float) -> QPixmap:
    """Pre-bakes a crisp beveled block for static solid terrain."""
    size: int = max(8, int(round(particle_radius * 1.75)))
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    base = QColor(material.color)
    hi = QColor(material.highlight_color)
    core = QColor(material.core_color)
    p.fillRect(0, 0, size, size, base)
    p.fillRect(0, 0, size, 2, hi)
    p.fillRect(0, 0, 2, size, hi)
    p.fillRect(0, size - 2, size, 2, core)
    p.fillRect(size - 2, 0, 2, size, core)
    p.setPen(QPen(QColor(core.red(), core.green(), core.blue(), 190), 1.0))
    p.drawRect(0, 0, size - 1, size - 1)
    p.end()
    return pix


def build_gas_pixmap(material: SandboxMaterialDTO, particle_radius: float) -> QPixmap:
    """Pre-bakes a soft glowing wisp for rising Fire and Steam gases."""
    rad: int = max(6, int(round(particle_radius * 1.9)))
    diam: int = rad * 2
    pix = QPixmap(diam, diam)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    hi = QColor(material.highlight_color)
    hi.setAlpha(205 if material.id == "fire" else 145)
    base = QColor(material.color)
    base.setAlpha(155 if material.id == "fire" else 95)
    core = QColor(material.core_color)
    core.setAlpha(0)
    grad = QRadialGradient(float(rad), float(rad) * 1.05, float(rad))
    grad.setColorAt(0.0, hi)
    grad.setColorAt(0.45, base)
    grad.setColorAt(1.0, core)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawEllipse(0, 0, diam, diam)
    p.end()
    return pix


def build_voxel_pixmaps(material: SandboxMaterialDTO, px_scale: int) -> list[QPixmap]:
    """Pre-bakes crisp pixel-snapped block variants for `PIXEL` sandbox mode."""
    sz: int = max(2, int(px_scale))
    shades: tuple[str, str, str] = (
        material.color,
        material.highlight_color,
        material.core_color,
    )
    pixmaps: list[QPixmap] = []
    alpha: int = 165 if material.phase == SandboxMaterialPhase.GAS else 245
    for idx, col_hex in enumerate(shades):
        pix = QPixmap(sz, sz)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        c = QColor(col_hex)
        c.setAlpha(alpha if idx == 0 else max(110, alpha - 25))
        p.fillRect(0, 0, sz, sz, c)
        if material.phase == SandboxMaterialPhase.SOLID and sz >= 4:
            hi = QColor(material.highlight_color)
            hi.setAlpha(190)
            p.fillRect(0, 0, sz, 1, hi)
            core = QColor(material.core_color)
            core.setAlpha(210)
            p.fillRect(0, sz - 1, sz, 1, core)
        p.end()
        pixmaps.append(pix)
    return pixmaps


def build_ascii_glyphs(
    material: SandboxMaterialDTO, particle_radius: float
) -> tuple[int, list[QPixmap]]:
    """Pre-bakes crisp transparent glyph pixmaps for each phase-specific ASCII ramp step."""
    cell: int = max(8, int(round(particle_radius * 1.4)))
    font = QFont("Pixel Code")
    font.setPixelSize(max(8, cell))
    font.setBold(True)
    col_hi = QColor(material.highlight_color)
    col_base = QColor(material.color)
    col_core = QColor(material.core_color)
    rect = QRectF(0.0, 0.0, float(cell), float(cell))
    ramp: str = PHASE_ASCII_RAMPS.get(material.phase, " ~-=+*#%@@")
    is_solid: bool = material.phase == SandboxMaterialPhase.SOLID

    glyphs: list[QPixmap] = []
    for idx, ch in enumerate(ramp):
        pix = QPixmap(cell, cell)
        pix.fill(Qt.GlobalColor.transparent)
        if ch != " ":
            gp = QPainter(pix)
            gp.setFont(font)
            if is_solid:
                gp.setPen(col_base if idx <= 2 else (col_hi if idx <= 4 else col_core))
            else:
                gp.setPen(col_hi if idx <= 1 else (col_base if idx <= 3 else col_core))
            gp.drawText(rect, Qt.AlignmentFlag.AlignCenter, ch)
            gp.end()
        glyphs.append(pix)
    return cell, glyphs
