"""Modular tab widgets for SettingsDialog."""
from __future__ import annotations

from .audio_tab import AudioTab
from .base_tab import BaseSettingsTab
from .combat_tab import CombatTab
from .developer_tab import DeveloperTab
from .discord_tab import DiscordTab
from .profile_tab import ProfileTab
from .updates_tab import UpdatesTab

__all__ = [
    "BaseSettingsTab",
    "ProfileTab",
    "CombatTab",
    "AudioTab",
    "DeveloperTab",
    "DiscordTab",
    "UpdatesTab",
]
