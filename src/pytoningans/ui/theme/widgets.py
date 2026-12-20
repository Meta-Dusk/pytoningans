"""Reusable icon + text widget styled consistently with the active UI theme."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel

from .icons import get_themed_pixmap

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget

_INNER_RESET_QSS: str = "background: transparent; border: none; padding: 0px;"


class IconLabel(QFrame):
    """Lightweight horizontal icon + label widget for badges, banners, and stat chips."""

    def __init__(
        self,
        text: str = "",
        *,
        icon_name: Optional[str] = None,
        icon_size: int = 13,
        icon_color: Optional[str] = None,
        spacing: int = 5,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._icon_name: Optional[str] = icon_name
        self._icon_size: int = icon_size
        self._icon_color: Optional[str] = icon_color

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(spacing)

        self._icon_lbl = QLabel()
        self._icon_lbl.setStyleSheet(_INNER_RESET_QSS)
        self._icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon_lbl.setFixedSize(icon_size, icon_size)

        self._text_lbl = QLabel(text)
        self._text_lbl.setStyleSheet(_INNER_RESET_QSS)
        self._text_lbl.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)

        layout.addWidget(self._icon_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self._text_lbl, 1)

        self.set_icon(icon_name, size=icon_size, color=icon_color)

    def text(self) -> str:
        return self._text_lbl.text()

    def setText(self, text: str) -> None:
        self._text_lbl.setText(text)

    def setWordWrap(self, enabled: bool) -> None:
        self._text_lbl.setWordWrap(enabled)

    def set_text_style(self, style: str) -> None:
        self._text_lbl.setStyleSheet(f"{_INNER_RESET_QSS} {style}")

    def set_icon(
        self,
        icon_name: Optional[str],
        *,
        size: Optional[int] = None,
        color: Optional[str] = None,
    ) -> None:
        self._icon_name = icon_name
        if size is not None:
            self._icon_size = size
            self._icon_lbl.setFixedSize(size, size)
        if color is not None:
            self._icon_color = color

        if not icon_name:
            self._icon_lbl.clear()
            self._icon_lbl.hide()
            return

        pix = get_themed_pixmap(
            icon_name, size=self._icon_size, color=self._icon_color
        )
        self._icon_lbl.setPixmap(pix)
        self._icon_lbl.show()
