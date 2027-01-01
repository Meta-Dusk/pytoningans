"""Translucent dimmed spotlight overlay drawn inside the active toured window."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from ..theme import get_active_palette, get_active_theme_name
from ..ui_animations import mark_no_motion

if TYPE_CHECKING:
    from PySide6.QtGui import QMouseEvent, QPaintEvent

_SPOTLIGHT_PAD_PX: int = 6
_CUTOUT_RADIUS_PX: float = 8.0


class TutorialSpotlightOverlay(QWidget):
    """Dims the host window while cutting out a rounded accent-framed spotlight."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("TutorialSpotlightOverlay")
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        mark_no_motion(self)
        self._spotlight_rect: Optional[QRect] = None
        self.sync_to_parent()

    def sync_to_parent(self) -> None:
        parent: Optional[QWidget] = self.parentWidget()
        if parent is None:
            return
        self.setGeometry(parent.rect())
        self.raise_()

    def set_spotlight_rect(self, rect: Optional[QRect]) -> None:
        if rect is None or not rect.isValid() or rect.isEmpty():
            self._spotlight_rect = None
        else:
            padded: QRect = rect.adjusted(
                -_SPOTLIGHT_PAD_PX,
                -_SPOTLIGHT_PAD_PX,
                _SPOTLIGHT_PAD_PX,
                _SPOTLIGHT_PAD_PX,
            )
            self._spotlight_rect = padded.intersected(self.rect().adjusted(2, 2, -2, -2))
        self.update()

    @property
    def spotlight_rect(self) -> Optional[QRect]:
        return self._spotlight_rect

    def mousePressEvent(self, event: QMouseEvent) -> None:
        # Absorb stray clicks on the dimmed backdrop during a guided tour.
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        event.accept()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        is_light: bool = get_active_theme_name().lower() == "light"
        dim_color = QColor(15, 23, 42, 120) if is_light else QColor(10, 12, 18, 155)

        full_path = QPainterPath()
        full_path.setFillRule(Qt.FillRule.OddEvenFill)
        full_path.addRect(QRectF(self.rect()))

        spot: Optional[QRect] = self._spotlight_rect
        if spot is not None and not spot.isEmpty():
            spot_f = QRectF(spot)
            full_path.addRoundedRect(spot_f, _CUTOUT_RADIUS_PX, _CUTOUT_RADIUS_PX)
            painter.fillPath(full_path, dim_color)

            accent = QColor(get_active_palette().accent)
            halo = QColor(accent)
            halo.setAlpha(90)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(halo, 5.0))
            painter.drawRoundedRect(
                spot_f.adjusted(-1.0, -1.0, 1.0, 1.0),
                _CUTOUT_RADIUS_PX + 1.0,
                _CUTOUT_RADIUS_PX + 1.0,
            )
            painter.setPen(QPen(accent, 2.0))
            painter.drawRoundedRect(spot_f, _CUTOUT_RADIUS_PX, _CUTOUT_RADIUS_PX)
        else:
            painter.fillPath(full_path, dim_color)

        painter.end()
