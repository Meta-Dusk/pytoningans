"""Lightweight procedural particle texture generator with typed shape caching."""
from __future__ import annotations

from collections import OrderedDict
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Union, cast, Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QRadialGradient

from ..api import Colors, DotShape, GlowCircleShape, RingShape, SquareShape

if TYPE_CHECKING:
    from ..api import ColorType
    from .types import PixmapTypes, QtColor


type ResolvableColor = Union[ColorType, QtColor, tuple[int, ...], int]
type _ColorCacheKey = tuple[str, int] | tuple[int, ...] | str | int
type _TextureCacheKey = tuple[object, ...]


def _color_cache_key(color: object) -> _ColorCacheKey:
    if isinstance(color, QColor):
        return ("qcolor", int(color.rgba()))
    if isinstance(color, Colors):
        return ("colors", int(color.value))
    if isinstance(color, (str, int, tuple)):
        return color
    return str(color)


class ProceduralGraphics:
    """Static helper generating LRU-cached procedural particle QPixmaps."""

    _CACHE: OrderedDict[_TextureCacheKey, QPixmap] = OrderedDict()
    _MAX_CACHE_SIZE: int = 256

    @classmethod
    def clear_cache(cls) -> None:
        """Clears cached procedural particle textures."""
        cls._CACHE.clear()

    @classmethod
    def _get_or_create(
        cls,
        key: _TextureCacheKey,
        factory: Callable[[], QPixmap],
    ) -> QPixmap:
        cached: Optional[QPixmap] = cls._CACHE.get(key)
        if cached is not None:
            cls._CACHE.move_to_end(key)
            return cached
        pixmap: QPixmap = factory()
        cls._CACHE[key] = pixmap
        while len(cls._CACHE) > cls._MAX_CACHE_SIZE:
            cls._CACHE.popitem(last=False)
        return pixmap

    @staticmethod
    def to_qcolor(color: ResolvableColor) -> QColor:
        """
        Converts any supported API, Qt, tuple, hex, or rgba()-capable color
        into a QColor.
        """
        if isinstance(color, QColor):
            return color
        if isinstance(color, Qt.GlobalColor):
            return QColor(color)
        if isinstance(color, Colors):
            return QColor(Qt.GlobalColor(color.value))
        if isinstance(color, tuple):
            if len(color) == 3:
                return QColor(color[0], color[1], color[2])
            if len(color) == 4:
                return QColor(color[0], color[1], color[2], color[3])
            return QColor(str(color))
        if isinstance(color, str):
            return QColor(color)
        if isinstance(color, int):
            return QColor(color)
        rgba_fn: object = getattr(color, "rgba", None)
        if callable(rgba_fn):
            rgba_val: object = rgba_fn()
            if isinstance(rgba_val, int):
                return QColor.fromRgba(rgba_val)
        return QColor(str(color))

    @staticmethod
    def create_dot(radius: int, color: QtColor) -> QPixmap:
        """Generates a solid anti-aliased circular dot pixmap."""
        radius = max(1, int(radius))
        qcolor: QColor = ProceduralGraphics.to_qcolor(color)
        diameter: int = radius * 2

        pixmap = QPixmap(diameter, diameter)
        pixmap.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(qcolor)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(0, 0, diameter, diameter)
        painter.end()

        return pixmap

    @staticmethod
    def create_square(size: int, color: QtColor) -> QPixmap:
        """Generates a solid square pixmap."""
        size = max(1, int(size))
        qcolor: QColor = ProceduralGraphics.to_qcolor(color)

        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(0, 0, size, size, qcolor)
        painter.end()

        return pixmap

    @staticmethod
    def create_ring(radius: int, thickness: int, color: QtColor) -> QPixmap:
        """Generates an anti-aliased hollow ring pixmap."""
        radius = max(1, int(radius))
        thickness = max(1, int(thickness))
        qcolor: QColor = ProceduralGraphics.to_qcolor(color)
        diameter: int = radius * 2

        pixmap = QPixmap(diameter, diameter)
        pixmap.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        pen = QPen(qcolor, float(thickness))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        half_th: float = thickness / 2.0
        rect = QRectF(half_th, half_th, diameter - thickness, diameter - thickness)
        painter.drawEllipse(rect)
        painter.end()

        return pixmap

    @staticmethod
    def create_glow_circle(
        radius: int,
        core_color: QtColor,
        outer_color: QtColor = Qt.GlobalColor.transparent,
    ) -> QPixmap:
        """Generates a radial gradient glowing circular particle texture."""
        radius = max(1, int(radius))
        core_clr: QColor = ProceduralGraphics.to_qcolor(core_color)
        outer_clr: QColor = ProceduralGraphics.to_qcolor(outer_color)
        diameter: int = radius * 2

        pixmap = QPixmap(diameter, diameter)
        pixmap.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        center = QPointF(float(radius), float(radius))
        gradient = QRadialGradient(center, float(radius))
        gradient.setColorAt(0.0, core_clr)
        gradient.setColorAt(1.0, outer_clr)

        painter.setBrush(gradient)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(0, 0, diameter, diameter)
        painter.end()

        return pixmap

    @classmethod
    def resolve_texture(cls, texture: PixmapTypes) -> QPixmap:
        """
        Resolves a `QPixmap`, image file path, or typed procedural shape
        (`DotShape`, `SquareShape`, `RingShape`, `GlowCircleShape`) into a
        cached `QPixmap`.
        """
        if isinstance(texture, QPixmap):
            return texture

        if isinstance(texture, DotShape):
            key = ("dot", texture.radius, _color_cache_key(texture.color))
            return cls._get_or_create(
                key,
                lambda: cls.create_dot(
                    texture.radius, cast("QtColor", texture.color)
                ),
            )

        if isinstance(texture, SquareShape):
            key = ("square", texture.size, _color_cache_key(texture.color))
            return cls._get_or_create(
                key,
                lambda: cls.create_square(
                    texture.size, cast("QtColor", texture.color)
                ),
            )

        if isinstance(texture, RingShape):
            key = (
                "ring",
                texture.radius,
                texture.thickness,
                _color_cache_key(texture.color),
            )
            return cls._get_or_create(
                key,
                lambda: cls.create_ring(
                    texture.radius,
                    texture.thickness,
                    cast("QtColor", texture.color),
                ),
            )

        if isinstance(texture, GlowCircleShape):
            key = (
                "glow",
                texture.radius,
                _color_cache_key(texture.core_color),
                _color_cache_key(texture.outer_color),
            )
            return cls._get_or_create(
                key,
                lambda: cls.create_glow_circle(
                    texture.radius,
                    cast("QtColor", texture.core_color),
                    cast("QtColor", texture.outer_color),
                ),
            )

        if isinstance(texture, str) and Path(texture).is_file():
            key = ("file", texture)
            return cls._get_or_create(key, lambda: QPixmap(texture))

        raise TypeError(
            "[ProceduralGraphics::resolve_texture] Unsupported texture "
            f"'{texture!r}'. Pass a QPixmap, image path, or one of: "
            "DotShape, SquareShape, RingShape, GlowCircleShape."
        )
