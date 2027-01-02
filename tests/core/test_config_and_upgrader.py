"""Tests for mod config schema, build_config(), and force_upgrade_mod()."""
from __future__ import annotations

import json
from typing import TYPE_CHECKING

from pytoningans.core.config_schema import CURRENT_CONFIG_VERSION, ModConfig
from pytoningans.core.mod_manager import ModManager
from pytoningans.core.mod_manager.upgrader import force_upgrade_mod
from pytoningans.utils.paths import get_app_version

if TYPE_CHECKING:
    from typing import Any


def test_current_config_version() -> None:
    assert CURRENT_CONFIG_VERSION == 14


def test_mod_config_to_dict_round_trip() -> None:
    cfg = ModConfig(name="Test Bot")
    data: dict[str, Any] = cfg.to_dict()
    assert data["name"] == "Test Bot"
    assert data["version"] == CURRENT_CONFIG_VERSION
    assert "sounds" in data
    assert "sound_mappings" in data
    assert "animations" in data


def test_build_config_is_pure(make_sample_mod: Any) -> None:
    mods_root = make_sample_mod("pure_mod", name="Pure Mod")
    mm = ModManager(mods_root.as_posix())
    try:
        assert mm.load_mod("pure_mod")
        original_app_ver = mm.app_version
        snapshot = mm.build_config(app_version="9.9.9")
        assert snapshot.name == "Pure Mod"
        assert snapshot.app_version == "9.9.9"
        assert snapshot.version == CURRENT_CONFIG_VERSION
        # Must not mutate manager state
        assert mm.app_version == original_app_ver
    finally:
        ModManager.clear_mod_cache("pure_mod")


def test_force_upgrade_legacy_mod(make_sample_mod: Any) -> None:
    mods_root = make_sample_mod(
        "legacy_mod",
        name="Legacy Mod",
        version=10,
        app_version="0.9.0",
    )
    try:
        res = force_upgrade_mod(mods_root, "legacy_mod", sync_pack=False)
        assert res.success is True
        assert res.previous_config_version == 10
        assert res.new_config_version == CURRENT_CONFIG_VERSION
        assert res.new_app_version == get_app_version()

        raw = json.loads((mods_root / "legacy_mod" / "config.json").read_text("utf-8"))
        assert raw["version"] == CURRENT_CONFIG_VERSION
        assert raw["app_version"] == get_app_version()
    finally:
        ModManager.clear_mod_cache("legacy_mod")
