"""Centralized customizable keybind registry, conflict detection, and matching."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum, unique
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QKeyCombination, Qt
from PySide6.QtGui import QKeySequence

from .settings import SettingsManager

if TYPE_CHECKING:
    from PySide6.QtGui import QKeyEvent


@unique
class KeybindScope(StrEnum):
    """Logical scope grouping shortcuts for conflict checking and UI display."""

    GLOBAL = "global"
    DIALOGUE = "dialogue"
    SPRITE_EDITOR = "sprite_editor"
    MOD_INSPECTOR = "mod_inspector"


KEYBIND_SCOPE_LABELS: dict[KeybindScope, str] = {
    KeybindScope.GLOBAL: "Global & Control Panel",
    KeybindScope.DIALOGUE: "Dialogue Editor",
    KeybindScope.SPRITE_EDITOR: "Sprite Editor",
    KeybindScope.MOD_INSPECTOR: "Mod Inspector",
}


@unique
class KeybindAction(StrEnum):
    """Stable identifier for every customizable keyboard shortcut."""

    # Global & Control Panel
    CONTEXT_HINT = "global.context_hint"
    TOGGLE_PAUSE = "global.toggle_pause"
    TOGGLE_MUTE = "global.toggle_mute"
    OPEN_SETTINGS = "global.open_settings"
    CANCEL_INTERACTIVE = "global.cancel_interactive"

    # Dialogue Editor
    DIALOGUE_GROUP_TAG = "dialogue.group_tag"
    DIALOGUE_STRIP_TAGS = "dialogue.strip_tags"
    DIALOGUE_SUBMIT = "dialogue.submit"
    DIALOGUE_DELETE = "dialogue.delete"

    # Sprite Editor
    SPRITE_UNDO = "sprite.undo"
    SPRITE_REDO = "sprite.redo"
    SPRITE_TOOL_PENCIL = "sprite.tool_pencil"
    SPRITE_TOOL_ERASER = "sprite.tool_eraser"
    SPRITE_TOOL_BUCKET = "sprite.tool_bucket"
    SPRITE_TOOL_EYEDROPPER = "sprite.tool_eyedropper"
    SPRITE_TOOL_LINE = "sprite.tool_line"
    SPRITE_TOOL_RECT = "sprite.tool_rect"
    SPRITE_SWAP_COLORS = "sprite.swap_colors"

    # Mod Inspector
    INSPECTOR_FIND = "inspector.find"


@dataclass(frozen=True, slots=True, kw_only=True)
class KeybindSpec:
    """Static metadata describing a customizable keyboard shortcut."""

    action: KeybindAction
    label: str
    description: str
    scope: KeybindScope
    default_sequence: str
    is_app_wide: bool = False


_KEYBIND_SPECS: tuple[KeybindSpec, ...] = (
    # Global & Control Panel
    KeybindSpec(
        action=KeybindAction.CONTEXT_HINT,
        label="Contextual Tip / Help",
        description=(
            "Show a tip popup for the hovered or focused control, or open Help & Docs."
        ),
        scope=KeybindScope.GLOBAL,
        default_sequence="F1",
        is_app_wide=True,
    ),
    KeybindSpec(
        action=KeybindAction.TOGGLE_PAUSE,
        label="Pause / Resume Simulation",
        description="Toggle simulation playback from the Control Panel.",
        scope=KeybindScope.GLOBAL,
        default_sequence="Ctrl+P",
    ),
    KeybindSpec(
        action=KeybindAction.TOGGLE_MUTE,
        label="Mute / Unmute Audio",
        description="Toggle global audio mute from the Control Panel.",
        scope=KeybindScope.GLOBAL,
        default_sequence="Ctrl+M",
    ),
    KeybindSpec(
        action=KeybindAction.OPEN_SETTINGS,
        label="Open Settings",
        description="Open Application Settings from the Control Panel.",
        scope=KeybindScope.GLOBAL,
        default_sequence="Ctrl+,",
    ),
    KeybindSpec(
        action=KeybindAction.CANCEL_INTERACTIVE,
        label="Cancel Placement / Grab",
        description=(
            "Cancel active cursor placement, region selection, or grabbed entity."
        ),
        scope=KeybindScope.GLOBAL,
        default_sequence="Esc",
    ),
    # Dialogue Editor
    KeybindSpec(
        action=KeybindAction.DIALOGUE_GROUP_TAG,
        label="Toggle Group Tag (<g>)",
        description="Wrap or unwrap selected dialogue text in <g>...</g> tags.",
        scope=KeybindScope.DIALOGUE,
        default_sequence="Ctrl+G",
    ),
    KeybindSpec(
        action=KeybindAction.DIALOGUE_STRIP_TAGS,
        label="Strip Group Tags",
        description="Remove <g> and <nobr> grouping tags from selection or line.",
        scope=KeybindScope.DIALOGUE,
        default_sequence="Ctrl+Shift+G",
    ),
    KeybindSpec(
        action=KeybindAction.DIALOGUE_SUBMIT,
        label="Save Dialogue Line / Trigger",
        description="Confirm and close the active dialogue or window-trigger dialog.",
        scope=KeybindScope.DIALOGUE,
        default_sequence="Ctrl+Return",
    ),
    KeybindSpec(
        action=KeybindAction.DIALOGUE_DELETE,
        label="Delete Selected Entry",
        description="Remove the selected dialogue line or window trigger row.",
        scope=KeybindScope.DIALOGUE,
        default_sequence="Del",
    ),
    # Sprite Editor
    KeybindSpec(
        action=KeybindAction.SPRITE_UNDO,
        label="Undo Sprite Edit",
        description="Revert the previous pixel drawing or sheet transform action.",
        scope=KeybindScope.SPRITE_EDITOR,
        default_sequence="Ctrl+Z",
    ),
    KeybindSpec(
        action=KeybindAction.SPRITE_REDO,
        label="Redo Sprite Edit",
        description="Re-apply a previously undone Sprite Editor action.",
        scope=KeybindScope.SPRITE_EDITOR,
        default_sequence="Ctrl+Y",
    ),
    KeybindSpec(
        action=KeybindAction.SPRITE_TOOL_PENCIL,
        label="Pencil Tool",
        description="Select the freehand pixel Pencil drawing tool.",
        scope=KeybindScope.SPRITE_EDITOR,
        default_sequence="B",
    ),
    KeybindSpec(
        action=KeybindAction.SPRITE_TOOL_ERASER,
        label="Eraser Tool",
        description="Select the transparent pixel Eraser tool.",
        scope=KeybindScope.SPRITE_EDITOR,
        default_sequence="E",
    ),
    KeybindSpec(
        action=KeybindAction.SPRITE_TOOL_BUCKET,
        label="Fill Bucket Tool",
        description="Select the contiguous flood-fill Bucket tool.",
        scope=KeybindScope.SPRITE_EDITOR,
        default_sequence="G",
    ),
    KeybindSpec(
        action=KeybindAction.SPRITE_TOOL_EYEDROPPER,
        label="Color Picker Tool",
        description="Select the Eyedropper tool to sample pixel colors.",
        scope=KeybindScope.SPRITE_EDITOR,
        default_sequence="I",
    ),
    KeybindSpec(
        action=KeybindAction.SPRITE_TOOL_LINE,
        label="Line Tool",
        description="Select the straight pixel Line drawing tool.",
        scope=KeybindScope.SPRITE_EDITOR,
        default_sequence="L",
    ),
    KeybindSpec(
        action=KeybindAction.SPRITE_TOOL_RECT,
        label="Rectangle Tool",
        description="Select the pixel Rectangle drawing tool.",
        scope=KeybindScope.SPRITE_EDITOR,
        default_sequence="R",
    ),
    KeybindSpec(
        action=KeybindAction.SPRITE_SWAP_COLORS,
        label="Swap Colors",
        description="Swap primary and secondary drawing colors.",
        scope=KeybindScope.SPRITE_EDITOR,
        default_sequence="X",
    ),
    # Mod Inspector
    KeybindSpec(
        action=KeybindAction.INSPECTOR_FIND,
        label="Find in Code",
        description="Open the find bar inside the Mod Inspector code viewer.",
        scope=KeybindScope.MOD_INSPECTOR,
        default_sequence="Ctrl+F",
    ),
)

_SPECS_BY_ACTION: dict[KeybindAction, KeybindSpec] = {
    spec.action: spec for spec in _KEYBIND_SPECS
}
_SPECS_BY_ID: dict[str, KeybindSpec] = {
    spec.action.value: spec for spec in _KEYBIND_SPECS
}

_BARE_MODIFIER_KEYS: frozenset[int] = frozenset(
    {
        int(Qt.Key.Key_Control),
        int(Qt.Key.Key_Shift),
        int(Qt.Key.Key_Alt),
        int(Qt.Key.Key_AltGr),
        int(Qt.Key.Key_Meta),
        int(Qt.Key.Key_CapsLock),
        int(Qt.Key.Key_NumLock),
        int(Qt.Key.Key_ScrollLock),
        int(Qt.Key.Key_unknown),
        0,
    }
)
_MODIFIER_TOKENS: frozenset[str] = frozenset({"ctrl", "control", "shift", "alt", "meta"})
_DISPLAY_TOKEN_MAP: dict[str, str] = {
    "return": "Enter",
    "enter": "Enter",
    "del": "Delete",
    "delete": "Delete",
    "esc": "Esc",
    "escape": "Esc",
    "backspace": "Backspace",
    "bksp": "Backspace",
    "pgup": "PgUp",
    "pgdown": "PgDn",
    "ins": "Insert",
    "space": "Space",
}


def list_keybind_specs() -> tuple[KeybindSpec, ...]:
    """Returns all registered customizable keybind specifications in display order."""
    return _KEYBIND_SPECS


def get_keybind_spec(action: KeybindAction) -> KeybindSpec:
    """Returns the static `KeybindSpec` for `action`."""
    return _SPECS_BY_ACTION[action]


def get_keybind_spec_by_id(action_id: str) -> Optional[KeybindSpec]:
    """Returns the `KeybindSpec` matching string `action_id`, or None if unknown."""
    return _SPECS_BY_ID.get(action_id.strip())


def normalize_key_sequence(raw: str) -> str:
    """Normalizes a key sequence string to single-chord portable text ('' = unbound)."""
    cleaned: str = raw.strip()
    if not cleaned:
        return ""
    # Extract the first chord before parsing so single-chord normalization is stub-clean.
    # Special-case a literal comma key like "Ctrl+,".
    parts: list[str] = cleaned.split(",")
    first_chord: str = (
        cleaned
        if cleaned.endswith("+,") or cleaned == ","
        else parts[0].strip()
    )
    if not first_chord:
        return ""
    seq = QKeySequence.fromString(first_chord, QKeySequence.SequenceFormat.PortableText)
    if seq.isEmpty():
        seq = QKeySequence.fromString(first_chord, QKeySequence.SequenceFormat.NativeText)
    if seq.isEmpty():
        return ""
    portable: str = seq.toString(QKeySequence.SequenceFormat.PortableText).strip()
    if not portable:
        return ""
    if portable.endswith("+,") or portable == ",":
        return portable
    single: str = portable.split(",")[0].strip()
    low_tokens: set[str] = {t.strip().lower() for t in single.split("+") if t.strip()}
    if not low_tokens or low_tokens.issubset(_MODIFIER_TOKENS):
        return ""
    return single


def format_key_display(sequence: str) -> str:
    """Formats a portable key sequence for UI display (`''` -> `'Unbound'`)."""
    norm: str = normalize_key_sequence(sequence)
    if not norm:
        return "Unbound"
    parts: list[str] = []
    for raw_part in norm.split("+"):
        if not raw_part:
            # Handles literal '+' key in sequences like "Ctrl++"
            parts.append("+")
            continue
        low: str = raw_part.lower()
        parts.append(_DISPLAY_TOKEN_MAP.get(low, raw_part))
    return "+".join(parts)


def extract_base_key_token(sequence: str) -> str:
    """Extracts the physical base key token (e.g. `'Ctrl+Shift+G'` -> `'G'`)."""
    norm: str = normalize_key_sequence(sequence)
    if not norm:
        return ""
    if norm.endswith("++"):
        return "+"
    if norm == "+":
        return "+"
    parts: list[str] = [p for p in norm.split("+") if p]
    for part in reversed(parts):
        if part.lower() not in _MODIFIER_TOKENS:
            return _canonical_board_token(part)
    return ""


def _canonical_board_token(token: str) -> str:
    low: str = token.lower()
    if low in ("return", "enter"):
        return "Return"
    if low in ("del", "delete"):
        return "Del"
    if low in ("esc", "escape"):
        return "Esc"
    if low in ("backspace", "bksp"):
        return "Backspace"
    if low == "space":
        return "Space"
    if low == "tab":
        return "Tab"
    if len(token) == 1:
        return token.upper()
    return token


def key_event_to_sequence(event: QKeyEvent) -> str:
    """Converts a `QKeyEvent` into a normalized single-chord portable sequence."""
    key_int: int = int(event.key())
    if key_int in _BARE_MODIFIER_KEYS:
        return ""
    if key_int == int(Qt.Key.Key_Enter):
        key_int = int(Qt.Key.Key_Return)
    mods: Qt.KeyboardModifier = event.modifiers() & (
        Qt.KeyboardModifier.ControlModifier
        | Qt.KeyboardModifier.ShiftModifier
        | Qt.KeyboardModifier.AltModifier
        | Qt.KeyboardModifier.MetaModifier
    )
    combo = QKeyCombination(mods, Qt.Key(key_int))
    return QKeySequence(combo).toString(QKeySequence.SequenceFormat.PortableText).strip()


def find_keybind_conflicts(
    bindings: Mapping[KeybindAction, str],
) -> dict[KeybindAction, tuple[KeybindAction, ...]]:
    """Returns actions sharing the same key sequence in overlapping scopes."""
    conflict_sets: dict[KeybindAction, list[KeybindAction]] = {}
    items: list[tuple[KeybindSpec, str]] = []
    for spec in _KEYBIND_SPECS:
        raw: str = bindings.get(spec.action, spec.default_sequence)
        norm: str = normalize_key_sequence(raw).lower()
        if norm:
            items.append((spec, norm))

    count: int = len(items)
    for i in range(count):
        spec_a, key_a = items[i]
        for j in range(i + 1, count):
            spec_b, key_b = items[j]
            if key_a != key_b:
                continue
            overlaps: bool = (
                spec_a.scope == spec_b.scope or
                spec_a.is_app_wide or
                spec_b.is_app_wide
            )
            if not overlaps:
                continue
            conflict_sets.setdefault(spec_a.action, []).append(spec_b.action)
            conflict_sets.setdefault(spec_b.action, []).append(spec_a.action)

    return {
        action: tuple(others)
        for action, others in conflict_sets.items()
        if others
    }


class KeybindManager:
    """Singleton managing active keybind overrides, matching, and recording state."""

    _instance: Optional[KeybindManager] = None

    def __init__(self) -> None:
        self._recording_active: bool = False

    @classmethod
    def get(cls) -> KeybindManager:
        if cls._instance is None:
            cls._instance = KeybindManager()
        return cls._instance

    @property
    def is_recording(self) -> bool:
        """True while the user is actively recording a new shortcut combo."""
        return self._recording_active

    def set_recording(self, active: bool) -> None:
        self._recording_active = bool(active)

    def get_sequence(self, action: KeybindAction) -> str:
        """Returns the normalized active portable sequence ('' if unbound)."""
        spec: KeybindSpec = _SPECS_BY_ACTION[action]
        overrides: dict[str, str] = SettingsManager.get().settings.keybinds
        if action.value in overrides:
            return normalize_key_sequence(overrides[action.value])
        return normalize_key_sequence(spec.default_sequence)

    def get_sequence_by_id(self, action_id: str) -> Optional[str]:
        spec: Optional[KeybindSpec] = get_keybind_spec_by_id(action_id)
        if spec is None:
            return None
        return self.get_sequence(spec.action)

    def get_display_text(self, action: KeybindAction) -> str:
        return format_key_display(self.get_sequence(action))

    def get_display_text_by_id(self, action_id: str) -> Optional[str]:
        spec: Optional[KeybindSpec] = get_keybind_spec_by_id(action_id)
        if spec is None:
            return None
        return self.get_display_text(spec.action)

    def get_qkeysequence(self, action: KeybindAction) -> QKeySequence:
        seq: str = self.get_sequence(action)
        if not seq:
            return QKeySequence()
        return QKeySequence.fromString(seq, QKeySequence.SequenceFormat.PortableText)

    def is_modified(self, action: KeybindAction) -> bool:
        spec: KeybindSpec = _SPECS_BY_ACTION[action]
        return (
            self.get_sequence(action).lower()
            != normalize_key_sequence(spec.default_sequence).lower()
        )

    def matches_key_event(self, action: KeybindAction, event: QKeyEvent) -> bool:
        bound: str = self.get_sequence(action)
        if not bound:
            return False
        pressed: str = key_event_to_sequence(event)
        if not pressed:
            return False
        return pressed.lower() == bound.lower()

    def get_all_bindings(self) -> dict[KeybindAction, str]:
        return {spec.action: self.get_sequence(spec.action) for spec in _KEYBIND_SPECS}

    def get_conflicts(
        self,
        bindings: Optional[Mapping[KeybindAction, str]] = None,
    ) -> dict[KeybindAction, tuple[KeybindAction, ...]]:
        source: Mapping[KeybindAction, str] = (
            bindings if bindings is not None else self.get_all_bindings()
        )
        return find_keybind_conflicts(source)

    @staticmethod
    def build_overrides_dict(
        bindings: Mapping[KeybindAction, str],
    ) -> dict[str, str]:
        """Serializes only non-default overrides to store cleanly in `settings.json`."""
        overrides: dict[str, str] = {}
        for spec in _KEYBIND_SPECS:
            raw: str = bindings.get(spec.action, spec.default_sequence)
            norm: str = normalize_key_sequence(raw)
            default_norm: str = normalize_key_sequence(spec.default_sequence)
            if norm.lower() != default_norm.lower():
                overrides[spec.action.value] = norm
        return overrides

    def set_binding(self, action: KeybindAction, sequence: str) -> None:
        self.set_bindings_bulk({action: sequence})

    def set_bindings_bulk(self, updates: Mapping[KeybindAction, str]) -> None:
        current: dict[KeybindAction, str] = self.get_all_bindings()
        for action, raw_seq in updates.items():
            current[action] = normalize_key_sequence(raw_seq)
        overrides: dict[str, str] = self.build_overrides_dict(current)
        SettingsManager.get().update_settings(keybinds=overrides)

    def reset_action(self, action: KeybindAction) -> None:
        spec: KeybindSpec = _SPECS_BY_ACTION[action]
        self.set_binding(action, spec.default_sequence)

    def reset_all(self) -> None:
        SettingsManager.get().update_settings(keybinds={})
