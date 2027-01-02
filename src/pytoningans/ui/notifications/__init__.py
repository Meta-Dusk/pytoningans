"""Toolbar notification indicator and dedicated Notifications / Log Viewer window."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .indicator import NotificationIndicatorWidget

if TYPE_CHECKING:
    from .dialog import NotificationsDialog as NotificationsDialog

__all__ = [
    "NotificationIndicatorWidget",
    "NotificationsDialog",
]


def __getattr__(name: str) -> Any:
    if name == "NotificationsDialog":
        from .dialog import NotificationsDialog

        return NotificationsDialog
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
