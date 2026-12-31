"""Tests for persistent startup caches, smart hardware accel, and CRUD UI SFX."""
from __future__ import annotations

import json, os
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox

from pytoningans.core.audio import AudioManager, SystemSound
from pytoningans.core.hardware_accel import (
    AccelBackendKind,
    BatchedParticleField,
    evaluate_accel_status,
    probe_hardware_capabilities,
)
from pytoningans.core.mod_manager import discovery
from pytoningans.core.mod_manager.discovery import (
    ModEntryInfo,
    clear_mod_meta_disk_cache,
    get_detailed_mod_list,
    invalidate_mod_list_cache,
)
from pytoningans.core.settings import AppSettings, HardwareAccelerationMode, SettingsManager
from pytoningans.ui.mod_catalog.previews import (
    clear_mod_preview_cache,
    load_mod_preview_pixmap,
)
from pytoningans.ui.mod_editor.panels.dialogue_panel import DialoguePanel
from pytoningans.ui.mod_editor.panels.instance_names_panel import InstanceNamesPanel
from pytoningans.ui.mod_editor.panels.physics_panel.extra_hitboxes import (
    ExtraHitboxesGroup,
)
from pytoningans.utils.cache import clear_app_caches, get_cache_storage_stats


def _make_sample_mod(mods_dir: Path, name: str = "sample_pet") -> Path:
    mod_dir: Path = mods_dir / name
    mod_dir.mkdir(parents=True, exist_ok=True)
    img = QImage(64, 32, QImage.Format.Format_ARGB32)
    img.fill(QColor(80, 180, 255, 255))
    assert img.save(str(mod_dir / "sprite_sheet.png"))
    cfg: dict[str, Any] = {
        "name": "Sample Pet",
        "entity_type": "entity",
        "columns": 2,
        "rows": 1,
        "version": 1,
    }
    (mod_dir / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    return mod_dir


def test_mod_preview_disk_cache_persists_and_prunes_stale(
    qapp: QApplication, tmp_path: Path
) -> None:
    mods_dir: Path = tmp_path / "mods"
    cache_dir: Path = tmp_path / "cache" / "mod_previews"
    mod_dir: Path = _make_sample_mod(mods_dir)
    entry = ModEntryInfo(
        mod_id="sample_pet",
        display_name="Sample Pet",
        entity_type="entity",
        is_static=False,
        folder_path=mod_dir,
    )

    clear_mod_preview_cache()
    pix1: QPixmap = load_mod_preview_pixmap(entry, size=48, cache_dir=cache_dir)
    assert not pix1.isNull()
    cached_files: list[Path] = list(cache_dir.glob("*.png"))
    assert len(cached_files) == 1
    first_file: Path = cached_files[0]

    # Clear RAM cache and verify disk cache returns valid pixmap
    clear_mod_preview_cache()
    pix2: QPixmap = load_mod_preview_pixmap(entry, size=48, cache_dir=cache_dir)
    assert not pix2.isNull()
    assert pix2.size() == pix1.size()
    assert first_file.is_file()

    # Bump sprite_sheet.png mtime -> stale file should be pruned and replaced
    sheet_path: Path = mod_dir / "sprite_sheet.png"
    old_mtime: float = sheet_path.stat().st_mtime
    os.utime(sheet_path, (old_mtime + 10, old_mtime + 10))
    clear_mod_preview_cache()
    pix3: QPixmap = load_mod_preview_pixmap(entry, size=48, cache_dir=cache_dir)
    assert not pix3.isNull()
    updated_files: list[Path] = list(cache_dir.glob("*.png"))
    assert len(updated_files) == 1
    assert updated_files[0].name != first_file.name


def test_mod_meta_disk_cache_reuses_and_clears(tmp_path: Path) -> None:
    mods_dir: Path = tmp_path / "mods"
    mod_dir: Path = _make_sample_mod(mods_dir)
    meta_cache_path: Path = tmp_path / "mod_meta_cache.json"

    clear_mod_meta_disk_cache(meta_cache_path)
    invalidate_mod_list_cache(mods_dir)

    with patch.object(discovery, "get_mod_meta_cache_path", return_value=meta_cache_path):
        entries: list[ModEntryInfo] = get_detailed_mod_list(mods_dir, force_refresh=True)
        assert len(entries) == 1
        assert entries[0].display_name == "Sample Pet"
        assert meta_cache_path.is_file()

        # Simulate fresh process restart: clear memory state, keep disk file
        discovery._DISK_META_CACHE.clear()
        discovery._DISK_META_LOADED = False
        discovery._DISK_META_DIRTY = False
        invalidate_mod_list_cache(mods_dir)

        with patch("builtins.open", side_effect=AssertionError("should use disk cache")):
            entries_cached = get_detailed_mod_list(mods_dir, force_refresh=True)
        assert len(entries_cached) == 1
        assert entries_cached[0].display_name == "Sample Pet"

        # Editing config.json invalidates entry automatically
        cfg_path: Path = mod_dir / "config.json"
        new_cfg: dict[str, Any] = json.loads(cfg_path.read_text(encoding="utf-8"))
        new_cfg["name"] = "Updated Pet"
        cfg_path.write_text(json.dumps(new_cfg), encoding="utf-8")
        old_mtime = cfg_path.stat().st_mtime
        os.utime(cfg_path, (old_mtime + 5, old_mtime + 5))

        entries_updated: list[ModEntryInfo] = get_detailed_mod_list(
            mods_dir, force_refresh=True
        )
        assert entries_updated[0].display_name == "Updated Pet"

        clear_mod_meta_disk_cache(meta_cache_path)
        assert not meta_cache_path.exists()


def test_app_cache_stats_and_clear_include_mod_caches(tmp_path: Path) -> None:
    app_data: Path = tmp_path / "app_data"
    previews_dir: Path = app_data / "cache" / "mod_previews"
    previews_dir.mkdir(parents=True)
    (previews_dir / "abc.png").write_bytes(b"12345")
    meta_file: Path = app_data / "cache" / "mod_meta_cache.json"
    meta_file.write_text('{"version": 1, "entries": {}}', encoding="utf-8")

    stats = get_cache_storage_stats(app_data_dir=app_data, preserve_avatar_path="")
    assert stats.media_count == 1
    assert stats.media_bytes == 5
    assert stats.metadata_count == 1
    assert stats.total_count == 2

    removed, freed = clear_app_caches(app_data_dir=app_data, preserve_avatar_path="")
    assert removed == 2
    assert freed > 0
    assert not (previews_dir / "abc.png").exists()
    assert not meta_file.exists()


def test_smart_hardware_accel_evaluation_and_settings_clamping(tmp_path: Path) -> None:
    caps = probe_hardware_capabilities(force_refresh=True)
    assert isinstance(caps.summary, str) and caps.summary

    cfg_auto = AppSettings(
        hardware_acceleration_mode=HardwareAccelerationMode.AUTO,
        hardware_accel_threshold=200,
    )
    low = evaluate_accel_status(50, cfg_auto)
    assert low.engaged is False
    assert low.active_backend == AccelBackendKind.CPU_SCALAR

    high = evaluate_accel_status(250, cfg_auto)
    assert high.engaged is True
    assert high.active_backend == caps.preferred_high_load_backend

    cfg_off = AppSettings(
        hardware_acceleration_mode=HardwareAccelerationMode.OFF,
        hardware_accel_threshold=50,
    )
    assert evaluate_accel_status(5000, cfg_off).engaged is False

    cfg_always = AppSettings(
        hardware_acceleration_mode=HardwareAccelerationMode.ALWAYS,
        hardware_accel_threshold=5000,
    )
    assert evaluate_accel_status(1, cfg_always).engaged is True

    settings_file: Path = tmp_path / "settings.json"
    with patch("pytoningans.core.settings.get_settings_path", return_value=settings_file):
        mgr = SettingsManager()
        mgr.update_settings(
            hardware_acceleration_mode="invalid_mode",
            hardware_accel_threshold=10,
        )
        assert mgr.settings.hardware_acceleration_mode == HardwareAccelerationMode.AUTO
        assert mgr.settings.hardware_accel_threshold == 50

        mgr.update_settings(
            hardware_acceleration_mode=HardwareAccelerationMode.ALWAYS,
            hardware_accel_threshold=99999,
        )
        reloaded = SettingsManager()
        assert (
            reloaded.settings.hardware_acceleration_mode
            == HardwareAccelerationMode.ALWAYS
        )
        assert reloaded.settings.hardware_accel_threshold == 5000


def test_batched_particle_field_physics_bounce_and_expiry() -> None:
    field = BatchedParticleField(max_particles=100)
    added: int = field.spawn_burst(50.0, 10.0, 20, lifetime=0.5)
    assert added == 20
    assert field.count == 20

    # Obstacle right under particles catches falling items
    obstacle = QRect(0, 40, 200, 20)
    surviving: int = field.step(0.05, 300.0, 300.0, obstacle_rects=[obstacle])
    assert surviving == 20
    assert all(y >= 0.0 for y in field.ys)

    # Advance past lifetime so swap-remove empties the buffer cleanly
    assert field.step(1.0, 300.0, 300.0) == 0
    assert field.count == 0


def test_crud_system_sound_cues_fire_on_modder_panels(qapp: QApplication) -> None:
    mock_controller = MagicMock()
    mock_controller.manager.plain_dialogue = []
    mock_controller.manager.death_dialogue = []
    mock_controller.manager.window_triggers = []
    mock_controller.get_instance_names.return_value = []

    calls: list[SystemSound] = []

    def _record(sound: SystemSound) -> bool:
        calls.append(sound)
        return True

    with patch.object(AudioManager.get(), "play_ui_action", side_effect=_record):
        # Instance names CRUD
        names_panel = InstanceNamesPanel(mock_controller)
        with patch.object(QInputDialog, "getText", return_value=("Buddy", True)):
            names_panel._on_add_name()
        names_panel.names_list.setCurrentRow(0)
        with patch.object(QInputDialog, "getText", return_value=("Pal", True)):
            names_panel._on_edit_name()
        with patch.object(
            QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes
        ):
            names_panel._on_clear_all()

        # Extra hitboxes CRUD
        hb_group = ExtraHitboxesGroup()
        hb_group._on_add()
        hb_group._on_duplicate()
        hb_group._on_remove()

        # Dialogue CRUD (remove path)
        dlg_panel = DialoguePanel(mock_controller)
        dlg_panel.plain_dialogue_list.addItem("hello")
        dlg_panel.plain_dialogue_list.setCurrentRow(0)
        dlg_panel._on_remove_plain_dialogue()

    assert calls == [
        SystemSound.ACTION_CREATE,
        SystemSound.ACTION_EDIT,
        SystemSound.ACTION_DELETE,
        SystemSound.ACTION_CREATE,
        SystemSound.ACTION_CREATE,
        SystemSound.ACTION_DELETE,
        SystemSound.ACTION_DELETE,
    ]
    names_panel.deleteLater()
    hb_group.deleteLater()
    dlg_panel.deleteLater()
    qapp.processEvents()
