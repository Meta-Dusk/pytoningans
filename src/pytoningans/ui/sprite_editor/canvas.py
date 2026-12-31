"""Theme-aware interactive pan/zoom sprite sheet canvas with grid overlay and cell hover."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..theme import get_active_palette

if TYPE_CHECKING:
    from PySide6.QtGui import QMouseEvent, QPaintEvent, QResizeEvent, QWheelEvent, QFont

MIN_ZOOM: float = 0.25
MAX_ZOOM: float = 16.0
ZOOM_STEPS: tuple[float, ...] = (
    0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 4.0, 6.0, 8.0, 12.0, 16.0
)


class SpriteSheetCanvas(QWidget):
    """Displays a sprite sheet with checkerboard, grid, labels, pan, and wheel zoom."""

    cell_hovered = Signal(int, int)
    zoom_changed = Signal(float)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._image: Optional[QImage] = None
        self._columns: int = 1
        self._rows: int = 1
        self._zoom: float = 1.0
        self._pan_offset: QPoint = QPoint(0, 0)
        self._is_panning: bool = False
        self._pan_start: QPoint = QPoint()
        self._pending_fit: bool = False
        self._show_grid: bool = True
        self._show_labels: bool = False
        self._hover_cell: tuple[int, int] = (-1, -1)
        self._padding: int = 16

        self.setMouseTracking(True)
        self.setMinimumSize(320, 240)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setToolTip("Scroll wheel: Zoom  |  Middle-click drag: Pan")

    def cleanup(self) -> None:
        """Placeholder cleanup hook for lifecycle symmetry."""
        return

    def set_sheet(self, image: Optional[QImage], columns: int, rows: int) -> None:
        """Updates the displayed image and grid dimensions."""
        self._image = image.copy() if (image is not None and not image.isNull()) else None
        self._columns = max(1, int(columns))
        self._rows = max(1, int(rows))
        self._hover_cell = (-1, -1)
        self._center_pan()
        self.update()

    def set_grid(self, columns: int, rows: int) -> None:
        """Updates the overlay grid dimensions without replacing the image."""
        self._columns = max(1, int(columns))
        self._rows = max(1, int(rows))
        self.update()

    def set_overlay_options(self, *, show_grid: bool, show_labels: bool) -> None:
        """Toggles grid lines and cell coordinate labels."""
        self._show_grid = bool(show_grid)
        self._show_labels = bool(show_labels)
        self.update()

    def zoom(self) -> float:
        return self._zoom

    def pan_offset(self) -> QPoint:
        return QPoint(self._pan_offset)

    def _center_pan(self) -> None:
        if self._image is None or self._image.isNull():
            self._pan_offset = QPoint(0, 0)
            return
        draw_w: int = max(1, int(round(self._image.width() * self._zoom)))
        draw_h: int = max(1, int(round(self._image.height() * self._zoom)))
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
        """Zooms anchored around the center of the viewport."""
        self._pending_fit = False
        center = QPoint(self.width() // 2, self.height() // 2)
        self._apply_zoom_at(zoom, center)

    def fit_to_viewport(self, viewport_w: int = 0, viewport_h: int = 0) -> None:
        """Adjusts zoom and centers the sheet to fit inside the viewport."""
        w: int = viewport_w if viewport_w > 0 else self.width()
        h: int = viewport_h if viewport_h > 0 else self.height()
        if self._image is None or self._image.isNull():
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
        raw_zoom: float = min(
            avail_w / self._image.width(), avail_h / self._image.height()
        )
        self._zoom = max(MIN_ZOOM, min(MAX_ZOOM, round(raw_zoom, 2)))
        self._center_pan()
        self.zoom_changed.emit(self._zoom)
        self.update()

    def reset_view(self) -> None:
        """Centers the current sprite sheet without changing zoom."""
        self._center_pan()
        self.update()

    def _sheet_rect(self) -> QRect:
        if self._image is None or self._image.isNull():
            return QRect()
        draw_w: int = max(1, int(round(self._image.width() * self._zoom)))
        draw_h: int = max(1, int(round(self._image.height() * self._zoom)))
        return QRect(self._pan_offset.x(), self._pan_offset.y(), draw_w, draw_h)

    def _draw_checkerboard(self, painter: QPainter, rect: QRect) -> None:
        palette = get_active_palette()
        c_light = QColor(palette.table_bg)
        c_dark = QColor(palette.bg_base)
        tile: int = 12
        painter.save()
        painter.setClipRect(rect)
        for y in range(rect.top(), rect.bottom() + 1, tile):
            row_parity: int = ((y - rect.top()) // tile) % 2
            for x in range(rect.left(), rect.right() + 1, tile):
                col_parity: int = ((x - rect.left()) // tile) % 2
                color = c_light if (row_parity ^ col_parity) == 0 else c_dark
                painter.fillRect(x, y, tile, tile, color)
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

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        palette = get_active_palette()
        painter.fillRect(self.rect(), QColor(palette.bg_base))
        painter.setPen(QColor(palette.input_border))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))

        if self._image is None or self._image.isNull():
            painter.setPen(QColor(palette.helper_text))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "No sprite sheet loaded.\nImport PNGs or use Combine Sheets to begin.",
            )
            painter.end()
            return

        painter.setClipRect(self.rect().adjusted(1, 1, -1, -1))
        target: QRect = self._sheet_rect()
        self._draw_checkerboard(painter, target)

        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.drawImage(target, self._image)

        border_pen = QPen(QColor(palette.input_border), 1)
        painter.setPen(border_pen)
        painter.drawRect(target.adjusted(0, 0, -1, -1))

        cell_w_px: float = target.width() / self._columns
        cell_h_px: float = target.height() / self._rows

        if self._hover_cell[0] >= 0 and self._hover_cell[1] >= 0:
            hr, hc = self._hover_cell
            hover_rect = QRect(
                int(target.x() + hc * cell_w_px),
                int(target.y() + hr * cell_h_px),
                max(1, int(round(cell_w_px))),
                max(1, int(round(cell_h_px))),
            )
            accent = QColor(palette.accent)
            fill = QColor(accent.red(), accent.green(), accent.blue(), 42)
            painter.fillRect(hover_rect, fill)
            painter.setPen(QPen(accent, 1.5))
            painter.drawRect(hover_rect.adjusted(0, 0, -1, -1))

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

        painter.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.MiddleButton:
            self._is_panning = True
            self._pan_start = event.position().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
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

        if self._image is None or self._image.isNull():
            return
        target: QRect = self._sheet_rect()
        if not target.contains(pos):
            if self._hover_cell != (-1, -1):
                self._hover_cell = (-1, -1)
                self.cell_hovered.emit(-1, -1)
                self.update()
            return
        rel_x: int = pos.x() - target.x()
        rel_y: int = pos.y() - target.y()
        col: int = min(
            self._columns - 1,
            max(0, int((rel_x / max(1, target.width())) * self._columns)),
        )
        row: int = min(
            self._rows - 1,
            max(0, int((rel_y / max(1, target.height())) * self._rows)),
        )
        if (row, col) != self._hover_cell:
            self._hover_cell = (row, col)
            self.cell_hovered.emit(row, col)
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.MiddleButton or self._is_panning:
            self._is_panning = False
            self.unsetCursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, _event: object) -> None:
        if not self._is_panning and self._hover_cell != (-1, -1):
            self._hover_cell = (-1, -1)
            self.cell_hovered.emit(-1, -1)
            self.update()

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta_y: int = event.angleDelta().y()
        if delta_y == 0:
            return
        self._pending_fit = False
        anchor: QPoint = event.position().toPoint()
        if delta_y > 0:
            next_steps: list[float] = [z for z in ZOOM_STEPS if z > self._zoom + 1e-4]
            target_zoom: float = next_steps[0] if next_steps else MAX_ZOOM
        else:
            prev_steps: list[float] = [z for z in ZOOM_STEPS if z < self._zoom - 1e-4]
            target_zoom = prev_steps[-1] if prev_steps else MIN_ZOOM
        self._apply_zoom_at(target_zoom, anchor)
        event.accept()
