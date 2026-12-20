from __future__ import annotations

import math
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QPolygonF
    

type EllipseParams = tuple[float, float, float, float, float]
"""(cx, cy, rx, ry, angle_rad) — center, semi-axes, rotation in radians."""

type HitboxShape = tuple[QRectF, Optional[QPolygonF], Optional[EllipseParams]]
type ShapePoints = tuple[tuple[float, float], ...]

_SAMPLE_ANGLES: tuple[tuple[float, float], ...] = tuple(
    (math.cos(i * (math.pi / 4.0)), math.sin(i * (math.pi / 4.0)))
    for i in range(8)
)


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


def _point_in_ellipse(px: float, py: float, ell: EllipseParams) -> bool:
    cx, cy, rx, ry, angle_rad = ell
    dx: float = px - cx
    dy: float = py - cy
    if abs(rx - ry) <= 1e-6 or abs(angle_rad) <= 1e-6:
        nx: float = dx / rx
        ny: float = dy / ry
        return (nx * nx + ny * ny) < 1.0
    cos_a: float = math.cos(-angle_rad)
    sin_a: float = math.sin(-angle_rad)
    lx: float = (dx * cos_a - dy * sin_a) / rx
    ly: float = (dx * sin_a + dy * cos_a) / ry
    return (lx * lx + ly * ly) < 1.0


def _dist_sq_origin_to_segment(
    ax: float, ay: float, bx: float, by: float
) -> float:
    abx: float = bx - ax
    aby: float = by - ay
    len_sq: float = abx * abx + aby * aby
    if len_sq <= 1e-12:
        return ax * ax + ay * ay
    t: float = -(ax * abx + ay * aby) / len_sq
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0
    px: float = ax + t * abx
    py: float = ay + t * aby
    return px * px + py * py


def _unit_circle_intersects_convex_quad(pts: ShapePoints) -> bool:
    has_pos: bool = False
    has_neg: bool = False
    n: int = len(pts)
    for i in range(n):
        ax, ay = pts[i]
        bx, by = pts[(i + 1) % n]
        if _dist_sq_origin_to_segment(ax, ay, bx, by) < 1.0:
            return True
        cross: float = (bx - ax) * (-ay) - (by - ay) * (-ax)
        if cross > 0.0:
            has_pos = True
        elif cross < 0.0:
            has_neg = True
    return not (has_pos and has_neg)


def _points_to_ellipse_unit_space(
    pts: ShapePoints, ell: EllipseParams
) -> ShapePoints:
    cx, cy, rx, ry, angle_rad = ell
    inv_rx: float = 1.0 / rx
    inv_ry: float = 1.0 / ry
    if abs(rx - ry) <= 1e-6 or abs(angle_rad) <= 1e-6:
        return tuple(((px - cx) * inv_rx, (py - cy) * inv_ry) for px, py in pts)
    cos_a: float = math.cos(-angle_rad)
    sin_a: float = math.sin(-angle_rad)
    return tuple(
        (
            ((px - cx) * cos_a - (py - cy) * sin_a) * inv_rx,
            ((px - cx) * sin_a + (py - cy) * cos_a) * inv_ry,
        )
        for px, py in pts
    )


def _ellipse_intersects_rect(ell: EllipseParams, rect: QRectF) -> bool:
    cx, cy, rx, ry, angle_rad = ell
    if abs(rx - ry) <= 1e-6:
        closest_x: float = max(rect.left(), min(cx, rect.right()))
        closest_y: float = max(rect.top(), min(cy, rect.bottom()))
        dx: float = cx - closest_x
        dy: float = cy - closest_y
        return (dx * dx + dy * dy) < (rx * rx)

    if abs(angle_rad) <= 1e-6:
        closest_x = max(rect.left(), min(cx, rect.right()))
        closest_y = max(rect.top(), min(cy, rect.bottom()))
        qx: float = (cx - closest_x) / rx
        qy: float = (cy - closest_y) / ry
        return (qx * qx + qy * qy) < 1.0

    norm_pts: ShapePoints = _points_to_ellipse_unit_space(_rect_points(rect), ell)
    return _unit_circle_intersects_convex_quad(norm_pts)


def _ellipse_intersects_quad(ell: EllipseParams, pts: ShapePoints) -> bool:
    return _unit_circle_intersects_convex_quad(_points_to_ellipse_unit_space(pts, ell))


def _ellipse_intersects_ellipse(ell_a: EllipseParams, ell_b: EllipseParams) -> bool:
    cxa, cya, rxa, rya, ang_a = ell_a
    cxb, cyb, rxb, ryb, ang_b = ell_b

    # Fast path: both are circles
    if abs(rxa - rya) <= 1e-6 and abs(rxb - ryb) <= 1e-6:
        dx: float = cxa - cxb
        dy: float = cya - cyb
        rad_sum: float = rxa + rxb
        return (dx * dx + dy * dy) < (rad_sum * rad_sum)

    if _point_in_ellipse(cxb, cyb, ell_a) or _point_in_ellipse(cxa, cya, ell_b):
        return True

    # Map ellipse B's center and semi-axes (u, v) into ellipse A's unit-circle space
    cos_b: float = math.cos(ang_b)
    sin_b: float = math.sin(ang_b)
    inv_rxa: float = 1.0 / rxa
    inv_rya: float = 1.0 / rya
    cos_na: float = math.cos(-ang_a)
    sin_na: float = math.sin(-ang_a)

    def _to_a_unit(vx: float, vy: float) -> tuple[float, float]:
        return (
            (vx * cos_na - vy * sin_na) * inv_rxa,
            (vx * sin_na + vy * cos_na) * inv_rya,
        )

    c_px, c_py = _to_a_unit(cxb - cxa, cyb - cya)
    ux, uy = _to_a_unit(rxb * cos_b, rxb * sin_b)
    vx, vy = _to_a_unit(-ryb * sin_b, ryb * cos_b)

    best_t: float = 0.0
    best_dist_sq: float = math.inf
    for idx, (ct, st) in enumerate(_SAMPLE_ANGLES):
        px: float = c_px + ux * ct + vx * st
        py: float = c_py + uy * ct + vy * st
        d_sq: float = px * px + py * py
        if d_sq < 1.0:
            return True
        if d_sq < best_dist_sq:
            best_dist_sq = d_sq
            best_t = idx * (math.pi / 4.0)

    # Refine minimum distance squared with 4 damped Newton steps on g(t) = p(t) · p(t)
    t: float = best_t
    for _ in range(4):
        ct = math.cos(t)
        st = math.sin(t)
        px = c_px + ux * ct + vx * st
        py = c_py + uy * ct + vy * st
        dpx: float = -ux * st + vx * ct
        dpy: float = -uy * st + vy * ct
        ddpx: float = -ux * ct - vx * st
        ddpy: float = -uy * ct - vy * st
        g1: float = 2.0 * (px * dpx + py * dpy)
        g2: float = 2.0 * (dpx * dpx + dpy * dpy + px * ddpx + py * ddpy)
        if abs(g2) <= 1e-9:
            break
        step: float = g1 / g2
        if abs(step) > 0.5:
            step = math.copysign(0.5, step)
        t -= step
        ct = math.cos(t)
        st = math.sin(t)
        nx = c_px + ux * ct + vx * st
        ny = c_py + uy * ct + vy * st
        nd_sq: float = nx * nx + ny * ny
        if nd_sq < 1.0:
            return True
        if nd_sq < best_dist_sq:
            best_dist_sq = nd_sq

    return best_dist_sq < 1.0


def hitbox_shape_intersects_rect(shape: HitboxShape, rect: QRectF) -> bool:
    """
    Tests intersection between a HitboxShape (AABB + optional OBB polygon or ellipse)
    and an axis-aligned QRectF using AABB broad-phase followed by exact narrow-phase.
    """
    aabb, poly, ellipse = shape
    if not aabb.intersects(rect):
        return False
    if ellipse is not None:
        return _ellipse_intersects_rect(ellipse, rect)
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
    circle/ellipse or 2D SAT OBB narrow-phase checks.
    """
    aabb_a, poly_a, ell_a = shape_a
    aabb_b, poly_b, ell_b = shape_b
    if not aabb_a.intersects(aabb_b):
        return False

    if ell_a is not None and ell_b is not None:
        return _ellipse_intersects_ellipse(ell_a, ell_b)
    if ell_a is not None:
        if poly_b is None or poly_b.size() < 4:
            return _ellipse_intersects_rect(ell_a, aabb_b)
        return _ellipse_intersects_quad(ell_a, _poly_points(poly_b))
    if ell_b is not None:
        if poly_a is None or poly_a.size() < 4:
            return _ellipse_intersects_rect(ell_b, aabb_a)
        return _ellipse_intersects_quad(ell_b, _poly_points(poly_a))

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
