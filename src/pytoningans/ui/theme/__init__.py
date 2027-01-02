"""UI Theme styling system with typed tokens, JSON overrides, icon registry, and QSS builders."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .builder import build_theme
from .glyphs import UiIcon, is_supported_glyph, render_glyph_pixmap, render_star_bar_pixmap
from .icons import (
    apply_button_icon,
    clear_icon_cache,
    get_active_icon_color,
    get_discord_icon,
    get_github_icon,
    get_google_icon,
    get_icon,
    get_main_icon,
    get_star_bar_icon,
    get_themed_icon,
    get_themed_pixmap,
    get_tray_quit_icon,
    get_tray_show_icon,
    paint_themed_icon,
    set_active_icon_color,
    set_icon_override_dir,
)
from .loader import (
    ResolvedTheme,
    apply_theme,
    apply_theme_with_loading,
    clear_theme_qss_cache,
    get_active_palette,
    get_active_theme_name,
    get_themes_dir,
    list_available_themes,
    load_palette_from_json,
    repolish,
    resolve_theme,
)
from .tokens import DARK_PALETTE, LIGHT_PALETTE, ThemePalette
from .rich_text import (
    format_ui_rich_text,
    render_rich_token_html,
    resolve_shortcut_pills,
    strip_rich_tokens,
)
from .widgets import (
    FlowLayout,
    IconLabel,
    PillBadge,
    PillGroupWidget,
    PillSpec,
    PillTone,
    entity_type_pill_tone,
    pack_type_icon,
    pack_type_pill_tone,
)

if TYPE_CHECKING:
    LIGHT_THEME: str
    DARK_THEME: str


def __getattr__(name: str) -> Any:
    if name == "LIGHT_THEME":
        return resolve_theme("light").qss
    if name == "DARK_THEME":
        return resolve_theme("dark").qss
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def get_theme(name: str = "dark") -> str:
    """Returns the rendered QSS stylesheet for the named theme ('dark', 'light', or custom JSON)."""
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
    "apply_theme_with_loading",
    "clear_theme_qss_cache",
    "repolish",
    "UiIcon",
    "IconLabel",
    "FlowLayout",
    "PillBadge",
    "PillGroupWidget",
    "PillSpec",
    "PillTone",
    "entity_type_pill_tone",
    "pack_type_icon",
    "pack_type_pill_tone",
    "format_ui_rich_text",
    "render_rich_token_html",
    "resolve_shortcut_pills",
    "strip_rich_tokens",
    "is_supported_glyph",
    "render_glyph_pixmap",
    "render_star_bar_pixmap",
    "get_icon",
    "get_themed_icon",
    "get_themed_pixmap",
    "get_star_bar_icon",
    "paint_themed_icon",
    "apply_button_icon",
    "get_active_icon_color",
    "set_active_icon_color",
    "get_main_icon",
    "get_google_icon",
    "get_github_icon",
    "get_discord_icon",
    "get_tray_show_icon",
    "get_tray_quit_icon",
    "set_icon_override_dir",
    "clear_icon_cache",
]
