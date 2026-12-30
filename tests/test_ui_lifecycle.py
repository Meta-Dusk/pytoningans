"""Headless Qt UI lifecycle, shutdown warning, and ModEditor preload/unsaved tests."""
from __future__ import annotations

import json
import warnings
from typing import Any

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton, QWidget

from pytoningans.core.entity_manager import EntityManager
from pytoningans.core.mod_manager import ModManager
from pytoningans.core.settings import SettingsManager
from pytoningans.ui.developer_console import DeveloperConsoleDialog
from pytoningans.ui.mod_editor import ModEditorWindow
from pytoningans.ui.mod_editor.panels.audio_preview_bar import AudioPreviewBar
from pytoningans.ui.notifications.dialog import NotificationsDialog
from pytoningans.ui.notifications.indicator import NotificationIndicatorWidget
from pytoningans.ui.settings_dialog.dialog import SettingsDialog
from pytoningans.ui.theme import apply_theme
from pytoningans.ui.title_bar import CustomTitleBar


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
