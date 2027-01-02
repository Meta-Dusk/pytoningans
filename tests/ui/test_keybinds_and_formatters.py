"""Unit and headless Qt tests for Keybinds, KeyboardMap, and Rich Formatters."""
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent

from pytoningans.core.keybinds import (
    KeybindAction,
    KeybindManager,
    KeybindScope,
    extract_base_key_token,
    find_keybind_conflicts,
    format_key_display,
    key_event_to_sequence,
    list_keybind_specs,
    normalize_key_sequence,
)
from pytoningans.core.settings import SettingsManager
from pytoningans.ui.help_dialog.markdown_render import render_markdown_to_html
from pytoningans.ui.hints import HintManager
from pytoningans.ui.mod_editor.dialogs import DialogueTextEdit
from pytoningans.ui.settings_dialog.dialog import SettingsDialog, SettingsTab
from pytoningans.ui.settings_dialog.tabs.keyboard_map import KeyboardMapWidget
from pytoningans.ui.sprite_editor.window import SpriteEditorWindow
from pytoningans.ui.theme import (
    DARK_PALETTE,
    LIGHT_PALETTE,
    PillTone,
    apply_theme,
    format_ui_rich_text,
    resolve_shortcut_pills,
    strip_rich_tokens,
)
from pytoningans.ui.tutorial import TourId, get_tour_definition

if TYPE_CHECKING:
    from PySide6.QtWidgets import QApplication


def test_keybind_registry_defaults_and_normalization(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    specs = list_keybind_specs()
    assert {s.action for s in specs} == set(KeybindAction)
    # Zero conflicts in built-in defaults
    km = KeybindManager.get()
    assert km.get_conflicts() == {}

    assert normalize_key_sequence("") == ""
    assert normalize_key_sequence("  ") == ""
    assert normalize_key_sequence("Ctrl+G") == "Ctrl+G"
    assert format_key_display("") == "Unbound"
    assert format_key_display("Ctrl+Return") == "Ctrl+Enter"
    assert format_key_display("Del") == "Delete"
    assert extract_base_key_token("Ctrl+Shift+G") == "G"
    assert extract_base_key_token("Ctrl+,") == ","
    assert extract_base_key_token("F1") == "F1"

    # Numpad Enter normalizes cleanly to Return
    ev_enter = QKeyEvent(
        QEvent.Type.KeyPress,
        Qt.Key.Key_Enter,
        Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.KeypadModifier,
    )
    assert key_event_to_sequence(ev_enter) == "Ctrl+Return"

    # Bare modifier key yields empty sequence
    ev_mod = QKeyEvent(
        QEvent.Type.KeyPress,
        Qt.Key.Key_Control,
        Qt.KeyboardModifier.ControlModifier,
    )
    assert key_event_to_sequence(ev_mod) == ""

    # Persistence across reload + reset
    km.set_binding(KeybindAction.CONTEXT_HINT, "F2")
    assert isolated_settings.settings.keybinds == {"global.context_hint": "F2"}
    reloaded = SettingsManager()
    assert reloaded.settings.keybinds == {"global.context_hint": "F2"}
    km.reset_all()
    assert isolated_settings.settings.keybinds == {}


def test_keybind_conflict_detection_scopes(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    km = KeybindManager.get()
    base = km.get_all_bindings()

    # Same scope conflict (Sprite Editor: Pencil & Eraser both on E)
    same = dict(base)
    same[KeybindAction.SPRITE_TOOL_PENCIL] = "E"
    conflicts = find_keybind_conflicts(same)
    assert KeybindAction.SPRITE_TOOL_ERASER in conflicts[KeybindAction.SPRITE_TOOL_PENCIL]
    assert KeybindAction.SPRITE_TOOL_PENCIL in conflicts[KeybindAction.SPRITE_TOOL_ERASER]

    # Cross-scope non-conflict (Sprite Editor & Dialogue Editor sharing Ctrl+G)
    cross = dict(base)
    cross[KeybindAction.SPRITE_TOOL_BUCKET] = "Ctrl+G"
    assert find_keybind_conflicts(cross) == {}

    # App-wide conflict (CONTEXT_HINT colliding with Dialogue Editor action)
    app_wide = dict(base)
    app_wide[KeybindAction.CONTEXT_HINT] = "Ctrl+G"
    wide_conflicts = find_keybind_conflicts(app_wide)
    assert KeybindAction.DIALOGUE_GROUP_TAG in wide_conflicts[KeybindAction.CONTEXT_HINT]


def test_rich_text_formatters_live_keybinds_and_themes(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    km = KeybindManager.get()
    km.set_binding(KeybindAction.CONTEXT_HINT, "F3")

    sample = (
        "Press {key:global.context_hint} or {kbd:Esc} in "
        "{menu:Control Panel > Menu > Interactive Tutorials} for {ui:Tips} and {tag:<g>}."
    )
    plain = strip_rich_tokens(sample)
    assert "F3" in plain
    assert "Control Panel › Menu › Interactive Tutorials" in plain
    assert "<g>" in plain

    dark_html = format_ui_rich_text(sample, DARK_PALETTE)
    light_html = format_ui_rich_text(sample, LIGHT_PALETTE)
    assert "F3" in dark_html and "Esc" in dark_html
    assert "›" in dark_html and "&lt;g&gt;" in dark_html
    assert DARK_PALETTE.badge_info_bg in dark_html
    assert LIGHT_PALETTE.badge_info_bg in light_html

    pills = resolve_shortcut_pills(
        ["{key:global.context_hint}", "{menu:Settings > Keybinds}", "{kbd:Scroll}"]
    )
    assert pills == [
        ("F3", PillTone.KEYCAP),
        ("Settings › Keybinds", PillTone.MENU),
        ("Scroll", PillTone.KEYCAP),
    ]

    # Unbound key renders muted pill
    km.set_binding(KeybindAction.CONTEXT_HINT, "")
    assert resolve_shortcut_pills(["{key:global.context_hint}"]) == [
        ("Unbound", PillTone.MUTED)
    ]

    # Markdown renderer formats inline tokens dynamically
    km.set_binding(KeybindAction.TOGGLE_MUTE, "Ctrl+Shift+M")
    md_html = render_markdown_to_html(
        "Mute with {key:global.toggle_mute} in {menu:Settings > Audio}.",
        DARK_PALETTE,
    )
    assert "Ctrl+Shift+M" in md_html
    assert "Settings" in md_html and "Audio" in md_html
    km.reset_all()


def test_keyboard_map_and_keybinds_tab_conflicts_and_policies(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    apply_theme("dark")
    dlg = SettingsDialog(defer_initial_load=False)
    try:
        assert dlg.tabs.tabText(SettingsTab.Keybinds) == "Keybinds"
        tab = dlg.keybinds_tab
        assert isinstance(tab.keyboard_map, KeyboardMapWidget)
        assert tab.conflict_banner.isHidden() is True
        assert tab.keyboard_map.key_status("F1") == "bound"
        assert tab.keyboard_map.key_status("F9") == "available"
        assert "Contextual Tip / Help" in tab.keyboard_map.tooltip_for_key("F1")
        assert not tab.keyboard_map.grab().isNull()

        # Keep policy leaves conflict highlighted on both rows + banner + keyboard map
        conflicts = tab.apply_binding(
            KeybindAction.SPRITE_TOOL_PENCIL, "E", conflict_policy="keep"
        )
        assert KeybindAction.SPRITE_TOOL_ERASER in conflicts
        assert tab.conflict_banner.isHidden() is False
        assert tab._rows[KeybindAction.SPRITE_TOOL_PENCIL].conflict_pill.isHidden() is False
        assert tab._rows[KeybindAction.SPRITE_TOOL_PENCIL].recorder_btn.objectName() == "KeybindBtnConflict"
        assert tab.keyboard_map.key_status("E") == "conflict"

        # Swap policy exchanges the two bindings cleanly
        tab._on_reset_all_clicked()
        conflicts_swap = tab.apply_binding(
            KeybindAction.SPRITE_TOOL_PENCIL, "E", conflict_policy="swap"
        )
        assert conflicts_swap == {}
        assert tab._bindings[KeybindAction.SPRITE_TOOL_PENCIL] == "E"
        assert tab._bindings[KeybindAction.SPRITE_TOOL_ERASER] == "B"

        # Overwrite policy unbinds the conflicting action
        tab._on_reset_all_clicked()
        conflicts_ow = tab.apply_binding(
            KeybindAction.SPRITE_TOOL_PENCIL, "E", conflict_policy="overwrite"
        )
        assert conflicts_ow == {}
        assert tab._bindings[KeybindAction.SPRITE_TOOL_PENCIL] == "E"
        assert tab._bindings[KeybindAction.SPRITE_TOOL_ERASER] == ""

        # Filter by scope and by clicking a key on the map
        tab._on_reset_all_clicked()
        idx_se = tab.scope_combo.findData(KeybindScope.SPRITE_EDITOR.value)
        tab.scope_combo.setCurrentIndex(idx_se)
        assert tab._rows[KeybindAction.SPRITE_TOOL_PENCIL].container.isHidden() is False
        assert tab._rows[KeybindAction.DIALOGUE_GROUP_TAG].container.isHidden() is True
        tab._on_map_key_clicked("B")
        assert tab.key_filter_pill.isHidden() is False
        assert tab._rows[KeybindAction.SPRITE_TOOL_PENCIL].container.isHidden() is False
        assert tab._rows[KeybindAction.SPRITE_TOOL_ERASER].container.isHidden() is True
        tab._clear_key_filter()

        # Light theme render smoke check
        apply_theme("light")
        assert not tab.keyboard_map.grab().isNull()
        apply_theme("dark")
    finally:
        dlg.force_close()
        dlg.deleteLater()
        qapp.processEvents()


def test_live_keybind_matching_in_hint_dialogue_and_sprite_editor(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    km = KeybindManager.get()
    hm = HintManager.get()

    # HintManager matches rebound F2 and ignores while recording
    km.set_binding(KeybindAction.CONTEXT_HINT, "F2")
    assert hm.get_hint_key_sequence().toString() == "F2"
    opened: list[object] = []
    hm.set_help_opener(opened.append)
    try:
        ev_f2 = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F2, Qt.KeyboardModifier.NoModifier)
        km.set_recording(True)
        assert hm.eventFilter(qapp, ev_f2) is False
        km.set_recording(False)
        assert hm.eventFilter(qapp, ev_f2) is True
        assert len(opened) == 1
    finally:
        hm.set_help_opener(None)
        km.set_recording(False)

    # DialogueTextEdit responds to rebound group-tag shortcut
    km.set_binding(KeybindAction.DIALOGUE_GROUP_TAG, "Ctrl+K")
    edit = DialogueTextEdit()
    try:
        edit.setPlainText("hello")
        edit.selectAll()
        ev_k = QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier
        )
        edit.keyPressEvent(ev_k)
        assert edit.toPlainText() == "<g>hello</g>"
    finally:
        edit.deleteLater()

    # SpriteEditorWindow + DrawToolsPanel refresh labels and match rebound tool key
    km.set_binding(KeybindAction.SPRITE_TOOL_ERASER, "Q")
    sprite_win = SpriteEditorWindow()
    try:
        assert "Q" in sprite_win.draw_panel._tool_buttons[
            next(iter(sprite_win.draw_panel._tool_buttons.keys())).__class__.ERASER
        ].text()
        sprite_win.show()
        ev_q = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Q, Qt.KeyboardModifier.NoModifier)
        sprite_win.keyPressEvent(ev_q)
        assert sprite_win.draw_panel._tool_buttons[
            next(iter(sprite_win.draw_panel._tool_buttons.keys())).__class__.ERASER
        ].isChecked() is True
    finally:
        sprite_win.force_close()
        sprite_win.deleteLater()
        km.reset_all()
        qapp.processEvents()


def test_settings_tour_includes_keybinds_step() -> None:
    tour = get_tour_definition(TourId.SETTINGS)
    step_ids = [s.step_id for s in tour.steps]
    assert "st_keybinds" in step_ids
    assert len(step_ids) == 7


def test_hint_popup_polish_and_custom_tooltip_coverage(
    qapp: QApplication,
    isolated_settings: SettingsManager,
    monkeypatch,
) -> None:
    from pathlib import Path

    from PySide6.QtGui import QHelpEvent
    from PySide6.QtWidgets import QMenu, QTabBar

    from pytoningans.ui.hints import HintPopup
    from pytoningans.ui.theme import PillBadge, PillTone
    from pytoningans.ui.tool_tip import CustomToolTipManager

    # 1. HintPopup footer Esc pill, non-mnemonic Help and Docs text, and theme QSS rules
    popup = HintPopup()
    try:
        assert isinstance(popup.footer_esc_pill, PillBadge)
        assert popup.footer_esc_pill.text() == "Esc"
        assert popup.footer_esc_pill.tone == PillTone.KEYCAP
        assert popup.help_link_btn.text() == "Help and Docs"
        assert "&" not in popup.help_link_btn.text()
    finally:
        popup.close()
        popup.deleteLater()

    for theme_name in ("dark", "light"):
        qss = apply_theme(theme_name)
        assert "QToolTip {" in qss
        assert "QWidget#HintPopupTips {" in qss
    apply_theme("dark")

    # 2. Zero direct QToolTip.showText calls left in src/pytoningans/ui/
    ui_root = Path(__file__).resolve().parents[2] / "src" / "pytoningans" / "ui"
    direct_calls = [
        str(p)
        for p in ui_root.rglob("*.py")
        if "QToolTip.showText" in p.read_text(encoding="utf-8")
    ]
    assert direct_calls == []

    # 3. CustomToolTipManager handles QTabBar tabToolTip and QMenu action toolTip
    tip_mgr = CustomToolTipManager.get()
    tab_bar = QTabBar()
    tab_bar.addTab("config.json")
    tab_bar.setTabToolTip(0, "mods/demo/config.json")
    tab_bar.show()
    menu = QMenu()
    act = menu.addAction("Control Panel Tour")
    act.setToolTip("Walk through Control Panel controls")
    menu.ensurePolished()
    try:
        tab_center = tab_bar.tabRect(0).center()
        ev_tab = QHelpEvent(
            QEvent.Type.ToolTip, tab_center, tab_bar.mapToGlobal(tab_center)
        )
        assert tip_mgr._extract_tooltip_text(tab_bar, ev_tab) == "mods/demo/config.json"

        act_rect = menu.actionGeometry(act)
        act_center = act_rect.center()
        ev_menu = QHelpEvent(
            QEvent.Type.ToolTip, act_center, menu.mapToGlobal(act_center)
        )
        assert (
            tip_mgr._extract_tooltip_text(menu, ev_menu)
            == "Walk through Control Panel controls"
        )
    finally:
        tab_bar.close()
        tab_bar.deleteLater()
        menu.close()
        menu.deleteLater()

    # 4. KeyboardMapWidget routes hover tooltips via CustomToolTipManager
    shown_tips: list[str] = []
    monkeypatch.setattr(
        tip_mgr,
        "show_tip",
        lambda _w, text, _pos: shown_tips.append(text),
    )
    kmap = KeyboardMapWidget()
    kmap.resize(680, 214)
    kmap.set_keybind_state(
        KeybindManager.get().get_all_bindings(),
        KeybindManager.get().get_conflicts(),
    )
    assert not kmap.grab().isNull()
    # Find rect for "F1" and simulate mouse move
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QMouseEvent

    f1_rect = next(r for k, r in kmap._key_rects if k.token == "F1")
    pos = QPointF(f1_rect.center())
    ev_move = QMouseEvent(
        QEvent.Type.MouseMove,
        pos,
        pos,
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    try:
        kmap.mouseMoveEvent(ev_move)
        assert any("Contextual Tip / Help" in t for t in shown_tips)
        assert bool(kmap.property("_pyto_dynamic_tooltip")) is True
    finally:
        kmap.deleteLater()
        qapp.processEvents()
