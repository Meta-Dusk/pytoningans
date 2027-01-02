"""Centralized theme icon registry with optional external override directory."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPixmap

from ...utils.seasonal import resolve_seasonal_asset_path
from .glyphs import render_glyph_pixmap, render_star_bar_pixmap

if TYPE_CHECKING:
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QPainter
    from PySide6.QtWidgets import QAbstractButton

_IS_WINDOWS: bool = sys.platform == "win32"

_DEFAULT_ICON_PATHS: dict[str, str] = {
    "app": "assets/icon.ico" if _IS_WINDOWS else "assets/icon.png",
    "google": "assets/ui/google_icon.png",
    "github": "assets/ui/github_icon.png",
    "discord": "assets/ui/discord_icon.png",
    "tray_show": "assets/ui/control_teto.png",
    "tray_quit": "assets/ui/leaving_teto.png",
}

_OVERRIDE_EXTENSIONS: tuple[str, ...] = (
    (".ico", ".png", ".svg")
    if _IS_WINDOWS else
    (".png", ".svg", ".ico")
)

_icon_override_dir: Optional[Path] = None
_active_icon_color: str = "#f3f3f3"
_icon_cache: dict[str, QIcon] = {}
_themed_pixmap_cache: dict[tuple[str, int, str], QPixmap] = {}
_themed_icon_cache: dict[tuple[str, int, str], QIcon] = {}
_fallback_builders: dict[str, Callable[[], QIcon]] = {}


def register_icon_fallback(name: str, builder: Callable[[], QIcon]) -> None:
    """Registers a programmatic fallback icon builder for a semantic icon name."""
    _fallback_builders[name] = builder


def clear_icon_cache() -> None:
    """Clears cached QIcon and QPixmap instances so overrides take effect immediately."""
    _icon_cache.clear()
    _themed_pixmap_cache.clear()
    _themed_icon_cache.clear()


def set_active_icon_color(color: str) -> None:
    """Sets the default foreground tint used for programmatic theme glyphs."""
    global _active_icon_color
    if color and color != _active_icon_color:
        _active_icon_color = color
        _themed_pixmap_cache.clear()
        _themed_icon_cache.clear()


def get_active_icon_color() -> str:
    """Returns the active default tint color for programmatic theme glyphs."""
    return _active_icon_color


def set_icon_override_dir(path: Optional[Path]) -> None:
    """Sets (or clears) the active theme's icon override directory."""
    global _icon_override_dir
    resolved: Optional[Path] = Path(path) if path is not None else None
    if resolved != _icon_override_dir:
        _icon_override_dir = resolved
        clear_icon_cache()


def _find_override_file(name: str) -> Optional[Path]:
    if _icon_override_dir is None or not _icon_override_dir.is_dir():
        return None
    for ext in _OVERRIDE_EXTENSIONS:
        candidate: Path = _icon_override_dir / f"{name}{ext}"
        if candidate.is_file():
            return candidate
    return None


def get_icon(name: str) -> QIcon:
    """Returns a cached QIcon by semantic key, checking theme overrides first."""
    if name in _icon_cache:
        return _icon_cache[name]

    override: Optional[Path] = _find_override_file(name)
    if override is not None:
        icon = QIcon(override.as_posix())
        _icon_cache[name] = icon
        return icon

    rel_path: Optional[str] = _DEFAULT_ICON_PATHS.get(name)
    if rel_path is not None:
        asset_path: Path = resolve_seasonal_asset_path(rel_path)
        if asset_path.exists():
            icon = QIcon(asset_path.as_posix())
            _icon_cache[name] = icon
            return icon

    fallback_builder = _fallback_builders.get(name)
    if fallback_builder is not None:
        icon = fallback_builder()
        _icon_cache[name] = icon
        return icon

    icon = QIcon()
    _icon_cache[name] = icon
    return icon


def get_themed_pixmap(
    name: str, *, size: int = 16, color: Optional[str] = None
) -> QPixmap:
    """Returns a cached `size x size` pixmap, checking theme overrides before glyphs."""
    resolved_color: str = color or _active_icon_color
    key: tuple[str, int, str] = (name, size, resolved_color)
    cached: Optional[QPixmap] = _themed_pixmap_cache.get(key)
    if cached is not None:
        return cached

    override: Optional[Path] = _find_override_file(name)
    if override is not None:
        raw = QPixmap(override.as_posix())
        if not raw.isNull():
            scaled = raw.scaled(
                size,
                size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            _themed_pixmap_cache[key] = scaled
            return scaled

    pix: QPixmap = render_glyph_pixmap(name, size=size, color=resolved_color)
    _themed_pixmap_cache[key] = pix
    return pix


def get_themed_icon(
    name: str, *, size: int = 16, color: Optional[str] = None
) -> QIcon:
    """Returns a cached QIcon backed by `get_themed_pixmap`."""
    resolved_color: str = color or _active_icon_color
    key: tuple[str, int, str] = (name, size, resolved_color)
    cached: Optional[QIcon] = _themed_icon_cache.get(key)
    if cached is not None:
        return cached
    icon = QIcon(get_themed_pixmap(name, size=size, color=resolved_color))
    _themed_icon_cache[key] = icon
    return icon


def get_star_bar_icon(
    filled: int,
    total: int = 5,
    *,
    size: int = 12,
    color: Optional[str] = None,
) -> QIcon:
    """Returns a cached QIcon displaying `filled` out of `total` crisp stars."""
    from .loader import get_active_palette

    resolved_color: str = color or get_active_palette().star_color
    cache_key: tuple[str, int, str] = (
        f"__star_bar_{filled}_{total}",
        size,
        resolved_color,
    )
    cached: Optional[QIcon] = _themed_icon_cache.get(cache_key)
    if cached is not None:
        return cached
    icon = QIcon(render_star_bar_pixmap(filled, total, size=size, color=resolved_color))
    _themed_icon_cache[cache_key] = icon
    return icon


def paint_themed_icon(
    painter: QPainter,
    rect: QRect,
    name: str,
    *,
    size: int = 14,
    color: Optional[str] = None,
) -> None:
    """Centers and paints a themed icon inside `rect`."""
    pix: QPixmap = get_themed_pixmap(name, size=size, color=color)
    if pix.isNull():
        return
    px: int = rect.left() + (rect.width() - pix.width()) // 2
    py: int = rect.top() + (rect.height() - pix.height()) // 2
    painter.drawPixmap(px, py, pix)


def apply_button_icon(
    btn: QAbstractButton,
    name: str,
    *,
    size: int = 14,
    color: Optional[str] = None,
    color_token: Optional[str] = None,
) -> None:
    """Sets a button's icon and stores its spec for live theme re-tinting."""
    resolved_color: Optional[str] = color
    if color_token:
        from .loader import get_active_palette

        token_val = getattr(get_active_palette(), color_token, None)
        if isinstance(token_val, str) and token_val:
            resolved_color = token_val
    btn.setProperty("_themed_icon_spec", (name, size, color, color_token))
    btn.setIcon(get_themed_icon(name, size=size, color=resolved_color))
    btn.setIconSize(QSize(size, size))


def refresh_button_icon(btn: QAbstractButton) -> None:
    """Re-renders a button's themed icon using the currently active palette."""
    spec = btn.property("_themed_icon_spec")
    if not isinstance(spec, (tuple, list)) or len(spec) != 4:
        return
    name, size, color, color_token = spec
    resolved_color: Optional[str] = color if isinstance(color, str) else None
    if isinstance(color_token, str) and color_token:
        from .loader import get_active_palette

        token_val = getattr(get_active_palette(), color_token, None)
        if isinstance(token_val, str) and token_val:
            resolved_color = token_val
    btn.setIcon(get_themed_icon(str(name), size=int(size), color=resolved_color))
    btn.setIconSize(QSize(int(size), int(size)))


def get_main_icon() -> QIcon:
    return get_icon("app")


def get_google_icon() -> QIcon:
    return get_icon("google")


def get_github_icon() -> QIcon:
    return get_icon("github")


def get_discord_icon() -> QIcon:
    return get_icon("discord")


def get_tray_show_icon() -> QIcon:
    return get_icon("tray_show")


def get_tray_quit_icon() -> QIcon:
    return get_icon("tray_quit")
