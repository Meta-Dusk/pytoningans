"""Compact visual swatch tile button with procedural phase icon."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QSize
from PySide6.QtGui import QColor

from ...api.ui import SwatchStyle
from .base import CustomUIWidget
from .helpers import _build_swatch_icon, _escape_qt_text

if TYPE_CHECKING:
    from PySide6.QtWidgets import QLayout, QPushButton

__all__ = ["CustomUISwatchButton"]


class CustomUISwatchButton(CustomUIWidget):
    """Compact visual tile button with painted phase icon and accent selection border."""

    def __init__(
        self,
        button: QPushButton,
        *,
        color: str,
        highlight_color: Optional[str] = None,
        core_color: Optional[str] = None,
        style: SwatchStyle = SwatchStyle.LIQUID,
        raw_text: str = "",
        subtitle: str = "",
        selected: bool = False,
        owner_layout: Optional[QLayout] = None,
    ) -> None:
        super().__init__(button, owner_layout)
        self._button: QPushButton = button
        self._color: str = color
        self._highlight_color: Optional[str] = highlight_color
        self._core_color: Optional[str] = core_color
        self._swatch_style: SwatchStyle = style
        self._raw_text: str = raw_text
        self._subtitle: str = subtitle
        self._selected: bool = bool(selected)
        self._apply_visuals()

    def _apply_visuals(self) -> None:
        accent = QColor(self._color)
        hi = (
            QColor(self._highlight_color)
            if self._highlight_color
            else accent.lighter(135)
        )
        self._button.setIcon(
            _build_swatch_icon(
                self._color, self._highlight_color,
                self._core_color, self._swatch_style
            )
        )
        self._button.setIconSize(QSize(20, 20))
        label: str = (
            f"{self._raw_text}\n{self._subtitle}" if self._subtitle else self._raw_text
        )
        self._button.setText(_escape_qt_text(label))
        if self._selected:
            bg: str = f"rgba({accent.red()}, {accent.green()}, {accent.blue()}, 56)"
            border: str = hi.name()
            self._button.setStyleSheet(
                f"QPushButton {{"
                f" background-color: {bg};"
                f" border: 2px solid {border};"
                f" border-radius: 6px;"
                f" padding: 5px 6px;"
                f" text-align: left;"
                f" font-weight: bold;"
                f" font-size: 11px;"
                f"}}"
                f"QPushButton:hover {{"
                f" background-color: rgba({accent.red()}, {accent.green()}, {accent.blue()}, 78);"
                f" border: 2px solid {border};"
                f"}}"
            )
            return
        self._button.setStyleSheet(
            f"QPushButton {{"
            f" background-color: rgba(255, 255, 255, 10);"
            f" border: 1px solid rgba({accent.red()}, {accent.green()}, {accent.blue()}, 110);"
            f" border-radius: 6px;"
            f" padding: 6px 7px;"
            f" text-align: left;"
            f" font-weight: 600;"
            f" font-size: 11px;"
            f"}}"
            f"QPushButton:hover {{"
            f" background-color: rgba({accent.red()}, {accent.green()}, {accent.blue()}, 38);"
            f" border: 1px solid {hi.name()};"
            f"}}"
            f"QPushButton:pressed {{"
            f" background-color: rgba({accent.red()}, {accent.green()}, {accent.blue()}, 64);"
            f"}}"
        )

    def get_text(self) -> str:
        return self._raw_text

    def set_text(self, text: str) -> None:
        self._raw_text = str(text)
        self._apply_visuals()

    def is_selected(self) -> bool:
        return self._selected

    def set_selected(self, selected: bool) -> None:
        if bool(selected) != self._selected:
            self._selected = bool(selected)
            self._apply_visuals()

    def set_colors(
        self,
        color: str,
        *,
        highlight_color: Optional[str] = None,
        core_color: Optional[str] = None,
    ) -> None:
        self._color = color
        self._highlight_color = highlight_color
        self._core_color = core_color
        self._apply_visuals()
