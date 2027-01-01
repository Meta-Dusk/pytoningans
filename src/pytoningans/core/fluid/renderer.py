"""
Single-item QGraphicsItem renderer supporting Metaball, Droplet, and Pixel Art styles.
"""
from __future__ import annotations

import math
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QPointF, QRectF, Qt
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
from PySide6.QtWidgets import QGraphicsItem

from ..api.fluid import FluidMaterialDTO, FluidRenderMode, FluidToolMode

if TYPE_CHECKING:
    from PySide6.QtWidgets import QStyleOptionGraphicsItem, QWidget
    from .manager import FluidSimulation
    from ..api import FluidEmitterInfo


_METABALL_SCALE: float = 0.25
_ASCII_RAMP: str = " .:-=+*#%@"
_TOOL_RETICLE_COLORS: dict[FluidToolMode, str] = {
    FluidToolMode.POUR: "#38bdf8",
    FluidToolMode.DRAIN: "#f87171",
    FluidToolMode.VORTEX: "#c084fc",
    FluidToolMode.FAUCET: "#fbbf24",
}


def _lerp_channel(a: int, b: int, t: float) -> int:
    return max(0, min(255, int(round(a + (b - a) * t))))


def _build_metaball_lut(material: FluidMaterialDTO) -> list[int]:
    """Builds a 256-entry RGBA LUT converting summed density to shaded liquid color."""
    base = QColor(material.color)
    hi = QColor(material.highlight_color)
    core = QColor(material.core_color)
    lut: list[int] = [0] * 256
    for i in range(85, 256):
        if i <= 118:
            t: float = (i - 85) / 33.0
            lut[i] = qRgba(
                _lerp_channel(hi.red(), base.red(), t),
                _lerp_channel(hi.green(), base.green(), t),
                _lerp_channel(hi.blue(), base.blue(), t),
                _lerp_channel(165, 212, t),
            )
        elif i <= 195:
            t = (i - 118) / 77.0
            lut[i] = qRgba(
                _lerp_channel(base.red(), core.red(), t * 0.45),
                _lerp_channel(base.green(), core.green(), t * 0.45),
                _lerp_channel(base.blue(), core.blue(), t * 0.45),
                210,
            )
        else:
            t = (i - 195) / 60.0
            lut[i] = qRgba(
                _lerp_channel(base.red(), core.red(), 0.45 + t * 0.55),
                _lerp_channel(base.green(), core.green(), 0.45 + t * 0.55),
                _lerp_channel(base.blue(), core.blue(), 0.45 + t * 0.55),
                _lerp_channel(214, 238, t),
            )
    return lut


def _build_metaball_stamp(particle_radius: float) -> QImage:
    sr: int = max(5, int(round(particle_radius * 2.2 * _METABALL_SCALE)))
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


def _build_pixel_pixmap(material: FluidMaterialDTO, particle_radius: float) -> QPixmap:
    size: int = max(6, int(round(particle_radius * 1.75)))
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    base = QColor(material.color)
    base.setAlpha(225)
    core = QColor(material.core_color)
    core.setAlpha(240)
    hi = QColor(material.highlight_color)
    hi.setAlpha(235)
    p.fillRect(0, 0, size, size, base)
    edge: int = max(1, size // 5)
    p.fillRect(0, 0, size, edge, hi)
    p.fillRect(0, 0, edge, size, hi)
    p.fillRect(0, size - edge, size, edge, core)
    p.fillRect(size - edge, 0, edge, size, core)
    p.end()
    return pix


class FluidFieldItem(QGraphicsItem):
    """
    Single click-through QGraphicsItem rendering all fluid, emitters, and tool reticle.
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

        self._cache_key: Optional[tuple[str, str, str, int]] = None
        self._lut: list[int] = []
        self._metaball_stamp: Optional[QImage] = None
        self._droplet_pixmap: Optional[QPixmap] = None
        self._pixel_pixmap: Optional[QPixmap] = None
        self._field_buf: Optional[QImage] = None

    def set_bounds(self, width: float, height: float) -> None:
        self.prepareGeometryChange()
        self._bounds = QRectF(0.0, 0.0, max(1.0, float(width)), max(1.0, float(height)))

    def boundingRect(self) -> QRectF:
        return self._bounds

    def _ensure_caches(self, mat: FluidMaterialDTO) -> None:
        r_key: int = max(3, int(round(mat.particle_radius)))
        key: tuple[str, str, str, int] = (
            mat.color,
            mat.highlight_color,
            mat.core_color,
            r_key,
        )
        if key == self._cache_key:
            return
        self._cache_key = key
        self._lut = _build_metaball_lut(mat)
        self._metaball_stamp = _build_metaball_stamp(float(r_key))
        self._droplet_pixmap = _build_droplet_pixmap(mat, float(r_key))
        self._pixel_pixmap = _build_pixel_pixmap(mat, float(r_key))

    def _compute_overlay_dirty_rect(self) -> Optional[QRectF]:
        rect: Optional[QRectF] = self.simulation.solver.active_bounds
        for em in self.simulation.list_emitters():
            er = QRectF(em.x - 20.0, em.y - 20.0, 40.0, 40.0)
            rect = er if rect is None else rect.united(er)
        if self.simulation.is_tool_active:
            cursor: Optional[tuple[float, float]] = self.simulation.cursor_pos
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

    def _paint_metaball(self, painter: QPainter, active: QRectF) -> None:
        stamp = self._metaball_stamp
        if stamp is None:
            return
        roi: QRectF = active.intersected(self._bounds)
        if roi.isEmpty():
            return
        roi_x: int = int(math.floor(roi.left() / 4.0)) * 4
        roi_y: int = int(math.floor(roi.top() / 4.0)) * 4
        roi_r: int = int(math.ceil(roi.right() / 4.0)) * 4
        roi_b: int = int(math.ceil(roi.bottom() / 4.0)) * 4
        roi_w: int = max(4, roi_r - roi_x)
        roi_h: int = max(4, roi_b - roi_y)

        bw: int = max(4, int(math.ceil(roi_w * _METABALL_SCALE)))
        bh: int = max(4, int(math.ceil(roi_h * _METABALL_SCALE)))
        buf: Optional[QImage] = self._field_buf
        if buf is None or buf.width() != bw or buf.height() != bh:
            buf = QImage(bw, bh, QImage.Format.Format_Grayscale8)
            self._field_buf = buf
        buf.fill(0)

        p = QPainter(buf)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        half: int = stamp.width() // 2
        xs: list[float] = self.simulation.solver.xs
        ys: list[float] = self.simulation.solver.ys
        for i in range(len(xs)):
            sx: int = int((xs[i] - roi_x) * _METABALL_SCALE) - half
            sy: int = int((ys[i] - roi_y) * _METABALL_SCALE) - half
            p.drawImage(sx, sy, stamp)
        p.end()

        idx_img = QImage(
            buf.constBits(),
            buf.width(),
            buf.height(),
            buf.bytesPerLine(),
            QImage.Format.Format_Indexed8,
        )
        idx_img.setColorTable(self._lut)
        prev_smooth: bool = painter.testRenderHint(
            QPainter.RenderHint.SmoothPixmapTransform
        )
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawImage(
            QRectF(float(roi_x), float(roi_y), float(roi_w), float(roi_h)), idx_img
        )
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, prev_smooth)

    def _paint_droplets(self, painter: QPainter, exposed: QRectF) -> None:
        pix: Optional[QPixmap] = self._droplet_pixmap
        if pix is None:
            return
        half: float = pix.width() * 0.5
        has_clip: bool = not exposed.isEmpty()
        cl: float = exposed.left() - half if has_clip else 0.0
        ct: float = exposed.top() - half if has_clip else 0.0
        cr: float = exposed.right() + half if has_clip else 0.0
        cb: float = exposed.bottom() + half if has_clip else 0.0
        xs: list[float] = self.simulation.solver.xs
        ys: list[float] = self.simulation.solver.ys
        for i in range(len(xs)):
            px: float = xs[i]
            py: float = ys[i]
            if has_clip and (px < cl or px > cr or py < ct or py > cb):
                continue
            painter.drawPixmap(QPointF(px - half, py - half), pix)

    def _paint_pixels(self, painter: QPainter, exposed: QRectF) -> None:
        pix: Optional[QPixmap] = self._pixel_pixmap
        if pix is None:
            return
        step: int = max(
            2, int(round(self.simulation.solver.material.particle_radius * 0.5))
        )
        half: float = pix.width() * 0.5
        has_clip: bool = not exposed.isEmpty()
        cl: float = exposed.left() - half if has_clip else 0.0
        ct: float = exposed.top() - half if has_clip else 0.0
        cr: float = exposed.right() + half if has_clip else 0.0
        cb: float = exposed.bottom() + half if has_clip else 0.0
        xs: list[float] = self.simulation.solver.xs
        ys: list[float] = self.simulation.solver.ys
        for i in range(len(xs)):
            px: float = float((int(xs[i]) // step) * step)
            py: float = float((int(ys[i]) // step) * step)
            if has_clip and (px < cl or px > cr or py < ct or py > cb):
                continue
            painter.drawPixmap(int(px - half), int(py - half), pix)

    def _paint_ascii(
        self, painter: QPainter, active: QRectF, mat: FluidMaterialDTO
    ) -> None:
        xs = self.simulation.solver.xs
        ys = self.simulation.solver.ys
        if not xs:
            return
        cell: int = max(10, int(round(mat.particle_radius * 1.8)))
        inv_cell: float = 1.0 / float(cell)
        min_x: float = active.left() - cell
        min_y: float = active.top() - cell
        max_x: float = active.right() + cell
        max_y: float = active.bottom() + cell

        counts: dict[tuple[int, int], int] = {}
        for i in range(len(xs)):
            px: float = xs[i]
            py: float = ys[i]
            if px < min_x or px > max_x or py < min_y or py > max_y:
                continue
            key = (int(px * inv_cell), int(py * inv_cell))
            counts[key] = counts.get(key, 0) + 1

        if not counts:
            return

        font = QFont("Pixel Code")
        font.setPixelSize(max(9, cell - 2))
        font.setBold(True)
        painter.setFont(font)

        col_hi = QColor(mat.highlight_color)
        col_base = QColor(mat.color)
        col_core = QColor(mat.core_color)
        ramp_max: int = len(_ASCII_RAMP) - 1

        for (gx, gy), cnt in counts.items():
            idx: int = min(ramp_max, cnt)
            ch: str = _ASCII_RAMP[idx]
            if ch == " ":
                continue
            if cnt <= 1:
                painter.setPen(col_hi)
            elif cnt <= 3:
                painter.setPen(col_base)
            else:
                painter.setPen(col_core)
            painter.drawText(
                QRectF(float(gx * cell), float(gy * cell), float(cell), float(cell)),
                Qt.AlignmentFlag.AlignCenter,
                ch,
            )

    def _paint_emitters(self, painter: QPainter, mat: FluidMaterialDTO) -> None:
        emitters: list[FluidEmitterInfo] = self.simulation.list_emitters()
        if not emitters:
            return
        color = QColor(mat.highlight_color)
        color.setAlpha(210)
        pen = QPen(color, 2.0)
        painter.setPen(pen)
        painter.setBrush(QColor(mat.core_color))
        for em in emitters:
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
        self._ensure_caches(mat)

        if self.simulation.solver.count > 0:
            mode: FluidRenderMode = self.simulation.render_mode
            if mode == FluidRenderMode.METABALL:
                active = self.simulation.solver.active_bounds
                if active is not None:
                    self._paint_metaball(painter, active)
            elif mode == FluidRenderMode.DROPLET:
                self._paint_droplets(painter, option.exposedRect)
            elif mode == FluidRenderMode.ASCII:
                active = self.simulation.solver.active_bounds
                if active is not None:
                    self._paint_ascii(painter, active, mat)
            else:
                self._paint_pixels(painter, option.exposedRect)

        self._paint_emitters(painter, mat)
        self._paint_tool_reticle(painter)
