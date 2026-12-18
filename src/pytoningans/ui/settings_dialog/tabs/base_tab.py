"""Base class for modular Settings dialog tabs."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

if TYPE_CHECKING:
    from pytoningans.core.settings import AppSettings


class BaseSettingsTab(QWidget):
    """Common interface and change-guard helper for Settings tabs."""

    values_changed = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._is_loading: bool = False

    def load_values(self, settings: AppSettings) -> None:
        """Populates tab controls from the provided AppSettings snapshot."""
        pass

    def collect_values(self) -> dict[str, Any]:
        """Returns a dictionary of AppSettings keyword arguments owned by this tab."""
        return {}

    def cleanup(self) -> None:
        """Releases external signal connections or resources when the dialog closes."""
        pass

    def _notify_values_changed(self, *_: Any) -> None:
        """
        Emits values_changed unless the tab is currently loading values programmatically.
        """
        if not self._is_loading:
            self.values_changed.emit()
