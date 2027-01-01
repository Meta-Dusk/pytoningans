from __future__ import annotations

import math
from typing import TYPE_CHECKING, Optional
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QGraphicsItem

from ...constants import HitboxType

if TYPE_CHECKING:
    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QStyleOptionGraphicsItem, QWidget
    from ...entity import BaseEntity
    from ..physics.hitbox_geometry import EllipseParams


_CUSTOM_HITBOX_PALETTE: tuple[str, ...] = (
    "#38bdf8",
    "#c084fc",
    "#f59e0b",
    "#ec4899",
    "#14b8a6",
)


def _color_for_extra_tag(tag: str) -> QColor:
    if tag == HitboxType.BODY:
        return QColor(34, 197, 94)
    if tag == HitboxType.ATTACK:
        return QColor(239, 68, 68)
    idx: int = sum(ord(ch) for ch in tag) % len(_CUSTOM_HITBOX_PALETTE)
    return QColor(_CUSTOM_HITBOX_PALETTE[idx])


def _draw_ellipse(painter: QPainter, ell: EllipseParams) -> None:
    cx, cy, rx, ry, angle_rad = ell
    painter.save()
    painter.translate(cx, cy)
    if angle_rad != 0.0:
        painter.rotate(math.degrees(angle_rad))
    painter.drawEllipse(QPointF(0.0, 0.0), rx, ry)
    painter.restore()


class DebugHitboxOverlayItem(QGraphicsItem):
    """
    Renders visual debug overlays directly over an entity in scene coordinates:
    - Physics collision hitbox (green rectangle) and extra body boxes (green dashed)
    - Attack hitbox if present (red rectangle) and extra attack boxes (red dashed)
    - Custom tagged hitboxes (palette-colored dashed rectangles with tag label)
    - Aggro / attack range (red dashed circle)
    Zero overhead when hidden or not active.
    """

    def __init__(self, parent_entity: BaseEntity) -> None:
        super().__init__(parent_entity)
        self.entity: BaseEntity = parent_entity
        self.show_hitboxes: bool = False
        self.show_attack_range: bool = False
        self.setZValue(10.0)
        self.setVisible(False)

    def boundingRect(self) -> QRectF:
        if not self.entity or not self.isVisible():
            return QRectF()

        rects: list[QRectF] = []

        if self.show_hitboxes:
            hitbox_poly: Optional[QPolygonF] = self.entity.current_hitbox_poly
            if hitbox_poly is not None:
                rects.append(hitbox_poly.boundingRect())
            else:
                hitbox: QRect = self.entity.current_hitbox
                if hitbox.width() > 0 and hitbox.height() > 0:
                    rects.append(QRectF(hitbox))

            atk_poly: Optional[QPolygonF] = self.entity.current_attack_hitbox_poly
            if atk_poly is not None:
                rects.append(atk_poly.boundingRect())
            else:
                atk_hb: QRect = self.entity.current_attack_hitbox
                if atk_hb.width() > 0 and atk_hb.height() > 0:
                    rects.append(QRectF(atk_hb))

            extra_polys: list[Optional[QPolygonF]] = self.entity.current_extra_hitbox_polys
            for idx, (_, ex_rect) in enumerate(self.entity.current_extra_hitboxes):
                ex_poly: Optional[QPolygonF] = extra_polys[idx] if idx < len(extra_polys) else None
                if ex_poly is not None:
                    rects.append(ex_poly.boundingRect().adjusted(0.0, -14.0, 24.0, 0.0))
                elif ex_rect.width() > 0 and ex_rect.height() > 0:
                    rects.append(QRectF(ex_rect).adjusted(0.0, -14.0, 24.0, 0.0))

        if self.show_attack_range:
            mod_manager = self.entity.mod_manager
            range_radius: int = mod_manager.attack_range if mod_manager is not None else 0
            if range_radius > 0:
                hitbox = self.entity.current_hitbox
                cx: float = hitbox.x() + hitbox.width() / 2.0
                cy: float = hitbox.y() + hitbox.height() / 2.0
                rects.append(QRectF(cx - range_radius, cy - range_radius, range_radius * 2, range_radius * 2))

        if not rects:
            return QRectF(self.entity.boundingRect())

        bounding: QRectF = rects[0]
        for r in rects[1:]:
            bounding = bounding.united(r)

        return bounding.adjusted(-4.0, -4.0, 4.0, 4.0)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        /,
        widget: Optional[QWidget] = None,
    ) -> None:
        if not self.entity or not self.isVisible():
            return

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Attack Range Circle
        if self.show_attack_range:
            mod_manager = self.entity.mod_manager
            range_radius: int = mod_manager.attack_range if mod_manager is not None else 0
            if range_radius > 0:
                hitbox: QRect = self.entity.current_hitbox
                cx: float = hitbox.x() + hitbox.width() / 2.0
                cy: float = hitbox.y() + hitbox.height() / 2.0
                center = QPointF(cx, cy)

                range_pen = QPen(QColor(239, 68, 68, 200), 1.5, Qt.PenStyle.DashLine)
                range_brush = QBrush(QColor(239, 68, 68, 18))
                painter.setPen(range_pen)
                painter.setBrush(range_brush)
                painter.drawEllipse(center, range_radius, range_radius)

        # Physics, Attack, and Extra/Tagged Hitboxes
        if self.show_hitboxes:
            # Physics Collision Hitbox (Green)
            hitbox_ellipse: Optional[EllipseParams] = self.entity.current_hitbox_ellipse
            hitbox_poly: Optional[QPolygonF] = self.entity.current_hitbox_poly
            hitbox: QRect = self.entity.current_hitbox
            if (
                hitbox_ellipse is not None or
                hitbox_poly is not None or
                (hitbox.width() > 0 and hitbox.height() > 0)
            ):
                hitbox_pen = QPen(QColor(34, 197, 94, 230), 1.6, Qt.PenStyle.SolidLine)
                hitbox_brush = QBrush(QColor(34, 197, 94, 45))
                painter.setPen(hitbox_pen)
                painter.setBrush(hitbox_brush)
                if hitbox_ellipse is not None:
                    _draw_ellipse(painter, hitbox_ellipse)
                elif hitbox_poly is not None:
                    painter.drawPolygon(hitbox_poly)
                else:
                    painter.drawRect(hitbox)

            # Attack Hitbox (Red)
            atk_poly: Optional[QPolygonF] = self.entity.current_attack_hitbox_poly
            atk_hb: QRect = self.entity.current_attack_hitbox
            if atk_poly is not None or (atk_hb.width() > 0 and atk_hb.height() > 0):
                atk_hb_pen = QPen(QColor(239, 68, 68, 230), 1.6, Qt.PenStyle.SolidLine)
                atk_hb_brush = QBrush(QColor(239, 68, 68, 55))
                painter.setPen(atk_hb_pen)
                painter.setBrush(atk_hb_brush)
                if atk_poly is not None:
                    painter.drawPolygon(atk_poly)
                else:
                    painter.drawRect(atk_hb)

            # Additional / Tagged Hitboxes
            extra_polys: list[Optional[QPolygonF]] = self.entity.current_extra_hitbox_polys
            extra_ellipses: list[Optional[EllipseParams]] = self.entity.current_extra_hitbox_ellipses
            for idx, (ex_tag, ex_rect) in enumerate(self.entity.current_extra_hitboxes):
                ex_poly: Optional[QPolygonF] = extra_polys[idx] if idx < len(extra_polys) else None
                ex_ell: Optional[EllipseParams] = (
                    extra_ellipses[idx] if idx < len(extra_ellipses) else None
                )
                if ex_ell is None and ex_poly is None and (ex_rect.width() <= 0 or ex_rect.height() <= 0):
                    continue
                base_col: QColor = _color_for_extra_tag(ex_tag)
                pen_col = QColor(base_col.red(), base_col.green(), base_col.blue(), 220)
                fill_col = QColor(base_col.red(), base_col.green(), base_col.blue(), 42)
                painter.setPen(QPen(pen_col, 1.4, Qt.PenStyle.DashLine))
                painter.setBrush(QBrush(fill_col))
                if ex_ell is not None:
                    _draw_ellipse(painter, ex_ell)
                    if ex_tag not in (HitboxType.BODY, HitboxType.ATTACK):
                        painter.setPen(pen_col)
                        painter.drawText(ex_rect.x() + 2, ex_rect.y() - 3, ex_tag)
                elif ex_poly is not None:
                    painter.drawPolygon(ex_poly)
                    if ex_tag not in (HitboxType.BODY, HitboxType.ATTACK):
                        ex_b: QRectF = ex_poly.boundingRect()
                        painter.setPen(pen_col)
                        painter.drawText(int(ex_b.x()) + 2, int(ex_b.y()) - 3, ex_tag)
                else:
                    painter.drawRect(ex_rect)
                    if ex_tag not in (HitboxType.BODY, HitboxType.ATTACK):
                        painter.setPen(pen_col)
                        painter.drawText(ex_rect.x() + 2, ex_rect.y() - 3, ex_tag)

        painter.restore()

    def update_overlay(self) -> None:
        """Notifies the graphics scene of bounds updates and triggers repaint."""
        self.prepareGeometryChange()
        self.update()
