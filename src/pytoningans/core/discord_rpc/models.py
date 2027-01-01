"""Shared constants, type aliases, DTOs, and window focus filter for Discord RPC."""
from __future__ import annotations

import weakref
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import QEvent, QObject

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget

    from .manager import DiscordRPCManager

DEFAULT_DISCORD_CLIENT_ID: str = "1579151064412725278"

type _JsonDict = dict[str, Any]
type _QueueItem = tuple[str, Optional[str | _JsonDict]]

_OP_HANDSHAKE: int = 0
_OP_FRAME: int = 1
_OP_CLOSE: int = 2


@dataclass(kw_only=True, slots=True)
class _PresenceContext:
    """Represents a scoped window presence entry on the Discord RPC stack."""

    key: str
    details: str
    state: str
    widget_ref: Optional[weakref.ref[QWidget]] = None


class _WindowFocusFilter(QObject):
    """Watches WindowActivate / Close on registered windows to keep RPC focus-aware."""

    def __init__(self, manager: DiscordRPCManager, key: str, parent: QWidget) -> None:
        super().__init__(parent)
        self._manager: DiscordRPCManager = manager
        self._key: str = key

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        event_type: QEvent.Type = event.type()
        if event_type == QEvent.Type.WindowActivate:
            self._manager.activate_context(self._key)
        elif event_type == QEvent.Type.Close:
            self._manager.pop_context(self._key)
        return False
