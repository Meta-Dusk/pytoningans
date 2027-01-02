"""
Single-item QGraphicsItem renderer for multi-fluid Metaball, Pixel/Voxel, Droplet, and ASCII styles.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    qRgba,
)
from PySide6.QtWidgets import QGraphicsItem

from ..api.fluid import FluidMaterialDTO, FluidRenderMode, FluidToolMode

if TYPE_CHECKING:
    from PySide6.QtWidgets import QStyleOptionGraphicsItem, QWidget
    from .manager import FluidSimulation
    from ..api import FluidEmitterInfo


type ColorLUT = list[int]
type StampKey = tuple[int, int]
type SlotCacheKey = tuple[str, str, str, int, int]
type Point2D = tuple[float, float]
type PointStream = list[Point2D] | zip[Point2D]
type IntRect = tuple[int, int, int, int]
type GridCell = tuple[int, int]
type CellCounts = dict[GridCell, int]
type CellSlotCounts = dict[GridCell, dict[int, int]]
type SlotPointsMap = dict[int, list[Point2D]]
type SlotRegion = tuple[int, list[Point2D], IntRect]
type StampedLayer = tuple[QImage, _SlotRenderAssets]


_METABALL_SCALE: float = 0.5
_ASCII_RAMP: str = " .:-=+*#%@"
_WINNER_MASK_LUT: ColorLUT = [qRgba(255, 255, 255, 255)] + [0] * 255
_TOOL_RETICLE_COLORS: dict[FluidToolMode, str] = {
    FluidToolMode.POUR: "#38bdf8",
    FluidToolMode.DRAIN: "#f87171",
    FluidToolMode.VORTEX: "#c084fc",
    FluidToolMode.FAUCET: "#fbbf24",
}


@dataclass(slots=True)
class _SlotRenderAssets:
    cache_key: SlotCacheKey
    lut: ColorLUT
    opaque_lut: ColorLUT
    droplet_pixmap: QPixmap
    ascii_glyphs: list[QPixmap]


def _lerp_channel(a: int, b: int, t: float) -> int:
    return max(0, min(255, int(round(a + (b - a) * t))))


def _build_metaball_lut(
    material: FluidMaterialDTO, *, opaque: bool = False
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


def _build_field_stamp(particle_radius: float, field_scale: float) -> QImage:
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


def _build_droplet_pixmap(material: FluidMaterialDTO, particle_radius: float) -> QPixmap:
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


def _build_ascii_glyphs(
    material: FluidMaterialDTO, particle_radius: float
) -> tuple[int, list[QPixmap]]:
    """Pre-bakes crisp transparent glyph pixmaps for each ASCII density ramp step."""
    cell: int = max(10, int(round(particle_radius * 1.8)))
    font = QFont("Pixel Code")
    font.setPixelSize(max(9, cell - 2))
    font.setBold(True)
    col_hi = QColor(material.highlight_color)
    col_base = QColor(material.color)
    col_core = QColor(material.core_color)
    rect = QRectF(0.0, 0.0, float(cell), float(cell))

    glyphs: list[QPixmap] = []
    for idx, ch in enumerate(_ASCII_RAMP):
        pix = QPixmap(cell, cell)
        pix.fill(Qt.GlobalColor.transparent)
        if ch != " ":
            gp = QPainter(pix)
            gp.setFont(font)
            gp.setPen(col_hi if idx <= 1 else (col_base if idx <= 3 else col_core))
            gp.drawText(rect, Qt.AlignmentFlag.AlignCenter, ch)
            gp.end()
        glyphs.append(pix)
    return cell, glyphs


class FluidFieldItem(QGraphicsItem):
    """
    Single click-through QGraphicsItem rendering all fluid types, emitters, and tool reticle.
    """

    def __init__(
        self,
        simulation: FluidSimulation,
        parent: Optional[QGraphicsItem] = None,
    ) -> None:
        super().__init__(parent)
        self.simulation: FluidSimulation = simulation
        self._bounds = QRectF(0.0, 0.0, 1.0, 1.0)
        self._prev_dirty_rect: Optional[QRectF] = None
        self.passthrough_mouse: bool = True
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.setAcceptHoverEvents(False)

        self._stamp_key: Optional[StampKey] = None
        self._metaball_stamp: Optional[QImage] = None
        self._pixel_stamp: Optional[QImage] = None
        self._field_buf: Optional[QImage] = None
        self._slot_bufs: dict[int, QImage] = {}
        self._max_buf: Optional[QImage] = None
        self._diff_buf: Optional[QImage] = None
        self._layer_buf: Optional[QImage] = None
        self._comp_buf: Optional[QImage] = None
        self._ascii_cell: int = 12
        self._slot_assets: dict[int, _SlotRenderAssets] = {}

    def set_bounds(self, width: float, height: float) -> None:
        self.prepareGeometryChange()
        self._bounds = QRectF(0.0, 0.0, max(1.0, float(width)), max(1.0, float(height)))

    def boundingRect(self) -> QRectF:
        return self._bounds

    def shape(self) -> QPainterPath:
        return QPainterPath()

    def _ensure_stamps(self, mat: FluidMaterialDTO) -> StampKey:
        r_key: int = max(3, int(round(mat.particle_radius)))
        px_scale: int = max(2, min(16, int(mat.pixel_scale)))
        key: StampKey = (r_key, px_scale)
        if key != self._stamp_key:
            self._stamp_key = key
            self._metaball_stamp = _build_field_stamp(float(r_key), _METABALL_SCALE)
            self._pixel_stamp = _build_field_stamp(float(r_key), 1.0 / float(px_scale))
            self._ascii_cell = max(10, int(round(float(r_key) * 1.8)))
            self._slot_assets.clear()
        return r_key, px_scale

    def _ensure_slot_assets(
        self, slot: int, mat: FluidMaterialDTO, r_key: int, px_scale: int
    ) -> _SlotRenderAssets:
        key: SlotCacheKey = (
            mat.color,
            mat.highlight_color,
            mat.core_color,
            r_key,
            px_scale,
        )
        cached: Optional[_SlotRenderAssets] = self._slot_assets.get(slot)
        if cached is not None and cached.cache_key == key:
            return cached
        _, glyphs = _build_ascii_glyphs(mat, float(r_key))
        assets = _SlotRenderAssets(
            cache_key=key,
            lut=_build_metaball_lut(mat, opaque=False),
            opaque_lut=_build_metaball_lut(mat, opaque=True),
            droplet_pixmap=_build_droplet_pixmap(mat, float(r_key)),
            ascii_glyphs=glyphs,
        )
        self._slot_assets[slot] = assets
        return assets

    def _compute_overlay_dirty_rect(self) -> Optional[QRectF]:
        rect: Optional[QRectF] = self.simulation.solver.active_bounds
        for em in self.simulation.list_emitters():
            er = QRectF(em.x - 20.0, em.y - 20.0, 40.0, 40.0)
            rect = er if rect is None else rect.united(er)
        if self.simulation.is_tool_active:
            cursor: Optional[Point2D] = self.simulation.cursor_pos
            if cursor is not None:
                rad: float = self.simulation.brush_radius + 10.0
                if self.simulation.active_tool == FluidToolMode.VORTEX:
                    rad = self.simulation.brush_radius * 1.6 + 10.0
                cr = QRectF(cursor[0] - rad, cursor[1] - rad, rad * 2.0, rad * 2.0)
                rect = cr if rect is None else rect.united(cr)
        return rect

    def update_dirty_region(self) -> None:
        curr: Optional[QRectF] = self._compute_overlay_dirty_rect()
        prev: Optional[QRectF] = self._prev_dirty_rect
        self._prev_dirty_rect = curr
        dirty: Optional[QRectF] = None
        if prev is not None and curr is not None:
            dirty = prev.united(curr)
        elif curr is not None:
            dirty = curr
        elif prev is not None:
            dirty = prev
        if dirty is not None:
            clipped: QRectF = dirty.intersected(self._bounds)
            if not clipped.isEmpty():
                self.update(clipped)
                return
        if curr is not None:
            self.update()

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

    def _stamp_density_buf(
        self,
        buf: QImage,
        stamp: QImage,
        roi_x: int,
        roi_y: int,
        field_scale: float,
        points: PointStream,
    ) -> None:
        buf.fill(0)
        p = QPainter(buf)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        half: int = stamp.width() // 2
        draw_img = p.drawImage
        for px, py in points:
            draw_img(
                int((px - roi_x) * field_scale) - half,
                int((py - roi_y) * field_scale) - half,
                stamp,
            )
        p.end()

    def _blit_density_layer(
        self,
        painter: QPainter,
        buf: QImage,
        stamp: QImage,
        lut: ColorLUT,
        roi_x: int,
        roi_y: int,
        roi_w: int,
        roi_h: int,
        field_scale: float,
        points: PointStream,
    ) -> None:
        self._stamp_density_buf(buf, stamp, roi_x, roi_y, field_scale, points)
        idx_img = QImage(
            buf.constBits(),
            buf.width(),
            buf.height(),
            buf.bytesPerLine(),
            QImage.Format.Format_Indexed8,
        )
        idx_img.setColorTable(lut)
        painter.drawImage(
            QRectF(float(roi_x), float(roi_y), float(roi_w), float(roi_h)),
            idx_img,
        )

    def _paint_single_occupancy_group(
        self,
        painter: QPainter,
        group: list[SlotRegion],
        stamp: QImage,
        snap: int,
        field_scale: float,
        r_key: int,
        px_scale: int,
    ) -> None:
        solver = self.simulation.solver
        ux: int = min(roi[0] for _, _, roi in group)
        uy: int = min(roi[1] for _, _, roi in group)
        ur: int = max(roi[0] + roi[2] for _, _, roi in group)
        ub: int = max(roi[1] + roi[3] for _, _, roi in group)
        uw: int = max(snap, ur - ux)
        uh: int = max(snap, ub - uy)
        bw: int = max(4, int(math.ceil(uw * field_scale)))
        bh: int = max(4, int(math.ceil(uh * field_scale)))

        # Sort heaviest fluid first for deterministic tie-breaking under DestinationOver
        ordered: list[SlotRegion] = sorted(
            group,
            key=lambda item: -float(solver.get_material_by_slot(item[0]).density_mass),
        )
        max_buf: QImage = self._ensure_image("_max_buf", bw, bh, QImage.Format.Format_Grayscale8)
        diff_buf: QImage = self._ensure_image("_diff_buf", bw, bh, QImage.Format.Format_Grayscale8)
        layer_buf: QImage = self._ensure_image(
            "_layer_buf", bw, bh, QImage.Format.Format_ARGB32_Premultiplied
        )
        comp_buf: QImage = self._ensure_image(
            "_comp_buf", bw, bh, QImage.Format.Format_ARGB32_Premultiplied
        )

        max_buf.fill(0)
        pm = QPainter(max_buf)
        pm.setCompositionMode(QPainter.CompositionMode.CompositionMode_Lighten)
        stamped: list[StampedLayer] = []
        for sl, pts, _roi in ordered:
            sbuf = self._ensure_slot_buf(sl, bw, bh)
            self._stamp_density_buf(sbuf, stamp, ux, uy, field_scale, pts)
            pm.drawImage(0, 0, sbuf)
            assets = self._ensure_slot_assets(
                sl, solver.get_material_by_slot(sl), r_key, px_scale
            )
            stamped.append((sbuf, assets))
        pm.end()

        comp_buf.fill(0)
        pc = QPainter(comp_buf)
        pc.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOver)
        for sbuf, assets in stamped:
            pd = QPainter(diff_buf)
            pd.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            pd.drawImage(0, 0, sbuf)
            pd.setCompositionMode(QPainter.CompositionMode.CompositionMode_Difference)
            pd.drawImage(0, 0, max_buf)
            pd.end()

            idx_col = QImage(
                sbuf.constBits(),
                bw,
                bh,
                sbuf.bytesPerLine(),
                QImage.Format.Format_Indexed8,
            )
            idx_col.setColorTable(assets.opaque_lut)
            idx_mask = QImage(
                diff_buf.constBits(),
                bw,
                bh,
                diff_buf.bytesPerLine(),
                QImage.Format.Format_Indexed8,
            )
            idx_mask.setColorTable(_WINNER_MASK_LUT)

            pl = QPainter(layer_buf)
            pl.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            pl.drawImage(0, 0, idx_col)
            pl.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
            pl.drawImage(0, 0, idx_mask)
            pl.end()

            pc.drawImage(0, 0, layer_buf)
        pc.end()

        prev_opacity: float = painter.opacity()
        painter.setOpacity(prev_opacity * 0.90)
        painter.drawImage(QRectF(float(ux), float(uy), float(uw), float(uh)), comp_buf)
        painter.setOpacity(prev_opacity)

    def _paint_density_field(
        self,
        painter: QPainter,
        active: QRectF,
        stamp: Optional[QImage],
        block_size: float,
        r_key: int,
        px_scale: int,
        *,
        smooth: bool,
    ) -> None:
        if stamp is None:
            return
        snap: int = max(2, int(round(block_size)))
        union_roi = self._snap_roi(active, snap)
        if union_roi is None:
            return

        solver = self.simulation.solver
        xs: list[float] = solver.xs
        ys: list[float] = solver.ys
        slots: list[int] = solver.type_slots
        field_scale: float = 1.0 / block_size
        prev_smooth: bool = painter.testRenderHint(
            QPainter.RenderHint.SmoothPixmapTransform
        )
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, smooth)

        first_slot: int = slots[0] if slots else 0
        if all(s == first_slot for s in slots):
            roi_x, roi_y, roi_w, roi_h = union_roi
            bw: int = max(4, int(math.ceil(roi_w * field_scale)))
            bh: int = max(4, int(math.ceil(roi_h * field_scale)))
            buf = self._ensure_image("_field_buf", bw, bh, QImage.Format.Format_Grayscale8)
            assets = self._ensure_slot_assets(
                first_slot, solver.get_material_by_slot(first_slot), r_key, px_scale
            )
            self._blit_density_layer(
                painter, buf, stamp, assets.lut, roi_x, roi_y, roi_w, roi_h,
                field_scale, zip(xs, ys),
            )
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, prev_smooth)
            return

        by_slot: SlotPointsMap = {}
        for px, py, sl in zip(xs, ys, slots):
            by_slot.setdefault(sl, []).append((px, py))

        pad_px: float = (stamp.width() * 0.5) * block_size + snap
        entries: list[SlotRegion] = []
        for sl, pts in by_slot.items():
            s_min_x: float = min(p[0] for p in pts) - pad_px
            s_min_y: float = min(p[1] for p in pts) - pad_px
            s_max_x: float = max(p[0] for p in pts) + pad_px
            s_max_y: float = max(p[1] for p in pts) + pad_px
            s_roi = self._snap_roi(
                QRectF(s_min_x, s_min_y, s_max_x - s_min_x, s_max_y - s_min_y), snap
            )
            if s_roi is not None:
                entries.append((sl, pts, s_roi))

        overlapping: list[SlotRegion] = []
        for idx, entry in enumerate(entries):
            r_a = QRectF(
                float(entry[2][0]), float(entry[2][1]),
                float(entry[2][2]), float(entry[2][3])
            )
            overlaps: bool = any(
                j != idx and
                r_a.intersects(
                    QRectF(
                        float(other[2][0]), float(other[2][1]),
                        float(other[2][2]), float(other[2][3])
                    )
                )
                for j, other in enumerate(entries)
            )
            if overlaps:
                overlapping.append(entry)
                continue
            sl, pts, (srx, sry, srw, srh) = entry
            sbw: int = max(4, int(math.ceil(srw * field_scale)))
            sbh: int = max(4, int(math.ceil(srh * field_scale)))
            sbuf = self._ensure_slot_buf(sl, sbw, sbh)
            assets = self._ensure_slot_assets(
                sl, solver.get_material_by_slot(sl), r_key, px_scale
            )
            self._blit_density_layer(
                painter, sbuf, stamp, assets.lut, srx, sry, srw, srh, field_scale, pts
            )

        if overlapping:
            self._paint_single_occupancy_group(
                painter, overlapping, stamp, snap, field_scale, r_key, px_scale
            )

        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, prev_smooth)

    def _paint_droplets(
        self, painter: QPainter, exposed: QRectF, r_key: int, px_scale: int
    ) -> None:
        solver = self.simulation.solver
        xs: list[float] = solver.xs
        ys: list[float] = solver.ys
        slots: list[int] = solver.type_slots
        if not xs:
            return
        half: float = max(4, int(round(r_key * 1.35)))
        has_clip: bool = not exposed.isEmpty()
        cl: float = exposed.left() - half if has_clip else 0.0
        ct: float = exposed.top() - half if has_clip else 0.0
        cr: float = exposed.right() + half if has_clip else 0.0
        cb: float = exposed.bottom() + half if has_clip else 0.0
        pix_map: dict[int, QPixmap] = {
            sl: self._ensure_slot_assets(
                sl, solver.get_material_by_slot(sl), r_key, px_scale
            ).droplet_pixmap
            for sl in set(slots)
        }
        draw_pix = painter.drawPixmap
        for px, py, sl in zip(xs, ys, slots):
            if has_clip and (px < cl or px > cr or py < ct or py > cb):
                continue
            draw_pix(int(px - half), int(py - half), pix_map[sl])

    def _paint_ascii(
        self, painter: QPainter, active: QRectF, r_key: int, px_scale: int
    ) -> None:
        solver = self.simulation.solver
        xs: list[float] = solver.xs
        ys: list[float] = solver.ys
        slots: list[int] = solver.type_slots
        if not xs:
            return
        cell: int = self._ascii_cell
        inv_cell: float = 1.0 / float(cell)
        min_x: float = active.left() - cell
        min_y: float = active.top() - cell
        max_x: float = active.right() + cell
        max_y: float = active.bottom() + cell

        counts: CellCounts = {}
        cell_slots: CellSlotCounts = {}
        get_cnt = counts.get
        for px, py, sl in zip(xs, ys, slots):
            if px < min_x or px > max_x or py < min_y or py > max_y:
                continue
            key: tuple[int, int] = (int(px * inv_cell), int(py * inv_cell))
            counts[key] = get_cnt(key, 0) + 1
            sc: dict[int, int] = cell_slots.setdefault(key, {})
            sc[sl] = sc.get(sl, 0) + 1

        if not counts:
            return

        dom_slot: CellCounts = {
            k: max(sc, key=lambda s: sc[s]) for k, sc in cell_slots.items()
        }
        glyph_map: dict[int, list[QPixmap]] = {
            sl: self._ensure_slot_assets(
                sl, solver.get_material_by_slot(sl), r_key, px_scale
            ).ascii_glyphs
            for sl in set(dom_slot.values())
        }
        ramp_max: int = len(_ASCII_RAMP) - 1
        draw_pix = painter.drawPixmap
        for cell_key, cnt in counts.items():
            if cnt <= 0:
                continue
            idx: int = cnt if cnt < ramp_max else ramp_max
            draw_pix(cell_key[0] * cell, cell_key[1] * cell, glyph_map[dom_slot[cell_key]][idx])

    def _paint_emitters(self, painter: QPainter) -> None:
        emitters: list[FluidEmitterInfo] = self.simulation.list_emitters()
        if not emitters:
            return
        solver = self.simulation.solver
        for em in emitters:
            em_mat = solver.get_material(em.fluid_type)
            color = QColor(em_mat.highlight_color)
            color.setAlpha(210)
            painter.setPen(QPen(color, 2.0))
            painter.setBrush(QColor(em_mat.core_color))
            painter.drawEllipse(QPointF(em.x, em.y), 7.0, 7.0)
            mag: float = math.hypot(em.vx, em.vy)
            if mag > 1.0:
                dx: float = (em.vx / mag) * 12.0
                dy: float = (em.vy / mag) * 12.0
                painter.drawLine(QPointF(em.x, em.y), QPointF(em.x + dx, em.y + dy))

    def _paint_tool_reticle(self, painter: QPainter) -> None:
        tool: FluidToolMode = self.simulation.active_tool
        cursor = self.simulation.cursor_pos
        if tool == FluidToolMode.NONE or cursor is None:
            return
        col = QColor(_TOOL_RETICLE_COLORS.get(tool, "#38bdf8"))
        col.setAlpha(215)
        pen = QPen(col, 2.0, Qt.PenStyle.DashLine)
        painter.setPen(pen)
        fill = QColor(col)
        fill.setAlpha(28)
        painter.setBrush(fill)
        rad: float = (
            self.simulation.brush_radius * 1.6
            if tool == FluidToolMode.VORTEX
            else (16.0 if tool == FluidToolMode.FAUCET else self.simulation.brush_radius)
        )
        painter.drawEllipse(QPointF(cursor[0], cursor[1]), rad, rad)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        /,
        widget: Optional[QWidget] = None,
    ) -> None:
        mat: FluidMaterialDTO = self.simulation.solver.material
        r_key, px_scale = self._ensure_stamps(mat)

        if self.simulation.solver.count > 0:
            mode: FluidRenderMode = self.simulation.render_mode
            active = self.simulation.solver.active_bounds
            if mode == FluidRenderMode.METABALL and active is not None:
                self._paint_density_field(
                    painter,
                    active,
                    self._metaball_stamp,
                    1.0 / _METABALL_SCALE,
                    r_key,
                    px_scale,
                    smooth=True,
                )
            elif mode == FluidRenderMode.PIXEL and active is not None:
                self._paint_density_field(
                    painter,
                    active,
                    self._pixel_stamp,
                    float(px_scale),
                    r_key,
                    px_scale,
                    smooth=False,
                )
            elif mode == FluidRenderMode.DROPLET:
                self._paint_droplets(painter, option.exposedRect, r_key, px_scale)
            elif mode == FluidRenderMode.ASCII and active is not None:
                self._paint_ascii(painter, active, r_key, px_scale)

        self._paint_emitters(painter)
        self._paint_tool_reticle(painter)
