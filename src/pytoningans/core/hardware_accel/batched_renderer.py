"""Cached shape pixmap renderer and QGraphicsItem for `BatchedParticleField`."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QGraphicsItem

from .constants import _FLAG_FADE_OUT, _SHAPE_GLOW, _SHAPE_RING, _SHAPE_SQUARE

if TYPE_CHECKING:
    import array
    from PySide6.QtWidgets import QStyleOptionGraphicsItem, QWidget
    from .batched_field import BatchedParticleField

_BATCHED_SPRITE_CACHE: dict[tuple[int, int, int, int], QPixmap] = {}
_MAX_BATCHED_SPRITE_CACHE: int = 512


def _get_shape_pixmap(
    shape_kind: int,
    argb: int,
    outer_argb: int,
    radius_px: int,
) -> QPixmap:
    key: tuple[int, int, int, int] = (shape_kind, argb, outer_argb, radius_px)
    cached: Optional[QPixmap] = _BATCHED_SPRITE_CACHE.get(key)
    if cached is not None:
        return cached
    if len(_BATCHED_SPRITE_CACHE) >= _MAX_BATCHED_SPRITE_CACHE:
        _BATCHED_SPRITE_CACHE.clear()
    diameter: int = max(2, radius_px * 2)
    pix = QPixmap(diameter, diameter)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    if shape_kind == _SHAPE_SQUARE:
        p.fillRect(0, 0, diameter, diameter, QColor.fromRgba(argb))
    elif shape_kind == _SHAPE_GLOW:
        center = QPointF(float(radius_px), float(radius_px))
        grad = QRadialGradient(center, float(radius_px))
        grad.setColorAt(0.0, QColor.fromRgba(argb))
        grad.setColorAt(1.0, QColor.fromRgba(outer_argb))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(grad)
        p.drawEllipse(0, 0, diameter, diameter)
    elif shape_kind == _SHAPE_RING:
        thickness: float = float(max(1, outer_argb))
        pen = QPen(QColor.fromRgba(argb), thickness)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        half_th: float = thickness * 0.5
        p.drawEllipse(
            QRectF(
                half_th, half_th, max(
                    1.0, diameter - thickness
                ), max(1.0, diameter - thickness)
            )
        )
    else:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor.fromRgba(argb))
        p.drawEllipse(0, 0, diameter, diameter)
    p.end()
    _BATCHED_SPRITE_CACHE[key] = pix
    return pix


class BatchedFieldItem(QGraphicsItem):
    """Single-item painter blitting cached shape pixmaps for a `BatchedParticleField`."""

    def __init__(
        self,
        field: BatchedParticleField,
        parent: Optional[QGraphicsItem] = None,
    ) -> None:
        super().__init__(parent)
        self.field: BatchedParticleField = field
        self._bounds = QRectF(0.0, 0.0, 1.0, 1.0)
        self._prev_dirty_rect: Optional[QRectF] = None
        self.passthrough_mouse: bool = True
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.setAcceptHoverEvents(False)

    def set_bounds(self, width: float, height: float) -> None:
        self.prepareGeometryChange()
        self._bounds = QRectF(0.0, 0.0, max(1.0, width), max(1.0, height))

    def boundingRect(self) -> QRectF:
        return self._bounds

    def shape(self) -> QPainterPath:
        return QPainterPath()

    def update_dirty_region(self) -> None:
        curr: Optional[QRectF] = self.field.active_bounds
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
        flags: array.array[int] = self.field.flags
        shapes: array.array[int] = self.field.shapes
        outer_colors_argb: array.array[int] = self.field.outer_colors_argb
        scale_targets: array.array[float] = self.field.scale_targets

        exposed: QRectF = option.exposedRect
        has_clip: bool = not exposed.isEmpty()
        clip_l: float = exposed.left() if has_clip else 0.0
        clip_t: float = exposed.top() if has_clip else 0.0
        clip_r: float = exposed.right() if has_clip else 0.0
        clip_b: float = exposed.bottom() if has_clip else 0.0

        dp = painter.drawPixmap
        last_key: tuple[int, int, int, int] = (-1, -1, -1, -1)
        last_pix: Optional[QPixmap] = None
        last_opacity: float = 1.0

        for i in range(n):
            max_life: float = max_lifetimes[i]
            progress: float = 1.0 - (
                lifetimes[i] / (max_life if max_life > 0.01 else 0.01)
            )
            st: float = scale_targets[i]
            if st != 1.0:
                scale: float = 1.0 + (st - 1.0) * progress
                r_int: int = max(
                    1, int(round(radii[i] * (scale if scale > 0.05 else 0.05)))
                )
            else:
                r_int = max(1, int(round(radii[i])))

            px: float = xs[i]
            py: float = ys[i]
            if has_clip and (
                px + r_int < clip_l or
                px - r_int > clip_r or
                py + r_int < clip_t or
                py - r_int > clip_b
            ):
                continue

            key: tuple[int, int, int, int] = (
                shapes[i],
                colors_argb[i],
                outer_colors_argb[i],
                r_int,
            )
            if key != last_key:
                last_key = key
                last_pix = _get_shape_pixmap(key[0], key[1], key[2], key[3])

            if flags[i] & _FLAG_FADE_OUT:
                opacity: float = round(max(0.0, 1.0 - progress), 1)
            else:
                opacity = 1.0
            if opacity != last_opacity:
                painter.setOpacity(opacity)
                last_opacity = opacity

            if last_pix is not None:
                dp(int(px - r_int), int(py - r_int), last_pix)

        if last_opacity != 1.0:
            painter.setOpacity(1.0)
