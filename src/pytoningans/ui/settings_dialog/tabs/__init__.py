"""Modular tab widgets for SettingsDialog."""
from __future__ import annotations

from .audio_tab import AudioTab
from .base_tab import BaseSettingsTab
from .combat_tab import CombatTab
from .developer_tab import DeveloperTab
from .discord_tab import DiscordTab
from .graphics_tab import GraphicsTab
from .keyboard_map import KeyboardMapWidget
from .keybinds_tab import KeybindsTab
from .profile_tab import ProfileTab
from .updates_tab import UpdatesTab

__all__ = [
    "BaseSettingsTab",
    "ProfileTab",
    "CombatTab",
    "GraphicsTab",
    "AudioTab",
    "KeyboardMapWidget",
    "KeybindsTab",
    "DeveloperTab",
    "DiscordTab",
    "UpdatesTab",
]
