"""Tests for SettingsManager persistence, clamping, and defaults."""
from __future__ import annotations

from pytoningans.core.settings import ScreenshotSaveMode, SettingsManager


def test_settings_update_persist_and_reset(isolated_settings: SettingsManager) -> None:
    isolated_settings.update_settings(
        audio_music_volume=0.42,
        preload_menus_on_startup=True,
        screenshot_save_mode=ScreenshotSaveMode.COPY_ONLY,
        max_entities=25,
    )
    assert abs(isolated_settings.settings.audio_music_volume - 0.42) < 1e-6
    assert isolated_settings.settings.preload_menus_on_startup is True
    assert isolated_settings.settings.screenshot_save_mode == ScreenshotSaveMode.COPY_ONLY
    assert isolated_settings.settings.max_entities == 25

    # Reload from disk into a fresh instance
    reloaded = SettingsManager()
    assert abs(reloaded.settings.audio_music_volume - 0.42) < 1e-6
    assert reloaded.settings.preload_menus_on_startup is True
    assert reloaded.settings.max_entities == 25

    isolated_settings.reset_to_defaults()
    assert isolated_settings.settings.preload_menus_on_startup is False
    assert isolated_settings.settings.enable_startup_animation is True
    assert isolated_settings.settings.enable_ui_animations is True
    assert abs(isolated_settings.settings.audio_music_volume - 0.8) < 1e-6
    assert isolated_settings.settings.max_entities == 0


def test_animation_settings_defaults_and_toggle(
    isolated_settings: SettingsManager
) -> None:
    assert isolated_settings.settings.enable_startup_animation is True
    assert isolated_settings.settings.enable_shutdown_animation is True
    assert isolated_settings.settings.enable_ui_animations is True
    isolated_settings.update_settings(
        enable_startup_animation=False,
        enable_shutdown_animation=False,
        enable_ui_animations=False,
    )
    reloaded = SettingsManager()
    assert reloaded.settings.enable_startup_animation is False
    assert reloaded.settings.enable_shutdown_animation is False
    assert reloaded.settings.enable_ui_animations is False


def test_settings_clamps_invalid_ranges(isolated_settings: SettingsManager) -> None:
    isolated_settings.update_settings(
        audio_master_volume=5.0,
        audio_music_volume=-2.0,
        max_entities=-10,
        audio_max_voices=999,
    )
    assert isolated_settings.settings.audio_master_volume == 1.0
    assert isolated_settings.settings.audio_music_volume == 0.0
    assert isolated_settings.settings.max_entities == 0
    assert isolated_settings.settings.audio_max_voices == 32
