from __future__ import annotations

import random
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGraphicsItem, QWidget

from ...api.types import Colors
from ...constants import RenderLayer

if TYPE_CHECKING:
    from PySide6.QtWidgets import QStyleOptionGraphicsItem, QWidget


def resolve_qcolor(value: Any, fallback: QColor) -> QColor:
    """
    Converts a QColor, Colors enum, Qt.GlobalColor, hex/name str, or RGB(A) tuple into a QColor.
    """
    if isinstance(value, QColor):
        return QColor(value) if value.isValid() else QColor(fallback)
    if isinstance(value, Colors):
        return QColor(Qt.GlobalColor(int(value)))
    if isinstance(value, Qt.GlobalColor):
        return QColor(value)
    if isinstance(value, str):
        parsed = QColor(value)
        return parsed if parsed.isValid() else QColor(fallback)
    if isinstance(value, (tuple, list)):
        if len(value) == 3:
            return QColor(int(value[0]), int(value[1]), int(value[2]))
        if len(value) == 4:
            return QColor(int(value[0]), int(value[1]), int(value[2]), int(value[3]))
    return QColor(fallback)


class FloatingTextItem(QGraphicsItem):
    """
    Lightweight floating text indicator rendered above entities.
    Supports custom text, color, outline, font size, lifetime, rise distance,
    horizontal drift, pop scale, and fade timing with dynamic bounds.
    """

    def __init__(
        self,
        text: str,
        start_pos: QPointF,
        *,
        color: Any = "#ffffff",
        outline_color: Optional[Any] = (12, 12, 12, 240),
        outline_width: float = 2.6,
        font_size: int = 11,
        font_family: str = "Pixel Code",
        bold: bool = True,
        duration_ms: int = 1000,
        rise_distance: float = 38.0,
        drift_x: float = 0.0,
        random_drift_x: float = 0.0,
        scale_pop: bool = True,
        fade_start: float = 0.6,
    ) -> None:
        super().__init__()
        self.text: str = str(text)
        self.start_pos: QPointF = QPointF(start_pos)
        self.setPos(self.start_pos)
        self.passthrough_mouse: bool = True
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.setAcceptHoverEvents(False)
        self.setZValue(RenderLayer.UI_DAMAGE_NUMBER)

        self.fill_color: QColor = resolve_qcolor(color, QColor(255, 255, 255))
        self.outline_color: Optional[QColor] = (
            resolve_qcolor(outline_color, QColor(12, 12, 12, 240))
            if outline_color is not None
            else None
        )
        self.outline_width: float = max(0.0, float(outline_width))

        self.font: QFont = QFont(font_family, max(1, int(font_size)))
        self.font.setBold(bool(bold))

        self.lifetime: int = max(1, int(duration_ms))
        self.elapsed: int = 0
        self.rise_distance: float = float(rise_distance)
        self.drift_x: float = float(drift_x) + (
            random.uniform(-abs(random_drift_x), abs(random_drift_x))
            if random_drift_x
            else 0.0
        )
        self.scale_pop: bool = bool(scale_pop)
        self.fade_start: float = max(0.0, min(1.0, float(fade_start)))

        self._lines: list[str] = self.text.splitlines() or [""]
        metrics = QFontMetricsF(self.font)
        max_w: float = max(
            (metrics.horizontalAdvance(line) for line in self._lines),
            default=0.0
        )
        line_h: float = max(metrics.height(), float(metrics.capHeight()), 1.0)
        self._line_height: float = line_h
        self._cap_height: float = max(float(metrics.capHeight()), 1.0)
        total_h: float = line_h * len(self._lines)
        pad: float = self.outline_width + 12.0
        self._bounds: QRectF = QRectF(
            -(max_w / 2.0) - pad,
            -(total_h / 2.0) - pad,
            max_w + (pad * 2.0),
            total_h + (pad * 2.0),
        )

    def boundingRect(self) -> QRectF:
        return self._bounds

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        /,
        widget: Optional[QWidget] = None,
    ) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(self.font)

        font_metrics = painter.fontMetrics()
        total_lines: int = len(self._lines)
        total_h: float = self._line_height * total_lines
        first_baseline_y: float = -(total_h / 2.0) + (self._line_height + self._cap_height) / 2.0

        path = QPainterPath()
        for idx, line in enumerate(self._lines):
            if not line:
                continue
            text_w: float = float(font_metrics.horizontalAdvance(line))
            baseline_y: float = first_baseline_y + (idx * self._line_height)
            path.addText(-text_w / 2.0, baseline_y, self.font, line)

        if self.outline_color is not None and self.outline_width > 0.0:
            outline_pen = QPen(
                self.outline_color,
                self.outline_width,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
            painter.strokePath(path, outline_pen)

        painter.fillPath(path, QBrush(self.fill_color))
        painter.restore()

    def tick(self, dt: int) -> bool:
        """
        Advances the floating animation. Returns True when expired and ready to remove.
        """
        self.elapsed += dt
        if self.elapsed >= self.lifetime:
            return True

        progress: float = min(1.0, self.elapsed / self.lifetime)

        # Smooth upward rise with deceleration
        rise_progress: float = 1.0 - ((1.0 - progress) ** 2)
        y: float = self.start_pos.y() - (self.rise_distance * rise_progress)
        x: float = self.start_pos.x() + (self.drift_x * progress)
        self.setPos(x, y)

        # Optional initial punch scale pop: 1.25 -> 1.0 in first 15% of lifetime
        if self.scale_pop and progress < 0.15:
            scale: float = 1.25 - ((progress / 0.15) * 0.25)
            self.setScale(scale)
        else:
            self.setScale(1.0)

        # Fade out during the tail of the lifetime
        if self.fade_start < 1.0 and progress > self.fade_start:
            fade: float = (progress - self.fade_start) / (1.0 - self.fade_start)
            self.setOpacity(max(0.0, 1.0 - fade))
        else:
            self.setOpacity(1.0)

        return False
