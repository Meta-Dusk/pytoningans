from __future__ import annotations

from typing import Optional, TYPE_CHECKING
import weakref

from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QLabel, QPushButton, QStyle, QStyleOption
)
from PySide6.QtCore import Qt, QPoint, QEvent, QObject
from PySide6.QtGui import QPainter

from ..utils import get_app_version
from .theme import UiIcon, apply_button_icon, get_active_palette

if TYPE_CHECKING:
    from PySide6.QtGui import QMouseEvent, QPaintEvent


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
        self._setup_ui(title, parent)
        parent.installEventFilter(self)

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
        
        icon_color: str = get_active_palette().titlebar_btn_color
        self.minimize_btn: Optional[QPushButton] = None
        if self._can_minimize:
            self.minimize_btn = QPushButton("")
            self.minimize_btn.setFixedSize(32, 32)
            self.minimize_btn.setObjectName("TitleBarBtn")
            apply_button_icon(
                self.minimize_btn,
                UiIcon.WIN_MINIMIZE,
                size=12,
                color=icon_color,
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
                color=icon_color,
            )
            self.maximize_btn.clicked.connect(self._toggle_maximize)
            layout.addWidget(self.maximize_btn)
        
        self.close_btn: QPushButton = QPushButton("")
        self.close_btn.setFixedSize(32, 32)
        self.close_btn.setObjectName("TitleBarCloseBtn")
        apply_button_icon(self.close_btn, UiIcon.WIN_CLOSE, size=12, color=icon_color)
        self.close_btn.clicked.connect(parent.close)
        layout.addWidget(self.close_btn)

    def add_action_widget(self, widget: QWidget) -> None:
        """Inserts a custom widget immediately before the window control buttons."""
        self._layout.insertWidget(self._action_insert_idx, widget)
        self._action_insert_idx += 1

    def paintEvent(self, _: QPaintEvent) -> None:
        """Forces the QSS engine to render backgrounds and borders on custom QWidgets."""
        opt = QStyleOption()
        opt.initFrom(self)
        painter = QPainter(self)
        self.style().drawPrimitive(QStyle.PrimitiveElement.PE_Widget, opt, painter, self)

    # --- Window Dragging Logic ---
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            parent = self.parent_window
            if parent is None:
                return
            topLeft: QPoint = parent.frameGeometry().topLeft()
            self._drag_offset = event.globalPosition().toPoint() - topLeft
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if event.buttons() == Qt.MouseButton.LeftButton and self._drag_offset is not None:
            parent = self.parent_window
            if parent is None:
                return
            if parent.isMaximized():
                # Fetch the exact width the window WILL be when it restores
                normal_width = parent.normalGeometry().width()
                
                # Fallback just in case the OS hasn't cached a normal geometry yet
                if normal_width == 0: normal_width = 880
                
                # Calculate the proportional offset using the active maximized width
                max_width = parent.width()
                ratio = self._drag_offset.x() / max_width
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
                        color=get_active_palette().titlebar_btn_color,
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
        if event.type() == QEvent.Type.WindowStateChange:
            parent = self.parent_window
            if parent is not None and watched is parent:
                self.sync_maximize_icon()
        return super().eventFilter(watched, event)

    def sync_maximize_icon(self) -> None:
        parent = self.parent_window
        if parent is None or self.maximize_btn is None:
            return
        icon_name = (
            UiIcon.WIN_RESTORE
            if parent.isMaximized()
            else UiIcon.WIN_MAXIMIZE
        )
        apply_button_icon(
            self.maximize_btn,
            icon_name,
            size=12,
            color=get_active_palette().titlebar_btn_color,
        )

    def _toggle_maximize(self) -> None:
        # Get the top-level parent widget
        window: QWidget = self.window()
        if window.isMaximized():
            window.showNormal()
        else:
            window.showMaximized()
        self.sync_maximize_icon()
