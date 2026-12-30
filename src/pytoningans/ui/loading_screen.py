"""Minimal themed startup loading screen with optional animated logo intro."""
from __future__ import annotations

import os
from typing import TYPE_CHECKING, Callable, Optional

from PySide6.QtCore import QEasingCurve, QEventLoop, Qt, QVariantAnimation
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from ..core.constants import APP_CONFIG
from ..utils import get_app_version, get_main_icon
from .theme import get_active_palette

if TYPE_CHECKING:
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QKeyEvent, QMouseEvent, QScreen
    from .theme import ThemePalette


class StartupLoadingScreen(QWidget):
    """Frameless centered splash screen with optional intro animation and progress bar."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        subtitle: Optional[str] = None,
    ) -> None:
        super().__init__(parent)
        self._subtitle: Optional[str] = subtitle
        self._intro_loop: Optional[QEventLoop] = None
        self._intro_anim: Optional[QVariantAnimation] = None
        self._intro_active: bool = False
        self._outro_active: bool = False
        self._outro_anim: Optional[QVariantAnimation] = None
        self._outro_done_cb: Optional[Callable[[], None]] = None
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.SplashScreen |
            Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setFixedSize(420, 204)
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

        self._stack = QStackedLayout(self)
        self._stack.setContentsMargins(0, 0, 0, 0)

        # Page 0: Standard loading progress screen (default active page)
        self._loading_page = QWidget(self)
        outer = QVBoxLayout(self._loading_page)
        outer.setContentsMargins(20, 18, 20, 18)
        outer.setSpacing(12)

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
        self._stack.addWidget(self._loading_page)

        # Page 1: Animated logo intro splash
        self._intro_page = QWidget(self)
        intro_layout = QVBoxLayout(self._intro_page)
        intro_layout.setContentsMargins(20, 20, 20, 16)
        intro_layout.setSpacing(6)
        intro_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.intro_icon_label = QLabel()
        self.intro_icon_label.setFixedSize(84, 84)
        self.intro_icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.intro_icon_label.setPixmap(get_main_icon().pixmap(76, 76))
        intro_layout.addWidget(
            self.intro_icon_label, alignment=Qt.AlignmentFlag.AlignCenter
        )

        self.intro_title_label = QLabel(APP_CONFIG.name)
        self.intro_title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.intro_title_label.setStyleSheet(
            f"color: {pal.text_base}; font-size: 20px; font-weight: bold;"
        )
        intro_layout.addWidget(self.intro_title_label)

        self.intro_version_label = QLabel(version_text)
        self.intro_version_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.intro_version_label.setStyleSheet(
            f"color: {pal.titlebar_version}; font-size: 11px;"
        )
        intro_layout.addWidget(self.intro_version_label)

        self.intro_skip_label = QLabel("Click anywhere to skip")
        self.intro_skip_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.intro_skip_label.setStyleSheet(
            f"color: {pal.helper_text}; font-size: 10px;"
        )
        intro_layout.addWidget(self.intro_skip_label)

        self._stack.addWidget(self._intro_page)
        self._stack.setCurrentWidget(self._loading_page)

    def _center_on_screen(self) -> None:
        screen: Optional[QScreen] = QGuiApplication.primaryScreen()
        if screen is None:
            return
        geom: QRect = self.frameGeometry()
        geom.moveCenter(screen.availableGeometry().center())
        self.move(geom.topLeft())

    def play_intro(self, *, duration_ms: int = 900) -> None:
        """Plays the brief animated logo splash before transitioning to loading progress."""
        if os.environ.get("QT_QPA_PLATFORM", "").strip().lower() == "offscreen":
            self._stack.setCurrentWidget(self._loading_page)
            self.setWindowOpacity(1.0)
            return

        self._intro_active = True
        self._stack.setCurrentWidget(self._intro_page)
        self.setWindowOpacity(0.0)
        self.intro_icon_label.setPixmap(get_main_icon().pixmap(44, 44))
        self.show()
        self.raise_()
        self.activateWindow()

        loop = QEventLoop(self)
        anim = QVariantAnimation(self)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setDuration(max(200, int(duration_ms)))

        fade_curve = QEasingCurve(QEasingCurve.Type.OutCubic)
        scale_curve = QEasingCurve(QEasingCurve.Type.OutBack)
        base_icon = get_main_icon()

        def _on_value(raw_val: object) -> None:
            if not self._intro_active or not isValid(self):
                return
            t: float = float(raw_val) if isinstance(raw_val, (int, float)) else 1.0
            fade_t: float = min(1.0, t / 0.40)
            self.setWindowOpacity(fade_curve.valueForProgress(fade_t))
            scale_t: float = min(1.0, t / 0.60)
            size: int = max(
                24, min(
                    84, round(44 + 32 * scale_curve.valueForProgress(scale_t))
                )
            )
            self.intro_icon_label.setPixmap(base_icon.pixmap(size, size))

        def _on_finished() -> None:
            self._intro_active = False
            if loop.isRunning():
                loop.quit()

        anim.valueChanged.connect(_on_value)
        anim.finished.connect(_on_finished)
        self._intro_loop = loop
        self._intro_anim = anim
        anim.start()
        loop.exec()

        self._intro_loop = None
        self._intro_anim = None
        self._intro_active = False
        if isValid(self):
            self.setWindowOpacity(1.0)
            self._stack.setCurrentWidget(self._loading_page)
            QApplication.processEvents()

    def skip_intro(self) -> None:
        """Immediately ends the startup logo animation and shows the loading bar."""
        self._intro_active = False
        if self._intro_anim is not None:
            self._intro_anim.stop()
        if self._intro_loop is not None and self._intro_loop.isRunning():
            self._intro_loop.quit()
        if isValid(self):
            self.setWindowOpacity(1.0)
            self._stack.setCurrentWidget(self._loading_page)

    def _finish_outro(self) -> None:
        cb: Optional[Callable[[], None]] = self._outro_done_cb
        self._outro_done_cb = None
        self._outro_active = False
        self._outro_anim = None
        if isValid(self):
            self.hide()
            self.close()
        if cb is not None:
            cb()

    def play_outro(
        self,
        *,
        duration_ms: int = 850,
        on_finished: Optional[Callable[[], None]] = None,
    ) -> None:
        """Plays a non-blocking farewell logo fade-out, invoking `on_finished` once."""
        self._outro_done_cb = on_finished
        if os.environ.get("QT_QPA_PLATFORM", "").strip().lower() == "offscreen":
            self._finish_outro()
            return

        self._outro_active = True
        self._stack.setCurrentWidget(self._intro_page)
        self.intro_version_label.setText("Shutting down...")
        self.intro_skip_label.setText("Click anywhere to skip")
        base_icon = get_main_icon()
        self.intro_icon_label.setPixmap(base_icon.pixmap(76, 76))
        self.setWindowOpacity(1.0)
        self.show()
        self.raise_()

        anim = QVariantAnimation(self)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setDuration(max(250, int(duration_ms)))
        settle_curve = QEasingCurve(QEasingCurve.Type.OutQuad)
        fade_curve = QEasingCurve(QEasingCurve.Type.InCubic)

        def _on_value(raw_val: object) -> None:
            if not self._outro_active or not isValid(self):
                return
            t: float = float(raw_val) if isinstance(raw_val, (int, float)) else 1.0
            if t <= 0.45:
                sub: float = t / 0.45
                size: int = round(76 - 8 * settle_curve.valueForProgress(sub))
                self.setWindowOpacity(1.0)
            else:
                sub = min(1.0, (t - 0.45) / 0.55)
                eased: float = fade_curve.valueForProgress(sub)
                self.setWindowOpacity(max(0.0, 1.0 - eased))
                size = round(68 - 20 * eased)
            self.intro_icon_label.setPixmap(base_icon.pixmap(max(24, size), max(24, size)))

        anim.valueChanged.connect(_on_value)
        anim.finished.connect(self._finish_outro)
        self._outro_anim = anim
        anim.start()

    def skip_outro(self) -> None:
        """Immediately completes the shutdown outro and triggers its callback once."""
        if not self._outro_active and self._outro_done_cb is None:
            return
        self._outro_active = False
        if self._outro_anim is not None:
            self._outro_anim.stop()
        self._finish_outro()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._intro_active:
            self.skip_intro()
            event.accept()
            return
        if self._outro_active:
            self.skip_outro()
            event.accept()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (
            Qt.Key.Key_Escape,
            Qt.Key.Key_Space,
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
        ):
            if self._intro_active:
                self.skip_intro()
                event.accept()
                return
            if self._outro_active:
                self.skip_outro()
                event.accept()
                return
        super().keyPressEvent(event)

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
        self.skip_intro()
        self.hide()
        self.close()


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
