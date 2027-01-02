"""Shared PEP 695 type aliases, constants, and asset container for sandbox rendering."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtGui import qRgba

from ...api.sandbox import SandboxMaterialPhase, SandboxToolMode

if TYPE_CHECKING:
    from PySide6.QtGui import QImage, QPixmap

type ColorLUT = list[int]
type StampKey = tuple[int, int]
type SlotCacheKey = tuple[str, str, str, str, int, int]
type Point2D = tuple[float, float]
type PointStream = list[Point2D] | zip[Point2D]
type IntRect = tuple[int, int, int, int]
type GridCell = tuple[int, int]
type CellCounts = dict[GridCell, int]
type CellSlotCounts = dict[GridCell, dict[int, int]]
type SlotPointsMap = dict[int, list[Point2D]]
type SlotRegion = tuple[int, list[Point2D], IntRect]
type PowderPoint = tuple[int, float, float, int]
type StampedLayer = tuple[QImage, SlotRenderAssets]
type PhasePartition = tuple[SlotPointsMap, SlotPointsMap, list[PowderPoint], SlotPointsMap]

METABALL_SCALE: float = 0.5
PHASE_ASCII_RAMPS: dict[SandboxMaterialPhase, str] = {
    SandboxMaterialPhase.LIQUID: " ~-=+*#%@@",
    SandboxMaterialPhase.POWDER: " :;oO0@##@",
    SandboxMaterialPhase.SOLID: " ##%%@@#%@",
    SandboxMaterialPhase.GAS: " ^~*+%@*+^",
}
WINNER_MASK_LUT: ColorLUT = [qRgba(255, 255, 255, 255)] + [0] * 255
TOOL_RETICLE_COLORS: dict[SandboxToolMode, str] = {
    SandboxToolMode.POUR: "#38bdf8",
    SandboxToolMode.DRAIN: "#f87171",
    SandboxToolMode.VORTEX: "#c084fc",
    SandboxToolMode.FAUCET: "#fbbf24",
}


@dataclass(slots=True)
class SlotRenderAssets:
    """Pre-baked per-material LUTs, sprites, voxels, and ASCII glyph pixmaps."""

    cache_key: SlotCacheKey
    lut: ColorLUT
    opaque_lut: ColorLUT
    droplet_pixmap: QPixmap
    grain_pixmaps: list[QPixmap]
    solid_pixmap: QPixmap
    gas_pixmap: QPixmap
    voxel_pixmaps: list[QPixmap]
    ascii_glyphs: list[QPixmap]


__all__ = [
    "ColorLUT",
    "StampKey",
    "SlotCacheKey",
    "Point2D",
    "PointStream",
    "IntRect",
    "GridCell",
    "CellCounts",
    "CellSlotCounts",
    "SlotPointsMap",
    "SlotRegion",
    "PowderPoint",
    "StampedLayer",
    "PhasePartition",
    "METABALL_SCALE",
    "PHASE_ASCII_RAMPS",
    "WINNER_MASK_LUT",
    "TOOL_RETICLE_COLORS",
    "SlotRenderAssets",
]
