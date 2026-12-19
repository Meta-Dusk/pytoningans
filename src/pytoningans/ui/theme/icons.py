"""Centralized theme icon registry with optional external override directory."""
from __future__ import annotations

import platform
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtGui import QIcon
from ...utils.paths import get_asset_path

_IS_WINDOWS: bool = platform.system() == "Windows"

_DEFAULT_ICON_PATHS: dict[str, str] = {
    "app": "assets/icon.ico" if _IS_WINDOWS else "assets/icon.png",
    "google": "assets/ui/google_icon.png",
    "github": "assets/ui/github_icon.png",
    "discord": "assets/ui/discord_icon.png",
    "tray_show": "assets/ui/control_teto.png",
    "tray_quit": "assets/ui/leaving_teto.png",
}

_OVERRIDE_EXTENSIONS: tuple[str, ...] = (".ico", ".png", ".svg") if _IS_WINDOWS else (".png", ".svg", ".ico")

_icon_override_dir: Optional[Path] = None
_icon_cache: dict[str, QIcon] = {}
_fallback_builders: dict[str, Callable[[], QIcon]] = {}


def register_icon_fallback(name: str, builder: Callable[[], QIcon]) -> None:
    """Registers a programmatic fallback icon builder for a semantic icon name."""
    _fallback_builders[name] = builder


def clear_icon_cache() -> None:
    """Clears cached QIcon instances so overrides take effect immediately."""
    _icon_cache.clear()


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
        asset_path: Path = get_asset_path(rel_path)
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
