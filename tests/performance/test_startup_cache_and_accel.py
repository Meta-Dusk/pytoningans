"""Tests for persistent startup caches, smart hardware accel, and CRUD UI SFX."""
from __future__ import annotations

import json, os
from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QGraphicsScene, QInputDialog, QMessageBox

from pytoningans.core.api import Colors, DotShape, Pos2D
from pytoningans.core.audio import AudioManager, SystemSound
from pytoningans.core.hardware_accel import (
    AccelBackendKind,
    BatchedParticleField,
    SpatialHashGrid,
    evaluate_accel_status,
    probe_hardware_capabilities,
)
from pytoningans.core.particle.particle_emitter import ParticleEmitter
from pytoningans.core.particle.particle_manager import ParticleManager
from pytoningans.core.particle.procedural_graphics import ProceduralGraphics
from pytoningans.core.particle.types import ParticleEmitterConfig
from pytoningans.ui.mod_browser.auth.config import AuthConfig
from pytoningans.ui.mod_browser.auth.session import AuthSessionStore
from pytoningans.ui.mod_editor.panels.animation_panel.preview_panel import (
    AnimationPreviewPanel,
)
from pytoningans.ui.settings_dialog.dialog import SettingsDialog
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

if TYPE_CHECKING:
    from pathlib import Path
    from typing import Any
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QApplication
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


def test_spatial_hash_grid_point_and_rect_queries() -> None:
    grid = SpatialHashGrid[str](cell_size=64.0)
    grid.insert_point("near", 10.0, 10.0)
    grid.insert_point("far", 500.0, 500.0)
    nearby = grid.query_radius(15.0, 15.0, 32.0)
    assert "near" in nearby
    assert "far" not in nearby

    rect_grid = SpatialHashGrid[tuple[str, int]](cell_size=64.0)
    box = ("big", 1)
    rect_grid.insert_rect(box, 0.0, 0.0, 200.0, 200.0)
    hits: list[tuple[str, int]] = rect_grid.query_rect(10.0, 10.0, 180.0, 180.0)
    assert hits == [box]


def test_auth_session_load_defers_keyring_read(tmp_path: Path) -> None:
    session_path: Path = tmp_path / "auth_session.json"
    now: float = 1_800_000_000.0
    session_path.write_text(
        json.dumps(
            {
                "expires_at": now - 10,
                "signed_in_at": now - 100,
                "last_active_at": now - 10,
                "session_expires_at": now + 86400 * 10,
                "remember_me": True,
                "user": {
                    "id": "uuid-cloud-user",
                    "username": "CloudTester",
                    "email": "c@example.com",
                },
            }
        ),
        encoding="utf-8",
    )
    cfg = AuthConfig()
    cfg.supabase_url = "https://example.supabase.co"
    cfg.supabase_pub_key = "pub-key"

    with patch(
        "pytoningans.ui.mod_browser.auth.session.keyring.get_password",
        side_effect=AssertionError("keyring must not be queried on startup load"),
    ):
        store = AuthSessionStore(cfg)
        store._session_path = session_path
        with (
            patch("pytoningans.ui.mod_browser.auth.session.time.time", return_value=now)
        ):
            store.load()
        assert store.current_session is not None
        assert store.current_session.refresh_token == ""
        assert store._refresh_token_loaded is False

    with patch(
        "pytoningans.ui.mod_browser.auth.session.keyring.get_password",
        return_value="lazy-refresh-token",
    ) as mock_get:
        token: str = store._ensure_refresh_token_loaded()
        assert token == "lazy-refresh-token"
        assert mock_get.call_count == 1
        assert store._ensure_refresh_token_loaded() == "lazy-refresh-token"
        assert mock_get.call_count == 1


def test_settings_dialog_size_tracks_profile_tab(
    qapp: QApplication, isolated_settings: SettingsManager
) -> None:
    dlg = SettingsDialog()
    try:
        profile_h: int = dlg.profile_tab.sizeHint().height()
        assert dlg.height() <= max(560, profile_h + 160)
    finally:
        dlg.force_close()
        dlg.deleteLater()
        qapp.processEvents()


def test_preview_panel_expand_and_restore(qapp: QApplication) -> None:
    panel = AnimationPreviewPanel()
    try:
        assert panel.is_expanded() is False
        panel.set_expanded(True, expanded_height=480)
        assert panel.is_expanded() is True
        assert panel.preview_label.height() == 480
        assert "Compact" in panel.expand_btn.text()
        panel.set_preview_height(220)
        assert panel.is_expanded() is False
        assert panel.preview_label.height() == 220
        assert "Expand" in panel.expand_btn.text()
    finally:
        panel.deleteLater()
        qapp.processEvents()


def test_particle_emitter_routes_to_batched_field_when_accel_engaged(
    qapp: QApplication, isolated_settings: SettingsManager
) -> None:
    isolated_settings.update_settings(
        hardware_acceleration_mode=HardwareAccelerationMode.ALWAYS
    )
    scene = QGraphicsScene(0, 0, 400, 300)
    field = BatchedParticleField(max_particles=200)
    pm = ParticleManager(scene, batched_field=field)
    cfg = ParticleEmitterConfig(
        pixmap=DotShape(radius=4, color="#60a5fa"),
        pos=Pos2D(50.0, 50.0),
        rate=100.0,
        duration=1.0,
    )
    assert pm.can_use_batched_emitter(cfg) is True
    emitter = ParticleEmitter(pm, cfg)
    emitter.update(0.1)
    assert field.count == 10
    assert len(pm.active_particles) == 0
    scene.clear()
    scene.deleteLater()


def test_to_qcolor_and_batched_emitter_color_inputs(
    qapp: QApplication,
) -> None:
    class _DuckColor:
        def rgba(self) -> int:
            return 0x80112233

    duck = _DuckColor()
    assert ProceduralGraphics.to_qcolor(QColor(1, 2, 3, 255)).rgba() == 0xFF010203
    assert ProceduralGraphics.to_qcolor(Qt.GlobalColor.green) == QColor(
        Qt.GlobalColor.green
    )
    assert ProceduralGraphics.to_qcolor(Colors.red).name() == "#ff0000"
    assert ProceduralGraphics.to_qcolor((10, 20, 30)).rgba() == QColor(10, 20, 30).rgba()
    assert (
        ProceduralGraphics.to_qcolor((10, 20, 30, 128)).rgba()
        == QColor(10, 20, 30, 128).rgba()
    )
    assert ProceduralGraphics.to_qcolor("#60a5fa").name() == "#60a5fa"
    assert ProceduralGraphics.to_qcolor(duck).rgba() == 0x80112233  # type: ignore[arg-type]

    scene = QGraphicsScene(0, 0, 200, 200)
    field = BatchedParticleField(max_particles=20)
    pm = ParticleManager(scene, batched_field=field)
    samples: list[tuple[Any, int]] = [
        (QColor(1, 2, 3, 255), 0xFF010203),
        (Qt.GlobalColor.green, QColor(Qt.GlobalColor.green).rgba()),
        (Colors.red, QColor(Qt.GlobalColor.red).rgba()),
        ((10, 20, 30), QColor(10, 20, 30).rgba()),
        ((10, 20, 30, 128), QColor(10, 20, 30, 128).rgba()),
        ("#60a5fa", QColor("#60a5fa").rgba()),
        (duck, 0x80112233),
    ]
    try:
        for idx, (raw_color, expected_argb) in enumerate(samples):
            cfg = ParticleEmitterConfig(pixmap=DotShape(radius=3, color=raw_color))
            assert pm.spawn_batched_from_emitter(
                cfg, Pos2D(10.0, 10.0), Pos2D(0.0, 0.0), 1.0
            )
            assert field.colors_argb[idx] == expected_argb
    finally:
        pm.cleanup()
        scene.clear()
        scene.deleteLater()
