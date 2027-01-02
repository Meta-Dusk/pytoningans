"""
Regression tests for Nuitka static lazy imports, Qt plugins, defaults, and seasonal icons.
"""
from __future__ import annotations

import ast, configparser
from datetime import date
from pathlib import Path

from pytoningans.core.settings import AppSettings
from pytoningans.ui.mod_browser.auth.models import UserProfile
from pytoningans.ui.mod_browser.auth.session import AuthSessionStore
from pytoningans.ui.mod_editor import panels as editor_panels
from pytoningans.ui.settings_dialog import tabs as settings_tabs
from pytoningans.utils.seasonal import (
    SeasonalEvent,
    get_active_seasonal_event,
    is_festive_season,
    resolve_seasonal_asset_path,
)

ROOT_DIR: Path = Path(__file__).resolve().parents[2]
SRC_PKG_DIR: Path = ROOT_DIR / "src" / "pytoningans"


def test_no_dynamic_import_module_in_package_getattr() -> None:
    """Ensures Nuitka can statically trace every lazy package __getattr__ import."""
    offenders: list[str] = []
    for init_path in SRC_PKG_DIR.rglob("__init__.py"):
        tree = ast.parse(init_path.read_text(encoding="utf-8"), filename=str(init_path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef) or node.name != "__getattr__":
                continue
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call):
                    func = sub.func
                    if isinstance(func, ast.Name) and func.id == "import_module":
                        offenders.append(
                            f"{init_path.relative_to(ROOT_DIR)}:{sub.lineno}"
                        )
                    elif isinstance(func, ast.Attribute) and func.attr == "import_module":
                        offenders.append(
                            f"{init_path.relative_to(ROOT_DIR)}:{sub.lineno}"
                        )
    assert not offenders, (
        f"Dynamic import_module inside __getattr__ breaks Nuitka: {offenders}"
    )


def test_lazy_editor_panels_and_settings_tabs_resolve_cleanly() -> None:
    for name in editor_panels.__all__:
        assert getattr(editor_panels, name) is not None
    for name in settings_tabs.__all__:
        assert getattr(settings_tabs, name) is not None


def test_pysidedeploy_spec_declares_multimedia_and_opengl() -> None:
    spec_path: Path = ROOT_DIR / "pysidedeploy.spec"
    parser = configparser.ConfigParser()
    parser.read(spec_path, encoding="utf-8")
    modules: set[str] = {
        m.strip() for m in parser.get("qt", "modules").split(",") if m.strip()
    }
    plugins: set[str] = {
        p.strip() for p in parser.get("qt", "plugins").split(",") if p.strip()
    }
    assert "OpenGL" in modules
    assert "Multimedia" in modules
    assert "multimedia" in plugins


def test_mod_catalog_defaults_to_folders_view() -> None:
    assert AppSettings().mod_catalog_view_mode == "folders"


def test_seasonal_festive_event_window_and_asset_resolution() -> None:
    assert get_active_seasonal_event(date(2026, 11, 30)) is None
    assert is_festive_season(date(2026, 11, 30)) is False

    assert get_active_seasonal_event(date(2026, 12, 1)) == SeasonalEvent.FESTIVE
    assert get_active_seasonal_event(date(2026, 12, 25)) == SeasonalEvent.FESTIVE
    assert get_active_seasonal_event(date(2027, 1, 1)) == SeasonalEvent.FESTIVE
    assert is_festive_season(date(2027, 1, 1)) is True

    assert get_active_seasonal_event(date(2027, 1, 2)) is None
    assert is_festive_season(date(2027, 1, 2)) is False

    festive_path = resolve_seasonal_asset_path(
        "assets/icon.png", today=date(2026, 12, 15)
    )
    assert festive_path.as_posix().endswith("assets/events/festive/icon.png")
    assert festive_path.is_file()

    normal_path = resolve_seasonal_asset_path(
        "assets/icon.png", today=date(2027, 1, 2)
    )
    assert normal_path.as_posix().endswith("assets/icon.png")
    assert "events/festive" not in normal_path.as_posix()


def test_stale_custom_avatar_falls_back_to_provider_url(tmp_path: Path) -> None:
    stale_path: str = str(tmp_path / "missing_avatar.png")
    provider_url: str = "https://avatars.githubusercontent.com/u/1?v=4"

    user_stale = UserProfile(
        id="u1",
        email="a@b.c",
        username="Meta-Dusk",
        avatar_url=provider_url,
        custom_avatar_path=stale_path,
    )
    assert user_stale.effective_avatar_source == provider_url

    real_avatar: Path = tmp_path / "real_avatar.png"
    real_avatar.write_bytes(b"png")
    user_real = UserProfile(
        id="u1",
        email="a@b.c",
        username="Meta-Dusk",
        avatar_url=provider_url,
        custom_avatar_path=str(real_avatar),
    )
    assert user_real.effective_avatar_source == str(real_avatar)

    assert (
        AuthSessionStore._resolve_custom_avatar({"custom_avatar_path": stale_path})
        is None
    )
