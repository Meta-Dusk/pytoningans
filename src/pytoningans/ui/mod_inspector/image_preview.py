"""Pixel-art friendly image preview widget with checkerboard and zoom presets."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from pytoningans.utils import formatted_size
from ..theme import get_active_palette

if TYPE_CHECKING:
    from pathlib import Path
    from PySide6.QtGui import QPaintEvent, QResizeEvent
    from ..theme.tokens import ThemePalette


class _CheckerboardCanvas(QWidget):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._pixmap: QPixmap = QPixmap()
        self._zoom: float = 0.0  # 0.0 = fit
        self._smooth: bool = False
        self._viewport_hint: QSize = QSize(480, 320)

    def set_pixmap(self, pixmap: QPixmap) -> None:
        self._pixmap = pixmap
        self._update_canvas_size()
        self.update()

    def set_zoom(self, zoom: float) -> None:
        self._zoom = zoom
        self._update_canvas_size()
        self.update()

    def set_smooth(self, smooth: bool) -> None:
        self._smooth = smooth
        self.update()

    def set_viewport_hint(self, size: QSize) -> None:
        self._viewport_hint = size
        if self._zoom == 0.0:
            self._update_canvas_size()
            self.update()

    def _effective_size(self) -> QSize:
        if self._pixmap.isNull():
            return QSize(1, 1)
        if self._zoom > 0.0:
            return QSize(
                max(1, int(self._pixmap.width() * self._zoom)),
                max(1, int(self._pixmap.height() * self._zoom)),
            )
        max_w: int = max(64, self._viewport_hint.width() - 32)
        max_h: int = max(64, self._viewport_hint.height() - 32)
        return self._pixmap.size().scaled(
            QSize(max_w, max_h), Qt.AspectRatioMode.KeepAspectRatio
        )

    def _update_canvas_size(self) -> None:
        scaled: QSize = self._effective_size()
        self.setMinimumSize(
            max(self._viewport_hint.width(), scaled.width() + 24),
            max(self._viewport_hint.height(), scaled.height() + 24),
        )
        self.resize(self.minimumSize())

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        pal: ThemePalette = get_active_palette()
        is_dark: bool = QColor(pal.bg_base).lightness() < 128
        tile: int = 12
        c1 = QColor("#1e1e2e" if is_dark else "#f3f4f6")
        c2 = QColor("#2a2b3d" if is_dark else "#e5e7eb")

        for y in range(0, self.height(), tile):
            for x in range(0, self.width(), tile):
                even = ((x // tile) + (y // tile)) % 2 == 0
                painter.fillRect(x, y, tile, tile, c1 if even else c2)

        if self._pixmap.isNull():
            return
        target_size: QSize = self._effective_size()
        mode: Qt.TransformationMode = (
            Qt.TransformationMode.SmoothTransformation
            if self._smooth
            else Qt.TransformationMode.FastTransformation
        )
        drawn: QPixmap = self._pixmap.scaled(
            target_size, Qt.AspectRatioMode.KeepAspectRatio, mode
        )
        dx: int = (self.width() - drawn.width()) // 2
        dy: int = (self.height() - drawn.height()) // 2
        painter.drawPixmap(dx, dy, drawn)


class ImagePreviewWidget(QWidget):
    """Scrollable sprite/image inspector with crisp zoom presets and metadata."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._file_path: Optional[Path] = None
        self._dimensions: tuple[int, int] = (0, 0)
        self._setup_ui()

    @property
    def file_path(self) -> Optional[Path]:
        return self._file_path

    @property
    def dimensions(self) -> tuple[int, int]:
        return self._dimensions

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        toolbar = QWidget()
        tb_layout = QHBoxLayout(toolbar)
        tb_layout.setContentsMargins(10, 6, 10, 6)
        tb_layout.setSpacing(6)

        self.meta_lbl = QLabel("No image loaded")
        self.meta_lbl.setObjectName("HelperText")
        tb_layout.addWidget(self.meta_lbl, stretch=1)

        for label, factor in (
            ("Fit", 0.0),
            ("100%", 1.0),
            ("200%", 2.0),
            ("400%", 4.0),
        ):
            btn = QPushButton(label)
            btn.setObjectName("RowBtn")
            btn.clicked.connect(
                lambda _chk=False, z=factor: self.canvas.set_zoom(z)
            )
            tb_layout.addWidget(btn)

        self.smooth_cb = QCheckBox("Smooth")
        self.smooth_cb.toggled.connect(lambda c: self.canvas.set_smooth(c))
        tb_layout.addWidget(self.smooth_cb)

        layout.addWidget(toolbar)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(False)
        self.scroll_area.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.canvas = _CheckerboardCanvas(self.scroll_area)
        self.scroll_area.setWidget(self.canvas)
        layout.addWidget(self.scroll_area, stretch=1)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.canvas.set_viewport_hint(self.scroll_area.viewport().size())

    def set_image(self, file_path: Path) -> bool:
        pixmap = QPixmap(str(file_path))
        if pixmap.isNull():
            return False
        self._file_path = file_path
        self._dimensions = (pixmap.width(), pixmap.height())
        size_str: str = formatted_size(file_path.stat().st_size)
        fmt: str = file_path.suffix.lstrip(".").upper()
        self.meta_lbl.setText(
            f"{pixmap.width()} x {pixmap.height()} px | {fmt} | {size_str}"
        )
        self.canvas.set_viewport_hint(self.scroll_area.viewport().size())
        self.canvas.set_pixmap(pixmap)
        return True
