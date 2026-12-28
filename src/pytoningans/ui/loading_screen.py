"""Minimal themed startup loading screen for PyToNingans."""
from __future__ import annotations

from typing import TYPE_CHECKING, Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from ..core.constants import APP_CONFIG
from ..utils import get_app_version, get_main_icon
from .theme import get_active_palette

if TYPE_CHECKING:
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QScreen
    from .theme import ThemePalette


class StartupLoadingScreen(QWidget):
    """Frameless centered splash screen displaying startup and mod loading progress."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        subtitle: Optional[str] = None,
    ) -> None:
        super().__init__(parent)
        self._subtitle: Optional[str] = subtitle
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.SplashScreen |
            Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setFixedSize(420, 196)
        self._setup_ui()
        self._center_on_screen()

    def _setup_ui(self) -> None:
        pal: ThemePalette = get_active_palette()
        self.setStyleSheet(
            f"StartupLoadingScreen {{"
            f"  background-color: {pal.bg_base};"
            f"  border: 1px solid {pal.table_border};"
            f"  border-radius: 8px;"
            f"}}"
        )

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

        # Top row: App icon, title, and version pill
        top_row = QHBoxLayout()
        top_row.setSpacing(12)

        self.icon_label = QLabel()
        self.icon_label.setFixedSize(42, 42)
        self.icon_label.setPixmap(get_main_icon().pixmap(42, 42))
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top_row.addWidget(self.icon_label)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(2)

        self.title_label = QLabel(APP_CONFIG.name)
        self.title_label.setStyleSheet(
            f"color: {pal.text_base}; font-size: 18px; font-weight: bold;"
        )
        title_col.addWidget(self.title_label)

        version_text: str = (
            self._subtitle if self._subtitle is not None else f"v{get_app_version()}"
        )
        self.version_label = QLabel(version_text)
        self.version_label.setStyleSheet(
            f"color: {pal.titlebar_version}; font-size: 11px;"
        )
        title_col.addWidget(self.version_label)

        top_row.addLayout(title_col, stretch=1)
        outer.addLayout(top_row)

        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setStyleSheet(f"color: {pal.table_border};")
        outer.addWidget(divider)

        # Status text block
        status_col = QVBoxLayout()
        status_col.setContentsMargins(0, 0, 0, 0)
        status_col.setSpacing(4)

        self.status_label = QLabel("Starting up...")
        self.status_label.setStyleSheet(
            f"color: {pal.text_base}; font-size: 12px; font-weight: bold;"
        )
        status_col.addWidget(self.status_label)

        self.detail_label = QLabel("")
        self.detail_label.setStyleSheet(
            f"color: {pal.helper_text}; font-size: 11px;"
        )
        status_col.addWidget(self.detail_label)
        outer.addLayout(status_col)

        # Progress bar + percent label
        bar_row = QHBoxLayout()
        bar_row.setSpacing(8)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(8)
        self.progress_bar.setStyleSheet(
            f"QProgressBar {{"
            f"  background-color: {pal.input_bg};"
            f"  border: 1px solid {pal.table_border};"
            f"  border-radius: 4px;"
            f"}}"
            f"QProgressBar::chunk {{"
            f"  background-color: {pal.accent};"
            f"  border-radius: 3px;"
            f"}}"
        )
        bar_row.addWidget(self.progress_bar, stretch=1)

        self.percent_label = QLabel("0%")
        self.percent_label.setFixedWidth(36)
        self.percent_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.percent_label.setStyleSheet(
            f"color: {pal.helper_text}; font-size: 11px;"
        )
        bar_row.addWidget(self.percent_label)

        outer.addLayout(bar_row)

    def _center_on_screen(self) -> None:
        screen: Optional[QScreen] = QGuiApplication.primaryScreen()
        if screen is None:
            return
        geom: QRect = self.frameGeometry()
        geom.moveCenter(screen.availableGeometry().center())
        self.move(geom.topLeft())

    def set_indeterminate(self, status: str, detail: str = "") -> None:
        """Switches the bar to an indeterminate marquee and updates status text."""
        self.progress_bar.setRange(0, 0)
        self.percent_label.hide()
        self.status_label.setText(status)
        self.detail_label.setText(detail)
        QApplication.processEvents()

    def set_progress(self, value: int, status: str, detail: str = "") -> None:
        """Updates the loading bar, primary status, and optional detail text."""
        if self.progress_bar.maximum() == 0:
            self.progress_bar.setRange(0, 100)
            self.percent_label.show()
        clamped: int = max(0, min(100, int(value)))
        self.progress_bar.setValue(clamped)
        self.percent_label.setText(f"{clamped}%")
        self.status_label.setText(status)
        self.detail_label.setText(detail)
        QApplication.processEvents()

    def finish(self) -> None:
        """Closes and hides the splash screen cleanly."""
        self.hide()
        self.close()


AppLoadingScreen = StartupLoadingScreen


def run_with_loading(
    title: str,
    detail: str,
    work: Callable[[StartupLoadingScreen], None],
    *,
    subtitle: Optional[str] = None,
) -> None:
    """Displays the themed loading screen while running synchronous UI setup work."""
    loader = StartupLoadingScreen(subtitle=subtitle)
    loader.set_progress(15, title, detail)
    loader.show()
    loader.raise_()
    QApplication.processEvents()
    try:
        work(loader)
    finally:
        loader.finish()
