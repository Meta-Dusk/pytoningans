"""Interactive pan/zoom sprite preview canvas with crop and physics overlays."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QPoint, QPointF, QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QLabel

from ....core.constants import HitboxShapeKind

if TYPE_CHECKING:
    from PySide6.QtGui import (
        QImage,
        QMouseEvent,
        QPaintEvent,
        QPixmap,
        QResizeEvent,
        QWheelEvent,
    )

_EXTRA_PALETTE: tuple[str, ...] = (
    "#38bdf8", "#c084fc", "#f59e0b", "#ec4899", "#14b8a6"
)


class PreviewLabel(QLabel):
    """Custom label drawing debug borders, crop boxes, physics overlays, and pan/zoom."""

    crop_updated = Signal(int, int, int, int)
    """Emits raw coordinates whenever the red crop box is dragged."""

    crop_drag_finished = Signal()
    zoom_changed = Signal(int)

    physics_changed = Signal(QPoint, QRect, QRect, QPoint, bool)
    """Emits (current_anchor, current_hitbox, atk_hitbox, hold_anchor, has_hold_point)."""

    extra_hitbox_changed = Signal(int, QRect)
    """Emits `(index, new_rect)` when an additional/tagged hitbox is dragged."""

    def __init__(self) -> None:
        super().__init__()
        self.show_borders: bool = False
        self.show_crop: bool = False
        self.crop_rect: QRect = QRect()
        self.crop_origin_offset: QPoint = QPoint(0, 0)
        self.crop_cell_rect: QRect = QRect()

        self.zoom: int = 2
        self.pan_offset: QPoint = QPoint(0, 0)
        self._is_panning: bool = False
        self._pan_start: QPoint = QPoint()
        self._first_load: bool = True

        self.setMouseTracking(True)
        self._drag_edge: str = ""
        self._drag_start_pos: QPoint = QPoint()
        self._original_rect: QRect = QRect()

        self.show_attack_range: bool = False
        self.show_physics_overlay: bool = False
        self.show_hitbox_overlay: bool = True
        self.show_anchor_overlay: bool = True
        self.show_attack_overlay: bool = True
        self.show_hold_overlay: bool = True
        self.show_extra_hitboxes_overlay: bool = True
        self.physics_editable: bool = False

        self.current_anchor: QPoint = QPoint(0, 0)
        self.attack_range: int = 0
        self.current_hitbox: QRect = QRect()
        self.current_hitbox_shape: HitboxShapeKind = HitboxShapeKind.RECT
        self.atk_hitbox: QRect = QRect(0, 0, 0, 0)
        self.is_attack_frame: bool = False
        self.hold_anchor: QPoint = QPoint(0, 0)
        self.has_hold_point: bool = False
        self.extra_hitboxes: list[tuple[str, QRect]] = []
        self.extra_hitbox_shapes: list[HitboxShapeKind] = []
        self.selected_extra_hitbox_index: int = -1

        self._dragging_anchor: bool = False
        self._dragging_hitbox: bool = False
        self._dragging_attack: bool = False
        self._dragging_hold: bool = False
        self._dragging_extra_index: int = -1
        self._physics_drag_offset: QPoint = QPoint()

    @property
    def is_dragging_crop(self) -> bool:
        return bool(self._drag_edge)

    def update_physics_overlay(
        self,
        anchor: QPoint,
        hitbox: QRect,
        atk_hitbox: Optional[QRect] = None,
        hold_anchor: Optional[QPoint] = None,
        has_hold_point: bool = False,
        is_attack_frame: bool = False,
        extra_hitboxes: Optional[list[tuple[str, QRect]]] = None,
        selected_extra_index: Optional[int] = None,
        *,
        hitbox_shape: Optional[HitboxShapeKind] = None,
        extra_hitbox_shapes: Optional[list[HitboxShapeKind]] = None,
    ) -> None:
        self.current_anchor = anchor
        self.current_hitbox = hitbox
        if hitbox_shape is not None:
            self.current_hitbox_shape = hitbox_shape
        self.atk_hitbox = atk_hitbox if atk_hitbox is not None else QRect(0, 0, 0, 0)
        self.hold_anchor = hold_anchor if hold_anchor is not None else QPoint(0, 0)
        self.has_hold_point = has_hold_point
        self.is_attack_frame = is_attack_frame
        if extra_hitboxes is not None:
            self.extra_hitboxes = list(extra_hitboxes)
        if extra_hitbox_shapes is not None:
            self.extra_hitbox_shapes = list(extra_hitbox_shapes)
        if selected_extra_index is not None:
            self.selected_extra_hitbox_index = selected_extra_index
        self.update()

    def _to_screen(self, pt: QPoint) -> QPoint:
        return QPoint(
            pt.x() * self.zoom + self.pan_offset.x(),
            pt.y() * self.zoom + self.pan_offset.y(),
        )

    def _to_screen_rect(self, rect: QRect) -> QRect:
        return QRect(
            rect.x() * self.zoom + self.pan_offset.x(),
            rect.y() * self.zoom + self.pan_offset.y(),
            rect.width() * self.zoom,
            rect.height() * self.zoom,
        )

    def _to_frame(self, screen_pt: QPoint) -> QPoint:
        z: int = max(1, self.zoom)
        return QPoint(
            int((screen_pt.x() - self.pan_offset.x()) / z),
            int((screen_pt.y() - self.pan_offset.y()) / z),
        )

    def setPixmap(self, pixmapOrImage: QPixmap | QImage) -> None:
        super().setPixmap(pixmapOrImage)
        if (
            (self.pixmap().isNull() or self._first_load)
            and not pixmapOrImage.isNull()
            and self.width() > 10
        ):
            self._first_load = False
            self.reset_view()
        else:
            self.update()

    def resizeEvent(self, event: QResizeEvent) -> None:
        old_h: int = event.oldSize().height()
        old_w: int = event.oldSize().width()
        super().resizeEvent(event)
        if self._first_load and not self.pixmap().isNull() and self.width() > 10:
            self._first_load = False
            self.reset_view()
        elif old_h > 0 and old_w > 0:
            dw: int = (self.width() - old_w) // 2
            dh: int = (self.height() - old_h) // 2
            self.pan_offset += QPoint(dw, dh)
            self.update()

    def reset_view(self) -> None:
        """Centers the preview pixmap in the viewport."""
        if not self.pixmap().isNull():
            sw: int = self.pixmap().width() * self.zoom
            sh: int = self.pixmap().height() * self.zoom
            self.pan_offset = QPoint(
                (self.width() - sw) // 2, (self.height() - sh) // 2
            )
        else:
            self.pan_offset = QPoint(0, 0)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.palette().base().color())
        painter.setPen(self.palette().shadow().color())
        painter.drawRect(0, 0, self.width() - 1, self.height() - 1)

        if self.pixmap().isNull():
            painter.setPen(self.palette().text().color())
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No Preview")
            painter.end()
            return

        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.setClipRect(self.rect().adjusted(1, 1, -1, -1))

        scaled_w: int = self.pixmap().width() * self.zoom
        scaled_h: int = self.pixmap().height() * self.zoom
        pan_x: int = self.pan_offset.x()
        pan_y: int = self.pan_offset.y()

        painter.drawPixmap(pan_x, pan_y, scaled_w, scaled_h, self.pixmap())

        if self.show_borders:
            painter.setPen(QPen(QColor(0, 150, 255), 2, Qt.PenStyle.DashLine))
            painter.drawRect(pan_x, pan_y, scaled_w - 1, scaled_h - 1)

        if self.show_crop and not self.crop_rect.isNull():
            self._paint_crop_overlay(painter, pan_x, pan_y, scaled_w, scaled_h)

        if self.show_physics_overlay:
            self._paint_physics_overlay(painter)

        if self.show_attack_range and self.attack_range > 0 and not self.current_hitbox.isEmpty():
            center_x: float = (
                pan_x + (
                    self.current_hitbox.x() + self.current_hitbox.width() / 2.0
                ) * self.zoom
            )
            center_y: float = (
                pan_y + (
                    self.current_hitbox.y() + self.current_hitbox.height() / 2.0
                ) * self.zoom
            )
            scaled_range: int = self.attack_range * self.zoom
            painter.setPen(QPen(QColor(255, 50, 50, 180), 2, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(center_x, center_y), scaled_range, scaled_range)

        painter.end()

    def _paint_crop_overlay(
        self, painter: QPainter, pan_x: int, pan_y: int, scaled_w: int, scaled_h: int
    ) -> None:
        ox: int = self.crop_origin_offset.x()
        oy: int = self.crop_origin_offset.y()

        if not self.crop_cell_rect.isNull():
            cell_x: int = pan_x + int((self.crop_cell_rect.x() + ox) * self.zoom)
            cell_y: int = pan_y + int((self.crop_cell_rect.y() + oy) * self.zoom)
            cell_w = int(self.crop_cell_rect.width() * self.zoom)
            cell_h = int(self.crop_cell_rect.height() * self.zoom)
            painter.setPen(QPen(QColor(148, 163, 184, 180), 1, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(cell_x, cell_y, max(0, cell_w - 1), max(0, cell_h - 1))

        cx: int = pan_x + int((self.crop_rect.x() + ox) * self.zoom)
        cy: int = pan_y + int((self.crop_rect.y() + oy) * self.zoom)
        cw = int(self.crop_rect.width() * self.zoom)
        ch = int(self.crop_rect.height() * self.zoom)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 120))
        img_right: int = pan_x + scaled_w
        img_bottom: int = pan_y + scaled_h
        clamped_l: int = max(pan_x, min(cx, img_right))
        clamped_r: int = max(pan_x, min(cx + cw, img_right))
        clamped_t: int = max(pan_y, min(cy, img_bottom))
        clamped_b: int = max(pan_y, min(cy + ch, img_bottom))

        if clamped_t > pan_y:
            painter.drawRect(pan_x, pan_y, scaled_w, clamped_t - pan_y)
        if img_bottom > clamped_b:
            painter.drawRect(pan_x, clamped_b, scaled_w, img_bottom - clamped_b)
        if clamped_l > pan_x and clamped_b > clamped_t:
            painter.drawRect(pan_x, clamped_t, clamped_l - pan_x, clamped_b - clamped_t)
        if img_right > clamped_r and clamped_b > clamped_t:
            painter.drawRect(clamped_r, clamped_t, img_right - clamped_r, clamped_b - clamped_t)

        painter.setPen(QPen(QColor(255, 0, 0), 2, Qt.PenStyle.SolidLine))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(cx, cy, max(0, cw - 1), max(0, ch - 1))

    def _paint_extra_hitboxes(self, painter: QPainter) -> None:
        for idx, (ex_tag, ex_rect) in enumerate(self.extra_hitboxes):
            if ex_rect.width() <= 0 or ex_rect.height() <= 0:
                continue
            if ex_tag == "body":
                base_col = QColor(248, 113, 113)
            elif ex_tag == "attack":
                base_col = QColor("#fb923c")
            else:
                color_hex = _EXTRA_PALETTE[sum(ord(ch) for ch in ex_tag) % len(_EXTRA_PALETTE)]
                base_col = QColor(color_hex)

            is_selected: bool = idx == self.selected_extra_hitbox_index
            pen_style = Qt.PenStyle.SolidLine if is_selected else Qt.PenStyle.DashLine
            scaled_ex: QRect = self._to_screen_rect(ex_rect)
            painter.setPen(QPen(base_col, 2 if is_selected else 1, pen_style))
            painter.setBrush(
                QColor(base_col.red(), base_col.green(), base_col.blue(), 60 if is_selected else 38)
            )
            ex_shape: HitboxShapeKind = (
                self.extra_hitbox_shapes[idx]
                if idx < len(self.extra_hitbox_shapes)
                else HitboxShapeKind.RECT
            )
            if ex_shape == HitboxShapeKind.ELLIPSE:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                painter.drawEllipse(scaled_ex)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            else:
                painter.drawRect(scaled_ex)
            painter.setPen(base_col)
            painter.setFont(self.font())
            painter.drawText(scaled_ex.x() + 2, scaled_ex.y() - 3, ex_tag)

    def _paint_physics_overlay(self, painter: QPainter) -> None:
        if self.show_hitbox_overlay and not self.current_hitbox.isNull():
            scaled_hb: QRect = self._to_screen_rect(self.current_hitbox)
            painter.setPen(Qt.GlobalColor.red)
            painter.setBrush(QColor(255, 0, 0, 60))
            if self.current_hitbox_shape == HitboxShapeKind.ELLIPSE:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                painter.drawEllipse(scaled_hb)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            else:
                painter.drawRect(scaled_hb)

        if self.show_extra_hitboxes_overlay and self.extra_hitboxes:
            self._paint_extra_hitboxes(painter)

        if (
            self.show_attack_overlay and
            self.is_attack_frame and
            not self.atk_hitbox.isNull() and
            self.atk_hitbox.width() > 0
        ):
            painter.setPen(QColor("#ffa500"))
            painter.setBrush(QColor(255, 165, 0, 80))
            painter.drawRect(self._to_screen_rect(self.atk_hitbox))

        if self.show_anchor_overlay:
            anchor_s: QPoint = self._to_screen(self.current_anchor)
            ax, ay = anchor_s.x(), anchor_s.y()
            painter.setPen(QPen(Qt.GlobalColor.cyan, 2))
            painter.drawLine(ax - 10, ay, ax + 10, ay)
            painter.drawLine(ax, ay - 10, ax, ay + 10)

        if self.show_hold_overlay and self.has_hold_point:
            hold_s: QPoint = self._to_screen(self.hold_anchor)
            hx, hy = hold_s.x(), hold_s.y()
            painter.setPen(QPen(QColor("#fbbf24"), 2))
            painter.drawLine(hx - 8, hy, hx + 8, hy)
            painter.drawLine(hx, hy - 8, hx, hy + 8)
            painter.setBrush(QColor(251, 191, 36, 120))
            painter.drawRect(hx - 3, hy - 3, 6, 6)
            painter.setPen(QColor("#fbbf24"))
            painter.setFont(self.font())
            painter.drawText(hx + 7, hy - 5, "Hold")

    def _get_edge_under_mouse(self, pos: QPoint) -> str:
        """Determines which crop edge, corner, or interior lies under `pos`."""
        if not self.show_crop or self.crop_rect.isNull():
            return ""
        cx: int = (
            self.pan_offset.x() + int(
                (self.crop_rect.x() + self.crop_origin_offset.x()) * self.zoom
            )
        )
        cy: int = (
            self.pan_offset.y() + int(
                (self.crop_rect.y() + self.crop_origin_offset.y()) * self.zoom
            )
        )
        cw = int(self.crop_rect.width() * self.zoom)
        ch = int(self.crop_rect.height() * self.zoom)
        rect = QRect(cx, cy, cw, ch)

        margin: int = 6
        edges: str = ""
        if abs(pos.y() - rect.top()) <= margin:
            edges += "t"
        elif abs(pos.y() - rect.bottom()) <= margin:
            edges += "b"
        if abs(pos.x() - rect.left()) <= margin:
            edges += "l"
        elif abs(pos.x() - rect.right()) <= margin:
            edges += "r"
        if not edges and rect.contains(pos):
            edges = "c"
        return edges

    def _find_extra_hitbox_at(self, click_pos: QPoint) -> int:
        sel_idx: int = self.selected_extra_hitbox_index
        if 0 <= sel_idx < len(self.extra_hitboxes) and self.extra_hitboxes[sel_idx][1].contains(click_pos):
            return sel_idx
        for idx in range(len(self.extra_hitboxes) - 1, -1, -1):
            if self.extra_hitboxes[idx][1].contains(click_pos):
                return idx
        return -1

    def _start_physics_drag(self, click_pos: QPoint) -> None:
        cx, cy = click_pos.x(), click_pos.y()
        if self.show_hold_overlay and self.has_hold_point and (
            abs(cx - self.hold_anchor.x()) <= 4 and abs(cy - self.hold_anchor.y()) <= 4
        ):
            self._dragging_hold = True
            return
        if self.show_anchor_overlay and (
            abs(cx - self.current_anchor.x()) <= 4 and abs(cy - self.current_anchor.y()) <= 4
        ):
            self._dragging_anchor = True
            return
        if self.show_attack_overlay and self.is_attack_frame and self.atk_hitbox.contains(click_pos):
            self._dragging_attack = True
            self._physics_drag_offset = click_pos - self.atk_hitbox.topLeft()
            return
        if self.show_extra_hitboxes_overlay and self.extra_hitboxes:
            hit_extra = self._find_extra_hitbox_at(click_pos)
            if hit_extra >= 0:
                self._dragging_extra_index = hit_extra
                self.selected_extra_hitbox_index = hit_extra
                self._physics_drag_offset = click_pos - self.extra_hitboxes[hit_extra][1].topLeft()
                return
        if self.show_hitbox_overlay and self.current_hitbox.contains(click_pos):
            self._dragging_hitbox = True
            self._physics_drag_offset = click_pos - self.current_hitbox.topLeft()

    def _move_physics_drag(self, event: QMouseEvent) -> None:
        frame_pos: QPoint = self._to_frame(event.pos())
        nx, ny = frame_pos.x(), frame_pos.y()
        if 0 <= self._dragging_extra_index < len(self.extra_hitboxes):
            ex_tag, ex_rect = self.extra_hitboxes[self._dragging_extra_index]
            moved = QRect(
                nx - self._physics_drag_offset.x(),
                ny - self._physics_drag_offset.y(),
                ex_rect.width(),
                ex_rect.height(),
            )
            self.extra_hitboxes[self._dragging_extra_index] = (ex_tag, moved)
            self.extra_hitbox_changed.emit(self._dragging_extra_index, moved)
            self.update()
            return

        if self._dragging_hold:
            self.hold_anchor = QPoint(nx, ny)
        elif self._dragging_anchor:
            px_w: int = self.pixmap().width() if not self.pixmap().isNull() else 2048
            px_h: int = self.pixmap().height() if not self.pixmap().isNull() else 2048
            self.current_anchor = QPoint(max(0, min(nx, px_w)), max(0, min(ny, px_h)))
        elif self._dragging_attack:
            self.atk_hitbox.moveTo(
                nx - self._physics_drag_offset.x(), ny - self._physics_drag_offset.y()
            )
        elif self._dragging_hitbox:
            self.current_hitbox.moveTo(
                nx - self._physics_drag_offset.x(), ny - self._physics_drag_offset.y()
            )

        self.physics_changed.emit(
            self.current_anchor,
            self.current_hitbox,
            self.atk_hitbox,
            self.hold_anchor,
            self.has_hold_point,
        )
        self.update()

    def _apply_crop_drag(self, pos: QPoint) -> None:
        dx = int((pos.x() - self._drag_start_pos.x()) / self.zoom)
        dy = int((pos.y() - self._drag_start_pos.y()) / self.zoom)
        new_rect = QRect(self._original_rect)

        if "c" in self._drag_edge:
            new_rect.translate(dx, dy)
        else:
            if "t" in self._drag_edge:
                new_rect.setTop(new_rect.top() + dy)
            if "b" in self._drag_edge:
                new_rect.setBottom(new_rect.bottom() + dy)
            if "l" in self._drag_edge:
                new_rect.setLeft(new_rect.left() + dx)
            if "r" in self._drag_edge:
                new_rect.setRight(new_rect.right() + dx)

        if new_rect.width() >= 1 and new_rect.height() >= 1:
            self.crop_rect = new_rect
            self.update()
            self.crop_updated.emit(
                new_rect.x(), new_rect.y(), new_rect.width(), new_rect.height()
            )

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self.pixmap().isNull():
            return
        if event.button() in (Qt.MouseButton.MiddleButton, Qt.MouseButton.RightButton):
            self._is_panning = True
            self._pan_start = event.pos()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if event.modifiers() & (
            Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier
        ):
            self._is_panning = True
            self._pan_start = event.pos()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return

        if self.show_crop:
            self._drag_edge = self._get_edge_under_mouse(event.pos())
            if self._drag_edge:
                self._drag_start_pos = event.pos()
                self._original_rect = QRect(self.crop_rect)
        elif self.show_physics_overlay and self.physics_editable:
            self._start_physics_drag(self._to_frame(event.pos()))

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._is_panning:
            delta: QPoint = event.pos() - self._pan_start
            self._pan_start = event.pos()
            self.pan_offset += delta
            self.update()
            return

        if (
            self._dragging_anchor or
            self._dragging_hitbox or
            self._dragging_attack or
            self._dragging_hold or
            self._dragging_extra_index >= 0
        ):
            self._move_physics_drag(event)
            return

        if not self.show_crop:
            self.unsetCursor()
            return

        if self._drag_edge:
            self._apply_crop_drag(event.pos())
            return

        edge: str = self._get_edge_under_mouse(event.pos())
        if edge in ("tl", "br"):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif edge in ("tr", "bl"):
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif edge in ("t", "b"):
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        elif edge in ("l", "r"):
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif edge == "c":
            self.setCursor(Qt.CursorShape.SizeAllCursor)
        else:
            self.unsetCursor()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if (
            event.button() in (
                Qt.MouseButton.MiddleButton, Qt.MouseButton.RightButton
            ) or self._is_panning
        ):
            self._is_panning = False
            self.unsetCursor()
        was_dragging_crop = bool(self._drag_edge)
        self._drag_edge = ""
        self._dragging_anchor = False
        self._dragging_hitbox = False
        self._dragging_attack = False
        self._dragging_hold = False
        self._dragging_extra_index = -1
        if was_dragging_crop:
            self.crop_drag_finished.emit()

    def wheelEvent(self, event: QWheelEvent) -> None:
        angle: int = event.angleDelta().y()
        if angle == 0:
            return
        old_zoom: int = self.zoom
        new_zoom: int = max(1, min(20, self.zoom + (1 if angle > 0 else -1)))
        if new_zoom == old_zoom:
            return
        cursor_pos: QPoint = event.position().toPoint()
        fx: float = (cursor_pos.x() - self.pan_offset.x()) / float(old_zoom)
        fy: float = (cursor_pos.y() - self.pan_offset.y()) / float(old_zoom)
        self.zoom = new_zoom
        self.pan_offset = QPoint(
            int(cursor_pos.x() - fx * new_zoom),
            int(cursor_pos.y() - fy * new_zoom),
        )
        self.zoom_changed.emit(self.zoom)
        self.update()

    def set_zoom(self, zoom: int) -> None:
        if self.zoom == zoom:
            return
        old_zoom: int = self.zoom
        center_x: float = self.width() / 2.0
        center_y: float = self.height() / 2.0
        fx: float = (center_x - self.pan_offset.x()) / float(old_zoom)
        fy: float = (center_y - self.pan_offset.y()) / float(old_zoom)
        self.zoom = zoom
        self.pan_offset = QPoint(
            int(center_x - fx * self.zoom),
            int(center_y - fy * self.zoom),
        )
        self.update()
