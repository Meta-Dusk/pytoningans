"""Reusable layout, section, and resize-handle widgets for Mod Editor dialogs."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QFrame, QPushButton, QSizeGrip, QVBoxLayout, QWidget

from ...theme import UiIcon, apply_button_icon

if TYPE_CHECKING:
    from PySide6.QtGui import QMouseEvent, QPaintEvent


class CollapsibleSection(QWidget):
    """A reusable UI component that expands and collapses its contents."""

    def __init__(
        self, title: str, checked: bool = False, parent: Optional[QWidget] = None
    ) -> None:
        super().__init__(parent)
        self.title = title

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.btn = QPushButton(f" {title}", self)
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

        self.content = QWidget(self)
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

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        pen = QPen(QColor("#888888"))
        pen.setWidth(2)
        painter.setPen(pen)

        w, h = self.width(), self.height()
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
            new_h: int = max(
                self.min_height, min(self.max_height, self._start_height + dy)
            )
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
