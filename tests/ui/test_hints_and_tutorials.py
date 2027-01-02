"""Headless Qt & unit tests for revamped Hint Popups and Interactive Tutorials."""
from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pytoningans.core.mod_manager import ModManager
from pytoningans.core.settings import SettingsManager
from pytoningans.ui.context_menu.helpers import create_info_row
from pytoningans.ui.hints import (
    HintButton,
    HintManager,
    HintSpec,
    attach_hint,
    clean_hint_title,
    hint_spec_from_text,
    set_window_help_topic,
)
from pytoningans.ui.mod_editor.components.helpers import (
    create_info_label,
    create_info_widget,
)
from pytoningans.ui.mod_editor.window import ModEditorWindow

if TYPE_CHECKING:
    from pathlib import Path
    from typing import Callable, Optional
    from PySide6.QtWidgets import QApplication
    from pytoningans.ui.hints import HintPopup
from pytoningans.ui.mod_manager_hub.hub import ModManagerHub
from pytoningans.ui.settings_dialog.dialog import SettingsDialog, SettingsTab
from pytoningans.ui.sprite_editor.window import SpriteEditorWindow
from pytoningans.ui.theme import PillBadge, apply_theme
from pytoningans.ui.tool_tip import ToolTipLabel
from pytoningans.ui.tutorial import (
    TourId,
    TutorialCalloutCard,
    TutorialManager,
    TutorialSpotlightOverlay,
    TutorialWelcomeDialog,
    get_tour_definition,
    list_all_tours,
)


@pytest.fixture(autouse=True)
def _cleanup_global_managers(qapp: QApplication) -> object:
    yield
    TutorialManager.get().stop()
    TutorialManager.get().clear_window_openers()
    HintManager.get().hide_popup()
    HintManager.get().set_help_opener(None)
    qapp.processEvents()


def test_hint_models_and_legacy_helpers_upgraded(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    assert clean_hint_title("Plain Dialogue (12):") == "Plain Dialogue"
    assert clean_hint_title("   ", fallback="Fallback") == "Fallback"

    spec = hint_spec_from_text(
        "Plain Dialogue (3):",
        "Lines spoken while wandering.\nTip: Press Ctrl+G to group.\n- Keep it short.",
        shortcuts=("Ctrl+G",),
        help_topic="builtin:mod_editor",
    )
    assert spec.title == "Plain Dialogue"
    assert spec.summary == "Lines spoken while wandering."
    assert spec.tips == ("Press Ctrl+G to group.", "Keep it short.")
    assert spec.shortcuts == ("Ctrl+G",)

    # Verify all legacy [?] helpers now embed clickable HintButton instead of ToolTipLabel.
    for row in (
        create_info_label("Field:", "Some description."),
        create_info_widget(QLabel("Widget (0):"), "Another description."),
        create_info_row("Action:", "Context info."),
    ):
        try:
            assert row.findChild(HintButton) is not None
            assert row.findChild(ToolTipLabel) is None
        finally:
            row.deleteLater()


def test_hint_popup_render_toggle_and_help_link(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    opened_topics: list[Optional[str]] = []
    hm = HintManager.get()
    hm.set_help_opener(opened_topics.append)

    host = QWidget()
    layout = QVBoxLayout(host)
    spec = HintSpec(
        title="Audio Engine",
        summary="Controls optional QtMultimedia playback.",
        tips=("Use .wav for instant SFX.", "Use .ogg for loops."),
        shortcuts=("F1", "Esc"),
        category="Audio",
        help_topic="builtin:physics_limits",
    )
    btn = HintButton(spec, host)
    layout.addWidget(btn)
    host.resize(240, 120)
    host.show()
    qapp.processEvents()

    try:
        btn.click()
        qapp.processEvents()
        assert hm.is_popup_visible is True
        popup: Optional[HintPopup] = hm._popup
        assert popup is not None
        assert popup.title_lbl.text() == "Audio Engine"
        assert popup.category_pill.text() == "Audio"
        assert popup.shortcuts_pills.pill_texts() == ["F1", "Esc"]
        assert popup.help_link_btn.isVisible() is True
        assert isinstance(popup.category_pill, PillBadge)

        # Offscreen render smoke test in both themes
        apply_theme("dark")
        pix = popup.grab()
        assert not pix.isNull()
        popup.refresh_theme()
        apply_theme("light")
        assert not popup.grab().isNull()
        apply_theme("dark")

        # Clicking Help & Docs hides popup and forwards topic_id
        popup.help_link_btn.click()
        qapp.processEvents()
        assert hm.is_popup_visible is False
        assert opened_topics == ["builtin:physics_limits"]

        # Re-open and hide via manager toggle
        hm.toggle_for_widget(btn, spec)
        assert hm.is_popup_visible is True
        hm.toggle_for_widget(btn, spec)
        assert hm.is_popup_visible is False
    finally:
        hm.hide_popup()
        host.close()
        host.deleteLater()
        qapp.processEvents()


def test_f1_contextual_hint_resolution_and_fallback(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    opened_topics: list[Optional[str]] = []
    hm = HintManager.get()
    hm.set_help_opener(opened_topics.append)

    win = QWidget()
    set_window_help_topic(win, "builtin:controls")
    layout = QVBoxLayout(win)

    attached_btn = QPushButton("Attached", win)
    attach_hint(
        attached_btn,
        HintSpec(title="Attached Tip", summary="Explicit spec.", category="Test"),
    )
    layout.addWidget(attached_btn)

    info_lbl = QLabel("Paired:", win)
    info_row = create_info_widget(info_lbl, "Paired hint body.")
    layout.addWidget(info_row)

    tooltip_btn = QPushButton("Plain Tooltip", win)
    tooltip_btn.setToolTip("Simple tooltip message.")
    layout.addWidget(tooltip_btn)

    bare_lbl = QLabel("Bare", win)
    layout.addWidget(bare_lbl)

    win.show()
    qapp.processEvents()

    try:
        # 1. Explicit attached HintSpec
        assert hm.trigger_contextual_hint(candidate=attached_btn) is True
        assert hm._popup is not None
        assert hm._popup.title_lbl.text() == "Attached Tip"
        hm.hide_popup()

        # 2. Sibling label inside create_info_widget
        assert hm.trigger_contextual_hint(candidate=info_lbl) is True
        assert hm._popup is not None
        assert hm._popup.title_lbl.text() == "Paired"
        hm.hide_popup()

        # 3. Plain widget with tooltip fallback
        assert hm.trigger_contextual_hint(candidate=tooltip_btn) is True
        assert hm._popup is not None
        assert hm._popup.title_lbl.text() == "Plain Tooltip"
        assert "Simple tooltip message." in hm._popup.body_lbl.text()
        hm.hide_popup()

        # 4. Bare widget with no tip falls back to window Help & Docs topic
        assert hm.trigger_contextual_hint(candidate=bare_lbl) is True
        assert hm.is_popup_visible is False
        assert opened_topics == ["builtin:controls"]
    finally:
        win.close()
        win.deleteLater()
        qapp.processEvents()


def test_tutorial_completed_setting_persistence(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    assert isolated_settings.settings.tutorial_completed is False
    isolated_settings.update_settings(tutorial_completed=True)
    reloaded = SettingsManager()
    assert reloaded.settings.tutorial_completed is True
    isolated_settings.reset_to_defaults()
    assert isolated_settings.settings.tutorial_completed is False


def test_all_seven_tours_registered_and_non_empty() -> None:
    tours = list_all_tours()
    ids = {t.tour_id for t in tours}
    assert ids == set(TourId)
    for tour in tours:
        assert len(tour.steps) >= 3
        assert get_tour_definition(tour.tour_id) is tour


def test_welcome_dialog_defaults_and_selection(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    dlg = TutorialWelcomeDialog()
    try:
        assert dlg.selected_tour_id == TourId.CONTROL_PANEL
        assert dlg.start_requested is False
        assert dlg.tour_combo.count() == len(TourId)
        assert not dlg.grab().isNull()

        idx: int = dlg.tour_combo.findData(TourId.SPRITE_EDITOR.value)
        assert idx >= 0
        dlg.tour_combo.setCurrentIndex(idx)
        dlg._on_start_clicked()
        assert dlg.start_requested is True
        assert dlg.selected_tour_id == TourId.SPRITE_EDITOR
    finally:
        dlg.close()
        dlg.deleteLater()
        qapp.processEvents()


def _walk_entire_tour(
    qapp: QApplication,
    tm: TutorialManager,
    tour_id: TourId,
    win: QWidget,
    *,
    after_start: Optional[Callable[[], None]] = None,
) -> None:
    finished_events: list[tuple[str, bool]] = []
    conn = tm.tour_finished.connect(
        lambda tid, done: finished_events.append((tid, done))
    )
    try:
        assert tm.start_tour(tour_id, win) is True
        qapp.processEvents()
        assert tm.is_active is True
        assert tm.active_tour_id == tour_id
        assert tm.current_step_index == 0

        if after_start is not None:
            after_start()

        overlay = tm._overlay
        card = tm._card
        assert isinstance(overlay, TutorialSpotlightOverlay)
        assert isinstance(card, TutorialCalloutCard)
        assert not overlay.grab().isNull()
        assert not card.grab().isNull()

        total: int = tm.total_steps
        for step_idx in range(1, total):
            tm.next_step()
            qapp.processEvents()
            assert tm.current_step_index == step_idx

        # Step back once then forward to finish
        tm.prev_step()
        qapp.processEvents()
        assert tm.current_step_index == max(0, total - 2)
        tm.next_step()
        qapp.processEvents()
        assert tm.current_step_index == total - 1
        assert card.next_btn.text() == "Finish"

        tm.next_step()
        qapp.processEvents()
        assert tm.is_active is False
        assert finished_events == [(tour_id.value, True)]
    finally:
        tm.stop()
        try:
            tm.tour_finished.disconnect(conn)
        except (RuntimeError, TypeError):
            pass


def test_interactive_tours_walkthrough_settings_sprite_editor_hub(
    qapp: QApplication,
    isolated_settings: SettingsManager,
    make_sample_mod: Callable[..., Path],
) -> None:
    tm = TutorialManager.get()
    mods_root: Path = make_sample_mod("tour_pet", name="Tour Pet")
    mm = ModManager(mods_root.as_posix())

    # 1. SettingsDialog tour (verifies auto-tab switching & completion persistence)
    settings_dlg = SettingsDialog(defer_initial_load=False)
    try:
        settings_dlg.show()
        _walk_entire_tour(
            qapp,
            tm,
            TourId.SETTINGS,
            settings_dlg,
            after_start=lambda: assert_tab(settings_dlg, SettingsTab.CreatorProfile),
        )
        assert isolated_settings.settings.tutorial_completed is True
        assert settings_dlg.tabs.currentIndex() == SettingsTab.Updates
    finally:
        settings_dlg.force_close()
        settings_dlg.deleteLater()
        qapp.processEvents()

    # 2. SpriteEditorWindow tour
    sprite_win = SpriteEditorWindow()
    try:
        sprite_win.show()
        _walk_entire_tour(qapp, tm, TourId.SPRITE_EDITOR, sprite_win)
    finally:
        sprite_win.force_close()
        sprite_win.deleteLater()
        qapp.processEvents()

    # 3. ModEditorWindow tour
    editor_win = ModEditorWindow(mm, initial_mod="tour_pet", defer_initial_load=True)
    try:
        editor_win.load_mod("tour_pet", defer_warnings=True)
        editor_win.show()
        _walk_entire_tour(qapp, tm, TourId.MOD_EDITOR, editor_win)
    finally:
        editor_win.force_close()
        editor_win.deleteLater()
        qapp.processEvents()

    # 4. ModManagerHub tour (with minimal fake main_menu reference)
    fake_main = MagicMock()
    fake_main.manager.mod_manager = mm
    hub = ModManagerHub(fake_main, defer_initial_refresh=True)
    try:
        hub.show()
        _walk_entire_tour(qapp, tm, TourId.MOD_MANAGER_HUB, hub)
    finally:
        hub.force_close()
        hub.deleteLater()
        qapp.processEvents()


def assert_tab(dlg: SettingsDialog, expected: SettingsTab) -> None:
    assert dlg.tabs.currentIndex() == int(expected)
    assert dlg.tabs.tabText(expected) in (
        "Profile",
        "Combat",
        "Graphics",
        "Audio",
        "Developer",
        "Discord",
        "Updates",
    )


def test_tutorial_stops_cleanly_when_host_window_closes(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    tm = TutorialManager.get()
    dlg = SettingsDialog(defer_initial_load=False)
    try:
        dlg.show()
        assert tm.start_tour(TourId.SETTINGS, dlg) is True
        assert tm.is_active is True
        # Closing the host window tears down overlay/card automatically
        dlg.force_close()
        qapp.processEvents()
        assert tm.is_active is False
    finally:
        tm.stop()
        dlg.deleteLater()
        qapp.processEvents()


def test_hint_manager_ignores_f1_while_tutorial_active(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtCore import QEvent

    tm = TutorialManager.get()
    hm = HintManager.get()
    opened: list[Optional[str]] = []
    hm.set_help_opener(opened.append)

    dlg = SettingsDialog(defer_initial_load=False)
    try:
        dlg.show()
        assert tm.start_tour(TourId.SETTINGS, dlg) is True
        key_ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F1, Qt.KeyboardModifier.NoModifier)
        assert hm.eventFilter(dlg, key_ev) is False
        assert opened == []
        assert hm.is_popup_visible is False
    finally:
        tm.stop()
        dlg.force_close()
        dlg.deleteLater()
        qapp.processEvents()


def test_tutorial_and_hint_audio_cues(
    qapp: QApplication,
    isolated_settings: SettingsManager,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pytoningans.core.audio import AudioManager, SystemSound

    played: list[SystemSound] = []
    audio_mgr = AudioManager.get()

    def _capture_action(
        sound: SystemSound,
        *,
        volume: float = 0.8,
        cooldown_ms: int = 70,
    ) -> bool:
        played.append(sound)
        return True

    monkeypatch.setattr(audio_mgr, "play_ui_action", _capture_action)

    # Hint popup cue
    host = QWidget()
    spec = HintSpec(title="Cue Tip", summary="Checks audio cue.", category="Audio")
    hint_btn = HintButton(spec, host)
    host.show()
    qapp.processEvents()
    try:
        hint_btn.click()
        qapp.processEvents()
        assert played == [SystemSound.ACTION_EDIT]
        HintManager.get().hide_popup()
    finally:
        host.close()
        host.deleteLater()
        qapp.processEvents()

    # Tutorial lifecycle cues: start -> next -> prev -> complete / skip / stop
    played.clear()
    tm = TutorialManager.get()
    dlg = SettingsDialog(defer_initial_load=False)
    try:
        dlg.show()
        assert tm.start_tour(TourId.SETTINGS, dlg) is True
        tm.next_step()
        tm.prev_step()
        tm.finish_tour(completed=True)
        assert played == [
            SystemSound.ACTION_CREATE,
            SystemSound.ACTION_EDIT,
            SystemSound.ACTION_EDIT,
            SystemSound.NOTIFICATION_BELL,
        ]

        played.clear()
        assert tm.start_tour(TourId.SETTINGS, dlg) is True
        tm.finish_tour(completed=False)
        assert played == [
            SystemSound.ACTION_CREATE,
            SystemSound.ACTION_DELETE,
        ]

        played.clear()
        assert tm.start_tour(TourId.SETTINGS, dlg) is True
        played.clear()
        tm.stop()
        assert played == []
    finally:
        tm.stop()
        dlg.force_close()
        dlg.deleteLater()
        qapp.processEvents()
