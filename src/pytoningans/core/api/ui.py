"""
PyToNingans Modding API - Custom UI Protocols and Types
=======================================================
Qt-free interfaces for building themed floating windows, lightweight HUD overlays,
and Mod Settings / Modpack action panels directly from `behavior.py` or `pack.py`.
"""
from __future__ import annotations

from enum import StrEnum, unique
from typing import Any, Callable, Optional, Protocol, Sequence, runtime_checkable

type OptionalVoidCallback = Optional[Callable[[], Any]]
type OptionalBoolCallback = Optional[Callable[[bool], Any]]
type OptionalIntCallback = Optional[Callable[[int], Any]]
type OptionalStrCallback = Optional[Callable[[str], Any]]
type OptionalFloatCallback = Optional[Callable[[float], Any]]
type UIPanelBuilder = Callable[[IUIContainer], Any]


@unique
class HUDAnchor(StrEnum):
    """Screen-corner or edge anchor for lightweight HUD overlays."""
    TOP_LEFT = "top_left"
    TOP_RIGHT = "top_right"
    BOTTOM_LEFT = "bottom_left"
    BOTTOM_RIGHT = "bottom_right"
    TOP_CENTER = "top_center"
    BOTTOM_CENTER = "bottom_center"


@unique
class SwatchStyle(StrEnum):
    """Procedural icon style rendered on `IUISwatchButton` tiles."""
    LIQUID = "liquid"
    POWDER = "powder"
    SOLID = "solid"
    GAS = "gas"
    DOT = "dot"


@runtime_checkable
class IUIWidget(Protocol):
    """Base handle returned by every Custom UI builder method."""

    def set_visible(self, visible: bool) -> None:
        ...

    def is_visible(self) -> bool:
        ...

    def set_enabled(self, enabled: bool) -> None:
        ...

    def set_tooltip(self, tooltip: str) -> None:
        ...

    def remove(self) -> None:
        ...


@runtime_checkable
class IUILabel(IUIWidget, Protocol):
    def get_text(self) -> str:
        ...

    def set_text(self, text: str) -> None:
        ...


@runtime_checkable
class IUIButton(IUIWidget, Protocol):
    def get_text(self) -> str:
        ...

    def set_text(self, text: str) -> None:
        ...

    def is_selected(self) -> bool:
        ...

    def set_selected(self, selected: bool) -> None:
        ...


@runtime_checkable
class IUISwatchButton(IUIWidget, Protocol):
    def get_text(self) -> str:
        ...

    def set_text(self, text: str) -> None:
        ...

    def is_selected(self) -> bool:
        ...

    def set_selected(self, selected: bool) -> None:
        ...

    def set_colors(
        self,
        color: str,
        *,
        highlight_color: Optional[str] = None,
        core_color: Optional[str] = None,
    ) -> None:
        ...


@runtime_checkable
class IUICheckbox(IUIWidget, Protocol):
    def is_checked(self) -> bool:
        ...

    def set_checked(self, checked: bool) -> None:
        ...


@runtime_checkable
class IUISlider(IUIWidget, Protocol):
    def get_value(self) -> int:
        ...

    def set_value(self, value: int) -> None:
        ...


@runtime_checkable
class IUIProgressBar(IUIWidget, Protocol):
    def get_value(self) -> int:
        ...

    def set_value(self, value: int) -> None:
        ...

    def set_max(self, max_val: int) -> None:
        ...


@runtime_checkable
class IUITextInput(IUIWidget, Protocol):
    def get_value(self) -> str:
        ...

    def set_value(self, value: str) -> None:
        ...


@runtime_checkable
class IUINumberInput(IUIWidget, Protocol):
    def get_value(self) -> float:
        ...

    def set_value(self, value: float) -> None:
        ...


@runtime_checkable
class IUIDropdown(IUIWidget, Protocol):
    def get_value(self) -> str:
        ...

    def set_value(self, value: str) -> None:
        ...

    def set_options(self, options: Sequence[str], selected: Optional[str] = None) -> None:
        ...


@runtime_checkable
class IUIContainer(Protocol):
    """Composable layout container exposing widget builder methods."""

    def add_label(
        self,
        text: str,
        *,
        bold: bool = False,
        color: Optional[str] = None,
        font_size: Optional[int] = None,
        wrap: Optional[bool] = None,
    ) -> IUILabel:
        ...

    def add_button(
        self,
        text: str,
        on_click: OptionalVoidCallback = None,
        *,
        variant: str = "default",
        tooltip: str = "",
        selected: bool = False,
    ) -> IUIButton:
        ...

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
    ) -> IUISwatchButton:
        ...

    def add_checkbox(
        self,
        label: str,
        checked: bool = False,
        on_change: OptionalBoolCallback = None,
        *,
        tooltip: str = "",
    ) -> IUICheckbox:
        ...

    def add_slider(
        self,
        min_val: int = 0,
        max_val: int = 100,
        value: int = 0,
        on_change: OptionalIntCallback = None,
        *,
        label: str = "",
    ) -> IUISlider:
        ...

    def add_progress_bar(
        self,
        value: int = 0,
        max_val: int = 100,
        *,
        text_format: str = "%p%",
    ) -> IUIProgressBar:
        ...

    def add_text_input(
        self,
        placeholder: str = "",
        value: str = "",
        on_change: OptionalStrCallback = None,
    ) -> IUITextInput:
        ...

    def add_number_input(
        self,
        min_val: float = 0.0,
        max_val: float = 100.0,
        value: float = 0.0,
        *,
        step: float = 1.0,
        decimals: int = 0,
        on_change: OptionalFloatCallback = None,
    ) -> IUINumberInput:
        ...

    def add_dropdown(
        self,
        options: Sequence[str],
        selected: Optional[str] = None,
        on_change: OptionalStrCallback = None,
    ) -> IUIDropdown:
        ...

    def add_separator(self) -> IUIWidget:
        ...

    def add_row(self, *, spacing: int = 8) -> IUIContainer:
        ...

    def add_column(self, *, spacing: int = 6) -> IUIContainer:
        ...

    def add_grid(self, *, columns: int = 3, spacing: int = 6) -> IUIContainer:
        ...

    def add_collapsible_section(
        self,
        title: str,
        *,
        collapsed: bool = False,
        spacing: int = 6,
    ) -> IUICollapsibleSection:
        ...

    def clear(self) -> None:
        ...


@runtime_checkable
class IUICollapsibleSection(IUIContainer, Protocol):
    """Expandable/collapsible section delegating builder calls to its body."""

    def is_collapsed(self) -> bool:
        ...

    def set_collapsed(self, collapsed: bool) -> None:
        ...

    def set_title(self, title: str) -> None:
        ...


@runtime_checkable
class ICustomWindow(IUIContainer, Protocol):
    """Floating themed tool window created by a mod or modpack."""

    def show(self) -> None:
        ...

    def hide(self) -> None:
        ...

    def close(self) -> None:
        ...

    def set_title(self, title: str) -> None:
        ...

    def move_to(self, x: int, y: int) -> None:
        ...

    def resize_to(self, width: int, height: int) -> None:
        ...

    def set_on_close(self, callback: OptionalVoidCallback) -> None:
        ...


@runtime_checkable
class ICustomHUD(IUIContainer, Protocol):
    """Lightweight floating HUD overlay pinned to a screen anchor."""

    def show(self) -> None:
        ...

    def hide(self) -> None:
        ...

    def close(self) -> None:
        ...

    def set_anchor(
        self, anchor: HUDAnchor | str, *, margin_x: int = 16, margin_y: int = 16
    ) -> None:
        ...

    def set_pos(self, x: int, y: int) -> None:
        ...

    def set_draggable(self, draggable: bool) -> None:
        ...

    def set_click_through(self, enabled: bool) -> None:
        ...

    def adjust_size(self) -> None:
        ...

    def width(self) -> int:
        ...

    def height(self) -> int:
        ...


@runtime_checkable
class IUIManager(Protocol):
    """Manager exposed as `world.ui` for creating mod windows, HUDs,
    and settings panels.
    """

    def create_window(
        self,
        title: str,
        *,
        width: int = 340,
        height: int = 240,
        always_on_top: bool = False,
        owner: Optional[Any] = None,
        on_close: OptionalVoidCallback = None,
    ) -> ICustomWindow:
        ...

    def create_hud(
        self,
        *,
        anchor: HUDAnchor | str = HUDAnchor.TOP_LEFT,
        margin_x: int = 16,
        margin_y: int = 16,
        draggable: bool = True,
        click_through: bool = False,
        owner: Optional[Any] = None,
    ) -> ICustomHUD:
        ...

    def register_mod_panel(
        self,
        mod_id: str,
        title: str,
        builder: UIPanelBuilder,
        *,
        owner: Optional[Any] = None,
    ) -> None:
        ...

    def unregister_mod_panel(self, mod_id: str) -> None:
        ...

    def close_owned(self, owner: Any) -> None:
        ...

    def close_all(self) -> None:
        ...
