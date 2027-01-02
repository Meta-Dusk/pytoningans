"""Plain non-Qt base class shared by sandbox renderer mixins."""
from __future__ import annotations

import math
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage

from ...api.sandbox import SandboxMaterialPhase
from .assets import (
    build_ascii_glyphs,
    build_droplet_pixmap,
    build_field_stamp,
    build_gas_pixmap,
    build_grain_pixmaps,
    build_metaball_lut,
    build_solid_pixmap,
    build_voxel_pixmaps,
)
from .types import (
    METABALL_SCALE,
    IntRect,
    PhasePartition,
    PowderPoint,
    SlotCacheKey,
    SlotPointsMap,
    SlotRenderAssets,
    StampKey,
)

if TYPE_CHECKING:
    from PySide6.QtGui import QPainter
    from ...api.sandbox import SandboxMaterialDTO
    from ..manager import SandboxSimulation

__all__ = ["SandboxRendererBase"]


class SandboxRendererBase:
    """Declares shared caches and helpers without inheriting `QGraphicsItem`."""

    simulation: SandboxSimulation
    _bounds: QRectF
    _prev_dirty_rect: Optional[QRectF]
    passthrough_mouse: bool

    _stamp_key: Optional[StampKey]
    _metaball_stamp: Optional[QImage]
    _pixel_stamp: Optional[QImage]
    _field_buf: Optional[QImage]
    _slot_bufs: dict[int, QImage]
    _max_buf: Optional[QImage]
    _diff_buf: Optional[QImage]
    _layer_buf: Optional[QImage]
    _comp_buf: Optional[QImage]
    _ascii_cell: int
    _slot_assets: dict[int, SlotRenderAssets]

    def _ensure_stamps(self, mat: SandboxMaterialDTO) -> StampKey:
        r_key: int = max(3, int(round(mat.particle_radius)))
        px_scale: int = max(2, min(16, int(mat.pixel_scale)))
        key: StampKey = (r_key, px_scale)
        if key != self._stamp_key:
            self._stamp_key = key
            self._metaball_stamp = build_field_stamp(float(r_key), METABALL_SCALE)
            self._pixel_stamp = build_field_stamp(float(r_key), 1.0 / float(px_scale))
            self._ascii_cell = max(10, int(round(float(r_key) * 1.8)))
            self._slot_assets.clear()
        return r_key, px_scale

    def _ensure_slot_assets(
        self, slot: int, mat: SandboxMaterialDTO, r_key: int, px_scale: int
    ) -> SlotRenderAssets:
        key: SlotCacheKey = (
            mat.color,
            mat.highlight_color,
            mat.core_color,
            mat.phase.value,
            r_key,
            px_scale,
        )
        cached: Optional[SlotRenderAssets] = self._slot_assets.get(slot)
        if cached is not None and cached.cache_key == key:
            return cached
        _, glyphs = build_ascii_glyphs(mat, float(r_key))
        assets = SlotRenderAssets(
            cache_key=key,
            lut=build_metaball_lut(mat, opaque=False),
            opaque_lut=build_metaball_lut(mat, opaque=True),
            droplet_pixmap=build_droplet_pixmap(mat, float(r_key)),
            grain_pixmaps=build_grain_pixmaps(mat, float(r_key)),
            solid_pixmap=build_solid_pixmap(mat, float(r_key)),
            gas_pixmap=build_gas_pixmap(mat, float(r_key)),
            voxel_pixmaps=build_voxel_pixmaps(mat, px_scale),
            ascii_glyphs=glyphs,
        )
        self._slot_assets[slot] = assets
        return assets

    def _ensure_image(
        self, attr: str, w: int, h: int, fmt: QImage.Format
    ) -> QImage:
        img: Optional[QImage] = getattr(self, attr)
        if img is None or img.width() != w or img.height() != h or img.format() != fmt:
            img = QImage(w, h, fmt)
            setattr(self, attr, img)
        return img

    def _ensure_slot_buf(self, slot: int, w: int, h: int) -> QImage:
        sbuf: Optional[QImage] = self._slot_bufs.get(slot)
        if sbuf is None or sbuf.width() != w or sbuf.height() != h:
            sbuf = QImage(w, h, QImage.Format.Format_Grayscale8)
            self._slot_bufs[slot] = sbuf
        return sbuf

    def _snap_roi(self, rect: QRectF, snap: int) -> Optional[IntRect]:
        clipped: QRectF = rect.intersected(self._bounds)
        if clipped.isEmpty():
            return None
        x0: int = int(math.floor(clipped.left() / snap)) * snap
        y0: int = int(math.floor(clipped.top() / snap)) * snap
        x1: int = int(math.ceil(clipped.right() / snap)) * snap
        y1: int = int(math.ceil(clipped.bottom() / snap)) * snap
        return x0, y0, max(snap, x1 - x0), max(snap, y1 - y0)

    def _partition_by_phase(self) -> PhasePartition:
        solver = self.simulation.solver
        mats = solver._materials
        solids: SlotPointsMap = {}
        liquids: SlotPointsMap = {}
        powders: list[PowderPoint] = []
        gases: SlotPointsMap = {}
        for idx, (px, py, sl) in enumerate(zip(solver.xs, solver.ys, solver.type_slots)):
            phase: SandboxMaterialPhase = mats[sl].phase
            if phase == SandboxMaterialPhase.LIQUID:
                liquids.setdefault(sl, []).append((px, py))
            elif phase == SandboxMaterialPhase.SOLID:
                solids.setdefault(sl, []).append((px, py))
            elif phase == SandboxMaterialPhase.POWDER:
                powders.append((idx, px, py, sl))
            else:
                gases.setdefault(sl, []).append((px, py))
        return solids, liquids, powders, gases

    def _paint_liquid_density(
        self,
        painter: QPainter,
        by_slot: SlotPointsMap,
        stamp: Optional[QImage],
        block_size: float,
        r_key: int,
        px_scale: int,
        *,
        smooth: bool,
    ) -> None:
        raise NotImplementedError
