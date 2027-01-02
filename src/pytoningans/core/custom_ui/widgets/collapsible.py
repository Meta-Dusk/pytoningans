"""Expandable/collapsible section container delegating `IUIContainer` calls to its body."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Sequence

from PySide6.QtWidgets import QPushButton, QVBoxLayout, QWidget

from ...api.ui import SwatchStyle
from .base import CustomUIWidget
from .container import CustomUIContainer, CustomUIGrid
from .helpers import _escape_qt_text

if TYPE_CHECKING:
    from PySide6.QtWidgets import QLayout
    from pytoningans.core.api.ui import (
        OptionalBoolCallback,
        OptionalFloatCallback,
        OptionalIntCallback,
        OptionalStrCallback,
        OptionalVoidCallback,
    )
    from .controls import (
        CustomUIButton,
        CustomUICheckbox,
        CustomUIDropdown,
        CustomUILabel,
        CustomUINumberInput,
        CustomUIProgressBar,
        CustomUISlider,
        CustomUITextInput,
    )
    from .swatch_button import CustomUISwatchButton

__all__ = ["CustomUICollapsibleSection"]


class CustomUICollapsibleSection(CustomUIWidget):
    """Expandable header + body container delegating `IUIContainer` calls to its body."""

    def __init__(
        self,
        parent: Optional[QWidget],
        *,
        title: str,
        collapsed: bool = False,
        spacing: int = 6,
        default_word_wrap: bool = True,
        owner_layout: Optional[QLayout] = None,
    ) -> None:
        wrapper = QWidget(parent)
        outer = QVBoxLayout(wrapper)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(4)

        self._title: str = str(title)
        self._collapsed: bool = bool(collapsed)

        header = QPushButton(wrapper)
        header.setStyleSheet(
            "QPushButton {"
            " background-color: rgba(255, 255, 255, 14);"
            " border: 1px solid rgba(255, 255, 255, 28);"
            " border-radius: 5px;"
            " padding: 5px 8px;"
            " text-align: left;"
            " font-weight: bold;"
            " font-size: 11px;"
            "}"
            "QPushButton:hover {"
            " background-color: rgba(255, 255, 255, 24);"
            " border: 1px solid rgba(148, 163, 184, 90);"
            "}"
        )
        header.clicked.connect(lambda _checked=False: self.set_collapsed(not self._collapsed))
        self._header: QPushButton = header
        outer.addWidget(header)

        self._body = CustomUIContainer(
            wrapper,
            orientation="vertical",
            spacing=spacing,
            margins=(6, 2, 2, 4),
            default_word_wrap=default_word_wrap,
        )
        outer.addWidget(self._body.widget)
        super().__init__(wrapper, owner_layout)
        self._sync_header()

    def _sync_header(self) -> None:
        prefix: str = "▸ " if self._collapsed else "▾ "
        self._header.setText(_escape_qt_text(f"{prefix}{self._title}"))
        self._body.widget.setVisible(not self._collapsed)

    def is_collapsed(self) -> bool:
        return self._collapsed

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = bool(collapsed)
        self._sync_header()

    def set_title(self, title: str) -> None:
        self._title = str(title)
        self._sync_header()

    def add_label(
        self,
        text: str,
        *,
        bold: bool = False,
        color: Optional[str] = None,
        font_size: Optional[int] = None,
        wrap: Optional[bool] = None,
    ) -> CustomUILabel:
        return self._body.add_label(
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
        return self._body.add_button(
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
        return self._body.add_swatch_button(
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
        return self._body.add_checkbox(label, checked, on_change, tooltip=tooltip)

    def add_slider(
        self,
        min_val: int = 0,
        max_val: int = 100,
        value: int = 0,
        on_change: OptionalIntCallback = None,
        *,
        label: str = "",
    ) -> CustomUISlider:
        return self._body.add_slider(min_val, max_val, value, on_change, label=label)

    def add_progress_bar(
        self,
        value: int = 0,
        max_val: int = 100,
        *,
        text_format: str = "%p%",
    ) -> CustomUIProgressBar:
        return self._body.add_progress_bar(value, max_val, text_format=text_format)

    def add_text_input(
        self,
        placeholder: str = "",
        value: str = "",
        on_change: OptionalStrCallback = None,
    ) -> CustomUITextInput:
        return self._body.add_text_input(placeholder, value, on_change)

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
        return self._body.add_number_input(
            min_val, max_val, value, step=step, decimals=decimals, on_change=on_change
        )

    def add_dropdown(
        self,
        options: Sequence[str],
        selected: Optional[str] = None,
        on_change: OptionalStrCallback = None,
    ) -> CustomUIDropdown:
        return self._body.add_dropdown(options, selected, on_change)

    def add_separator(self) -> CustomUIWidget:
        return self._body.add_separator()

    def add_row(self, *, spacing: int = 8) -> CustomUIContainer:
        return self._body.add_row(spacing=spacing)

    def add_column(self, *, spacing: int = 6) -> CustomUIContainer:
        return self._body.add_column(spacing=spacing)

    def add_grid(self, *, columns: int = 3, spacing: int = 6) -> CustomUIGrid:
        return self._body.add_grid(columns=columns, spacing=spacing)

    def add_collapsible_section(
        self,
        title: str,
        *,
        collapsed: bool = False,
        spacing: int = 6,
    ) -> CustomUICollapsibleSection:
        return self._body.add_collapsible_section(
            title, collapsed=collapsed, spacing=spacing
        )

    def clear(self) -> None:
        self._body.clear()
