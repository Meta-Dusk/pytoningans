"""
PyToNingans - Optional Discord Rich Presence (IPC)
==================================================
Offline-first, zero-dependency Discord Rich Presence client using Discord's
local IPC pipe/socket on a dedicated background daemon thread.
Never blocks the Qt main thread and never auto-retries after a failed connect.
"""
from __future__ import annotations

from .manager import DiscordRPCManager
from .models import DEFAULT_DISCORD_CLIENT_ID

__all__ = [
    "DEFAULT_DISCORD_CLIENT_ID",
    "DiscordRPCManager",
]
