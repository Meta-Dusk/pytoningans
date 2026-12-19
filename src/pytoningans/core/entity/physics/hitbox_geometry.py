from __future__ import annotations

from typing import Optional
from PySide6.QtCore import QRectF
from PySide6.QtGui import QPolygonF

type HitboxShape = tuple[QRectF, Optional[QPolygonF]]
type ShapePoints = tuple[tuple[float, float], ...]


def _poly_points(poly: QPolygonF) -> ShapePoints:
    return tuple((pt.x(), pt.y()) for pt in poly.toList())


def _rect_points(rect: QRectF) -> ShapePoints:
    x0: float = rect.left()
    y0: float = rect.top()
    x1: float = rect.right()
    y1: float = rect.bottom()
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1))


def _obb_axes(
    pts: ShapePoints,
) -> tuple[tuple[float, float], tuple[float, float]]:
    """Returns the two unique edge-normal axes of a 4-corner oriented bounding box."""
    e0x: float = pts[1][0] - pts[0][0]
    e0y: float = pts[1][1] - pts[0][1]
    e1x: float = pts[2][0] - pts[1][0]
    e1y: float = pts[2][1] - pts[1][1]
    return ((-e0y, e0x), (-e1y, e1x))


def _separated_on_axis(
    pts_a: ShapePoints,
    pts_b: ShapePoints,
    nx: float,
    ny: float,
) -> bool:
    if nx == 0.0 and ny == 0.0:
        return False
    min_a = max_a = pts_a[0][0] * nx + pts_a[0][1] * ny
    for px, py in pts_a[1:]:
        proj: float = px * nx + py * ny
        if proj < min_a:
            min_a = proj
        elif proj > max_a:
            max_a = proj

    min_b = max_b = pts_b[0][0] * nx + pts_b[0][1] * ny
    for px, py in pts_b[1:]:
        proj = px * nx + py * ny
        if proj < min_b:
            min_b = proj
        elif proj > max_b:
            max_b = proj

    return max_a <= min_b or max_b <= min_a


def hitbox_shape_intersects_rect(shape: HitboxShape, rect: QRectF) -> bool:
    """
    Tests intersection between a HitboxShape (AABB + optional rotated OBB polygon)
    and an axis-aligned QRectF using AABB broad-phase followed by 2D SAT narrow-phase.
    """
    aabb, poly = shape
    if not aabb.intersects(rect):
        return False
    if poly is None or poly.size() < 4:
        return True
    pts_a: ShapePoints = _poly_points(poly)
    pts_b: ShapePoints = _rect_points(rect)
    for nx, ny in _obb_axes(pts_a):
        if _separated_on_axis(pts_a, pts_b, nx, ny):
            return False
    return True


def hitbox_shape_intersects(shape_a: HitboxShape, shape_b: HitboxShape) -> bool:
    """
    Tests intersection between two HitboxShapes using AABB broad-phase followed by
    2D SAT narrow-phase when either shape carries a rotated OBB polygon.
    """
    aabb_a, poly_a = shape_a
    aabb_b, poly_b = shape_b
    if not aabb_a.intersects(aabb_b):
        return False
    if poly_a is None and poly_b is None:
        return True
    if poly_b is None:
        return hitbox_shape_intersects_rect(shape_a, aabb_b)
    if poly_a is None:
        return hitbox_shape_intersects_rect(shape_b, aabb_a)
    if poly_a.size() < 4 or poly_b.size() < 4:
        return True
    pts_a: ShapePoints = _poly_points(poly_a)
    pts_b: ShapePoints = _poly_points(poly_b)
    for nx, ny in _obb_axes(pts_a):
        if _separated_on_axis(pts_a, pts_b, nx, ny):
            return False
    for nx, ny in _obb_axes(pts_b):
        if _separated_on_axis(pts_a, pts_b, nx, ny):
            return False
    return True


def hitbox_shapes_intersect(
    shapes_a: list[HitboxShape], shapes_b: list[HitboxShape]
) -> bool:
    """Returns True if any HitboxShape in `shapes_a` intersects any in `shapes_b`."""
    return any(hitbox_shape_intersects(a, b) for a in shapes_a for b in shapes_b)
