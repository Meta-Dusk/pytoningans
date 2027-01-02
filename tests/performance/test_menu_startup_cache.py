"""Tests for persistent startup QSS/catalog caches and lazy menu tab materialization."""
from __future__ import annotations

import json, os, warnings
from typing import TYPE_CHECKING
from unittest.mock import patch

from pytoningans.core.discord_rpc import (
    DEFAULT_DISCORD_CLIENT_ID,
    DiscordRPCManager,
)
from pytoningans.core.mod_manager import ModManager, dependencies
from pytoningans.core.mod_manager.dependencies import (
    clear_startup_catalog_cache,
    invalidate_dependency_cache,
    reset_startup_catalog_memory_cache,
    resolve_dependency_states,
)
from pytoningans.ui.mod_editor import ModEditorWindow
from pytoningans.ui.settings_dialog import SettingsDialog, SettingsTab
from pytoningans.ui.theme import loader as theme_loader
from pytoningans.ui.theme.loader import clear_theme_qss_cache, get_cached_theme_qss
from pytoningans.ui.theme.tokens import DARK_PALETTE, LIGHT_PALETTE
from pytoningans.ui.tutorial import TourId, get_tour_definition
from pytoningans.utils.cache import clear_app_caches, get_cache_storage_stats

if TYPE_CHECKING:
    from pathlib import Path
    from typing import Any
    from PySide6.QtWidgets import QApplication
    from pytoningans.core.settings import SettingsManager


def test_theme_qss_disk_cache_hits_and_clears(tmp_path: Path) -> None:
    qss_cache: Path = tmp_path / "theme_qss_cache.json"
    clear_theme_qss_cache(qss_cache)

    qss_dark_1: str = get_cached_theme_qss(DARK_PALETTE, cache_path=qss_cache)
    assert qss_dark_1
    assert qss_cache.is_file()

    # Simulate fresh process restart: clear memory cache, keep disk cache
    theme_loader._QSS_MEM_CACHE.clear()
    theme_loader._QSS_DISK_CACHE.clear()
    theme_loader._QSS_DISK_LOADED = False

    with patch.object(
        theme_loader,
        "build_theme",
        side_effect=AssertionError("should hit QSS disk cache"),
    ):
        qss_dark_2: str = get_cached_theme_qss(DARK_PALETTE, cache_path=qss_cache)
    assert qss_dark_2 == qss_dark_1

    # Different palette compiles fresh entry and preserves both
    qss_light: str = get_cached_theme_qss(LIGHT_PALETTE, cache_path=qss_cache)
    assert qss_light != qss_dark_1

    clear_theme_qss_cache(qss_cache)
    assert not qss_cache.exists()


def test_startup_catalog_disk_cache_hits_invalidates_and_bypasses(
    tmp_path: Path, make_sample_mod: Any
) -> None:
    mods_dir: Path = make_sample_mod("cached_pet", name="Cached Pet")
    cat_cache: Path = tmp_path / "startup_catalog_cache.json"
    clear_startup_catalog_cache(cat_cache)
    invalidate_dependency_cache(mods_dir)

    with patch.object(
        dependencies.cache, "get_startup_catalog_cache_path", return_value=cat_cache
    ):
        snap1 = resolve_dependency_states(mods_dir, force_refresh=True)
        assert "cached_pet" in snap1.installed
        assert snap1.installed["cached_pet"].display_name == "Cached Pet"
        assert cat_cache.is_file()

        # Simulate fresh process restart: clear RAM state, keep disk cache
        reset_startup_catalog_memory_cache()
        invalidate_dependency_cache(mods_dir)

        with patch.object(
            dependencies.resolver,
            "_read_json_safe",
            side_effect=AssertionError("should hit startup catalog disk cache"),
        ):
            snap2 = resolve_dependency_states(mods_dir, force_refresh=False)
        assert snap2.installed["cached_pet"].display_name == "Cached Pet"

        # Mutate config.json -> fingerprint changes -> cache invalidates
        cfg_path: Path = mods_dir / "cached_pet" / "config.json"
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        data["name"] = "Renamed Pet"
        cfg_path.write_text(json.dumps(data), encoding="utf-8")
        old_mtime: float = cfg_path.stat().st_mtime
        os.utime(cfg_path, (old_mtime + 5, old_mtime + 5))

        invalidate_dependency_cache(mods_dir)
        snap3 = resolve_dependency_states(mods_dir, force_refresh=False)
        assert snap3.installed["cached_pet"].display_name == "Renamed Pet"

        clear_startup_catalog_cache(cat_cache)
        assert not cat_cache.exists()


def test_app_cache_stats_and_clear_include_startup_caches(tmp_path: Path) -> None:
    app_data: Path = tmp_path / "app_data"
    cache_dir: Path = app_data / "cache"
    cache_dir.mkdir(parents=True)
    (cache_dir / "theme_qss_cache.json").write_text('{"version": 1}', encoding="utf-8")
    (cache_dir / "startup_catalog_cache.json").write_text(
        '{"version": 1}', encoding="utf-8"
    )

    stats = get_cache_storage_stats(app_data_dir=app_data, preserve_avatar_path="")
    assert stats.metadata_count == 2
    assert stats.total_count == 2

    removed, freed = clear_app_caches(app_data_dir=app_data, preserve_avatar_path="")
    assert removed == 2
    assert freed > 0
    assert not (cache_dir / "theme_qss_cache.json").exists()
    assert not (cache_dir / "startup_catalog_cache.json").exists()


def test_settings_dialog_lazy_tabs_and_tour_compatibility(
    qapp: QApplication, isolated_settings: SettingsManager
) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        dlg = SettingsDialog(defer_initial_load=True)
        try:
            dlg.finish_initial_load()
            assert dlg.tabs.count() == 8
            assert dlg.is_tab_loaded(SettingsTab.CreatorProfile) is True
            for tid in SettingsTab:
                if tid != SettingsTab.CreatorProfile:
                    assert dlg.is_tab_loaded(tid) is False

            # prepare_for_show must NOT force-materialize unvisited tabs
            dlg.prepare_for_show()
            assert dlg.is_tab_loaded(SettingsTab.Audio) is False
            assert dlg.is_tab_loaded(SettingsTab.DeveloperAndDebugging) is False

            # Property access materializes only that tab
            _ = dlg.graphics_tab
            assert dlg.is_tab_loaded(SettingsTab.Graphics) is True
            assert dlg.is_tab_loaded(SettingsTab.Combat) is False

            # set_tab materializes target tab on demand
            dlg.set_tab(SettingsTab.Keybinds)
            assert dlg.is_tab_loaded(SettingsTab.Keybinds) is True

            # Verify Settings tour prepare + target_getter work with lazy tabs
            tour = get_tour_definition(TourId.SETTINGS)
            for step in tour.steps:
                if step.prepare is not None:
                    step.prepare(dlg)
                assert step.target_getter(dlg) is not None
        finally:
            dlg.force_close()
            dlg.deleteLater()
            qapp.processEvents()


def test_mod_editor_lazy_secondary_tabs_preserve_clean_state_and_save(
    qapp: QApplication,
    isolated_settings: SettingsManager,
    make_sample_mod: Any,
) -> None:
    mods_root: Path = make_sample_mod("lazy_mod", name="Lazy Hero")
    cfg_path: Path = mods_root / "lazy_mod" / "config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    cfg["behavior"] = {"tags": ["hero"], "max_health": 123}
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")

    mm = ModManager(mods_root.as_posix())
    editor = ModEditorWindow(mm, defer_initial_load=True)
    try:
        assert editor.is_physics_tab_loaded() is False
        assert editor.is_behavior_tab_loaded() is False

        assert editor.load_mod("lazy_mod", defer_warnings=True) is True
        assert editor.is_physics_tab_loaded() is False
        assert editor.is_behavior_tab_loaded() is False
        assert editor.has_unsaved_changes() is False

        # Saving without opening lazy tabs preserves untouched config fields
        editor._save_changes(show_confirmation=False)
        saved = json.loads(cfg_path.read_text(encoding="utf-8"))
        assert saved["behavior"]["max_health"] == 123

        # Switching to Physics and Behavior materializes them cleanly without dirtying
        editor.category_tabs.setCurrentIndex(editor._physics_tab_idx)
        assert editor.is_physics_tab_loaded() is True
        assert editor.has_unsaved_changes() is False

        editor.category_tabs.setCurrentIndex(editor._behavior_tab_idx)
        assert editor.is_behavior_tab_loaded() is True
        assert editor.has_unsaved_changes() is False

        # Verify Mod Editor tour works cleanly
        tour = get_tour_definition(TourId.MOD_EDITOR)
        for step in tour.steps:
            if step.prepare is not None:
                step.prepare(editor)
            assert step.target_getter(editor) is not None
    finally:
        editor.force_close()
        editor.deleteLater()
        qapp.processEvents()
        ModManager.clear_mod_cache("lazy_mod")


def test_mod_editor_force_close_without_materializing_secondary_tabs(
    qapp: QApplication,
    isolated_settings: SettingsManager,
    make_sample_mod: Any,
) -> None:
    mods_root: Path = make_sample_mod("unopened_mod")
    mm = ModManager(mods_root.as_posix())
    editor = ModEditorWindow(mm, defer_initial_load=True)
    try:
        assert editor.load_mod("unopened_mod", defer_warnings=True) is True
        assert editor.is_physics_tab_loaded() is False
        assert editor.is_behavior_tab_loaded() is False
        editor.clear_loaded_mod()
        assert editor.is_behavior_tab_loaded() is False
    finally:
        editor.force_close()
        editor.deleteLater()
        qapp.processEvents()
        ModManager.clear_mod_cache("unopened_mod")


def test_discord_rpc_modular_package_helpers_and_contexts(
    isolated_settings: SettingsManager,
) -> None:
    assert DEFAULT_DISCORD_CLIENT_ID
    assert DiscordRPCManager._sanitize_field("") is None
    assert DiscordRPCManager._sanitize_field("A") == "A "
    assert len(DiscordRPCManager._sanitize_field("x" * 200) or "") == 128

    buttons = DiscordRPCManager._sanitize_buttons(
        [
            ("Docs", "https://example.com/docs"),
            ("Bad", "ftp://example.com"),
            ("Extra", "https://example.com/extra"),
        ]
    )
    assert buttons == [{"label": "Docs", "url": "https://example.com/docs"}]

    mgr = DiscordRPCManager()
    try:
        mgr.push_context(
            "ctx_a", details="Editing A", state="State A", require_focus=False
        )
        assert mgr._current_activity["details"] == "Editing A"
        assert mgr._current_activity["state"] == "State A"

        mgr.update_context("ctx_a", state="Updated A")
        assert mgr._current_activity["state"] == "Updated A"

        mgr.push_context(
            "ctx_b", details="Editing B", state="State B", require_focus=False
        )
        assert mgr._current_activity["details"] == "Editing B"

        mgr.activate_context("ctx_a")
        assert mgr._current_activity["details"] == "Editing A"

        mgr.pop_context("ctx_a")
        assert mgr._current_activity["details"] == "Editing B"

        mgr.pop_context("ctx_b")
        assert mgr._current_activity["details"] == mgr._base_details
    finally:
        mgr.shutdown()
