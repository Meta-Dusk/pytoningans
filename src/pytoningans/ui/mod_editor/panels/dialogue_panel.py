"""Mod Editor panel for Plain Dialogue, Death Dialogue, and Window Triggers."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import QMetaObject, QObject, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ....core.audio import AudioManager, SystemSound
from ....core.keybinds import KeybindAction, KeybindManager
from ....core.settings import SettingsManager
from ...theme import UiIcon, apply_button_icon
from ..components import CollapsibleSection, create_info_widget
from ..dialogs import DialogueLineDialog, TriggerDialog
from .base_panel import BasePanel

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget
    from ..controller import ModEditorController


class DialoguePanel(BasePanel):
    """Panel managing plain, death, and window-triggered dialogue entries."""

    def __init__(
        self, controller: ModEditorController, parent: Optional[QWidget] = None
    ) -> None:
        super().__init__(controller, parent=parent)
        self._is_updating_ui: bool = False
        self._build_ui()
        self._connect_signals()

    def _make_action_row(
        self,
    ) -> tuple[QHBoxLayout, QPushButton, QPushButton, QPushButton]:
        row = QHBoxLayout()
        row.setSpacing(6)
        add_btn = QPushButton("Add")
        apply_button_icon(add_btn, UiIcon.PLUS, size=12)
        edit_btn = QPushButton("Edit")
        apply_button_icon(edit_btn, UiIcon.EDIT, size=12)
        del_btn = QPushButton("Remove")
        apply_button_icon(del_btn, UiIcon.TRASH, size=12, color_token="danger_icon")
        row.addWidget(add_btn)
        row.addWidget(edit_btn)
        row.addWidget(del_btn)
        row.addStretch()
        return row, add_btn, edit_btn, del_btn

    def _build_ui(self) -> None:
        """Constructs the UI specific to Dialogue, Speech, and Window Triggers."""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.section = CollapsibleSection("Dialogue and Speech", parent=self)
        layout.addWidget(self.section)
        sec_layout = QVBoxLayout()

        # --- Plain Dialogue UI ---
        self.plain_header_lbl = QLabel("Plain Dialogue (0):")
        sec_layout.addWidget(
            create_info_widget(
                self.plain_header_lbl,
                "Dialogues randomly spoken while wandering.",
                title="Plain Dialogue",
                tips=(
                    "Select a kaomoji or phrase and press {key:dialogue.group_tag} to wrap it in {tag:<g>...</g>} so it never splits mid-line.",
                    "Press {key:dialogue.strip_tags} to strip grouping tags or {key:dialogue.submit} to save quickly.",
                ),
                shortcuts=(
                    "{key:dialogue.group_tag}",
                    "{key:dialogue.strip_tags}",
                    "{key:dialogue.submit}",
                    "{key:dialogue.delete}",
                ),
                category="Dialogue",
                help_topic="builtin:mod_editor",
            )
        )

        self.plain_filter_input = QLineEdit()
        self.plain_filter_input.setPlaceholderText("Filter plain dialogue...")
        self.plain_filter_input.setClearButtonEnabled(True)
        sec_layout.addWidget(self.plain_filter_input)

        self.plain_dialogue_list = QListWidget()
        self.plain_dialogue_list.setMinimumHeight(100)
        sec_layout.addWidget(self.plain_dialogue_list)

        plain_btns, self.add_plain_btn, self.edit_plain_btn, self.del_plain_btn = (
            self._make_action_row()
        )
        sec_layout.addLayout(plain_btns)

        # --- Death Dialogue UI ---
        sec_layout.addSpacing(12)
        self.death_header_lbl = QLabel("Death Dialogue (0):")
        sec_layout.addWidget(
            create_info_widget(
                self.death_header_lbl,
                "Dialogues spoken when the entity dies or takes fatal damage.",
                title="Death Dialogue",
                tips=("Supports {tag:<g>...</g>} grouping tags just like Plain Dialogue.",),
                shortcuts=(
                    "{key:dialogue.group_tag}",
                    "{key:dialogue.submit}",
                    "{key:dialogue.delete}",
                ),
                category="Dialogue",
                help_topic="builtin:mod_editor",
            )
        )

        self.death_filter_input = QLineEdit()
        self.death_filter_input.setPlaceholderText("Filter death dialogue...")
        self.death_filter_input.setClearButtonEnabled(True)
        sec_layout.addWidget(self.death_filter_input)

        self.death_dialogue_list = QListWidget()
        self.death_dialogue_list.setMinimumHeight(100)
        sec_layout.addWidget(self.death_dialogue_list)

        death_btns, self.add_death_btn, self.edit_death_btn, self.del_death_btn = (
            self._make_action_row()
        )
        sec_layout.addLayout(death_btns)

        # --- Window Triggers UI (Table Display) ---
        sec_layout.addSpacing(12)
        self.trigger_header_lbl = QLabel("Window Triggers (0):")
        sec_layout.addWidget(
            create_info_widget(
                self.trigger_header_lbl,
                "Dialogues triggered locally by matching active window titles.",
                title="Window Triggers",
                tips=(
                    "Matching runs strictly offline on your PC and window titles are never uploaded.",
                    "Use the offline preset dropdown inside the dialog for common apps.",
                ),
                shortcuts=("{key:dialogue.submit}", "{key:dialogue.delete}"),
                category="Dialogue",
                help_topic="builtin:mod_editor",
            )
        )

        self.trigger_filter_input = QLineEdit()
        self.trigger_filter_input.setPlaceholderText(
            "Filter window triggers by text, window match, chance, or duration..."
        )
        self.trigger_filter_input.setClearButtonEnabled(True)
        sec_layout.addWidget(self.trigger_filter_input)

        self.window_triggers_table = QTableWidget()
        self.window_triggers_table.setColumnCount(4)
        self.window_triggers_table.setHorizontalHeaderLabels(
            ["Spoken Text", "Window Matches", "Chance", "Duration"]
        )

        header: QHeaderView = self.window_triggers_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)

        self.window_triggers_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.window_triggers_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.window_triggers_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.window_triggers_table.setAlternatingRowColors(True)
        self.window_triggers_table.verticalHeader().setVisible(False)
        self.window_triggers_table.setShowGrid(True)
        self.window_triggers_table.setMinimumHeight(160)
        sec_layout.addWidget(self.window_triggers_table)

        (
            trigger_btns,
            self.add_trigger_btn,
            self.edit_trigger_btn,
            self.del_trigger_btn,
        ) = self._make_action_row()
        sec_layout.addLayout(trigger_btns)

        self.section.content_layout.addLayout(sec_layout)

    def _connect_signals(self) -> None:
        """Binds this panel's buttons, shortcuts, and filter inputs to logic."""
        # Plain dialogue
        self.add_plain_btn.clicked.connect(self._on_add_plain_dialogue)
        self.edit_plain_btn.clicked.connect(self._on_edit_plain_dialogue)
        self.del_plain_btn.clicked.connect(self._on_remove_plain_dialogue)
        self.plain_dialogue_list.itemDoubleClicked.connect(
            lambda _item: self._on_edit_plain_dialogue()
        )
        self.plain_filter_input.textChanged.connect(self._apply_plain_filter)
        self._plain_del_sc = QShortcut(
            QKeySequence(),
            self.plain_dialogue_list,
            self._on_remove_plain_dialogue,
            context=Qt.ShortcutContext.WidgetShortcut,
        )

        # Death dialogue
        self.add_death_btn.clicked.connect(self._on_add_death_dialogue)
        self.edit_death_btn.clicked.connect(self._on_edit_death_dialogue)
        self.del_death_btn.clicked.connect(self._on_remove_death_dialogue)
        self.death_dialogue_list.itemDoubleClicked.connect(
            lambda _item: self._on_edit_death_dialogue()
        )
        self.death_filter_input.textChanged.connect(self._apply_death_filter)
        self._death_del_sc = QShortcut(
            QKeySequence(),
            self.death_dialogue_list,
            self._on_remove_death_dialogue,
            context=Qt.ShortcutContext.WidgetShortcut,
        )

        # Window triggers
        self.add_trigger_btn.clicked.connect(self._on_add_window_trigger)
        self.edit_trigger_btn.clicked.connect(self._on_edit_window_trigger)
        self.del_trigger_btn.clicked.connect(self._on_remove_window_trigger)
        self.window_triggers_table.cellDoubleClicked.connect(
            lambda _row, _col: self._on_edit_window_trigger()
        )
        self.trigger_filter_input.textChanged.connect(self._apply_trigger_filter)
        self._trigger_del_sc = QShortcut(
            QKeySequence(),
            self.window_triggers_table,
            self._on_remove_window_trigger,
            context=Qt.ShortcutContext.WidgetShortcut,
        )
        self._sync_delete_shortcuts()
        self._keybind_settings_conn: Optional[QMetaObject.Connection] = (
            SettingsManager.get().settings_changed.connect(self._sync_delete_shortcuts)
        )
        self.destroyed.connect(self._disconnect_keybind_settings)

    def _sync_delete_shortcuts(self) -> None:
        seq: QKeySequence = KeybindManager.get().get_qkeysequence(
            KeybindAction.DIALOGUE_DELETE
        )
        self._plain_del_sc.setKey(seq)
        self._death_del_sc.setKey(seq)
        self._trigger_del_sc.setKey(seq)

    def _disconnect_keybind_settings(self) -> None:
        conn: Optional[QMetaObject.Connection] = self._keybind_settings_conn
        if conn is not None:
            self._keybind_settings_conn = None
            QObject.disconnect(conn)

    def _refresh_counts(self) -> None:
        self.plain_header_lbl.setText(
            f"Plain Dialogue ({self.plain_dialogue_list.count()}):"
        )
        self.death_header_lbl.setText(
            f"Death Dialogue ({self.death_dialogue_list.count()}):"
        )
        self.trigger_header_lbl.setText(
            f"Window Triggers ({self.window_triggers_table.rowCount()}):"
        )

    def load_data(self) -> None:
        """Called by the main window whenever a new mod is selected."""
        self._is_updating_ui = True

        self.plain_filter_input.clear()
        self.death_filter_input.clear()
        self.trigger_filter_input.clear()

        self.plain_dialogue_list.clear()
        if self.controller.manager.plain_dialogue:
            self.plain_dialogue_list.addItems(self.controller.manager.plain_dialogue)

        self.death_dialogue_list.clear()
        if self.controller.manager.death_dialogue:
            self.death_dialogue_list.addItems(self.controller.manager.death_dialogue)

        self.window_triggers_table.setRowCount(0)
        if self.controller.manager.window_triggers:
            for trigger in self.controller.manager.window_triggers:
                self._add_trigger_row(trigger)

        self._refresh_counts()
        self._is_updating_ui = False

    def _add_trigger_row(self, trigger: dict[str, Any]) -> None:
        row: int = self.window_triggers_table.rowCount()
        self.window_triggers_table.insertRow(row)

        text: str = trigger.get("text", "...")
        matches: list[str] = trigger.get("title_matches", [])
        chance: float = float(trigger.get("chance", 1.0))
        duration: int = int(trigger.get("duration", 4000))

        item_text = QTableWidgetItem(text)
        item_text.setData(Qt.ItemDataRole.UserRole, trigger)
        item_text.setToolTip(f'Spoken dialogue: "{text}"')

        match_str: str = ", ".join(matches)
        item_matches = QTableWidgetItem(match_str)
        item_matches.setToolTip(f"Matching window titles: {match_str}")

        item_chance = QTableWidgetItem(f"{int(round(chance * 100))}%")
        item_chance.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item_chance.setToolTip(f"Trigger probability: {chance * 100:.1f}%")

        item_duration = QTableWidgetItem(f"{duration}ms")
        item_duration.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item_duration.setToolTip(f"Display duration: {duration} ms")

        self.window_triggers_table.setItem(row, 0, item_text)
        self.window_triggers_table.setItem(row, 1, item_matches)
        self.window_triggers_table.setItem(row, 2, item_chance)
        self.window_triggers_table.setItem(row, 3, item_duration)

    # --- Filtering Logic ---
    def _apply_plain_filter(self, filter_text: str) -> None:
        query: str = filter_text.strip().lower()
        for i in range(self.plain_dialogue_list.count()):
            item = self.plain_dialogue_list.item(i)
            item.setHidden(bool(query and query not in item.text().lower()))

    def _apply_death_filter(self, filter_text: str) -> None:
        query: str = filter_text.strip().lower()
        for i in range(self.death_dialogue_list.count()):
            item = self.death_dialogue_list.item(i)
            item.setHidden(bool(query and query not in item.text().lower()))

    def _apply_trigger_filter(self, filter_text: str) -> None:
        query: str = filter_text.strip().lower()
        for row in range(self.window_triggers_table.rowCount()):
            if not query:
                self.window_triggers_table.setRowHidden(row, False)
                continue

            cells = [self.window_triggers_table.item(row, col) for col in range(4)]
            combined: str = " ".join(c.text() if c is not None else "" for c in cells).lower()
            self.window_triggers_table.setRowHidden(row, query not in combined)

    # --- Plain Dialogue Actions ---
    def _on_add_plain_dialogue(self) -> None:
        dlg = DialogueLineDialog("Add Plain Dialogue", parent=self)
        if not dlg.exec(): return
        text: str = dlg.get_text()
        if not text: return
        self.plain_dialogue_list.addItem(text)
        self._save_dialogue_state()
        self._apply_plain_filter(self.plain_filter_input.text())
        self._refresh_counts()
        AudioManager.get().play_ui_action(SystemSound.ACTION_CREATE)

    def _on_remove_plain_dialogue(self) -> None:
        current_row: int = self.plain_dialogue_list.currentRow()
        if current_row < 0: return
        self.plain_dialogue_list.takeItem(current_row)
        self._save_dialogue_state()
        self._refresh_counts()
        AudioManager.get().play_ui_action(SystemSound.ACTION_DELETE)

    def _on_edit_plain_dialogue(self) -> None:
        current_item: Optional[QListWidgetItem] = self.plain_dialogue_list.currentItem()
        if current_item is None:
            return
        dlg = DialogueLineDialog(
            "Edit Plain Dialogue", initial_text=current_item.text(), parent=self
        )
        if not dlg.exec(): return
        text: str = dlg.get_text()
        if not text: return
        current_item.setText(text)
        self._save_dialogue_state()
        self._apply_plain_filter(self.plain_filter_input.text())
        AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)

    def _save_dialogue_state(self) -> None:
        if self._is_updating_ui:
            return
        self.controller.manager.plain_dialogue = [
            self.plain_dialogue_list.item(i).text()
            for i in range(self.plain_dialogue_list.count())
        ]

    # --- Death Dialogue Actions ---
    def _on_add_death_dialogue(self) -> None:
        dlg = DialogueLineDialog("Add Death Dialogue", parent=self)
        if not dlg.exec(): return
        text: str = dlg.get_text()
        if not text: return
        self.death_dialogue_list.addItem(text)
        self._save_death_dialogue_state()
        self._apply_death_filter(self.death_filter_input.text())
        self._refresh_counts()
        AudioManager.get().play_ui_action(SystemSound.ACTION_CREATE)

    def _on_remove_death_dialogue(self) -> None:
        current_row: int = self.death_dialogue_list.currentRow()
        if current_row < 0: return
        self.death_dialogue_list.takeItem(current_row)
        self._save_death_dialogue_state()
        self._refresh_counts()
        AudioManager.get().play_ui_action(SystemSound.ACTION_DELETE)

    def _on_edit_death_dialogue(self) -> None:
        current_item: Optional[QListWidgetItem] = self.death_dialogue_list.currentItem()
        if current_item is None:
            return
        dlg = DialogueLineDialog(
            "Edit Death Dialogue", initial_text=current_item.text(), parent=self
        )
        if not dlg.exec(): return
        text: str = dlg.get_text()
        if not text: return
        current_item.setText(text)
        self._save_death_dialogue_state()
        self._apply_death_filter(self.death_filter_input.text())
        AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)

    def _save_death_dialogue_state(self) -> None:
        if self._is_updating_ui:
            return
        self.controller.manager.death_dialogue = [
            self.death_dialogue_list.item(i).text()
            for i in range(self.death_dialogue_list.count())
        ]

    # --- Window Triggers Actions ---
    def _on_add_window_trigger(self) -> None:
        dialog = TriggerDialog(self.window_triggers_table)
        if not dialog.exec(): return
        data: dict[str, Any] = dialog.get_data()
        if not data["text"] or not data["title_matches"]:
            return
        self._add_trigger_row(data)
        new_row: int = self.window_triggers_table.rowCount() - 1
        self.window_triggers_table.selectRow(new_row)
        self._save_trigger_state()
        self._apply_trigger_filter(self.trigger_filter_input.text())
        self._refresh_counts()
        AudioManager.get().play_ui_action(SystemSound.ACTION_CREATE)

    def _on_remove_window_trigger(self) -> None:
        current_row: int = self.window_triggers_table.currentRow()
        if current_row < 0: return
        self.window_triggers_table.removeRow(current_row)
        self._save_trigger_state()
        self._refresh_counts()
        AudioManager.get().play_ui_action(SystemSound.ACTION_DELETE)

    def _save_trigger_state(self) -> None:
        if self._is_updating_ui:
            return
        new_triggers: list[dict[str, Any]] = []
        for row in range(self.window_triggers_table.rowCount()):
            item_0: Optional[QTableWidgetItem] = self.window_triggers_table.item(row, 0)
            if item_0 is None:
                continue
            data = item_0.data(Qt.ItemDataRole.UserRole)
            if data:
                new_triggers.append(data)
        self.controller.manager.window_triggers = new_triggers

    def _on_edit_window_trigger(self) -> None:
        current_row: int = self.window_triggers_table.currentRow()
        if current_row < 0:
            return
        item_0: Optional[QTableWidgetItem] = self.window_triggers_table.item(
            current_row, 0
        )
        if item_0 is None:
            return
        current_data: Optional[dict[str, Any]] = item_0.data(Qt.ItemDataRole.UserRole)
        if not current_data:
            return

        dialog = TriggerDialog(self.window_triggers_table)
        dialog.set_data(current_data)
        if not dialog.exec(): return
        new_data: dict[str, Any] = dialog.get_data()
        if not new_data["text"] or not new_data["title_matches"]:
            return

        text = new_data.get("text", "...")
        matches = new_data.get("title_matches", [])
        chance = float(new_data.get("chance", 1.0))
        duration = int(new_data.get("duration", 4000))

        item_0.setText(text)
        item_0.setData(Qt.ItemDataRole.UserRole, new_data)
        item_0.setToolTip(f'Spoken dialogue: "{text}"')

        item_1: Optional[QTableWidgetItem] = self.window_triggers_table.item(
            current_row, 1
        )
        if item_1 is not None:
            match_str = ", ".join(matches)
            item_1.setText(match_str)
            item_1.setToolTip(f"Matching window titles: {match_str}")

        item_2: Optional[QTableWidgetItem] = self.window_triggers_table.item(
            current_row, 2
        )
        if item_2 is not None:
            item_2.setText(f"{int(round(chance * 100))}%")
            item_2.setToolTip(f"Trigger probability: {chance * 100:.1f}%")

        item_3: Optional[QTableWidgetItem] = self.window_triggers_table.item(
            current_row, 3
        )
        if item_3 is not None:
            item_3.setText(f"{duration}ms")
            item_3.setToolTip(f"Display duration: {duration} ms")

        self._save_trigger_state()
        self._apply_trigger_filter(self.trigger_filter_input.text())
        AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)
