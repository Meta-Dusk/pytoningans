"""Keybinds customization tab with conflict highlights and visual keyboard map."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import QMetaObject, QObject, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from ....core.audio import AudioManager, SystemSound
from ....core.keybinds import (
    KEYBIND_SCOPE_LABELS,
    KeybindAction,
    KeybindManager,
    KeybindScope,
    KeybindSpec,
    extract_base_key_token,
    find_keybind_conflicts,
    format_key_display,
    get_keybind_spec,
    key_event_to_sequence,
    list_keybind_specs,
    normalize_key_sequence,
)
from ....core.settings import SettingsManager
from ...hints import HintSpec, create_section_header_with_hint
from ...theme import (
    PillBadge,
    PillGroupWidget,
    PillTone,
    UiIcon,
    apply_button_icon,
    repolish,
)
from ...ui_sounds import mark_silent_click
from ..helpers import create_separator
from .base_tab import BaseSettingsTab
from .keyboard_map import KeyboardMapWidget

if TYPE_CHECKING:
    from PySide6.QtGui import QFocusEvent, QKeyEvent
    from PySide6.QtWidgets import QAbstractButton
    from ....core.settings import AppSettings


class KeybindRecorderButton(QPushButton):
    """Click-to-record shortcut button emitting portable chord strings."""

    sequence_recorded = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__("", parent)
        self.setObjectName("KeybindBtn")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._recording: bool = False
        self._display_label: str = "Unbound"
        self._base_object_name: str = "KeybindBtn"
        mark_silent_click(self)
        self.clicked.connect(self.start_recording)

    @property
    def is_recording(self) -> bool:
        return self._recording

    def set_visual_state(
        self,
        label: str,
        *,
        is_conflict: bool = False,
        is_modified: bool = False,
    ) -> None:
        self._display_label = label
        if is_conflict:
            self._base_object_name = "KeybindBtnConflict"
        elif is_modified:
            self._base_object_name = "KeybindBtnModified"
        else:
            self._base_object_name = "KeybindBtn"
        if not self._recording:
            self.setText(label)
            if self.objectName() != self._base_object_name:
                self.setObjectName(self._base_object_name)
                repolish(self)

    def start_recording(self) -> None:
        if self._recording:
            return
        self._recording = True
        KeybindManager.get().set_recording(True)
        self.setText("Press keys...")
        self.setObjectName("KeybindBtnRecording")
        repolish(self)
        self.setFocus()

    def stop_recording(self) -> None:
        if not self._recording:
            return
        self._recording = False
        KeybindManager.get().set_recording(False)
        self.setText(self._display_label)
        if self.objectName() != self._base_object_name:
            self.setObjectName(self._base_object_name)
            repolish(self)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if not self._recording:
            super().keyPressEvent(event)
            return
        if (
            event.key() == Qt.Key.Key_Escape and
            event.modifiers() == Qt.KeyboardModifier.NoModifier
        ):
            self.stop_recording()
            event.accept()
            return
        seq: str = key_event_to_sequence(event)
        if not seq:
            event.accept()
            return
        self.stop_recording()
        self.sequence_recorded.emit(seq)
        event.accept()

    def focusOutEvent(self, event: QFocusEvent) -> None:
        self.stop_recording()
        super().focusOutEvent(event)


@dataclass(frozen=True, slots=True, kw_only=True)
class _KeybindRowWidgets:
    spec: KeybindSpec
    container: QWidget
    conflict_pill: PillBadge
    recorder_btn: KeybindRecorderButton
    unbind_btn: QPushButton
    reset_btn: QPushButton


class KeybindsTab(BaseSettingsTab):
    """
    Settings tab allowing live rebinding, conflict resolution, and key map filtering.
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._alive: bool = True
        self._bindings: dict[KeybindAction, str] = {}
        self._rows: dict[KeybindAction, _KeybindRowWidgets] = {}
        self._scope_headers: dict[KeybindScope, QWidget] = {}
        self._selected_map_key: str = ""
        self.destroyed.connect(self._mark_destroyed)
        self._setup_ui()
        self._settings_conn: Optional[QMetaObject.Connection] = (
            SettingsManager.get().settings_changed.connect(
                self._on_external_settings_changed
            )
        )

    def _mark_destroyed(self) -> None:
        self._alive = False
        self.cleanup()

    def cleanup(self) -> None:
        self._alive = False
        KeybindManager.get().set_recording(False)
        for row in self._rows.values():
            if isValid(row.recorder_btn):
                row.recorder_btn.stop_recording()
        conn: Optional[QMetaObject.Connection] = self._settings_conn
        if conn is not None:
            self._settings_conn = None
            QObject.disconnect(conn)

    def _on_external_settings_changed(self) -> None:
        if not self._alive or not isValid(self) or self._is_loading:
            return
        self.load_values(SettingsManager.get().settings)

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        layout.addWidget(
            create_section_header_with_hint(
                "Keyboard Shortcuts:",
                HintSpec(
                    title="Custom Keybinds",
                    summary=(
                        "Click any shortcut button to record a new combo. Conflicts "
                        "inside the same scope (or with app-wide {key:global.context_hint}) "
                        "are highlighted in red."
                    ),
                    tips=(
                        "Press {kbd:Esc} while recording to cancel.",
                        "Click any key on the visual keyboard map to filter actions.",
                        "All keycap chips in hints, tours, and {ui:Help & Docs} update live.",
                    ),
                    category="Keybinds",
                    help_topic="builtin:controls",
                ),
            )
        )

        intro = QLabel(
            "Customize shortcuts across the Control Panel, Dialogue Editor, "
            "Sprite Editor, and Mod Inspector."
        )
        intro.setObjectName("HelperText")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        # Conflict Summary Banner (hidden when zero conflicts)
        self.conflict_banner = QFrame(self)
        self.conflict_banner.setObjectName("SecurityDangerous")
        cb_layout = QHBoxLayout(self.conflict_banner)
        cb_layout.setContentsMargins(10, 6, 10, 6)
        cb_layout.setSpacing(8)
        self.conflict_banner_lbl = QLabel("", self.conflict_banner)
        self.conflict_banner_lbl.setObjectName("StatusTitle")
        self.conflict_banner_lbl.setWordWrap(True)
        cb_layout.addWidget(self.conflict_banner_lbl, 1)
        self.conflict_banner.hide()
        layout.addWidget(self.conflict_banner)

        # Interactive Keyboard Map section
        map_header_row = QHBoxLayout()
        map_header_row.setSpacing(8)
        map_header_row.addWidget(QLabel("Scope:"))
        self.scope_combo = QComboBox(self)
        self.scope_combo.addItem("All Scopes", userData="")
        for scope, label in KEYBIND_SCOPE_LABELS.items():
            self.scope_combo.addItem(label, userData=scope.value)
        self.scope_combo.currentIndexChanged.connect(self._on_filter_changed)
        map_header_row.addWidget(self.scope_combo)

        legend = PillGroupWidget(self, h_spacing=5, v_spacing=3)
        legend.set_pills([
            ("Available", PillTone.MUTED),
            ("Bound", PillTone.INFO),
            ("Conflict", PillTone.DANGER),
        ])
        map_header_row.addWidget(legend, 1)

        self.toggle_map_btn = QPushButton("Hide Map", self)
        self.toggle_map_btn.setObjectName("RowBtn")
        self.toggle_map_btn.clicked.connect(self._on_toggle_map)
        map_header_row.addWidget(self.toggle_map_btn)
        layout.addLayout(map_header_row)

        self.keyboard_map = KeyboardMapWidget(self)
        self.keyboard_map.key_filter_clicked.connect(self._on_map_key_clicked)
        layout.addWidget(self.keyboard_map)

        # Search + active key filter row
        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)
        self.search_input = QLineEdit(self)
        self.search_input.setPlaceholderText("Search actions or keybinds...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._apply_filters)
        filter_row.addWidget(self.search_input, 1)

        self.key_filter_pill = PillBadge("", PillTone.KEYCAP, parent=self)
        self.key_filter_pill.hide()
        filter_row.addWidget(self.key_filter_pill)

        self.clear_key_filter_btn = QPushButton("Clear Key Filter", self)
        self.clear_key_filter_btn.setObjectName("RowBtn")
        self.clear_key_filter_btn.clicked.connect(self._clear_key_filter)
        self.clear_key_filter_btn.hide()
        filter_row.addWidget(self.clear_key_filter_btn)
        layout.addLayout(filter_row)

        layout.addWidget(create_separator())

        # Grouped keybind action rows
        specs_by_scope: dict[KeybindScope, list[KeybindSpec]] = {}
        for spec in list_keybind_specs():
            specs_by_scope.setdefault(spec.scope, []).append(spec)

        for scope in KeybindScope:
            scope_specs: list[KeybindSpec] = specs_by_scope.get(scope, [])
            if not scope_specs:
                continue
            hdr = QLabel(f"{KEYBIND_SCOPE_LABELS[scope]}:", self)
            hdr.setObjectName("SectionHeader")
            self._scope_headers[scope] = hdr
            layout.addWidget(hdr)

            for spec in scope_specs:
                row_widgets = self._build_action_row(spec)
                self._rows[spec.action] = row_widgets
                layout.addWidget(row_widgets.container)

        layout.addWidget(create_separator())

        bottom_row = QHBoxLayout()
        self.reset_all_btn = QPushButton("Reset All Keybinds", self)
        self.reset_all_btn.setToolTip("Restore every keyboard shortcut back to its default")
        self.reset_all_btn.clicked.connect(self._on_reset_all_clicked)
        bottom_row.addWidget(self.reset_all_btn)
        bottom_row.addStretch()
        layout.addLayout(bottom_row)
        layout.addStretch()

    def _build_action_row(self, spec: KeybindSpec) -> _KeybindRowWidgets:
        row_frame = QFrame(self)
        row_frame.setObjectName("ActionRow")
        row_layout = QHBoxLayout(row_frame)
        row_layout.setContentsMargins(10, 6, 8, 6)
        row_layout.setSpacing(8)

        info_col = QVBoxLayout()
        info_col.setContentsMargins(0, 0, 0, 0)
        info_col.setSpacing(2)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(6)
        title_lbl = QLabel(spec.label, row_frame)
        title_lbl.setStyleSheet("font-weight: bold;")
        title_row.addWidget(title_lbl)
        if spec.is_app_wide:
            title_row.addWidget(PillBadge("App-Wide", PillTone.INFO, parent=row_frame))

        conflict_pill = PillBadge("", PillTone.DANGER, parent=row_frame)
        conflict_pill.hide()
        title_row.addWidget(conflict_pill)
        title_row.addStretch()
        info_col.addLayout(title_row)

        desc_lbl = QLabel(spec.description, row_frame)
        desc_lbl.setObjectName("HelperText")
        desc_lbl.setWordWrap(True)
        info_col.addWidget(desc_lbl)
        row_layout.addLayout(info_col, 1)

        recorder_btn = KeybindRecorderButton(row_frame)
        recorder_btn.sequence_recorded.connect(
            lambda seq, act=spec.action: self._handle_recorded_sequence(act, seq)
        )
        row_layout.addWidget(recorder_btn)

        unbind_btn = QPushButton("", row_frame)
        unbind_btn.setObjectName("RowBtn")
        unbind_btn.setFixedSize(26, 24)
        unbind_btn.setToolTip("Clear / unbind this shortcut")
        apply_button_icon(unbind_btn, UiIcon.CROSS, size=10)
        unbind_btn.clicked.connect(lambda _c=False, act=spec.action: self._on_unbind(act))
        mark_silent_click(unbind_btn)
        row_layout.addWidget(unbind_btn)

        reset_btn = QPushButton("Reset", row_frame)
        reset_btn.setObjectName("RowBtn")
        reset_btn.setToolTip("Reset this shortcut back to default")
        reset_btn.clicked.connect(
            lambda _c=False, act=spec.action: self._on_reset_one(act)
        )
        mark_silent_click(reset_btn)
        row_layout.addWidget(reset_btn)

        return _KeybindRowWidgets(
            spec=spec,
            container=row_frame,
            conflict_pill=conflict_pill,
            recorder_btn=recorder_btn,
            unbind_btn=unbind_btn,
            reset_btn=reset_btn,
        )

    def _current_scope_filter(self) -> Optional[KeybindScope]:
        raw: object = self.scope_combo.currentData()
        if isinstance(raw, str) and raw:
            try:
                return KeybindScope(raw)
            except ValueError:
                return None
        return None

    def _on_toggle_map(self) -> None:
        show_next: bool = not self.keyboard_map.isVisible()
        self.keyboard_map.setVisible(show_next)
        self.toggle_map_btn.setText("Hide Map" if show_next else "Show Map")

    def _on_map_key_clicked(self, key_token: str) -> None:
        self._selected_map_key = key_token
        if key_token:
            self.key_filter_pill.setText(f"Key: {key_token}")
            self.key_filter_pill.show()
            self.clear_key_filter_btn.show()
        else:
            self.key_filter_pill.hide()
            self.clear_key_filter_btn.hide()
        self._apply_filters()

    def _clear_key_filter(self) -> None:
        self._on_map_key_clicked("")
        self._refresh_visuals()

    def _on_filter_changed(self, *_args: Any) -> None:
        self._refresh_visuals()
        self._apply_filters()

    def _apply_filters(self) -> None:
        query: str = self.search_input.text().strip().lower()
        scope_filter: Optional[KeybindScope] = self._current_scope_filter()
        key_filter: str = self._selected_map_key

        visible_per_scope: dict[KeybindScope, int] = {s: 0 for s in KeybindScope}
        for action, row in self._rows.items():
            spec: KeybindSpec = row.spec
            seq: str = self._bindings.get(action, spec.default_sequence)
            disp: str = format_key_display(seq)
            matches_scope: bool = (
                scope_filter is None or spec.scope == scope_filter
            )
            matches_query: bool = (
                not query or
                query in spec.label.lower() or
                query in spec.description.lower() or
                query in disp.lower() or
                query in spec.action.value.lower()
            )
            matches_key: bool = (
                not key_filter or extract_base_key_token(seq) == key_filter
            )
            visible: bool = matches_scope and matches_query and matches_key
            row.container.setVisible(visible)
            if visible:
                visible_per_scope[spec.scope] = visible_per_scope.get(spec.scope, 0) + 1

        for scope, hdr in self._scope_headers.items():
            hdr.setVisible(visible_per_scope.get(scope, 0) > 0)

    def _refresh_visuals(self) -> None:
        conflicts: dict[KeybindAction, tuple[KeybindAction, ...]] = (
            find_keybind_conflicts(self._bindings)
        )
        if conflicts:
            names: list[str] = [
                f"{get_keybind_spec(a).label} ({format_key_display(self._bindings.get(a, ''))})"
                for a in conflicts
            ]
            self.conflict_banner_lbl.setText(
                f"{len(conflicts)} conflicting shortcut(s): " + ", ".join(names)
            )
            self.conflict_banner.show()
        else:
            self.conflict_banner.hide()

        for action, row in self._rows.items():
            spec: KeybindSpec = row.spec
            seq: str = self._bindings.get(action, spec.default_sequence)
            disp: str = format_key_display(seq)
            default_norm: str = normalize_key_sequence(spec.default_sequence)
            is_mod: bool = seq.lower() != default_norm.lower()
            other_conflicts: tuple[KeybindAction, ...] = conflicts.get(action, ())
            is_conflict: bool = bool(other_conflicts)

            row.recorder_btn.set_visual_state(
                disp, is_conflict=is_conflict, is_modified=is_mod
            )
            row.unbind_btn.setEnabled(bool(seq))
            row.reset_btn.setEnabled(is_mod)
            if is_conflict:
                other_names: str = ", ".join(
                    get_keybind_spec(o).label for o in other_conflicts
                )
                row.conflict_pill.configure(
                    f"Conflicts with: {other_names}", PillTone.DANGER
                )
                row.conflict_pill.show()
            else:
                row.conflict_pill.hide()

        self.keyboard_map.set_keybind_state(
            self._bindings,
            conflicts,
            scope_filter=self._current_scope_filter(),
            selected_key=self._selected_map_key,
        )

    def apply_binding(
        self,
        action: KeybindAction,
        new_sequence: str,
        *,
        conflict_policy: str = "keep",
    ) -> dict[KeybindAction, tuple[KeybindAction, ...]]:
        """
        Applies `new_sequence` to `action` using `conflict_policy` (`'keep'`,
        `'swap'`, or `'overwrite'`), returning remaining conflicts.
        """
        norm: str = normalize_key_sequence(new_sequence)
        old_seq: str = self._bindings.get(action, get_keybind_spec(action).default_sequence)
        trial: dict[KeybindAction, str] = dict(self._bindings)
        trial[action] = norm
        prospective: dict[KeybindAction, tuple[KeybindAction, ...]] = (
            find_keybind_conflicts(trial)
        )
        direct_conflicts: tuple[KeybindAction, ...] = prospective.get(action, ())

        if direct_conflicts and conflict_policy == "overwrite":
            for other in direct_conflicts:
                trial[other] = ""
        elif (
            direct_conflicts and
            conflict_policy == "swap" and
            len(direct_conflicts) == 1
        ):
            trial[direct_conflicts[0]] = old_seq

        self._bindings = trial
        self._refresh_visuals()
        self._apply_filters()
        self._notify_values_changed()
        return find_keybind_conflicts(self._bindings)

    def _handle_recorded_sequence(self, action: KeybindAction, new_seq: str) -> None:
        norm: str = normalize_key_sequence(new_seq)
        trial: dict[KeybindAction, str] = dict(self._bindings)
        trial[action] = norm
        conflicts: tuple[KeybindAction, ...] = find_keybind_conflicts(trial).get(
            action, ()
        )
        if not conflicts:
            self.apply_binding(action, norm, conflict_policy="keep")
            AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)
            return

        AudioManager.get().play_system(SystemSound.WARNING_CHIME)
        other_labels: str = "\n".join(
            f"• {get_keybind_spec(o).label} "
            f"({KEYBIND_SCOPE_LABELS[get_keybind_spec(o).scope]})"
            for o in conflicts
        )
        msg_box = QMessageBox(self)
        msg_box.setIcon(QMessageBox.Icon.Warning)
        msg_box.setWindowTitle("Keybind Conflict")
        msg_box.setText(
            f"'{format_key_display(norm)}' is already bound to:"
        )
        msg_box.setInformativeText(f"{other_labels}\n\nHow would you like to resolve it?")

        swap_btn: Optional[QAbstractButton] = None
        if len(conflicts) == 1:
            swap_btn = msg_box.addButton("Swap", QMessageBox.ButtonRole.AcceptRole)
        overwrite_btn: QAbstractButton = msg_box.addButton(
            "Overwrite (Unbind Other)", QMessageBox.ButtonRole.DestructiveRole
        )
        keep_btn: QAbstractButton = msg_box.addButton(
            "Keep Both", QMessageBox.ButtonRole.YesRole
        )
        cancel_btn: QAbstractButton = msg_box.addButton(
            "Cancel", QMessageBox.ButtonRole.RejectRole
        )
        msg_box.setDefaultButton(swap_btn if swap_btn is not None else overwrite_btn)
        msg_box.exec()
        clicked: QAbstractButton = msg_box.clickedButton()
        if clicked == cancel_btn:
            return
        if swap_btn is not None and clicked == swap_btn:
            self.apply_binding(action, norm, conflict_policy="swap")
            AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)
        elif clicked == overwrite_btn:
            self.apply_binding(action, norm, conflict_policy="overwrite")
            AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)
        elif clicked == keep_btn:
            self.apply_binding(action, norm, conflict_policy="keep")
            AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)

    def _on_unbind(self, action: KeybindAction) -> None:
        self._bindings[action] = ""
        self._refresh_visuals()
        self._apply_filters()
        self._notify_values_changed()
        AudioManager.get().play_ui_action(SystemSound.ACTION_DELETE)

    def _on_reset_one(self, action: KeybindAction) -> None:
        default_seq: str = normalize_key_sequence(
            get_keybind_spec(action).default_sequence
        )
        self._bindings[action] = default_seq
        self._refresh_visuals()
        self._apply_filters()
        self._notify_values_changed()
        AudioManager.get().play_ui_action(SystemSound.ACTION_DELETE)

    def _on_reset_all_clicked(self) -> None:
        self._bindings = {
            spec.action: normalize_key_sequence(spec.default_sequence)
            for spec in list_keybind_specs()
        }
        self._refresh_visuals()
        self._apply_filters()
        self._notify_values_changed()
        AudioManager.get().play_ui_action(SystemSound.ACTION_DELETE)

    def load_values(self, settings: AppSettings) -> None:
        self._is_loading = True
        overrides: dict[str, str] = settings.keybinds
        self._bindings = {
            spec.action: normalize_key_sequence(
                overrides[spec.action.value]
                if spec.action.value in overrides
                else spec.default_sequence
            )
            for spec in list_keybind_specs()
        }
        self._refresh_visuals()
        self._apply_filters()
        self._is_loading = False

    def collect_values(self) -> dict[str, Any]:
        return {
            "keybinds": KeybindManager.build_overrides_dict(self._bindings),
        }
