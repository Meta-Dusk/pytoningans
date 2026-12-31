"""Pure-core per-pixel drawing, fill, replace, shape, and sampling helpers."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from enum import StrEnum, unique
from typing import Optional

from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QColor, QImage

MAX_BRUSH_SIZE: int = 16


@unique
class DrawTool(StrEnum):
    """Interactive pixel-editing tools available in the Sprite Editor."""

    PENCIL = "pencil"
    ERASER = "eraser"
    BUCKET = "bucket"
    COLOR_REPLACE = "color_replace"
    EYEDROPPER = "eyedropper"
    LINE = "line"
    RECT = "rect"


@unique
class BrushShape(StrEnum):
    """Tip geometry for pixel brush and eraser strokes."""

    SQUARE = "square"
    CIRCLE = "circle"


@dataclass(frozen=True, slots=True, kw_only=True)
class PixelBrushSpec:
    """Immutable brush configuration for pixel painting and shape drawing."""

    size: int = 1
    shape: BrushShape = BrushShape.SQUARE


def get_cell_rect(
    sheet_w: int,
    sheet_h: int,
    columns: int,
    rows: int,
    row: int,
    col: int,
) -> QRect:
    """Returns the pixel rectangle of cell `(row, col)` within a grid sprite sheet."""
    cols: int = max(1, int(columns))
    r_count: int = max(1, int(rows))
    safe_col: int = max(0, min(cols - 1, int(col)))
    safe_row: int = max(0, min(r_count - 1, int(row)))
    cell_w: int = max(1, int(sheet_w) // cols)
    cell_h: int = max(1, int(sheet_h) // r_count)
    return QRect(safe_col * cell_w, safe_row * cell_h, cell_w, cell_h)


def _effective_clip(image: QImage, clip_rect: Optional[QRect]) -> QRect:
    if clip_rect is None:
        return image.rect()
    return image.rect().intersected(clip_rect)


def bresenham_points(x0: int, y0: int, x1: int, y1: int) -> list[tuple[int, int]]:
    """Returns integer pixel coordinates along the Bresenham line from `(x0, y0)` to `(x1, y1)`."""
    points: list[tuple[int, int]] = []
    dx: int = abs(x1 - x0)
    dy: int = abs(y1 - y0)
    sx: int = 1 if x0 < x1 else -1
    sy: int = 1 if y0 < y1 else -1
    err: int = dx - dy

    cx, cy = x0, y0
    while True:
        points.append((cx, cy))
        if cx == x1 and cy == y1:
            break
        e2: int = err * 2
        if e2 > -dy:
            err -= dy
            cx += sx
        if e2 < dx:
            err += dx
            cy += sy
    return points


def _brush_offsets(brush: PixelBrushSpec) -> list[tuple[int, int]]:
    size: int = max(1, min(MAX_BRUSH_SIZE, int(brush.size)))
    if size == 1:
        return [(0, 0)]
    start: int = -(size // 2)
    end: int = start + size
    center: float = (start + end - 1) / 2.0
    radius_sq: float = (size / 2.0) ** 2
    offsets: list[tuple[int, int]] = []
    for dy in range(start, end):
        for dx in range(start, end):
            if brush.shape == BrushShape.CIRCLE:
                dist_sq: float = ((dx - center) ** 2) + ((dy - center) ** 2)
                if dist_sq > radius_sq + 0.01:
                    continue
            offsets.append((dx, dy))
    return offsets


def paint_brush_stamp(
    image: QImage,
    cx: int,
    cy: int,
    color: QColor,
    *,
    brush: PixelBrushSpec = PixelBrushSpec(),
    clip_rect: Optional[QRect] = None,
) -> bool:
    """
    Stamps a single brush footprint centered at `(cx, cy)`. Returns True if modified.
    """
    if image.isNull():
        return False
    clip: QRect = _effective_clip(image, clip_rect)
    if clip.isEmpty():
        return False
    target_rgba: int = color.rgba()
    changed: bool = False
    for ox, oy in _brush_offsets(brush):
        px: int = cx + ox
        py: int = cy + oy
        if not clip.contains(px, py):
            continue
        if image.pixel(px, py) != target_rgba:
            image.setPixelColor(px, py, color)
            changed = True
    return changed


def paint_stroke(
    image: QImage,
    start: QPoint,
    end: QPoint,
    color: QColor,
    *,
    brush: PixelBrushSpec = PixelBrushSpec(),
    clip_rect: Optional[QRect] = None,
) -> bool:
    """Paints a continuous Bresenham stroke between `start` and `end`."""
    if image.isNull():
        return False
    clip: QRect = _effective_clip(image, clip_rect)
    if clip.isEmpty():
        return False
    offsets: list[tuple[int, int]] = _brush_offsets(brush)
    target_rgba: int = color.rgba()
    changed: bool = False
    for bx, by in bresenham_points(start.x(), start.y(), end.x(), end.y()):
        for ox, oy in offsets:
            px: int = bx + ox
            py: int = by + oy
            if not clip.contains(px, py):
                continue
            if image.pixel(px, py) != target_rgba:
                image.setPixelColor(px, py, color)
                changed = True
    return changed


def draw_line_shape(
    image: QImage,
    start: QPoint,
    end: QPoint,
    color: QColor,
    *,
    brush: PixelBrushSpec = PixelBrushSpec(),
    clip_rect: Optional[QRect] = None,
) -> bool:
    """Draws a straight pixel line between `start` and `end`."""
    return paint_stroke(image, start, end, color, brush=brush, clip_rect=clip_rect)


def draw_rect_shape(
    image: QImage,
    start: QPoint,
    end: QPoint,
    color: QColor,
    *,
    filled: bool = False,
    brush: PixelBrushSpec = PixelBrushSpec(),
    clip_rect: Optional[QRect] = None,
) -> bool:
    """Draws an outlined or filled pixel rectangle bounded by `start` and `end`."""
    if image.isNull():
        return False
    clip: QRect = _effective_clip(image, clip_rect)
    if clip.isEmpty():
        return False

    x0: int = min(start.x(), end.x())
    x1: int = max(start.x(), end.x())
    y0: int = min(start.y(), end.y())
    y1: int = max(start.y(), end.y())

    if filled:
        target_rgba: int = color.rgba()
        changed: bool = False
        rx0: int = max(clip.left(), x0)
        rx1: int = min(clip.right(), x1)
        ry0: int = max(clip.top(), y0)
        ry1: int = min(clip.bottom(), y1)
        for py in range(ry0, ry1 + 1):
            for px in range(rx0, rx1 + 1):
                if image.pixel(px, py) != target_rgba:
                    image.setPixelColor(px, py, color)
                    changed = True
        return changed

    changed = False
    tl = QPoint(x0, y0)
    tr = QPoint(x1, y0)
    br = QPoint(x1, y1)
    bl = QPoint(x0, y1)
    changed = paint_stroke(image, tl, tr, color, brush=brush, clip_rect=clip) or changed
    changed = paint_stroke(image, tr, br, color, brush=brush, clip_rect=clip) or changed
    changed = paint_stroke(image, br, bl, color, brush=brush, clip_rect=clip) or changed
    changed = paint_stroke(image, bl, tl, color, brush=brush, clip_rect=clip) or changed
    return changed


def flood_fill(
    image: QImage,
    start: QPoint,
    fill_color: QColor,
    *,
    clip_rect: Optional[QRect] = None,
) -> bool:
    """Performs an iterative 4-neighbor RGBA flood fill bounded by `clip_rect`."""
    if image.isNull():
        return False
    clip: QRect = _effective_clip(image, clip_rect)
    sx: int = start.x()
    sy: int = start.y()
    if clip.isEmpty() or not clip.contains(sx, sy):
        return False

    target_rgba: int = image.pixel(sx, sy)
    new_rgba: int = fill_color.rgba()
    if target_rgba == new_rgba:
        return False

    left: int = clip.left()
    right: int = clip.right()
    top: int = clip.top()
    bottom: int = clip.bottom()

    queue: deque[tuple[int, int]] = deque([(sx, sy)])
    visited: set[tuple[int, int]] = {(sx, sy)}
    changed: bool = False

    while queue:
        px, py = queue.popleft()
        if image.pixel(px, py) != target_rgba:
            continue
        image.setPixelColor(px, py, fill_color)
        changed = True
        if px > left and (px - 1, py) not in visited:
            visited.add((px - 1, py))
            queue.append((px - 1, py))
        if px < right and (px + 1, py) not in visited:
            visited.add((px + 1, py))
            queue.append((px + 1, py))
        if py > top and (px, py - 1) not in visited:
            visited.add((px, py - 1))
            queue.append((px, py - 1))
        if py < bottom and (px, py + 1) not in visited:
            visited.add((px, py + 1))
            queue.append((px, py + 1))
    return changed


def replace_color(
    image: QImage,
    target_color: QColor,
    replacement_color: QColor,
    *,
    clip_rect: Optional[QRect] = None,
) -> bool:
    """Replaces all pixels matching `target_color` RGBA inside `clip_rect`."""
    if image.isNull():
        return False
    clip: QRect = _effective_clip(image, clip_rect)
    if clip.isEmpty():
        return False
    target_rgba: int = target_color.rgba()
    new_rgba: int = replacement_color.rgba()
    if target_rgba == new_rgba:
        return False

    changed: bool = False
    for py in range(clip.top(), clip.bottom() + 1):
        for px in range(clip.left(), clip.right() + 1):
            if image.pixel(px, py) == target_rgba:
                image.setPixelColor(px, py, replacement_color)
                changed = True
    return changed


def sample_pixel(image: QImage, pt: QPoint) -> Optional[QColor]:
    """Returns the pixel `QColor` at `pt`, or None if out of bounds."""
    if image.isNull() or not image.rect().contains(pt):
        return None
    return image.pixelColor(pt.x(), pt.y())
