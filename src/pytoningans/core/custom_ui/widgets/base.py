"""Base handle wrapper for Qt widgets created via the Custom UI API."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from PySide6.QtWidgets import QLayout, QWidget

__all__ = ["CustomUIWidget"]


class CustomUIWidget:
    """Base handle wrapping a QWidget created through the Custom UI API."""

    def __init__(
        self, widget: QWidget, owner_layout: Optional[QLayout] = None
    ) -> None:
        self._widget: QWidget = widget
        self._owner_layout: Optional[QLayout] = owner_layout

    @property
    def widget(self) -> QWidget:
        return self._widget

    def set_visible(self, visible: bool) -> None:
        self._widget.setVisible(bool(visible))

    def is_visible(self) -> bool:
        return not self._widget.isHidden()

    def set_enabled(self, enabled: bool) -> None:
        self._widget.setEnabled(bool(enabled))

    def set_tooltip(self, tooltip: str) -> None:
        self._widget.setToolTip(str(tooltip))

    def remove(self) -> None:
        if self._owner_layout is not None:
            self._owner_layout.removeWidget(self._widget)
            self._owner_layout = None
        self._widget.hide()
        self._widget.setParent(None)
        self._widget.deleteLater()
