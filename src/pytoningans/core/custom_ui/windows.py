"""Floating themed tool windows and anchored HUD overlays for mods."""
from __future__ import annotations

from typing import TYPE_CHECKING, Callable, Optional, Sequence

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QCloseEvent, QGuiApplication, QMouseEvent, QResizeEvent
from PySide6.QtWidgets import QFrame, QLayout, QScrollArea, QVBoxLayout, QWidget

from ..api import HUDAnchor, SwatchStyle
from ...ui.mod_editor.components import CustomSizeGrip

if TYPE_CHECKING:
    from pytoningans.core.api.ui import (
        OptionalBoolCallback,
        OptionalFloatCallback,
        OptionalIntCallback,
        OptionalStrCallback,
        OptionalVoidCallback,
    )
from pytoningans.ui.title_bar import CustomTitleBar
from .widgets import (
    CustomUIButton,
    CustomUICheckbox,
    CustomUICollapsibleSection,
    CustomUIContainer,
    CustomUIDropdown,
    CustomUIGrid,
    CustomUILabel,
    CustomUINumberInput,
    CustomUIProgressBar,
    CustomUISlider,
    CustomUISwatchButton,
    CustomUITextInput,
    CustomUIWidget,
    _safe_call,
)

type OptionalOnDestroyCallable = Optional[Callable[[CustomModWindow], None]]
type OptionalOnHUDDestroyCallable = Optional[Callable[[CustomModHUD], None]]


class _ContainerDelegationMixin:
    """Delegates `IUIContainer` builder calls to `self._container`."""

    _container: CustomUIContainer

    def add_label(
        self,
        text: str,
        *,
        bold: bool = False,
        color: Optional[str] = None,
        font_size: Optional[int] = None,
        wrap: Optional[bool] = None,
    ) -> CustomUILabel:
        return self._container.add_label(
            text, bold=bold, color=color, font_size=font_size, wrap=wrap
        )

    def add_button(
        self,
        text: str,
        on_click: OptionalVoidCallback = None,
        *,
        variant: str = "default",
        tooltip: str = "",
        selected: bool = False,
    ) -> CustomUIButton:
        return self._container.add_button(
            text, on_click, variant=variant, tooltip=tooltip, selected=selected
        )

    def add_swatch_button(
        self,
        text: str,
        color: str,
        on_click: OptionalVoidCallback = None,
        *,
        highlight_color: Optional[str] = None,
        core_color: Optional[str] = None,
        style: SwatchStyle | str = SwatchStyle.LIQUID,
        subtitle: str = "",
        selected: bool = False,
        tooltip: str = "",
    ) -> CustomUISwatchButton:
        return self._container.add_swatch_button(
            text, color, on_click,
            highlight_color=highlight_color,
            core_color=core_color,
            style=style,
            subtitle=subtitle,
            selected=selected,
            tooltip=tooltip,
        )

    def add_checkbox(
        self,
        label: str,
        checked: bool = False,
        on_change: OptionalBoolCallback = None,
        *,
        tooltip: str = "",
    ) -> CustomUICheckbox:
        return self._container.add_checkbox(label, checked, on_change, tooltip=tooltip)

    def add_slider(
        self,
        min_val: int = 0,
        max_val: int = 100,
        value: int = 0,
        on_change: OptionalIntCallback = None,
        *,
        label: str = "",
    ) -> CustomUISlider:
        return self._container.add_slider(min_val, max_val, value, on_change, label=label)

    def add_progress_bar(
        self,
        value: int = 0,
        max_val: int = 100,
        *,
        text_format: str = "%p%",
    ) -> CustomUIProgressBar:
        return self._container.add_progress_bar(value, max_val, text_format=text_format)

    def add_text_input(
        self,
        placeholder: str = "",
        value: str = "",
        on_change: OptionalStrCallback = None,
    ) -> CustomUITextInput:
        return self._container.add_text_input(placeholder, value, on_change)

    def add_number_input(
        self,
        min_val: float = 0.0,
        max_val: float = 100.0,
        value: float = 0.0,
        *,
        step: float = 1.0,
        decimals: int = 0,
        on_change: OptionalFloatCallback = None,
    ) -> CustomUINumberInput:
        return self._container.add_number_input(
            min_val, max_val, value, step=step, decimals=decimals, on_change=on_change
        )

    def add_dropdown(
        self,
        options: Sequence[str],
        selected: Optional[str] = None,
        on_change: OptionalStrCallback = None,
    ) -> CustomUIDropdown:
        return self._container.add_dropdown(options, selected, on_change)

    def add_separator(self) -> CustomUIWidget:
        return self._container.add_separator()

    def add_row(self, *, spacing: int = 8) -> CustomUIContainer:
        return self._container.add_row(spacing=spacing)

    def add_column(self, *, spacing: int = 6) -> CustomUIContainer:
        return self._container.add_column(spacing=spacing)

    def add_grid(self, *, columns: int = 3, spacing: int = 6) -> CustomUIGrid:
        return self._container.add_grid(columns=columns, spacing=spacing)

    def add_collapsible_section(
        self,
        title: str,
        *,
        collapsed: bool = False,
        spacing: int = 6,
    ) -> CustomUICollapsibleSection:
        return self._container.add_collapsible_section(
            title, collapsed=collapsed, spacing=spacing
        )

    def clear(self) -> None:
        self._container.clear()


class CustomModWindow(_ContainerDelegationMixin, QWidget):
    """Frameless themed tool window created by a mod or modpack
    via `world.ui.create_window()`.
    """

    def __init__(
        self,
        title: str,
        *,
        width: int = 340,
        height: int = 240,
        always_on_top: bool = False,
        on_close: OptionalVoidCallback = None,
        on_destroy_notify: OptionalOnDestroyCallable = None,
    ) -> None:
        super().__init__(None)
        self._on_close_cb: OptionalVoidCallback = on_close
        self._on_destroy_notify: OptionalOnDestroyCallable = on_destroy_notify
        self._closed: bool = False

        flags: Qt.WindowType = (
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window
        )
        if always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setWindowTitle(str(title))
        init_w: int = max(180, int(width))
        init_h: int = max(100, int(height))
        self.resize(init_w, init_h)
        self.setMinimumSize(min(280, init_w), min(180, init_h))

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self.title_bar = CustomTitleBar(
            self, str(title), can_minimize=True, can_maximize=True
        )
        root_layout.addWidget(self.title_bar)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        self._container = CustomUIContainer(
            scroll, spacing=8, margins=(12, 10, 12, 18)
        )
        wrapper = QWidget(scroll)
        wrapper_layout = QVBoxLayout(wrapper)
        wrapper_layout.setContentsMargins(0, 0, 0, 0)
        wrapper_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        wrapper_layout.addWidget(self._container.widget)
        scroll.setWidget(wrapper)
        root_layout.addWidget(scroll, stretch=1)

        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)
        self._position_grip()

    def _position_grip(self) -> None:
        self.grip.move(
            self.width() - self.grip.width() - 2,
            self.height() - self.grip.height() - 2,
        )
        self.grip.raise_()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._position_grip()

    def set_title(self, title: str) -> None:
        text = str(title)
        self.setWindowTitle(text)
        self.title_bar.title_label.setText(text)

    def move_to(self, x: int, y: int) -> None:
        self.move(int(x), int(y))

    def resize_to(self, width: int, height: int) -> None:
        self.resize(max(180, int(width)), max(100, int(height)))

    def set_on_close(self, callback: OptionalVoidCallback) -> None:
        self._on_close_cb = callback

    def show(self) -> None:
        self._container.layout.activate()
        layout = self.layout()
        if layout is not None:
            layout.activate()
        self._position_grip()
        super().show()

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._closed:
            self._closed = True
            _safe_call(self._on_close_cb)
            if self._on_destroy_notify is not None:
                self._on_destroy_notify(self)
        super().closeEvent(event)


class CustomModHUD(_ContainerDelegationMixin, QWidget):
    """
    Lightweight floating HUD overlay pinned to a screen anchor
    (e.g. score/affection counter).
    """

    def __init__(
        self,
        *,
        anchor: HUDAnchor | str = HUDAnchor.TOP_LEFT,
        margin_x: int = 16,
        margin_y: int = 16,
        draggable: bool = True,
        click_through: bool = False,
        on_destroy_notify: OptionalOnHUDDestroyCallable = None,
    ) -> None:
        super().__init__(None)
        self._anchor: str = str(anchor)
        self._margin_x: int = int(margin_x)
        self._margin_y: int = int(margin_y)
        self._draggable: bool = bool(draggable)
        self._click_through: bool = bool(click_through)
        self._has_manual_pos: bool = False
        self._drag_offset: Optional[QPoint] = None
        self._on_destroy_notify: OptionalOnHUDDestroyCallable = on_destroy_notify
        self._closed: bool = False

        flags: Qt.WindowType = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        if self._click_through:
            flags |= Qt.WindowType.WindowTransparentForInput
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)

        self.frame = QFrame(self)
        self.frame.setObjectName("CustomHUDFrame")
        frame_layout = QVBoxLayout(self.frame)
        frame_layout.setContentsMargins(10, 8, 10, 8)
        frame_layout.setSpacing(4)

        self._container = CustomUIContainer(
            self.frame, spacing=4, default_word_wrap=False
        )
        frame_layout.addWidget(self._container.widget)
        outer.addWidget(self.frame)

    def set_anchor(
        self, anchor: HUDAnchor | str, *,
        margin_x: int = 16, margin_y: int = 16
    ) -> None:
        self._anchor = str(anchor)
        self._margin_x = int(margin_x)
        self._margin_y = int(margin_y)
        self._has_manual_pos = False
        self._reposition()

    def set_pos(self, x: int, y: int) -> None:
        self._has_manual_pos = True
        self.move(int(x), int(y))

    def set_draggable(self, draggable: bool) -> None:
        self._draggable = bool(draggable)

    def set_click_through(self, enabled: bool) -> None:
        self._click_through = bool(enabled)
        was_visible: bool = self.isVisible()
        self.setWindowFlag(
            Qt.WindowType.WindowTransparentForInput,
            self._click_through
        )
        if was_visible:
            self.show()

    def adjust_size(self) -> None:
        self._container.layout.activate()
        frame_layout: Optional[QLayout] = self.frame.layout()
        if frame_layout is not None:
            frame_layout.activate()
        outer_layout: Optional[QLayout] = self.layout()
        if outer_layout is not None:
            outer_layout.activate()
        self.adjustSize()

    def _reposition(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        self.adjust_size()
        avail = screen.availableGeometry()
        w: int = max(self.width(), self.sizeHint().width())
        h: int = max(self.height(), self.sizeHint().height())
        x: int
        y: int
        
        match self._anchor:
            case HUDAnchor.TOP_RIGHT | "top_right":
                x = avail.right() - w - self._margin_x
                y = avail.top() + self._margin_y
            case HUDAnchor.BOTTOM_LEFT | "bottom_left":
                x = avail.left() + self._margin_x
                y = avail.bottom() - h - self._margin_y
            case HUDAnchor.BOTTOM_RIGHT | "bottom_right":
                x = avail.right() - w - self._margin_x
                y = avail.bottom() - h - self._margin_y
            case HUDAnchor.TOP_CENTER | "top_center":
                x = avail.center().x() - w // 2
                y = avail.top() + self._margin_y
            case HUDAnchor.BOTTOM_CENTER | "bottom_center":
                x = avail.center().x() - w // 2
                y = avail.bottom() - h - self._margin_y
            case _:
                x = avail.left() + self._margin_x
                y = avail.top() + self._margin_y
        self.move(x, y)

    def show(self) -> None:
        self.adjust_size()
        if not self._has_manual_pos:
            self._reposition()
        super().show()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._draggable and event.button() == Qt.MouseButton.LeftButton:
            self._has_manual_pos = True
            self._drag_offset = (
                event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            )
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if (
            self._draggable and
            self._drag_offset is not None and
            (event.buttons() & Qt.MouseButton.LeftButton)
        ):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None:
            self._drag_offset = None
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._closed:
            self._closed = True
            if self._on_destroy_notify is not None:
                self._on_destroy_notify(self)
        super().closeEvent(event)
