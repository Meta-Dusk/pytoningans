"""Shared pytest fixtures for PyToNingans unit and headless Qt tests."""
from __future__ import annotations

import json, math, os, struct, wave
from pathlib import Path
from typing import TYPE_CHECKING, Callable

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor, QFont, QFontDatabase, QImage
from PySide6.QtWidgets import QApplication

from pytoningans.core.config_schema import CURRENT_CONFIG_VERSION
from pytoningans.core.settings import SettingsManager
from pytoningans.ui.theme import apply_theme
from pytoningans.utils import get_asset_path

if TYPE_CHECKING:
    from typing import Any, Iterator


def _write_test_wav(
    path: Path, *, duration_s: float = 0.05, sample_rate: int = 22050
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    n_samples: int = max(1, int(sample_rate * duration_s))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_samples):
            val = int(12000 * math.sin(2.0 * math.pi * 440.0 * (i / sample_rate)))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))


def _write_test_png(path: Path, *, width: int = 64, height: int = 32) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = QImage(width, height, QImage.Format.Format_ARGB32)
    img.fill(QColor(80, 160, 240, 255))
    img.save(str(path))


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    """Provides a single offscreen QApplication with PixelCode font and dark theme."""
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    font_path = get_asset_path("assets/ui/PixelCode.otf").as_posix()
    font_id = QFontDatabase.addApplicationFont(font_path)
    if font_id >= 0:
        families = QFontDatabase.applicationFontFamilies(font_id)
        if families:
            font = QFont(families[0])
            font.setPixelSize(14)
            app.setFont(font)
    apply_theme("dark")
    return app


@pytest.fixture
def isolated_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[SettingsManager]:
    """Provides an isolated SettingsManager backed by a temp JSON file."""
    import pytoningans.core.settings as settings_mod

    settings_file = tmp_path / "settings.json"
    monkeypatch.setattr(settings_mod, "get_settings_path", lambda: settings_file)
    old_instance = SettingsManager._instance
    fresh = SettingsManager()
    SettingsManager._instance = fresh
    try:
        yield fresh
    finally:
        from pytoningans.utils import wait_for_active_workers

        wait_for_active_workers(timeout_ms=2000)
        SettingsManager._instance = old_instance


type SampleModFactory = Callable[..., Path]


@pytest.fixture
def make_sample_mod(qapp: QApplication, tmp_path: Path) -> SampleModFactory:
    """Creates a valid standalone test mod under `tmp_path/mods/<mod_id>`."""

    def _factory(
        mod_id: str = "sample_entity",
        *,
        name: str = "Sample Entity",
        entity_type: str = "entity",
        version: int = CURRENT_CONFIG_VERSION,
        app_version: str = "0.14.0",
        extra_config: dict[str, Any] | None = None,
    ) -> Path:
        mods_root = tmp_path / "mods"
        mod_dir = mods_root / mod_id
        mod_dir.mkdir(parents=True, exist_ok=True)
        _write_test_png(mod_dir / "sprite_sheet.png", width=64, height=32)
        _write_test_wav(mod_dir / "sounds" / "beep.wav")
        config: dict[str, Any] = {
            "name": name,
            "entity_type": entity_type,
            "is_static": False,
            "version": version,
            "app_version": app_version,
            "columns": 2,
            "rows": 1,
            "scale": 1.0,
            "animations": {
                "idle": {
                    "row": 0,
                    "start_frame": 0,
                    "end_frame": 1,
                    "fps": 6,
                    "loop": True,
                }
            },
            "state_animations": {"idle": "idle"},
        }
        if extra_config:
            config.update(extra_config)
        (mod_dir / "config.json").write_text(
            json.dumps(config, indent=2), encoding="utf-8"
        )
        return mods_root

    return _factory
