from typing import TYPE_CHECKING, Optional

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QLabel, QPushButton, QSizeGrip, QHBoxLayout,
    QSpinBox, QDoubleSpinBox, QFrame
)
from PySide6.QtCore import Qt, QRect, Signal, QPoint, QPointF
from PySide6.QtGui import QPainter, QPen, QColor

from ..theme import UiIcon, apply_button_icon
from ..tool_tip import ToolTipLabel
from ...core.constants import HitboxShapeKind

if TYPE_CHECKING:
    from PySide6.QtGui import (
        QWheelEvent, QImage, QPaintEvent, QMouseEvent, QPixmap, QResizeEvent
    )

# TODO: Refactor Components by moving large components into their own script

def create_info_widget(widget: QWidget, tooltip_text: str) -> QWidget:
    combined_widget = QWidget()
    layout = QHBoxLayout(combined_widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(widget)
    layout.addWidget(ToolTipLabel(text="[?]", tooltip_text=tooltip_text))
    layout.addStretch()
    return combined_widget

def create_info_label(text: str, tooltip_text: str) -> QWidget:
    return create_info_widget(QLabel(text), tooltip_text)

def create_spinbox(min_val: int, max_val: int) -> QSpinBox:
    spin = QSpinBox(); spin.setRange(min_val, max_val)
    return spin

def create_double_spinbox(
    min_val: float, max_val: float, step: float = 0.1, decimals: int = 1
) -> QDoubleSpinBox:
    spin = QDoubleSpinBox()
    spin.setRange(min_val, max_val); spin.setSingleStep(step)
    spin.setDecimals(decimals)
    return spin

class PreviewLabel(QLabel):
    """Custom label that draws debug borders, interactive cropping overlays, and supports pan/zoom."""
    
    crop_updated = Signal(int, int, int, int)
    """Emits the raw coordinates whenever the red box is dragged"""

    crop_drag_finished = Signal()
    
    zoom_changed = Signal(int)
    
    physics_changed = Signal(QPoint, QRect, QRect, QPoint, bool)
    """Emits the following when the `PreviewLabel` gets dragged:
    ```python
    (
        current_anchor,
        current_hitbox,
        atk_hitbox,
        hold_anchor,
        has_hold_point
    )
    ```
    """

    extra_hitbox_changed = Signal(int, QRect)
    """Emits `(index, new_rect)` when an additional/tagged hitbox is dragged."""

    def __init__(self) -> None:
        super().__init__()
        self.show_borders: bool = False
        self.show_crop: bool = False
        self.crop_rect: QRect = QRect()
        self.crop_origin_offset: QPoint = QPoint(0, 0)
        self.crop_cell_rect: QRect = QRect()
        
        # Pan and Zoom variables
        self.zoom: int = 2
        self.pan_offset: QPoint = QPoint(0, 0)
        self._is_panning: bool = False
        self._pan_start: QPoint = QPoint()
        self._first_load: bool = True

        # Mouse tracking variables
        self.setMouseTracking(True) 
        self._drag_edge: str = ""
        self._drag_start_pos: QPoint = QPoint()
        self._original_rect: QRect = QRect()
        
        # Attack Range & Physics Overlays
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
            (self.pixmap().isNull() or self._first_load) and
            not pixmapOrImage.isNull() and self.width() > 10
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
            self.pan_offset = QPoint((self.width() - sw) // 2, (self.height() - sh) // 2)
        else:
            self.pan_offset = QPoint(0, 0)
        self.update()

    def paintEvent(self, _: QPaintEvent) -> None:
        if self.pixmap().isNull():
            painter = QPainter(self)
            painter.fillRect(self.rect(), self.palette().base().color())
            painter.setPen(self.palette().shadow().color())
            painter.drawRect(0, 0, self.width() - 1, self.height() - 1)
            painter.setPen(self.palette().text().color())
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No Preview")
            painter.end()
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.fillRect(self.rect(), self.palette().base().color())
        painter.setPen(self.palette().shadow().color())
        painter.drawRect(0, 0, self.width() - 1, self.height() - 1)

        painter.setClipRect(self.rect().adjusted(1, 1, -1, -1))

        px_w: int = self.pixmap().width()
        px_h: int = self.pixmap().height()
        scaled_w: int = px_w * self.zoom
        scaled_h: int = px_h * self.zoom

        pan_x: int = self.pan_offset.x()
        pan_y: int = self.pan_offset.y()

        # Draw frame pixmap scaled with nearest neighbor for crisp pixel art
        painter.drawPixmap(pan_x, pan_y, scaled_w, scaled_h, self.pixmap())

        if self.show_borders:
            painter.setPen(QPen(QColor(0, 150, 255), 2, Qt.PenStyle.DashLine))
            painter.drawRect(pan_x, pan_y, scaled_w - 1, scaled_h - 1)

        if self.show_crop and not self.crop_rect.isNull():
            ox: int = self.crop_origin_offset.x()
            oy: int = self.crop_origin_offset.y()

            if not self.crop_cell_rect.isNull():
                cell_x: int = pan_x + int((self.crop_cell_rect.x() + ox) * self.zoom)
                cell_y: int = pan_y + int((self.crop_cell_rect.y() + oy) * self.zoom)
                cell_w: int = int(self.crop_cell_rect.width() * self.zoom)
                cell_h: int = int(self.crop_cell_rect.height() * self.zoom)
                painter.setPen(QPen(QColor(148, 163, 184, 180), 1, Qt.PenStyle.DashLine))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(cell_x, cell_y, max(0, cell_w - 1), max(0, cell_h - 1))

            cx: int = pan_x + int((self.crop_rect.x() + ox) * self.zoom)
            cy: int = pan_y + int((self.crop_rect.y() + oy) * self.zoom)
            cw: int = int(self.crop_rect.width() * self.zoom)
            ch: int = int(self.crop_rect.height() * self.zoom)

            # Dim the cropped-out areas to make the red box pop
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 120))

            img_left: int = pan_x
            img_top: int = pan_y
            img_right: int = pan_x + scaled_w
            img_bottom: int = pan_y + scaled_h
            clamped_l: int = max(img_left, min(cx, img_right))
            clamped_r: int = max(img_left, min(cx + cw, img_right))
            clamped_t: int = max(img_top, min(cy, img_bottom))
            clamped_b: int = max(img_top, min(cy + ch, img_bottom))

            # Top
            if clamped_t > img_top:
                painter.drawRect(img_left, img_top, scaled_w, clamped_t - img_top)
            # Bottom
            if img_bottom > clamped_b:
                painter.drawRect(img_left, clamped_b, scaled_w, img_bottom - clamped_b)
            # Left
            if clamped_l > img_left and clamped_b > clamped_t:
                painter.drawRect(img_left, clamped_t, clamped_l - img_left, clamped_b - clamped_t)
            # Right
            if img_right > clamped_r and clamped_b > clamped_t:
                painter.drawRect(clamped_r, clamped_t, img_right - clamped_r, clamped_b - clamped_t)

            painter.setPen(QPen(QColor(255, 0, 0), 2, Qt.PenStyle.SolidLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(cx, cy, max(0, cw - 1), max(0, ch - 1))

        if self.show_physics_overlay:
            # Hitbox (Red)
            if self.show_hitbox_overlay and not self.current_hitbox.isNull():
                scaled_hb = self._to_screen_rect(self.current_hitbox)
                painter.setPen(Qt.GlobalColor.red)
                painter.setBrush(QColor(255, 0, 0, 60))
                if self.current_hitbox_shape == HitboxShapeKind.ELLIPSE:
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                    painter.drawEllipse(scaled_hb)
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
                else:
                    painter.drawRect(scaled_hb)

            # Additional / Tagged Hitboxes
            if self.show_extra_hitboxes_overlay and self.extra_hitboxes:
                palette: tuple[str, ...] = (
                    "#38bdf8", "#c084fc", "#f59e0b", "#ec4899", "#14b8a6"
                )
                for idx, (ex_tag, ex_rect) in enumerate(self.extra_hitboxes):
                    if ex_rect.width() <= 0 or ex_rect.height() <= 0:
                        continue
                    if ex_tag == "body":
                        base_col = QColor(248, 113, 113)
                    elif ex_tag == "attack":
                        base_col = QColor("#fb923c")
                    else:
                        base_col = QColor(palette[sum(ord(ch) for ch in ex_tag) % len(palette)])
                    is_selected: bool = idx == self.selected_extra_hitbox_index
                    pen_style: Qt.PenStyle = (
                        Qt.PenStyle.SolidLine if is_selected else Qt.PenStyle.DashLine
                    )
                    pen_w: int = 2 if is_selected else 1
                    scaled_ex: QRect = self._to_screen_rect(ex_rect)
                    painter.setPen(QPen(base_col, pen_w, pen_style))
                    painter.setBrush(
                        QColor(
                            base_col.red(), base_col.green(), base_col.blue(),
                            60 if is_selected else 38
                        )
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

            # Attack Hitbox (Orange)
            if (
                self.show_attack_overlay and
                self.is_attack_frame and
                not self.atk_hitbox.isNull() and
                self.atk_hitbox.width() > 0
            ):
                scaled_atk = self._to_screen_rect(self.atk_hitbox)
                painter.setPen(QColor("#ffa500"))
                painter.setBrush(QColor(255, 165, 0, 80))
                painter.drawRect(scaled_atk)

            # Primary Anchor (Cyan Crosshair)
            if self.show_anchor_overlay:
                anchor_s: QPoint = self._to_screen(self.current_anchor)
                ax, ay = anchor_s.x(), anchor_s.y()
                painter.setPen(QPen(Qt.GlobalColor.cyan, 2))
                painter.drawLine(ax - 10, ay, ax + 10, ay)
                painter.drawLine(ax, ay - 10, ax, ay + 10)

            # Item Hold Anchor (Gold Crosshair)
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

        if self.show_attack_range and self.attack_range > 0 and not self.current_hitbox.isEmpty():
            center_x: float = pan_x + (self.current_hitbox.x() + self.current_hitbox.width() / 2.0) * self.zoom
            center_y: float = pan_y + (self.current_hitbox.y() + self.current_hitbox.height() / 2.0) * self.zoom
            scaled_range: float = self.attack_range * self.zoom

            pen = QPen(QColor(255, 50, 50, 180), 2, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(center_x, center_y), scaled_range, scaled_range)

        painter.end()

    # --- Interactive Mouse Controls ---
    def _get_edge_under_mouse(self, pos: QPoint) -> str:
        """Determines if the mouse is hovering over an edge, corner, or the center of the crop rect."""
        if not self.show_crop or self.crop_rect.isNull(): return ""

        cx: int = self.pan_offset.x() + int((self.crop_rect.x() + self.crop_origin_offset.x()) * self.zoom)
        cy: int = self.pan_offset.y() + int((self.crop_rect.y() + self.crop_origin_offset.y()) * self.zoom)
        cw: int = int(self.crop_rect.width() * self.zoom)
        ch: int = int(self.crop_rect.height() * self.zoom)
        rect = QRect(cx, cy, cw, ch)

        margin: int = 6
        edges: str = ""
        if abs(pos.y() - rect.top()) <= margin: edges += "t"
        elif abs(pos.y() - rect.bottom()) <= margin: edges += "b"

        if abs(pos.x() - rect.left()) <= margin: edges += "l"
        elif abs(pos.x() - rect.right()) <= margin: edges += "r"

        if not edges and rect.contains(pos): edges = "c" # Center drag
        return edges

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self.pixmap().isNull(): return

        # Middle or Right mouse button drag pans the viewport
        if event.button() in (
            Qt.MouseButton.MiddleButton, Qt.MouseButton.RightButton
        ):
            self._is_panning = True
            self._pan_start = event.pos()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return

        if event.button() == Qt.MouseButton.LeftButton:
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
                click_pos: QPoint = self._to_frame(event.pos())
                cx, cy = click_pos.x(), click_pos.y()
                if self.show_hold_overlay and self.has_hold_point and (
                    abs(cx - self.hold_anchor.x()) <= 4 and abs(cy - self.hold_anchor.y()) <= 4
                ):
                    self._dragging_hold = True
                elif self.show_anchor_overlay and (
                    abs(cx - self.current_anchor.x()) <= 4 and abs(cy - self.current_anchor.y()) <= 4
                ):
                    self._dragging_anchor = True
                elif self.show_attack_overlay and self.is_attack_frame and self.atk_hitbox.contains(click_pos):
                    self._dragging_attack = True
                    self._physics_drag_offset = click_pos - self.atk_hitbox.topLeft()
                elif self.show_extra_hitboxes_overlay and self.extra_hitboxes:
                    hit_extra: int = -1
                    sel_idx: int = self.selected_extra_hitbox_index
                    if 0 <= sel_idx < len(self.extra_hitboxes) and self.extra_hitboxes[sel_idx][1].contains(click_pos):
                        hit_extra = sel_idx
                    else:
                        for idx in range(len(self.extra_hitboxes) - 1, -1, -1):
                            if self.extra_hitboxes[idx][1].contains(click_pos):
                                hit_extra = idx
                                break
                    if hit_extra >= 0:
                        self._dragging_extra_index = hit_extra
                        self.selected_extra_hitbox_index = hit_extra
                        self._physics_drag_offset = click_pos - self.extra_hitboxes[hit_extra][1].topLeft()
                    elif self.show_hitbox_overlay and self.current_hitbox.contains(click_pos):
                        self._dragging_hitbox = True
                        self._physics_drag_offset = click_pos - self.current_hitbox.topLeft()
                elif self.show_hitbox_overlay and self.current_hitbox.contains(click_pos):
                    self._dragging_hitbox = True
                    self._physics_drag_offset = click_pos - self.current_hitbox.topLeft()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._is_panning:
            delta: QPoint = event.pos() - self._pan_start
            self._pan_start = event.pos()
            self.pan_offset += delta
            self.update()
            return

        if (
            self._dragging_anchor or self._dragging_hitbox or
            self._dragging_attack or self._dragging_hold or
            self._dragging_extra_index >= 0
        ):
            frame_pos: QPoint = self._to_frame(event.pos())
            nx, ny = frame_pos.x(), frame_pos.y()
            if self._dragging_extra_index >= 0 and self._dragging_extra_index < len(self.extra_hitboxes):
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
                self.current_anchor, self.current_hitbox, self.atk_hitbox,
                self.hold_anchor, self.has_hold_point
            )
            self.update()
            return

        if not self.show_crop:
            self.unsetCursor()
            return

        if self._drag_edge:
            # Apply translations based on the starting drag position and zoom
            dx: int = int((event.pos().x() - self._drag_start_pos.x()) / self.zoom)
            dy: int = int((event.pos().y() - self._drag_start_pos.y()) / self.zoom)
            new_rect = QRect(self._original_rect)

            if "c" in self._drag_edge:
                new_rect.translate(dx, dy)
            else:
                if "t" in self._drag_edge: new_rect.setTop(new_rect.top() + dy)
                if "b" in self._drag_edge: new_rect.setBottom(new_rect.bottom() + dy)
                if "l" in self._drag_edge: new_rect.setLeft(new_rect.left() + dx)
                if "r" in self._drag_edge: new_rect.setRight(new_rect.right() + dx)

            # Prevent the user from collapsing the box into itself
            if new_rect.width() >= 1 and new_rect.height() >= 1:
                self.crop_rect = new_rect
                self.update() # Force instant visual refresh

                # Broadcast the new math back to the UI panel
                self.crop_updated.emit(new_rect.x(), new_rect.y(), new_rect.width(), new_rect.height())
        else:
            # Dynamically update the mouse cursor icon based on hover position
            edge: str = self._get_edge_under_mouse(event.pos())
            if edge in ("tl", "br"): self.setCursor(Qt.CursorShape.SizeFDiagCursor)
            elif edge in ("tr", "bl"): self.setCursor(Qt.CursorShape.SizeBDiagCursor)
            elif edge in ("t", "b"): self.setCursor(Qt.CursorShape.SizeVerCursor)
            elif edge in ("l", "r"): self.setCursor(Qt.CursorShape.SizeHorCursor)
            elif edge == "c": self.setCursor(Qt.CursorShape.SizeAllCursor)
            else: self.unsetCursor()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if (
            event.button() in (
                Qt.MouseButton.MiddleButton, Qt.MouseButton.RightButton
            ) or self._is_panning
        ):
            self._is_panning = False
            self.unsetCursor()
        was_dragging_crop: bool = bool(self._drag_edge)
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
        if angle == 0: return
        old_zoom: int = self.zoom
        delta: int = 1 if angle > 0 else -1
        new_zoom: int = max(1, min(20, self.zoom + delta))
        if new_zoom != old_zoom:
            cursor_pos: QPoint = event.position().toPoint()
            fx: float = (cursor_pos.x() - self.pan_offset.x()) / float(old_zoom)
            fy: float = (cursor_pos.y() - self.pan_offset.y()) / float(old_zoom)
            self.zoom = new_zoom
            self.pan_offset = QPoint(
                int(cursor_pos.x() - fx * new_zoom),
                int(cursor_pos.y() - fy * new_zoom)
            )
            self.zoom_changed.emit(self.zoom)
            self.update()

    def set_zoom(self, zoom: int) -> None:
        if self.zoom == zoom: return
        old_zoom: int = self.zoom
        center_x: float = self.width() / 2.0
        center_y: float = self.height() / 2.0
        fx: float = (center_x - self.pan_offset.x()) / float(old_zoom)
        fy: float = (center_y - self.pan_offset.y()) / float(old_zoom)
        self.zoom = zoom
        self.pan_offset = QPoint(
            int(center_x - fx * self.zoom),
            int(center_y - fy * self.zoom)
        )
        self.update()

class CollapsibleSection(QWidget):
    """A reusable UI component that expands and collapses its contents."""
    def __init__(self, title: str, checked: bool = False):
        super().__init__()
        self.title = title
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(0)
        
        self.btn = QPushButton(f" {title}")
        self.btn.setCheckable(True)
        self.btn.setChecked(checked)
        self.btn.toggled.connect(self._on_toggle)
        self.btn.setStyleSheet("""
            QPushButton {
                text-align: left;
                font-weight: bold;
                font-size: 16px;
                font-family: 'Pixel Code', monospace;
                padding: 6px; background-color: rgba(150, 150, 150, 40);
                border-radius: 4px;
            }
            QPushButton:hover { background-color: rgba(150, 150, 150, 80); }
        """)
        
        self.content = QWidget()
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(10, 10, 10, 15)
        
        layout.addWidget(self.btn)
        layout.addWidget(self.content)
        self._on_toggle(checked)

    def set_title(self, title: str) -> None:
        self.title = title
        self.btn.setText(f" {title}")
        apply_button_icon(
            self.btn,
            UiIcon.CHEVRON_DOWN if self.content.isVisible() else UiIcon.CHEVRON_RIGHT,
            size=12,
        )
        
    def _on_toggle(self, checked: bool) -> None:
        self.content.setVisible(checked)
        self.btn.setText(f" {self.title}")
        apply_button_icon(
            self.btn,
            UiIcon.CHEVRON_DOWN if checked else UiIcon.CHEVRON_RIGHT,
            size=12,
        )

class CustomSizeGrip(QSizeGrip):
    """A foolproof size grip that manually paints its own diagonal lines."""
    def paintEvent(self, _: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        pen = QPen(QColor("#888888")) 
        pen.setWidth(2)
        painter.setPen(pen)
        
        w, h = self.width(), self.height()
        
        # Draw two diagonal lines in the bottom right corner
        painter.drawLine(w - 12, h, w, h - 12)
        painter.drawLine(w - 6, h, w, h - 6)

class VerticalResizeHandle(QFrame):
    """
    A sleek, draggable handle bar that resizes a target widget vertically.
    Supports mouse dragging to resize and double-clicking to reset to default height.
    """

    height_changed = Signal(int)

    def __init__(
        self,
        target_widget: QWidget,
        default_height: int = 200,
        min_height: int = 120,
        max_height: int = 800,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.target_widget: QWidget = target_widget
        self.default_height: int = default_height
        self.min_height: int = min_height
        self.max_height: int = max_height
        self._dragging: bool = False
        self._drag_start_y: int = 0
        self._start_height: int = default_height

        self.setFixedHeight(12)
        self.setCursor(Qt.CursorShape.SizeVerCursor)
        self.setToolTip("Drag up/down to resize preview height • Double-click to reset")
        self.setObjectName("VerticalResizeHandle")

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        cx: int = self.width() // 2
        cy: int = self.height() // 2
        is_active: bool = self.underMouse() or self._dragging
        dot_color = QColor("#89b4fa" if is_active else "#6c7086")
        painter.setBrush(dot_color)
        painter.setPen(Qt.PenStyle.NoPen)
        for offset in (-12, 0, 12):
            painter.drawEllipse(cx + offset - 2, cy - 2, 4, 4)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._drag_start_y = event.globalPosition().toPoint().y()
            self._start_height = self.target_widget.height()
            self.update()
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            dy: int = event.globalPosition().toPoint().y() - self._drag_start_y
            new_h: int = max(self.min_height, min(self.max_height, self._start_height + dy))
            self.target_widget.setFixedHeight(new_h)
            self.height_changed.emit(new_h)
            event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self.update()
            event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.target_widget.setFixedHeight(self.default_height)
            self.height_changed.emit(self.default_height)
            self.update()
            event.accept()
