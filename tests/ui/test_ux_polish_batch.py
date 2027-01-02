"""Unit and headless UI tests for Batch 1: RingLoader, Verbose Stats, and Pill widgets."""
from __future__ import annotations

import warnings
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

from PySide6.QtGui import QColor

from pytoningans.core.entity.indicators.stats_overlay import StatsOverlayWindow
from pytoningans.core.hardware_accel import BatchedParticleField
from pytoningans.core.mod_manager.discovery import ModEntryInfo
from pytoningans.core.mod_manager.security import SecurityRiskLevel, SecurityReport
from pytoningans.core.settings import HardwareAccelerationMode, SettingsManager
from pytoningans.core.updater import (
    ReleaseAssetInfo,
    UpdateCheckResult,
    UpdateCheckStatus,
)
from pytoningans.ui.loading_screen import RingLoadingOverlay, run_with_ring_loading
from pytoningans.ui.mod_catalog.models import CatalogFolderInfo
from pytoningans.ui.mod_catalog.picker_popup import ModPickerPopup
from pytoningans.ui.mod_inspector.security_panel import SecurityOverviewWidget
from pytoningans.ui.mod_manager_hub.preview_card import ModPreviewCard
from pytoningans.ui.settings_dialog.dialog import SettingsDialog
from pytoningans.ui.theme import (
    DARK_PALETTE,
    PillGroupWidget,
    PillTone,
    apply_theme,
    apply_theme_with_loading,
)
from pytoningans.ui.updater.dialog import AppUpdateDialog

if TYPE_CHECKING:
    from pathlib import Path
    from PySide6.QtWidgets import QApplication


def test_ring_loading_overlay_and_theme_switch_progress(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    overlay = RingLoadingOverlay("Testing...", "Step 1")
    try:
        overlay.set_status("Testing...", "Step 2")
        assert overlay.status_label.text() == "Testing..."
        assert overlay.detail_label.text() == "Step 2"
        overlay.grab()  # paintEvent smoke check
    finally:
        overlay.finish()
        assert overlay._spinner._timer.isActive() is False
        overlay.deleteLater()

    captured: list[str] = []
    result: int = run_with_ring_loading(
        "Working...",
        lambda ov: (ov.set_status("Working...", "Almost done"), 42)[1],
    )
    assert result == 42

    apply_theme("light", on_progress=captured.append)
    assert any("Building theme styles" in msg for msg in captured)
    assert any("Applying stylesheet" in msg for msg in captured)

    # Round-trip back to dark via apply_theme_with_loading
    qss = apply_theme_with_loading("dark")
    assert "PillTagInfo" in qss
    assert "BannerStrip" in qss
    qapp.processEvents()


def test_show_fps_verbose_setting_and_developer_tab_sync(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    dlg = SettingsDialog(defer_initial_load=False)
    try:
        dev = dlg.developer_tab
        assert dev.show_fps_cb.isChecked() is False
        assert dev.show_fps_verbose_cb.isChecked() is False
        assert dev.show_fps_verbose_cb.isEnabled() is False

        dev.show_fps_cb.setChecked(True)
        assert dev.show_fps_verbose_cb.isEnabled() is True
        dev.show_fps_verbose_cb.setChecked(True)
        assert dev.collect_values()["show_fps_verbose"] is True

        # External toggle via SettingsManager (simulates overlay context menu)
        isolated_settings.update_settings(show_fps=True, show_fps_verbose=False)
        qapp.processEvents()
        assert dev.show_fps_cb.isChecked() is True
        assert dev.show_fps_verbose_cb.isChecked() is False
        assert dev.show_fps_verbose_cb.isEnabled() is True

        # Persistence across reload
        isolated_settings.update_settings(show_fps_verbose=True)
        reloaded = SettingsManager()
        assert reloaded.settings.show_fps_verbose is True
    finally:
        dlg.force_close()
        dlg.deleteLater()
        qapp.processEvents()


def test_stats_overlay_compact_verbose_and_cleanup(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    living = MagicMock()
    living.is_dead = False
    dead = MagicMock()
    dead.is_dead = True

    world = MagicMock()
    world.is_particle_system_active = True
    world.is_sandbox_active = False
    world.particle_manager.active_particles = [1, 2, 3]
    world.particle_manager.active_emitters = [1]
    world.batched_field = BatchedParticleField(max_particles=50)
    world.batched_field.add_particle(10.0, 10.0, 0.0, 0.0, radius=2.0, lifetime=5.0)
    world.batched_field.add_particle(20.0, 20.0, 0.0, 0.0, radius=2.0, lifetime=5.0)
    world.batched_particle_count = world.batched_field.count

    fake_em = MagicMock()
    fake_em.active_entities = [living, dead]
    fake_em.active_structures = [object()]
    fake_em.active_items = [object(), object(), object()]
    fake_em.active_worlds = [world]
    fake_em.time_scale = 1.5
    fake_em.is_paused = False

    isolated_settings.update_settings(
        show_fps_verbose=False,
        hardware_acceleration_mode=HardwareAccelerationMode.ALWAYS,
    )

    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        overlay = StatsOverlayWindow(fake_em)
        compact_w, compact_h = overlay.width(), overlay.height()
        overlay.update_stats(16, sim_ticks=1)
        overlay.refresh_now()
        overlay.grab()  # compact paintEvent

        isolated_settings.update_settings(show_fps_verbose=True)
        qapp.processEvents()
        assert overlay.width() > compact_w
        assert overlay.height() > compact_h
        for _ in range(4):
            overlay.update_stats(20, sim_ticks=1)
        overlay.refresh_now()
        snap = overlay._snapshot
        assert snap.living_count == 1
        assert snap.dead_count == 1
        assert snap.structure_count == 1
        assert snap.item_count == 3
        assert snap.particle_count == 3
        assert snap.batched_particle_count == 2
        assert snap.emitter_count == 1
        assert snap.world_count == 1
        assert snap.accel_engaged is True
        assert abs(snap.sim_tps - (5000.0 / 96.0)) < 0.1
        overlay.grab()  # verbose paintEvent

        overlay.cleanup()
        overlay.cleanup()
        overlay.close()
        overlay.deleteLater()
        qapp.processEvents()


def test_pill_group_reuse_flow_and_empty_hide(qapp: QApplication) -> None:
    apply_theme("dark")
    group = PillGroupWidget()
    try:
        assert group.styleSheet() == ""
        assert group.objectName() == "PillGroupWidget"
        assert group.isHidden() is True
        group.set_pills([
            ("Entity", PillTone.ENTITY),
            ("Standalone", PillTone.NEUTRAL),
            ("v0.16.0", PillTone.MUTED),
        ])
        assert group.isHidden() is False
        assert group.pill_texts() == ["Entity", "Standalone", "v0.16.0"]
        first_widget = group._pills[0]

        # Render check: child PillBadge must paint its styled capsule background
        group.resize(320, 40)
        group.show()
        qapp.processEvents()
        pill_img = first_widget.grab().toImage()
        expected_bg = QColor(DARK_PALETTE.badge_entity_bg)
        matched_bg = False
        for px in range(pill_img.width()):
            for py in range(pill_img.height()):
                c = pill_img.pixelColor(px, py)
                if (
                    abs(c.red() - expected_bg.red()) <= 3
                    and abs(c.green() - expected_bg.green()) <= 3
                    and abs(c.blue() - expected_bg.blue()) <= 3
                ):
                    matched_bg = True
                    break
            if matched_bg:
                break
        assert matched_bg is True

        # Reuses existing PillBadge instances in place
        group.set_pills([
            ("Structure", PillTone.STRUCTURE),
            ("Pack: Demo", PillTone.PACK),
        ])
        assert len(group._pills) == 2
        assert group._pills[0] is first_widget
        assert group.pill_texts() == ["Structure", "Pack: Demo"]
        assert group._flow.hasHeightForWidth() is True
        assert group._flow.heightForWidth(120) >= group._flow.heightForWidth(600)

        group.clear()
        assert group.pill_texts() == []
        assert group.isHidden() is True
    finally:
        group.deleteLater()
        qapp.processEvents()


def test_ui_surfaces_render_pill_badges(
    qapp: QApplication,
    isolated_settings: SettingsManager,
    tmp_path: Path,
) -> None:
    mod_dir = tmp_path / "demo_mod"
    mod_dir.mkdir()
    entry = ModEntryInfo(
        mod_id="demo_mod",
        display_name="Demo Mod",
        entity_type="item",
        is_static=False,
        folder_path=mod_dir,
        app_version="0.16.0",
        tags=["cute", "bouncy"],
    )
    folder = CatalogFolderInfo(
        folder_key="pack:demo",
        name="Demo Pack",
        is_standalone=False,
        entries=[entry],
        version="1.2.0",
        app_version="0.16.0",
        author="MetaDusk",
        tags=["fun", "starter"],
    )

    card = ModPreviewCard()
    try:
        card.show_folder(folder)
        assert "1 mod" in card.meta_pills.pill_texts()
        assert "v1.2.0" in card.meta_pills.pill_texts()
        assert card.tags_pills.pill_texts() == ["fun", "starter"]

        card.show_entry(entry)
        assert "Item" in card.meta_pills.pill_texts()
        assert "Standalone" in card.meta_pills.pill_texts()
        assert card.tags_pills.pill_texts() == ["cute", "bouncy"]
    finally:
        card.deleteLater()

    mm = MagicMock()
    mm.get_detailed_mod_list.return_value = [entry]
    mm.get_available_packs.return_value = []
    picker = ModPickerPopup(
        mm, current_mod_id="demo_mod", defer_initial_populate=True
    )
    try:
        picker.finish_initial_populate()
        assert picker.preview_meta_pills.pill_texts()
        assert picker.preview_tags_pills.pill_texts() == ["cute", "bouncy"]
    finally:
        picker.close()
        picker.deleteLater()

    sec = SecurityOverviewWidget()
    try:
        report = SecurityReport(
            target_name="Demo Mod",
            target_path=mod_dir,
            risk_level=SecurityRiskLevel.LOW,
            is_safe=True,
            issues=[],
            capabilities=["Network Access", "File Write"],
            scanned_files=["behavior.py"],
        )
        sec.set_report(report)
        assert sec.caps_pills.pill_texts() == ["Network Access", "File Write"]
        assert sec.caps_empty_lbl.isHidden() is True
    finally:
        sec.deleteLater()

    upd = AppUpdateDialog()
    try:
        res = UpdateCheckResult(
            status=UpdateCheckStatus.UPDATE_AVAILABLE,
            current_version="0.16.0",
            latest_version="0.17.0",
            release_name="v0.17.0",
            release_url="https://example.com",
            release_notes="Test notes",
            published_at="2027-01-01T00:00:00Z",
            installer_asset=ReleaseAssetInfo(
                name="PyToNingans-Setup.exe",
                download_url="https://example.com/setup.exe",
                size_bytes=1024 * 1024,
            ),
        )
        upd.apply_check_result(res)
        assert upd.status_detail_lbl.isHidden() is True
        assert any("Current: v0.16.0" in t for t in upd.status_detail_pills.pill_texts())
    finally:
        upd.close()
        upd.deleteLater()

    qapp.processEvents()
