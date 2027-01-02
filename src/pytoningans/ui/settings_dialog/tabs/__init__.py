"""Modular tab widgets for SettingsDialog."""
from __future__ import annotations

from importlib import import_module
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

_TAB_EXPORTS: dict[str, tuple[str, str]] = {
    "BaseSettingsTab": (".base_tab", "BaseSettingsTab"),
    "ProfileTab": (".profile_tab", "ProfileTab"),
    "CombatTab": (".combat_tab", "CombatTab"),
    "GraphicsTab": (".graphics_tab", "GraphicsTab"),
    "AudioTab": (".audio_tab", "AudioTab"),
    "KeyboardMapWidget": (".keyboard_map", "KeyboardMapWidget"),
    "KeybindsTab": (".keybinds_tab", "KeybindsTab"),
    "DeveloperTab": (".developer_tab", "DeveloperTab"),
    "DiscordTab": (".discord_tab", "DiscordTab"),
    "UpdatesTab": (".updates_tab", "UpdatesTab"),
}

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
    target = _TAB_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    mod_name, attr_name = target
    mod = import_module(mod_name, __name__)
    val = getattr(mod, attr_name)
    globals()[name] = val
    return val
