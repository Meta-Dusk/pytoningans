"""Modular tab widgets for SettingsDialog."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .audio_tab import AudioTab as AudioTab
    from .base_tab import BaseSettingsTab as BaseSettingsTab
    from .combat_tab import CombatTab as CombatTab
    from .developer_tab import DeveloperTab as DeveloperTab
    from .discord_tab import DiscordTab as DiscordTab
    from .graphics_tab import GraphicsTab as GraphicsTab
    from .keyboard_map import KeyboardMapWidget as KeyboardMapWidget
    from .keybinds_tab import KeybindsTab as KeybindsTab
    from .profile_tab import ProfileTab as ProfileTab
    from .updates_tab import UpdatesTab as UpdatesTab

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


def __getattr__(name: str) -> Any:
    match name:
        case "BaseSettingsTab":
            from .base_tab import BaseSettingsTab as val
        case "ProfileTab":
            from .profile_tab import ProfileTab as val
        case "CombatTab":
            from .combat_tab import CombatTab as val
        case "GraphicsTab":
            from .graphics_tab import GraphicsTab as val
        case "AudioTab":
            from .audio_tab import AudioTab as val
        case "KeyboardMapWidget":
            from .keyboard_map import KeyboardMapWidget as val
        case "KeybindsTab":
            from .keybinds_tab import KeybindsTab as val
        case "DeveloperTab":
            from .developer_tab import DeveloperTab as val
        case "DiscordTab":
            from .discord_tab import DiscordTab as val
        case "UpdatesTab":
            from .updates_tab import UpdatesTab as val
        case _:
            raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    globals()[name] = val
    return val
