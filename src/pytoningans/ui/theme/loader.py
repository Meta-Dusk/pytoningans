"""JSON-based theme loader, discovery, and runtime application helper."""
from __future__ import annotations

import dataclasses, hashlib, json, os
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Optional

from PySide6.QtWidgets import QAbstractButton, QApplication
from shiboken6 import isValid

from ...utils.paths import (
    get_app_version,
    get_settings_path,
    get_theme_qss_cache_path,
    is_compiled,
)
from .builder import build_theme
from .icons import (
    refresh_button_icon,
    set_active_icon_color,
    set_icon_override_dir,
)
from .tokens import DARK_PALETTE, LIGHT_PALETTE, ThemePalette

if TYPE_CHECKING:
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtWidgets import QWidget, QStyle


_PALETTE_FIELDS: frozenset[str] = frozenset(
    f.name for f in dataclasses.fields(ThemePalette)
)

_active_theme_name: str = "dark"
_active_palette: ThemePalette = DARK_PALETTE
_QSS_CACHE_SCHEMA_VERSION: int = 1
_QSS_MEM_CACHE: dict[str, str] = {}
_QSS_DISK_CACHE: dict[str, str] = {}
_QSS_DISK_LOADED: bool = False


def _theme_sources_fingerprint() -> str:
    """Computes a lightweight mtime/size fingerprint of theme builder sources."""
    if is_compiled():
        return "compiled"
    theme_dir: Path = Path(__file__).resolve().parent
    parts: list[str] = []
    candidates: list[Path] = [theme_dir / "builder.py", theme_dir / "tokens.py"]
    comp_dir: Path = theme_dir / "components"
    if comp_dir.is_dir():
        candidates.extend(sorted(comp_dir.glob("*.py"), key=lambda p: p.name))
    for src in candidates:
        try:
            st = src.stat()
            parts.append(f"{src.name}:{st.st_mtime_ns}:{st.st_size}")
        except OSError:
            continue
    return "|".join(parts)


def _compute_theme_cache_key(
    palette: ThemePalette,
    source_path: Optional[Path] = None,
) -> str:
    payload: dict[str, Any] = {
        "schema": _QSS_CACHE_SCHEMA_VERSION,
        "app_version": get_app_version(),
        "palette": dataclasses.asdict(palette),
        "sources": _theme_sources_fingerprint(),
    }
    if source_path is not None:
        try:
            st = source_path.stat()
            payload["source_file"] = f"{source_path.resolve()}:{st.st_mtime_ns}:"
            f"{st.st_size}"
        except OSError:
            payload["source_file"] = str(source_path)
    raw: bytes = json.dumps(payload, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _ensure_qss_disk_cache_loaded(cache_path: Optional[Path] = None) -> None:
    global _QSS_DISK_LOADED, _QSS_DISK_CACHE
    if _QSS_DISK_LOADED and cache_path is None:
        return
    path: Path = cache_path if cache_path is not None else get_theme_qss_cache_path()
    if cache_path is None:
        _QSS_DISK_LOADED = True
    if not path.is_file():
        if cache_path is None:
            _QSS_DISK_CACHE = {}
        return
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if (
            isinstance(raw, dict)
            and raw.get("version") == _QSS_CACHE_SCHEMA_VERSION
            and isinstance(raw.get("entries"), dict)
        ):
            entries: dict[str, str] = {
                str(k): str(v) for k, v in raw["entries"].items() if isinstance(v, str)
            }
            if cache_path is None:
                _QSS_DISK_CACHE = entries
            else:
                _QSS_DISK_CACHE.update(entries)
    except Exception:
        if cache_path is None:
            _QSS_DISK_CACHE = {}


def _save_qss_disk_cache(cache_path: Optional[Path] = None) -> None:
    path: Path = cache_path if cache_path is not None else get_theme_qss_cache_path()
    tmp_path: Path = path.with_suffix(".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {
            "version": _QSS_CACHE_SCHEMA_VERSION,
            "entries": _QSS_DISK_CACHE,
        }
        tmp_path.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp_path, path)
    except OSError:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


def get_cached_theme_qss(
    palette: ThemePalette,
    *,
    source_path: Optional[Path] = None,
    cache_path: Optional[Path] = None,
) -> str:
    """Returns compiled QSS for `palette`, using memory and disk caches."""
    key: str = _compute_theme_cache_key(palette, source_path=source_path)
    if cache_path is None:
        cached_mem: Optional[str] = _QSS_MEM_CACHE.get(key)
        if cached_mem is not None:
            return cached_mem
    _ensure_qss_disk_cache_loaded(cache_path)
    cached_disk: Optional[str] = _QSS_DISK_CACHE.get(key)
    if cached_disk is not None:
        _QSS_MEM_CACHE[key] = cached_disk
        return cached_disk
    qss: str = build_theme(palette)
    _QSS_MEM_CACHE[key] = qss
    _QSS_DISK_CACHE[key] = qss
    _save_qss_disk_cache(cache_path)
    return qss


def clear_theme_qss_cache(cache_path: Optional[Path] = None) -> None:
    """Clears compiled theme QSS cache from memory and disk."""
    global _QSS_DISK_LOADED
    _QSS_MEM_CACHE.clear()
    _QSS_DISK_CACHE.clear()
    _QSS_DISK_LOADED = False
    try:
        path: Path = cache_path if cache_path is not None else get_theme_qss_cache_path()
        if path.is_file():
            path.unlink(missing_ok=True)
    except OSError:
        pass


def get_themes_dir() -> Path:
    """Returns the user themes directory (`<app_data>/themes`)."""
    return get_settings_path().parent / "themes"


def get_active_theme_name() -> str:
    return _active_theme_name


def get_active_palette() -> ThemePalette:
    return _active_palette


def repolish(widget: QWidget) -> None:
    """Re-applies QSS after dynamically changing a widget's objectName or property."""
    style: QStyle = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()


def load_palette_from_json(path: Path) -> tuple[ThemePalette, Optional[Path]]:
    """
    Loads a custom JSON theme override file.

    Supported schema:
    ```json
    {
        "base": "dark",
        "tokens": { "accent": "#f59e0b", "bg_base": "#11111b" }
    }
    ```
    
    If placed at `<themes_dir>/<name>/theme.json`, a sibling `icons/` directory
    is automatically detected as the theme's icon override folder.
    """
    raw_data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    base_name: str = str(raw_data.get("base", "dark")).strip().lower()
    base_palette: ThemePalette = LIGHT_PALETTE if base_name == "light" else DARK_PALETTE

    tokens_raw: Any = raw_data.get("tokens", {})
    overrides: dict[str, str] = {}
    if isinstance(tokens_raw, dict):
        for key, value in tokens_raw.items():
            if key in _PALETTE_FIELDS and isinstance(value, str):
                overrides[key] = value

    palette: ThemePalette = (
        dataclasses.replace(base_palette, **overrides) if overrides else base_palette
    )

    icons_dir: Optional[Path] = None
    sibling_icons: Path = path.parent / "icons"
    named_icons: Path = path.parent / f"{path.stem}_icons"
    if path.name == "theme.json" and sibling_icons.is_dir():
        icons_dir = sibling_icons
    elif named_icons.is_dir():
        icons_dir = named_icons

    return palette, icons_dir


def list_available_themes(themes_dir: Optional[Path] = None) -> list[str]:
    """Lists built-in ('dark', 'light') and discovered user JSON theme names."""
    names: list[str] = ["dark", "light"]
    target_dir: Path = themes_dir if themes_dir is not None else get_themes_dir()
    if not target_dir.is_dir():
        return names

    extras: set[str] = set()
    for entry in target_dir.iterdir():
        if entry.is_file() and entry.suffix.lower() == ".json":
            if entry.stem.lower() not in ("dark", "light"):
                extras.add(entry.stem)
        elif entry.is_dir() and (entry / "theme.json").is_file():
            if entry.name.lower() not in ("dark", "light"):
                extras.add(entry.name)

    names.extend(sorted(extras, key=str.lower))
    return names


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class ResolvedTheme:
    """Lightweight DTO containing a resolved theme's palette, stylesheet, and icon path."""

    palette: ThemePalette
    qss: str
    icons_dir: Optional[Path] = None


def resolve_theme(
    name: str = "dark",
    themes_dir: Optional[Path] = None,
) -> ResolvedTheme:
    """Resolves a built-in or JSON theme into a ResolvedTheme DTO."""
    clean: str = name.strip() or "dark"
    lower: str = clean.lower()
    if lower == "light":
        return ResolvedTheme(
            palette=LIGHT_PALETTE,
            qss=get_cached_theme_qss(LIGHT_PALETTE),
        )
    if lower == "dark":
        return ResolvedTheme(
            palette=DARK_PALETTE,
            qss=get_cached_theme_qss(DARK_PALETTE),
        )

    target_dir: Path = themes_dir if themes_dir is not None else get_themes_dir()
    candidates: tuple[Path, Path] = (
        target_dir / clean / "theme.json",
        target_dir / f"{clean}.json",
    )
    for candidate in candidates:
        if not candidate.is_file(): continue
        try:
            palette, icons_dir = load_palette_from_json(candidate)
            return ResolvedTheme(
                palette=palette,
                qss=get_cached_theme_qss(palette, source_path=candidate),
                icons_dir=icons_dir,
            )
        except Exception as e:
            print(f"Warning: Failed to load theme '{clean}' from {candidate}: {e}")
            break

    return ResolvedTheme(
        palette=DARK_PALETTE,
        qss=get_cached_theme_qss(DARK_PALETTE),
    )


def _refresh_live_widgets(
    app: QApplication,
    *,
    on_progress: Optional[Callable[[str], None]] = None,
    chunk_size: int = 36,
) -> None:
    """Re-tints themed buttons and invokes `refresh_theme()` on open widgets."""
    targets: list[tuple[QWidget, bool, Optional[Callable[[], object]]]] = []
    for widget in list(app.allWidgets()):
        if not isValid(widget):
            continue
        has_icon_spec: bool = (
            isinstance(widget, QAbstractButton)
            and bool(widget.property("_themed_icon_spec"))
        )
        refresh_attr: object = getattr(widget, "refresh_theme", None)
        refresh_fn: Optional[Callable[[], object]] = (
            refresh_attr if callable(refresh_attr) else None
        )
        if has_icon_spec or refresh_fn is not None:
            targets.append((widget, has_icon_spec, refresh_fn))

    total: int = len(targets)
    if total == 0:
        return
    step: int = max(1, int(chunk_size))
    for idx, (widget, has_icon_spec, refresh_fn) in enumerate(targets, start=1):
        if not isValid(widget):
            continue
        if has_icon_spec and isinstance(widget, QAbstractButton):
            refresh_button_icon(widget)
        if refresh_fn is not None:
            refresh_fn()
        if on_progress is not None and (idx % step == 0 or idx == total):
            on_progress(f"Refreshing widgets ({idx}/{total})...")


def apply_theme(
    name: str = "dark",
    themes_dir: Optional[Path] = None,
    *,
    on_progress: Optional[Callable[[str], None]] = None,
) -> str:
    """Applies a built-in or JSON theme to the active QApplication and icon registry."""
    global _active_theme_name, _active_palette
    if on_progress is not None:
        on_progress("Building theme styles...")
    resolved = resolve_theme(name, themes_dir=themes_dir)
    _active_theme_name = name
    _active_palette = resolved.palette
    set_icon_override_dir(resolved.icons_dir)
    set_active_icon_color(resolved.palette.text_base)

    app: Optional[QCoreApplication] = QApplication.instance()
    if isinstance(app, QApplication):
        if on_progress is not None:
            on_progress("Applying stylesheet...")
        app.setStyleSheet(resolved.qss)
        _refresh_live_widgets(app, on_progress=on_progress)
    return resolved.qss


def apply_theme_with_loading(
    name: str = "dark",
    *,
    themes_dir: Optional[Path] = None,
    anchor: Optional[QWidget] = None,
) -> str:
    """Applies a theme while showing the reusable ring-spinner loading overlay."""
    from ..loading_screen import run_with_ring_loading

    label_name: str = name.strip().capitalize() or "Dark"
    status: str = f"Switching to {label_name} Theme..."
    return run_with_ring_loading(
        status,
        lambda overlay: apply_theme(
            name,
            themes_dir=themes_dir,
            on_progress=lambda msg: overlay.set_status(status, msg),
        ),
        detail="Preparing theme...",
        anchor=anchor,
    )
