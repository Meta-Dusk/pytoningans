"""UI Theme styling system with typed tokens, JSON overrides, icon registry, and QSS builders."""
from .builder import build_theme
from .icons import (
    clear_icon_cache,
    get_discord_icon,
    get_github_icon,
    get_google_icon,
    get_icon,
    get_main_icon,
    get_tray_quit_icon,
    get_tray_show_icon,
    set_icon_override_dir,
)
from .loader import (
    apply_theme,
    get_active_palette,
    get_active_theme_name,
    get_themes_dir,
    list_available_themes,
    load_palette_from_json,
    repolish,
    ResolvedTheme,
    resolve_theme,
)
from .tokens import DARK_PALETTE, LIGHT_PALETTE, ThemePalette

LIGHT_THEME: str = build_theme(LIGHT_PALETTE)
DARK_THEME: str = build_theme(DARK_PALETTE)


def get_theme(name: str = "dark") -> str:
    """Returns the rendered QSS stylesheet for the named theme ('dark', 'light', or custom JSON)."""
    lower: str = name.lower()
    if lower == "light":
        return LIGHT_THEME
    if lower == "dark":
        return DARK_THEME
    return resolve_theme(name).qss


__all__ = [
    "LIGHT_THEME",
    "DARK_THEME",
    "ThemePalette",
    "LIGHT_PALETTE",
    "DARK_PALETTE",
    "build_theme",
    "get_theme",
    "get_themes_dir",
    "get_active_theme_name",
    "get_active_palette",
    "list_available_themes",
    "load_palette_from_json",
    "ResolvedTheme",
    "resolve_theme",
    "apply_theme",
    "repolish",
    "get_icon",
    "get_main_icon",
    "get_google_icon",
    "get_github_icon",
    "get_discord_icon",
    "get_tray_show_icon",
    "get_tray_quit_icon",
    "set_icon_override_dir",
    "clear_icon_cache",
]

