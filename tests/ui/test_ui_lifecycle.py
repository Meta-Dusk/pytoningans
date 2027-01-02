"""Headless Qt UI lifecycle, shutdown warning, and ModEditor preload/unsaved tests."""
from __future__ import annotations

import json
import warnings
from typing import TYPE_CHECKING

import pytest
from PySide6.QtWidgets import QMessageBox, QPushButton, QWidget

from pytoningans.core.entity_manager import EntityManager
from pytoningans.core.mod_manager import ModManager
from pytoningans.ui.developer_console import DeveloperConsoleDialog
from pytoningans.ui.mod_editor import ModEditorWindow
from pytoningans.ui.mod_editor.panels.audio_preview_bar import AudioPreviewBar
from pytoningans.ui.notifications.dialog import NotificationsDialog
from pytoningans.ui.notifications.indicator import NotificationIndicatorWidget
from pytoningans.ui.loading_screen import StartupLoadingScreen
from pytoningans.ui.settings_dialog.dialog import SettingsDialog, SettingsTab
from pytoningans.ui.theme import apply_theme
from pytoningans.ui.title_bar import CustomTitleBar
from pytoningans.ui.ui_animations import UiMotionFilter, mark_no_motion

if TYPE_CHECKING:
    from typing import Any
    from PySide6.QtWidgets import QApplication
    from pytoningans.core.settings import SettingsManager


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_idempotent_shutdown_disconnects_zero_runtime_warnings(
    qapp: QApplication,
    isolated_settings: SettingsManager,
    make_sample_mod: Any,
    theme: str,
) -> None:
    mods_root = make_sample_mod("lifecycle_mod")
    mm = ModManager(mods_root.as_posix())
    em = EntityManager(mm)
    apply_theme(theme)

    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        s_dlg = SettingsDialog(defer_initial_load=False)
        n_dlg = NotificationsDialog()
        c_dlg = DeveloperConsoleDialog(em)
        host = QWidget()
        bar = AudioPreviewBar(host)
        tb = CustomTitleBar(host, "Test")
        ind = NotificationIndicatorWidget(host)

        for dlg in (s_dlg, n_dlg, c_dlg):
            dlg.force_close()
            dlg.deleteLater()
        # Simulate second close from _close_open_windows()
        for dlg in (s_dlg, n_dlg, c_dlg):
            dlg.close()
        for tab in s_dlg._tab_widgets:
            tab.cleanup()
        bar.cleanup()
        bar.cleanup()
        ind.cleanup()
        ind.cleanup()
        tb._on_destroyed()
        tb._on_destroyed()
        host.close()
        host.deleteLater()
        qapp.processEvents()

    ModManager.clear_mod_cache("lifecycle_mod")


def test_mod_editor_preload_hide_and_unsaved_tracking(
    qapp: QApplication,
    isolated_settings: SettingsManager,
    make_sample_mod: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mods_root = make_sample_mod("edit_mod", name="Original Name")
    mm = ModManager(mods_root.as_posix())
    editor = ModEditorWindow(mm, defer_initial_load=True)
    try:
        # Preloaded hidden shell has no active preview timer
        assert editor.anim_sys._preview_timer.isActive() is False
        assert editor.load_mod("edit_mod", defer_warnings=True) is True
        assert editor.has_unsaved_changes() is False
        assert editor.unsaved_badge.isHidden() is True
        assert not editor.windowTitle().endswith(" *")

        # Editing Display Name marks unsaved immediately
        editor.name_input.setText("Modified Name")
        assert editor.has_unsaved_changes() is True
        assert editor.unsaved_badge.isHidden() is False
        assert editor.windowTitle().endswith(" *")

        # Reverting back clears dirty state automatically
        editor.name_input.setText("Original Name")
        assert editor.has_unsaved_changes() is False
        assert editor.unsaved_badge.isHidden() is True
        assert not editor.windowTitle().endswith(" *")

        # Show editor, edit, and cancel close -> stays visible & dirty
        editor.prepare_for_show()
        editor.show()
        editor.name_input.setText("Pending Save")
        assert editor.has_unsaved_changes() is True

        def _click_button_with_text(target_text: str) -> None:
            def _fake_exec(self: QMessageBox) -> int:
                for btn in self.buttons():
                    if btn.text() == target_text:
                        if isinstance(btn, QPushButton):
                            self.setDefaultButton(btn)
                        btn.click()
                        break
                return 0

            monkeypatch.setattr(QMessageBox, "exec", _fake_exec)

        _click_button_with_text("Cancel")
        editor.close()
        assert editor.isVisible() is True
        assert editor.has_unsaved_changes() is True

        # Discard reloads disk state and hides (does not destroy)
        _click_button_with_text("Discard")
        editor.close()
        assert editor.isVisible() is False
        assert editor.has_unsaved_changes() is False
        assert editor.controller.get_mod_name() == "Original Name"

        # Save persists to config.json and hides cleanly
        editor.prepare_for_show()
        editor.show()
        editor.name_input.setText("Saved Name")
        _click_button_with_text("Save")
        editor.close()
        assert editor.isVisible() is False
        assert editor.has_unsaved_changes() is False
        saved_json = json.loads(
            (mods_root / "edit_mod" / "config.json").read_text("utf-8")
        )
        assert saved_json["name"] == "Saved Name"
    finally:
        editor.force_close()
        editor.deleteLater()
        qapp.processEvents()
        ModManager.clear_mod_cache("edit_mod")


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_settings_dialog_splits_combat_and_graphics_tabs(
    qapp: QApplication,
    isolated_settings: SettingsManager,
    theme: str,
) -> None:
    apply_theme(theme)
    dlg = SettingsDialog(defer_initial_load=False)
    try:
        assert dlg.tabs.count() == 8
        assert dlg.tabs.tabText(SettingsTab.Combat) == "Combat"
        assert dlg.tabs.tabText(SettingsTab.Graphics) == "Graphics"
        assert dlg.tabs.tabText(SettingsTab.Keybinds) == "Keybinds"
        assert hasattr(dlg.graphics_tab, "run_benchmark_btn")
        assert hasattr(dlg.graphics_tab, "startup_anim_cb")
        assert hasattr(dlg.graphics_tab, "shutdown_anim_cb")
        assert hasattr(dlg.graphics_tab, "ui_animations_cb")
        assert hasattr(dlg.audio_tab, "test_create_btn")
        assert hasattr(dlg.audio_tab, "test_edit_btn")
        assert hasattr(dlg.audio_tab, "test_delete_btn")
        sheet = qapp.styleSheet()
        assert "QPushButton#TitleBarBtn:hover" in sheet
        assert "QPushButton#TitleBarBtn:pressed" in sheet
        assert "background-color:" in sheet.split("QPushButton#TitleBarBtn:hover", 1)[1].split("}", 1)[0]
    finally:
        dlg.force_close()
        dlg.deleteLater()
        qapp.processEvents()


def test_startup_intro_and_ui_motion_filter_safe_offscreen(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    splash = StartupLoadingScreen()
    outro_calls: list[int] = []
    try:
        splash.play_intro(duration_ms=250)
        splash.skip_intro()
        assert splash._stack.currentWidget() is splash._loading_page
        before = splash.progress_bar._shimmer_pos
        splash.set_progress(45, "Loading...", "Shimmer check")
        assert splash.progress_bar._shimmer_pos != before
        splash.grab()  # determinate shimmer paintEvent
        splash.set_indeterminate("Working...")
        splash.grab()  # indeterminate marquee shimmer paintEvent
        splash.play_outro(duration_ms=250, on_finished=lambda: outro_calls.append(1))
        splash.skip_outro()
        assert outro_calls == [1]
    finally:
        splash.finish()
        assert splash.progress_bar._shimmer_timer.isActive() is False
        splash.deleteLater()

    motion = UiMotionFilter(qapp)
    btn = QWidget()
    mark_no_motion(btn)
    assert btn.property("_pyto_no_motion") is True
    assert motion is not None
    btn.deleteLater()
    qapp.processEvents()
