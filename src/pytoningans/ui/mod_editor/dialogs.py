"""Themed dialogs for editing dialogue lines and window-triggered dialogue."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ...core.entity.speech_bubble import parse_dialogue_tokens
from ...core.keybinds import KeybindAction, KeybindManager
from ...utils import get_main_icon
from ..theme import UiIcon, apply_button_icon, get_active_palette
from ..title_bar import CustomTitleBar
from .components import CustomSizeGrip
from .dialogue_presets import (
    QUICK_KAOMOJI_SNIPPETS,
    get_preset_categories,
    get_presets_for_category,
    merge_window_aliases,
    strip_group_tags,
    toggle_group_tag,
)

if TYPE_CHECKING:
    from PySide6.QtGui import QKeyEvent, QResizeEvent
    from ..theme import ThemePalette


class DialogueTextEdit(QPlainTextEdit):
    """Plain-text dialogue editor with Ctrl+G grouping and Ctrl+Enter submit."""

    submit_requested = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        km: KeybindManager = KeybindManager.get()
        if km.matches_key_event(KeybindAction.DIALOGUE_GROUP_TAG, event):
            self.wrap_or_unwrap_group_tag()
            event.accept()
            return
        if km.matches_key_event(KeybindAction.DIALOGUE_STRIP_TAGS, event):
            self.strip_group_tags_action()
            event.accept()
            return
        if km.matches_key_event(KeybindAction.DIALOGUE_SUBMIT, event):
            self.submit_requested.emit()
            event.accept()
            return

        super().keyPressEvent(event)

    def _apply_text_transform(
        self,
        transform_fn: Any,
    ) -> None:
        cursor: QTextCursor = self.textCursor()
        start: int = cursor.selectionStart()
        end: int = cursor.selectionEnd()
        full_text: str = self.toPlainText()
        new_text, new_s, new_e = transform_fn(full_text, start, end)
        if new_text == full_text and (new_s, new_e) == (start, end):
            return

        edit_cursor: QTextCursor = self.textCursor()
        edit_cursor.beginEditBlock()
        edit_cursor.select(QTextCursor.SelectionType.Document)
        edit_cursor.insertText(new_text)
        edit_cursor.endEditBlock()

        edit_cursor.setPosition(new_s)
        if new_e != new_s:
            edit_cursor.setPosition(new_e, QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(edit_cursor)

    def wrap_or_unwrap_group_tag(self) -> None:
        """Toggles `<g>...</g>` around the active selection (single undo step)."""
        self._apply_text_transform(toggle_group_tag)

    def strip_group_tags_action(self) -> None:
        """Removes `<g>` and `<nobr>` tags from the selection or whole text."""
        self._apply_text_transform(strip_group_tags)

    def insert_wrapped_snippet(self, snippet: str) -> None:
        """Inserts `snippet` wrapped inside `<g>...</g>` at the current cursor."""
        cursor: QTextCursor = self.textCursor()
        cursor.beginEditBlock()
        cursor.insertText(f"<g>{snippet}</g>")
        cursor.endEditBlock()
        self.setTextCursor(cursor)
        self.setFocus()


class _DialogueEditorWidget(QWidget):
    """Reusable dialogue text editor with formatting toolbar and live preview."""

    submit_requested = Signal()

    def __init__(
        self,
        *,
        placeholder: str = "Enter dialogue line...",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._setup_ui(placeholder)

    def _setup_ui(self, placeholder: str) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)

        self.group_btn = QPushButton("Group <g>", self)
        self.group_btn.setToolTip(
            "Wrap or unwrap selected text in <g>...</g> so it never splits "
            "mid-phrase (Ctrl+G)"
        )
        self.group_btn.clicked.connect(self._on_group_clicked)
        toolbar.addWidget(self.group_btn)

        self.strip_btn = QPushButton("Remove Tags", self)
        self.strip_btn.setToolTip(
            "Remove <g> and <nobr> tags from selection or entire line (Ctrl+Shift+G)"
        )
        self.strip_btn.clicked.connect(self._on_strip_clicked)
        toolbar.addWidget(self.strip_btn)

        self.kaomoji_btn = QPushButton("Kaomoji", self)
        self.kaomoji_btn.setToolTip("Insert a kaomoji already wrapped in <g>...</g>")
        self.kaomoji_btn.clicked.connect(self._show_kaomoji_menu)
        toolbar.addWidget(self.kaomoji_btn)

        toolbar.addStretch()
        hint_lbl = QLabel("Ctrl+G: Group | Ctrl+Enter: Save", self)
        hint_lbl.setObjectName("HelperText")
        toolbar.addWidget(hint_lbl)
        layout.addLayout(toolbar)

        self.text_edit = DialogueTextEdit(self)
        self.text_edit.setPlaceholderText(placeholder)
        self.text_edit.setFixedHeight(84)
        self.text_edit.textChanged.connect(self._update_preview)
        self.text_edit.submit_requested.connect(self.submit_requested.emit)
        layout.addWidget(self.text_edit)

        p: ThemePalette = get_active_palette()
        preview_card = QFrame(self)
        preview_card.setObjectName("ActionRow")
        prev_layout = QVBoxLayout(preview_card)
        prev_layout.setContentsMargins(10, 8, 10, 8)
        prev_layout.setSpacing(3)

        prev_hdr = QHBoxLayout()
        prev_title = QLabel("Live Preview", preview_card)
        prev_title.setStyleSheet(
            f"font-size: 11px; font-weight: bold; color: {p.section_header};"
        )
        prev_hdr.addWidget(prev_title)
        prev_hdr.addStretch()

        self.preview_stats_lbl = QLabel("0 group(s) • 0 step(s)", preview_card)
        self.preview_stats_lbl.setObjectName("HelperText")
        prev_hdr.addWidget(self.preview_stats_lbl)
        prev_layout.addLayout(prev_hdr)

        self.preview_text_lbl = QLabel("", preview_card)
        self.preview_text_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.preview_text_lbl.setWordWrap(True)
        self.preview_text_lbl.setStyleSheet(
            f"font-size: 12px; color: {p.text_base};"
        )
        prev_layout.addWidget(self.preview_text_lbl)
        layout.addWidget(preview_card)

        self._update_preview()

    def _on_group_clicked(self) -> None:
        self.text_edit.wrap_or_unwrap_group_tag()
        self.text_edit.setFocus()

    def _on_strip_clicked(self) -> None:
        self.text_edit.strip_group_tags_action()
        self.text_edit.setFocus()

    def _show_kaomoji_menu(self) -> None:
        menu = QMenu(self)
        for label, snippet in QUICK_KAOMOJI_SNIPPETS:
            act = menu.addAction(f"{label}  {snippet}")
            act.triggered.connect(
                lambda _checked=False, s=snippet: self.text_edit.insert_wrapped_snippet(s)
            )
        menu.exec(self.kaomoji_btn.mapToGlobal(self.kaomoji_btn.rect().bottomLeft()))

    def _update_preview(self) -> None:
        raw: str = self.text_edit.toPlainText()
        parsed = parse_dialogue_tokens(raw)
        if not raw.strip():
            self.preview_text_lbl.setText("(Preview appears here as you type)")
            self.preview_stats_lbl.setText("0 group(s) • 0 step(s)")
            return
        self.preview_text_lbl.setText(parsed.rendered_text)
        g_count: int = len(parsed.raw_groups)
        t_count: int = len(parsed.tokens)
        self.preview_stats_lbl.setText(f"{g_count} group(s) • {t_count} step(s)")

    def text(self) -> str:
        return self.text_edit.toPlainText().strip()

    def set_text(self, value: str) -> None:
        self.text_edit.setPlainText(value)
        cursor = self.text_edit.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self.text_edit.setTextCursor(cursor)


class DialogueLineDialog(QDialog):
    """Frameless themed dialog for adding or editing a single dialogue line."""

    def __init__(
        self,
        title: str,
        initial_text: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowIcon(get_main_icon())
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setMinimumSize(500, 300)
        self.resize(540, 330)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.title_bar = CustomTitleBar(
            self, title, show_version=False, can_minimize=False, can_maximize=False
        )
        root.addWidget(self.title_bar)

        body = QWidget(self)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        group_key: str = KeybindManager.get().get_display_text(
            KeybindAction.DIALOGUE_GROUP_TAG
        )
        self.editor = _DialogueEditorWidget(
            placeholder=(
                f"Type dialogue here. Select text and press {group_key} to group."
                if group_key != "Unbound"
                else "Type dialogue here. Use the Group button to wrap selections."
            ),
            parent=body,
        )
        self.editor.set_text(initial_text)
        self.editor.submit_requested.connect(self._on_accept)
        layout.addWidget(self.editor)
        layout.addStretch()

        btns = QHBoxLayout()
        btns.setSpacing(8)
        btns.addStretch()
        cancel_btn = QPushButton("Cancel", body)
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Save", body)
        save_btn.setObjectName("PrimaryBtn")
        save_btn.clicked.connect(self._on_accept)
        btns.addWidget(cancel_btn)
        btns.addWidget(save_btn)
        layout.addLayout(btns)

        root.addWidget(body, stretch=1)

        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)
        self._position_grip()

    def _on_accept(self) -> None:
        if not self.editor.text():
            QMessageBox.warning(self, "Empty Dialogue", "Please enter dialogue text.")
            self.editor.text_edit.setFocus()
            return
        self.accept()

    def get_text(self) -> str:
        return self.editor.text()

    def _position_grip(self) -> None:
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._position_grip()


class TriggerDialog(QDialog):
    """Frameless themed dialog for adding or editing a window-triggered dialogue."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._title_text: str = "Window Trigger"
        self.setWindowTitle(self._title_text)
        self.setWindowIcon(get_main_icon())
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setMinimumSize(540, 460)
        self.resize(620, 540)

        self._setup_ui()

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.title_bar = CustomTitleBar(
            self,
            self._title_text,
            show_version=False,
            can_minimize=False,
            can_maximize=False,
        )
        root.addWidget(self.title_bar)

        body = QWidget(self)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        spoken_hdr = QLabel("Spoken Text:", body)
        spoken_hdr.setObjectName("SectionHeader")
        layout.addWidget(spoken_hdr)

        self.dialogue_editor = _DialogueEditorWidget(
            placeholder="What should the entity say when this window is active?",
            parent=body,
        )
        self.dialogue_editor.submit_requested.connect(self._on_save)
        self.text_input = self.dialogue_editor.text_edit
        layout.addWidget(self.dialogue_editor)

        win_hdr = QLabel("Window Detection:", body)
        win_hdr.setObjectName("SectionHeader")
        layout.addWidget(win_hdr)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)

        self.preset_category_combo = QComboBox(body)
        for cat in get_preset_categories():
            self.preset_category_combo.addItem(cat, userData=cat)
        self.preset_category_combo.currentIndexChanged.connect(
            self._populate_presets_for_category
        )
        preset_row.addWidget(self.preset_category_combo, stretch=1)

        self.preset_combo = QComboBox(body)
        preset_row.addWidget(self.preset_combo, stretch=1)

        self.add_preset_btn = QPushButton("Add Preset", body)
        apply_button_icon(self.add_preset_btn, UiIcon.PLUS, size=12)
        self.add_preset_btn.setToolTip(
            "Append this program's common window title aliases to the match list"
        )
        self.add_preset_btn.clicked.connect(self._on_add_preset_clicked)
        preset_row.addWidget(self.add_preset_btn)
        layout.addLayout(preset_row)

        self.matches_input = QLineEdit(body)
        self.matches_input.setPlaceholderText(
            "e.g. visual studio code, vscode, code.exe"
        )
        layout.addWidget(self.matches_input)

        privacy_lbl = QLabel(
            "Privacy: Window matching runs locally against active window titles only "
            "— nothing is logged or uploaded.",
            body,
        )
        privacy_lbl.setObjectName("HelperText")
        privacy_lbl.setWordWrap(True)
        layout.addWidget(privacy_lbl)

        settings_hdr = QLabel("Trigger Settings:", body)
        settings_hdr.setObjectName("SectionHeader")
        layout.addWidget(settings_hdr)

        settings_row = QHBoxLayout()
        settings_row.setSpacing(12)

        settings_row.addWidget(QLabel("Trigger Chance:", body))
        self.chance_spin = QSpinBox(body)
        self.chance_spin.setRange(1, 100)
        self.chance_spin.setSuffix("%")
        self.chance_spin.setValue(50)
        settings_row.addWidget(self.chance_spin)

        settings_row.addSpacing(8)
        settings_row.addWidget(QLabel("Duration:", body))
        self.duration_spin = QSpinBox(body)
        self.duration_spin.setRange(500, 20000)
        self.duration_spin.setSingleStep(500)
        self.duration_spin.setSuffix(" ms")
        self.duration_spin.setValue(4000)
        settings_row.addWidget(self.duration_spin)
        settings_row.addStretch()
        layout.addLayout(settings_row)

        layout.addStretch()

        btns = QHBoxLayout()
        btns.setSpacing(8)
        btns.addStretch()
        cancel_btn = QPushButton("Cancel", body)
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Save Trigger", body)
        save_btn.setObjectName("PrimaryBtn")
        save_btn.clicked.connect(self._on_save)
        btns.addWidget(cancel_btn)
        btns.addWidget(save_btn)
        layout.addLayout(btns)

        root.addWidget(body, stretch=1)

        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)
        self._position_grip()
        self._populate_presets_for_category()

    def _populate_presets_for_category(self) -> None:
        cat: str = str(self.preset_category_combo.currentData() or "")
        self.preset_combo.clear()
        for preset in get_presets_for_category(cat):
            self.preset_combo.addItem(preset.name, userData=preset.aliases)

    def _on_add_preset_clicked(self) -> None:
        aliases = self.preset_combo.currentData()
        if not aliases:
            return
        merged: str = merge_window_aliases(self.matches_input.text(), aliases)
        self.matches_input.setText(merged)

    def _on_save(self) -> None:
        data = self.get_data()
        if not data["text"]:
            QMessageBox.warning(
                self, "Missing Text", "Please enter spoken dialogue text."
            )
            self.dialogue_editor.text_edit.setFocus()
            return
        if not data["title_matches"]:
            QMessageBox.warning(
                self,
                "Missing Matches",
                "Please enter at least one window title keyword or add a preset.",
            )
            self.matches_input.setFocus()
            return
        self.accept()

    def get_data(self) -> dict[str, Any]:
        matches: list[str] = [
            m.strip() for m in self.matches_input.text().split(",") if m.strip()
        ]
        return {
            "text": self.dialogue_editor.text(),
            "title_matches": matches,
            "chance": round(self.chance_spin.value() / 100.0, 2),
            "duration": self.duration_spin.value(),
        }

    def set_data(self, data: dict[str, Any]) -> None:
        """Pre-fills the form fields for editing an existing trigger."""
        self.dialogue_editor.set_text(str(data.get("text", "")))
        matches = data.get("title_matches", [])
        self.matches_input.setText(", ".join(str(m) for m in matches))
        raw_chance: float = float(data.get("chance", 1.0))
        self.chance_spin.setValue(max(1, min(100, int(round(raw_chance * 100)))))
        self.duration_spin.setValue(int(data.get("duration", 4000)))
        self.title_bar.title_label.setText("Edit Window Trigger")
        self.setWindowTitle("Edit Window Trigger")

    def _position_grip(self) -> None:
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._position_grip()
