"""Theme-aware interactive pan/zoom & pixel-drawing sprite sheet canvas."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from ...core.mod_manager.pixel_ops import (
    BrushShape,
    DrawTool,
    PixelBrushSpec,
    draw_line_shape,
    draw_rect_shape,
    flood_fill,
    get_cell_rect,
    paint_brush_stamp,
    paint_stroke,
    replace_color,
    sample_pixel,
)
from ..theme import get_active_palette

if TYPE_CHECKING:
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QMouseEvent, QPaintEvent, QResizeEvent, QWheelEvent, QFont
    from ..theme import ThemePalette

MIN_ZOOM: float = 0.25
MAX_ZOOM: float = 16.0
ZOOM_STEPS: tuple[float, ...] = (
    0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0, 8.0, 12.0, 16.0
)


class SpriteSheetCanvas(QWidget):
    """
    Displays a sprite sheet with checkerboard, grid, pixel drawing, pan, and wheel zoom.
    """

    cell_hovered = Signal(int, int)
    pixel_hovered = Signal(int, int, object)  # x, y, Optional[QColor]
    color_picked = Signal(object)  # QColor
    edit_committed = Signal(object, object, str)  # before QImage, after QImage, label
    zoom_changed = Signal(float)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._image: Optional[QImage] = None
        self._preview_image: Optional[QImage] = None
        self._columns: int = 1
        self._rows: int = 1
        self._zoom: float = 1.0
        self._pan_offset: QPoint = QPoint(0, 0)
        self._is_panning: bool = False
        self._pan_start: QPoint = QPoint()
        self._pending_fit: bool = False

        self._show_grid: bool = True
        self._show_labels: bool = False
        self._show_pixel_grid: bool = True
        self._isolated_cell: Optional[tuple[int, int]] = None
        self._hover_cell: tuple[int, int] = (-1, -1)
        self._hover_pixel: Optional[QPoint] = None
        self._padding: int = 16

        # Drawing state
        self._draw_enabled: bool = True
        self._draw_tool: DrawTool = DrawTool.PENCIL
        self._brush: PixelBrushSpec = PixelBrushSpec(size=1, shape=BrushShape.SQUARE)
        self._primary_color: QColor = QColor(255, 255, 255, 255)
        self._rect_filled: bool = False
        self._clip_to_active_cell: bool = True

        self._is_drawing: bool = False
        self._stroke_before: Optional[QImage] = None
        self._stroke_start_px: Optional[QPoint] = None
        self._stroke_last_px: Optional[QPoint] = None
        self._stroke_clip: Optional[QRect] = None
        self._stroke_changed: bool = False

        self.setMouseTracking(True)
        self.setMinimumSize(320, 240)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setToolTip(
            "Left-click: Draw  |  Right-click: Pick color  |  "
            "Scroll: Zoom  |  Middle-drag: Pan"
        )

    def cleanup(self) -> None:
        """Placeholder cleanup hook for lifecycle symmetry."""
        return

    # --- State setters ---
    def set_sheet(self, image: Optional[QImage], columns: int, rows: int) -> None:
        self._image = (
            image.convertToFormat(QImage.Format.Format_ARGB32)
            if (image is not None and not image.isNull())
            else None
        )
        self._preview_image = None
        self._columns = max(1, int(columns))
        self._rows = max(1, int(rows))
        if self._isolated_cell is not None:
            r, c = self._isolated_cell
            self._isolated_cell = (
                max(0, min(self._rows - 1, r)),
                max(0, min(self._columns - 1, c)),
            )
        self._hover_cell = (-1, -1)
        self._hover_pixel = None
        self._center_pan()
        self.update()

    def set_grid(self, columns: int, rows: int) -> None:
        self._columns = max(1, int(columns))
        self._rows = max(1, int(rows))
        if self._isolated_cell is not None:
            r, c = self._isolated_cell
            self._isolated_cell = (
                max(0, min(self._rows - 1, r)),
                max(0, min(self._columns - 1, c)),
            )
        self.update()

    def set_overlay_options(self, *, show_grid: bool, show_labels: bool) -> None:
        self._show_grid = bool(show_grid)
        self._show_labels = bool(show_labels)
        self.update()

    def set_draw_enabled(self, enabled: bool) -> None:
        self._draw_enabled = bool(enabled)
        self.update()

    def set_draw_tool(self, tool: DrawTool) -> None:
        self._draw_tool = tool
        self.update()

    def set_brush(self, brush: PixelBrushSpec) -> None:
        self._brush = brush
        self.update()

    def set_primary_color(self, color: QColor) -> None:
        self._primary_color = QColor(color)

    def set_rect_filled(self, filled: bool) -> None:
        self._rect_filled = bool(filled)

    def set_clip_to_active_cell(self, enabled: bool) -> None:
        self._clip_to_active_cell = bool(enabled)

    def set_show_pixel_grid(self, enabled: bool) -> None:
        self._show_pixel_grid = bool(enabled)
        self.update()

    def set_isolated_cell(self, cell: Optional[tuple[int, int]]) -> None:
        if cell is None:
            self._isolated_cell = None
        else:
            r, c = cell
            self._isolated_cell = (
                max(0, min(self._rows - 1, int(r))),
                max(0, min(self._columns - 1, int(c))),
            )
        self._hover_pixel = None
        self._hover_cell = (-1, -1)
        self._center_pan()
        self.update()

    def isolated_cell(self) -> Optional[tuple[int, int]]:
        return self._isolated_cell

    def zoom(self) -> float:
        return self._zoom

    def pan_offset(self) -> QPoint:
        return QPoint(self._pan_offset)

    # --- Coordinate & view math ---
    def _active_source_rect(self) -> QRect:
        if self._image is None or self._image.isNull():
            return QRect()
        if self._isolated_cell is None:
            return self._image.rect()
        r, c = self._isolated_cell
        return get_cell_rect(
            self._image.width(), self._image.height(), self._columns, self._rows, r, c
        )

    def _sheet_rect(self) -> QRect:
        src: QRect = self._active_source_rect()
        if src.isEmpty():
            return QRect()
        draw_w: int = max(1, int(round(src.width() * self._zoom)))
        draw_h: int = max(1, int(round(src.height() * self._zoom)))
        return QRect(self._pan_offset.x(), self._pan_offset.y(), draw_w, draw_h)

    def _screen_to_pixel(self, screen_pos: QPoint) -> Optional[QPoint]:
        src: QRect = self._active_source_rect()
        target: QRect = self._sheet_rect()
        if src.isEmpty() or target.isEmpty() or not target.contains(screen_pos):
            return None
        lx: int = int(
            ((screen_pos.x() - target.x()) / max(1, target.width())) * src.width()
        )
        ly: int = int(
            ((screen_pos.y() - target.y()) / max(1, target.height())) * src.height()
        )
        lx = max(0, min(src.width() - 1, lx))
        ly = max(0, min(src.height() - 1, ly))
        return QPoint(src.x() + lx, src.y() + ly)

    def _center_pan(self) -> None:
        src: QRect = self._active_source_rect()
        if src.isEmpty():
            self._pan_offset = QPoint(0, 0)
            return
        draw_w: int = max(1, int(round(src.width() * self._zoom)))
        draw_h: int = max(1, int(round(src.height() * self._zoom)))
        self._pan_offset = QPoint(
            (self.width() - draw_w) // 2,
            (self.height() - draw_h) // 2,
        )

    def _apply_zoom_at(self, new_zoom: float, anchor: QPoint) -> None:
        clamped: float = max(MIN_ZOOM, min(MAX_ZOOM, round(float(new_zoom), 2)))
        if abs(clamped - self._zoom) < 1e-4:
            return
        old_zoom: float = max(0.01, self._zoom)
        fx: float = (anchor.x() - self._pan_offset.x()) / old_zoom
        fy: float = (anchor.y() - self._pan_offset.y()) / old_zoom
        self._zoom = clamped
        self._pan_offset = QPoint(
            int(round(anchor.x() - fx * self._zoom)),
            int(round(anchor.y() - fy * self._zoom)),
        )
        self.zoom_changed.emit(self._zoom)
        self.update()

    def set_zoom(self, zoom: float) -> None:
        self._pending_fit = False
        self._apply_zoom_at(zoom, QPoint(self.width() // 2, self.height() // 2))

    def fit_to_viewport(self, viewport_w: int = 0, viewport_h: int = 0) -> None:
        w: int = viewport_w if viewport_w > 0 else self.width()
        h: int = viewport_h if viewport_h > 0 else self.height()
        src: QRect = self._active_source_rect()
        if src.isEmpty():
            self._pending_fit = False
            self._zoom = 1.0
            self._pan_offset = QPoint(0, 0)
            self.zoom_changed.emit(self._zoom)
            self.update()
            return
        if w <= 32 or h <= 32:
            self._pending_fit = True
            return
        self._pending_fit = False
        avail_w: int = max(32, w - (self._padding * 2))
        avail_h: int = max(32, h - (self._padding * 2))
        raw_zoom: float = min(avail_w / src.width(), avail_h / src.height())
        self._zoom = max(MIN_ZOOM, min(MAX_ZOOM, round(raw_zoom, 2)))
        self._center_pan()
        self.zoom_changed.emit(self._zoom)
        self.update()

    def reset_view(self) -> None:
        self._center_pan()
        self.update()

    def _compute_clip_for_pixel(self, px: QPoint) -> Optional[QRect]:
        if self._image is None:
            return None
        if self._isolated_cell is not None:
            return self._active_source_rect()
        if not self._clip_to_active_cell:
            return self._image.rect()
        cell_w: int = max(1, self._image.width() // self._columns)
        cell_h: int = max(1, self._image.height() // self._rows)
        col: int = max(0, min(self._columns - 1, px.x() // cell_w))
        row: int = max(0, min(self._rows - 1, px.y() // cell_h))
        return get_cell_rect(
            self._image.width(), self._image.height(),
            self._columns, self._rows, row, col
        )

    # --- Painting ---
    def _draw_checkerboard(self, painter: QPainter, rect: QRect) -> None:
        palette: ThemePalette = get_active_palette()
        c_light = QColor(palette.table_bg)
        c_dark = QColor(palette.bg_base)
        tile: int = 12
        painter.save()
        painter.setClipRect(rect)
        for y in range(rect.top(), rect.bottom() + 1, tile):
            row_parity: int = ((y - rect.top()) // tile) % 2
            for x in range(rect.left(), rect.right() + 1, tile):
                col_parity: int = ((x - rect.left()) // tile) % 2
                painter.fillRect(
                    x, y, tile, tile, c_light if (row_parity ^ col_parity) == 0 else c_dark
                )
        painter.restore()

    def resizeEvent(self, event: QResizeEvent) -> None:
        old_w: int = event.oldSize().width()
        old_h: int = event.oldSize().height()
        super().resizeEvent(event)
        if self._pending_fit and self.width() > 32 and self.height() > 32:
            self.fit_to_viewport()
            return
        if old_w > 0 and old_h > 0:
            self._pan_offset += QPoint(
                (self.width() - old_w) // 2,
                (self.height() - old_h) // 2,
            )
            self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        palette = get_active_palette()
        painter.fillRect(self.rect(), QColor(palette.bg_base))
        painter.setPen(QColor(palette.input_border))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))

        active_img: Optional[QImage] = (
            self._preview_image if self._preview_image is not None else self._image
        )
        if active_img is None or active_img.isNull():
            painter.setPen(QColor(palette.helper_text))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "No sprite sheet loaded.\nImport PNGs or use Combine Sheets to begin.",
            )
            painter.end()
            return

        painter.setClipRect(self.rect().adjusted(1, 1, -1, -1))
        src: QRect = self._active_source_rect()
        target: QRect = self._sheet_rect()
        self._draw_checkerboard(painter, target)

        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.drawImage(target, active_img, src)

        border_color = (
            QColor(palette.accent)
            if self._isolated_cell is not None
            else QColor(palette.input_border)
        )
        painter.setPen(QPen(border_color, 2 if self._isolated_cell is not None else 1))
        painter.drawRect(target.adjusted(0, 0, -1, -1))

        if self._show_pixel_grid and self._zoom >= 4.0:
            px_color = QColor(palette.input_border)
            px_color.setAlpha(90)
            painter.setPen(QPen(px_color, 1))
            for gx in range(1, src.width()):
                sx: int = int(round(target.x() + gx * self._zoom))
                painter.drawLine(sx, target.top(), sx, target.bottom())
            for gy in range(1, src.height()):
                sy: int = int(round(target.y() + gy * self._zoom))
                painter.drawLine(target.left(), sy, target.right(), sy)

        if self._isolated_cell is None:
            cell_w_px: float = target.width() / self._columns
            cell_h_px: float = target.height() / self._rows
            if self._show_grid:
                grid_color = QColor(palette.accent)
                grid_color.setAlpha(125)
                painter.setPen(QPen(grid_color, 1, Qt.PenStyle.DashLine))
                for c in range(1, self._columns):
                    x: int = int(round(target.x() + (c * cell_w_px)))
                    painter.drawLine(x, target.top(), x, target.bottom())
                for r in range(1, self._rows):
                    y: int = int(round(target.y() + (r * cell_h_px)))
                    painter.drawLine(target.left(), y, target.right(), y)

            if self._show_labels and cell_w_px >= 28 and cell_h_px >= 18:
                font: QFont = painter.font()
                font.setPointSize(max(7, min(10, int(cell_h_px // 5))))
                painter.setFont(font)
                badge_bg = QColor(0, 0, 0, 145)
                label_fg = QColor("#f8fafc")
                for r in range(self._rows):
                    for c in range(self._columns):
                        tx: int = int(round(target.x() + (c * cell_w_px))) + 3
                        ty: int = int(round(target.y() + (r * cell_h_px))) + 3
                        text: str = f"R{r}:C{c}"
                        metrics = painter.fontMetrics()
                        bw: int = metrics.horizontalAdvance(text) + 6
                        bh: int = metrics.height() + 2
                        painter.fillRect(tx, ty, bw, bh, badge_bg)
                        painter.setPen(label_fg)
                        painter.drawText(
                            QRect(tx, ty, bw, bh),
                            Qt.AlignmentFlag.AlignCenter,
                            text,
                        )

        if self._draw_enabled and self._hover_pixel is not None:
            size: int = max(1, self._brush.size)
            half: int = -(size // 2)
            hx: int = self._hover_pixel.x() + half - src.x()
            hy: int = self._hover_pixel.y() + half - src.y()
            px_rect = QRect(
                int(round(target.x() + hx * self._zoom)),
                int(round(target.y() + hy * self._zoom)),
                max(1, int(round(size * self._zoom))),
                max(1, int(round(size * self._zoom))),
            )
            painter.setPen(QPen(QColor(palette.accent), 1))
            painter.drawRect(px_rect.adjusted(0, 0, -1, -1))

        painter.end()

    # --- Mouse & wheel events ---
    def _effective_draw_color(self) -> QColor:
        return (
            QColor(0, 0, 0, 0)
            if self._draw_tool == DrawTool.ERASER
            else QColor(self._primary_color)
        )

    def _begin_draw(self, px: QPoint) -> None:
        if self._image is None:
            return
        if self._draw_tool == DrawTool.EYEDROPPER:
            picked = sample_pixel(self._image, px)
            if picked is not None:
                self.color_picked.emit(picked)
            return

        clip: Optional[QRect] = self._compute_clip_for_pixel(px)
        if self._draw_tool == DrawTool.BUCKET:
            before: QImage = self._image.copy()
            if flood_fill(self._image, px, self._primary_color, clip_rect=clip):
                self.edit_committed.emit(before, self._image.copy(), "Flood fill")
                self.update()
            return

        if self._draw_tool == DrawTool.COLOR_REPLACE:
            target_col = sample_pixel(self._image, px)
            if target_col is None:
                return
            before = self._image.copy()
            if replace_color(
                self._image, target_col, self._primary_color, clip_rect=clip
            ):
                self.edit_committed.emit(before, self._image.copy(), "Replace color")
                self.update()
            return

        self._is_drawing = True
        self._stroke_before = self._image.copy()
        self._stroke_start_px = px
        self._stroke_last_px = px
        self._stroke_clip = clip
        self._stroke_changed = False

        if self._draw_tool in (DrawTool.PENCIL, DrawTool.ERASER):
            changed = paint_brush_stamp(
                self._image,
                px.x(),
                px.y(),
                self._effective_draw_color(),
                brush=self._brush,
                clip_rect=clip,
            )
            self._stroke_changed = changed
            self.update()
        else:
            self._update_shape_preview(px)

    def _update_shape_preview(self, end_px: QPoint) -> None:
        if self._stroke_before is None or self._stroke_start_px is None:
            return
        preview: QImage = self._stroke_before.copy()
        if self._draw_tool == DrawTool.LINE:
            self._stroke_changed = draw_line_shape(
                preview,
                self._stroke_start_px,
                end_px,
                self._primary_color,
                brush=self._brush,
                clip_rect=self._stroke_clip,
            )
        elif self._draw_tool == DrawTool.RECT:
            self._stroke_changed = draw_rect_shape(
                preview,
                self._stroke_start_px,
                end_px,
                self._primary_color,
                filled=self._rect_filled,
                brush=self._brush,
                clip_rect=self._stroke_clip,
            )
        self._preview_image = preview
        self.update()

    def _finish_draw(self) -> None:
        if not self._is_drawing:
            return
        before: Optional[QImage] = self._stroke_before
        changed: bool = self._stroke_changed
        label_map: dict[DrawTool, str] = {
            DrawTool.PENCIL: "Pencil stroke",
            DrawTool.ERASER: "Erase stroke",
            DrawTool.LINE: "Draw line",
            DrawTool.RECT: "Draw rectangle",
        }
        if self._preview_image is not None:
            self._image = self._preview_image
            self._preview_image = None
        self._is_drawing = False
        self._stroke_before = None
        self._stroke_start_px = None
        self._stroke_last_px = None
        self._stroke_clip = None
        self._stroke_changed = False
        if changed and before is not None and self._image is not None:
            self.edit_committed.emit(
                before, self._image.copy(), label_map.get(self._draw_tool, "Pixel edit")
            )
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.MiddleButton:
            self._is_panning = True
            self._pan_start = event.position().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if self._draw_enabled and self._image is not None:
            px: Optional[QPoint] = self._screen_to_pixel(event.position().toPoint())
            if px is not None:
                if event.button() == Qt.MouseButton.RightButton:
                    picked = sample_pixel(self._image, px)
                    if picked is not None:
                        self.color_picked.emit(picked)
                    event.accept()
                    return
                if event.button() == Qt.MouseButton.LeftButton:
                    self._begin_draw(px)
                    event.accept()
                    return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos: QPoint = event.position().toPoint()
        if self._is_panning:
            delta: QPoint = pos - self._pan_start
            self._pan_start = pos
            self._pan_offset += delta
            self.update()
            event.accept()
            return

        px: Optional[QPoint] = self._screen_to_pixel(pos)
        if self._is_drawing and self._image is not None and px is not None:
            if self._draw_tool in (DrawTool.PENCIL, DrawTool.ERASER):
                start_px: QPoint = self._stroke_last_px or px
                changed: bool = paint_stroke(
                    self._image,
                    start_px,
                    px,
                    self._effective_draw_color(),
                    brush=self._brush,
                    clip_rect=self._stroke_clip,
                )
                self._stroke_changed = self._stroke_changed or changed
                self._stroke_last_px = px
                self.update()
            else:
                self._update_shape_preview(px)

        if self._image is None or self._image.isNull():
            return

        if px is None:
            if self._hover_pixel is not None or self._hover_cell != (-1, -1):
                self._hover_pixel = None
                self._hover_cell = (-1, -1)
                self.cell_hovered.emit(-1, -1)
                self.pixel_hovered.emit(-1, -1, None)
                self.update()
            return

        cell_w: int = max(1, self._image.width() // self._columns)
        cell_h: int = max(1, self._image.height() // self._rows)
        row: int = min(self._rows - 1, max(0, px.y() // cell_h))
        col: int = min(self._columns - 1, max(0, px.x() // cell_w))
        if (row, col) != self._hover_cell:
            self._hover_cell = (row, col)
            self.cell_hovered.emit(row, col)
        if self._hover_pixel != px:
            self._hover_pixel = px
            self.pixel_hovered.emit(px.x(), px.y(), sample_pixel(self._image, px))
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.MiddleButton or self._is_panning:
            self._is_panning = False
            self.unsetCursor()
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton and self._is_drawing:
            self._finish_draw()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        if not self._is_panning and not self._is_drawing:
            if self._hover_pixel is not None or self._hover_cell != (-1, -1):
                self._hover_pixel = None
                self._hover_cell = (-1, -1)
                self.cell_hovered.emit(-1, -1)
                self.pixel_hovered.emit(-1, -1, None)
                self.update()

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta_y: int = event.angleDelta().y()
        if delta_y == 0:
            return
        self._pending_fit = False
        anchor: QPoint = event.position().toPoint()
        if delta_y > 0:
            next_steps = [z for z in ZOOM_STEPS if z > self._zoom + 1e-4]
            target_zoom = next_steps[0] if next_steps else MAX_ZOOM
        else:
            prev_steps = [z for z in ZOOM_STEPS if z < self._zoom - 1e-4]
            target_zoom = prev_steps[-1] if prev_steps else MIN_ZOOM
        self._apply_zoom_at(target_zoom, anchor)
        event.accept()
