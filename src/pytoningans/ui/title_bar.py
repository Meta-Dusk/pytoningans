from __future__ import annotations

from typing import Optional, TYPE_CHECKING
import weakref

from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QLabel, QMenu, QMessageBox, QPushButton, QStyle, QStyleOption
)
from PySide6.QtCore import Qt, QPoint, QEvent, QMetaObject, QObject, QRect, QTimer
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPen
from PySide6.QtCore import QUrl
from shiboken6 import isValid

from ..core.settings import ScreenshotSaveMode, SettingsManager
from ..utils import (
    capture_window_screenshot,
    get_app_version,
    get_screenshots_directory,
    request_application_quit,
)
from .theme import UiIcon, apply_button_icon, get_active_palette, get_themed_icon
from .tool_tip import CustomToolTipManager

if TYPE_CHECKING:
    from PySide6.QtGui import QAction, QMouseEvent, QPaintEvent


class _WindowBorderOverlay(QWidget):
    """Click-through 1px perimeter border drawn over frameless app windows."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("WindowBorderOverlay")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setGeometry(parent.rect())
        self.setVisible(parent.isVisible() and not parent.isMaximized())
        self.raise_()

    def sync_to_parent(self) -> None:
        parent: Optional[QWidget] = self.parentWidget()
        if parent is None or not isValid(parent):
            return
        self.setGeometry(parent.rect())
        should_show: bool = parent.isVisible() and not parent.isMaximized()
        self.setVisible(should_show)
        if should_show:
            self.raise_()
            self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        color = QColor(get_active_palette().input_border)
        color.setAlpha(180)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setPen(QPen(color, 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        rect: QRect = self.rect().adjusted(0, 0, -1, -1)
        painter.drawRect(rect)


class CustomTitleBar(QWidget):
    def __init__(
        self, parent: QWidget, title: str, /, *,
        show_version: bool = True,
        can_minimize: bool = True,
        can_maximize: bool = True
    ) -> None:
        super().__init__(parent)
        self._parent_ref: weakref.ref[QWidget] = weakref.ref(parent)
        self._show_version: bool = show_version
        self._can_minimize: bool = can_minimize
        self._can_maximize: bool = can_maximize
        self._drag_offset: Optional[QPoint] = None
        self._border_overlay: Optional[_WindowBorderOverlay] = None
        self._title_text: str = title
        self._setup_ui(title, parent)
        if bool(parent.windowFlags() & Qt.WindowType.FramelessWindowHint):
            self._border_overlay = _WindowBorderOverlay(parent)
        parent.installEventFilter(self)
        self._settings_conn: Optional[QMetaObject.Connection] = (
            SettingsManager.get().settings_changed.connect(
                self._sync_screenshot_btn_visibility
            )
        )
        self.destroyed.connect(self._on_destroyed)

    @property
    def parent_window(self) -> Optional[QWidget]:
        ref = self.__dict__.get("_parent_ref")
        return ref() if ref is not None else None

    def _setup_ui(self, title: str, parent: QWidget) -> None:
        self.setFixedHeight(32); self.setObjectName("CustomTitleBar")
        
        layout: QHBoxLayout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 0, 0); layout.setSpacing(6)
        self._layout: QHBoxLayout = layout
        
        self.title_label: QLabel = QLabel(title)
        self.title_label.setObjectName("TitleBarText")
        layout.addWidget(self.title_label)
        
        if self._show_version:
            self.version_label: QLabel = QLabel(f"v{get_app_version()}")
            self.version_label.setObjectName("TitleBarVersion")
            layout.addWidget(self.version_label)
        
        layout.addStretch()
        self._action_insert_idx: int = layout.count()

        self.screenshot_btn: QPushButton = QPushButton("")
        self.screenshot_btn.setFixedSize(32, 32)
        self.screenshot_btn.setObjectName("TitleBarBtn")
        self.screenshot_btn.setToolTip(
            "Capture clean screenshot of this window (Right-click for options)"
        )
        apply_button_icon(
            self.screenshot_btn,
            UiIcon.CAMERA,
            size=12,
            color_token="titlebar_btn_color",
        )
        self.screenshot_btn.clicked.connect(self._on_screenshot_clicked)
        self.screenshot_btn.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu
        )
        self.screenshot_btn.customContextMenuRequested.connect(
            self._on_screenshot_context_menu
        )
        self.screenshot_btn.setVisible(
            SettingsManager.get().settings.enable_window_screenshots
        )
        layout.addWidget(self.screenshot_btn)

        self.minimize_btn: Optional[QPushButton] = None
        if self._can_minimize:
            self.minimize_btn = QPushButton("")
            self.minimize_btn.setFixedSize(32, 32)
            self.minimize_btn.setObjectName("TitleBarBtn")
            apply_button_icon(
                self.minimize_btn,
                UiIcon.WIN_MINIMIZE,
                size=12,
                color_token="titlebar_btn_color",
            )
            self.minimize_btn.clicked.connect(parent.showMinimized)
            layout.addWidget(self.minimize_btn)
        
        self.maximize_btn: Optional[QPushButton] = None
        if self._can_maximize:
            self.maximize_btn = QPushButton("")
            self.maximize_btn.setFixedSize(32, 32)
            self.maximize_btn.setObjectName("TitleBarBtn")
            apply_button_icon(
                self.maximize_btn,
                UiIcon.WIN_MAXIMIZE,
                size=12,
                color_token="titlebar_btn_color",
            )
            self.maximize_btn.clicked.connect(self._toggle_maximize)
            layout.addWidget(self.maximize_btn)
        
        self.close_btn: QPushButton = QPushButton("")
        self.close_btn.setFixedSize(32, 32)
        self.close_btn.setObjectName("TitleBarCloseBtn")
        self.close_btn.setToolTip("Close window (Right-click for Shut Down)")
        apply_button_icon(
            self.close_btn,
            UiIcon.WIN_CLOSE,
            size=12,
            color_token="titlebar_btn_color",
        )
        self.close_btn.clicked.connect(parent.close)
        self.close_btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.close_btn.customContextMenuRequested.connect(
            self._on_close_btn_context_menu
        )
        layout.addWidget(self.close_btn)

    def add_action_widget(self, widget: QWidget) -> None:
        """Inserts a custom widget immediately before the window control buttons."""
        self._layout.insertWidget(self._action_insert_idx, widget)
        self._action_insert_idx += 1

    def paintEvent(self, event: QPaintEvent) -> None:
        """Forces the QSS engine to render backgrounds and borders on custom QWidgets."""
        opt = QStyleOption()
        opt.initFrom(self)
        painter = QPainter(self)
        self.style().drawPrimitive(QStyle.PrimitiveElement.PE_Widget, opt, painter, self)

    # --- Window Dragging Logic ---
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            parent: Optional[QWidget] = self.parent_window
            if parent is None:
                return
            topLeft: QPoint = parent.frameGeometry().topLeft()
            self._drag_offset = event.globalPosition().toPoint() - topLeft
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if (
            event.buttons() == Qt.MouseButton.LeftButton and
            self._drag_offset is not None
        ):
            parent: Optional[QWidget] = self.parent_window
            if parent is None:
                return
            if parent.isMaximized():
                # Fetch the exact width the window WILL be when it restores
                normal_width: int = parent.normalGeometry().width()
                
                # Fallback just in case the OS hasn't cached a normal geometry yet
                if normal_width == 0: normal_width = 880
                
                # Calculate the proportional offset using the active maximized width
                max_width: int = parent.width()
                ratio: float = self._drag_offset.x() / max_width
                new_offset_x = int(normal_width * ratio)
                
                # Update the offset BEFORE restoring the window
                self._drag_offset = QPoint(new_offset_x, self._drag_offset.y())
                
                # Restore the window
                parent.showNormal()
                if self.maximize_btn is not None:
                    apply_button_icon(
                        self.maximize_btn,
                        UiIcon.WIN_MAXIMIZE,
                        size=12,
                        color_token="titlebar_btn_color",
                    )

            # Move the window
            parent.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = None
            event.accept()
    
    # --- Other Window Events ---
    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._can_maximize:
            self._toggle_maximize()
            event.accept()
    
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        parent: Optional[QWidget] = self.parent_window
        if parent is not None and watched is parent:
            event_type: QEvent.Type = event.type()
            if event_type == QEvent.Type.WindowStateChange:
                self.sync_maximize_icon()
            if event_type in (
                QEvent.Type.Resize,
                QEvent.Type.Show,
                QEvent.Type.WindowStateChange,
                QEvent.Type.PaletteChange,
                QEvent.Type.StyleChange,
            ):
                overlay = self.__dict__.get("_border_overlay")
                if overlay is not None and isValid(overlay):
                    overlay.sync_to_parent()
        return super().eventFilter(watched, event)

    def sync_maximize_icon(self) -> None:
        parent: Optional[QWidget] = self.parent_window
        if parent is None or self.maximize_btn is None:
            return
        icon_name: UiIcon = (
            UiIcon.WIN_RESTORE
            if parent.isMaximized()
            else UiIcon.WIN_MAXIMIZE
        )
        apply_button_icon(
            self.maximize_btn,
            icon_name,
            size=12,
            color_token="titlebar_btn_color",
        )

    def _on_destroyed(self) -> None:
        conn = self._settings_conn
        if conn is not None:
            self._settings_conn = None
            QObject.disconnect(conn)

    def _sync_screenshot_btn_visibility(self) -> None:
        if not isValid(self) or not isValid(self.screenshot_btn):
            return
        self.screenshot_btn.setVisible(
            SettingsManager.get().settings.enable_window_screenshots
        )

    def _capture_screenshot(self, mode: Optional[str] = None) -> None:
        parent: Optional[QWidget] = self.parent_window
        if parent is None or not isValid(parent):
            return
        effective_mode: str = (
            mode if mode is not None
            else SettingsManager.get().settings.screenshot_save_mode
        )
        result = capture_window_screenshot(
            parent,
            mode=effective_mode,
            hide_widgets=(self.screenshot_btn,),
            title_hint=self._title_text,
        )
        if result.cancelled:
            return
        if result.success and isValid(self) and isValid(self.screenshot_btn):
            apply_button_icon(
                self.screenshot_btn,
                UiIcon.CHECK,
                size=12,
                color_token="success_icon",
            )
            QTimer.singleShot(1400, self._restore_camera_icon)
        if isValid(self) and isValid(self.screenshot_btn):
            CustomToolTipManager.get().show_tip(
                self.screenshot_btn,
                result.message,
                self.screenshot_btn.mapToGlobal(
                    QPoint(0, self.screenshot_btn.height())
                ),
            )

    def _restore_camera_icon(self) -> None:
        if not isValid(self) or not isValid(self.screenshot_btn):
            return
        apply_button_icon(
            self.screenshot_btn,
            UiIcon.CAMERA,
            size=12,
            color_token="titlebar_btn_color",
        )

    def _on_close_btn_context_menu(self, pos: QPoint) -> None:
        menu = QMenu(self)
        close_act: QAction = menu.addAction(
            get_themed_icon(UiIcon.WIN_CLOSE, size=14), "Close Window"
        )
        menu.addSeparator()
        shutdown_act: QAction = menu.addAction(
            get_themed_icon(
                UiIcon.POWER,
                size=14,
                color=get_active_palette().danger_icon,
            ),
            "Shut Down PyToNingans...",
        )

        chosen: Optional[QAction] = menu.exec(self.close_btn.mapToGlobal(pos))
        if chosen is None:
            return
        parent: Optional[QWidget] = self.parent_window
        if chosen == close_act:
            if parent is not None and isValid(parent):
                parent.close()
        elif chosen == shutdown_act:
            anchor: QWidget = (
                parent if (parent is not None and isValid(parent)) else self
            )
            reply: QMessageBox.StandardButton = QMessageBox.question(
                anchor,
                "Shut Down PyToNingans",
                "Shut down PyToNingans completely and close all windows?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.Yes:
                request_application_quit()

    def _on_screenshot_clicked(self) -> None:
        self._capture_screenshot()

    def _on_screenshot_context_menu(self, pos: QPoint) -> None:
        menu = QMenu(self)
        now_act: QAction = menu.addAction("Capture Now")
        delay_act: QAction = menu.addAction("Capture in 3 Seconds")
        save_as_act: QAction = menu.addAction("Save As...")
        copy_act: QAction = menu.addAction("Copy to Clipboard")
        menu.addSeparator()
        open_dir_act: QAction = menu.addAction("Open Screenshots Folder")

        chosen: Optional[QAction] = menu.exec(self.screenshot_btn.mapToGlobal(pos))
        if chosen is None:
            return
        if chosen == now_act:
            self._capture_screenshot()
        elif chosen == delay_act:
            QTimer.singleShot(3000, self._capture_screenshot)
        elif chosen == save_as_act:
            self._capture_screenshot(ScreenshotSaveMode.ASK_SAVE_AS)
        elif chosen == copy_act:
            self._capture_screenshot(ScreenshotSaveMode.COPY_ONLY)
        elif chosen == open_dir_act:
            QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(get_screenshots_directory()))
            )

    def refresh_theme(self) -> None:
        """Updates window border overlay and control button icons for active theme."""
        overlay = self.__dict__.get("_border_overlay")
        if overlay is not None and isValid(overlay):
            overlay.sync_to_parent()
        if isValid(self.screenshot_btn):
            apply_button_icon(
                self.screenshot_btn,
                UiIcon.CAMERA,
                size=12,
                color_token="titlebar_btn_color",
            )
        if self.minimize_btn is not None:
            apply_button_icon(
                self.minimize_btn,
                UiIcon.WIN_MINIMIZE,
                size=12,
                color_token="titlebar_btn_color",
            )
        self.sync_maximize_icon()
        apply_button_icon(
            self.close_btn,
            UiIcon.WIN_CLOSE,
            size=12,
            color_token="titlebar_btn_color",
        )

    def _toggle_maximize(self) -> None:
        # Get the top-level parent widget
        window: QWidget = self.window()
        if window.isMaximized():
            window.showNormal()
        else:
            window.showMaximized()
        self.sync_maximize_icon()
