"""Interactive themed QWERTY + Function-row visual keyboard map widget."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from ....core.keybinds import (
    KeybindAction,
    KeybindScope,
    KeybindSpec,
    extract_base_key_token,
    format_key_display,
    list_keybind_specs,
)
from ...theme import get_active_palette
from ...tool_tip import CustomToolTipManager

if TYPE_CHECKING:
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QMouseEvent, QPaintEvent
    from ...theme import ThemePalette


@dataclass(frozen=True, slots=True)
class _KeyDef:
    token: str
    label: str
    width_units: float = 1.0


_GAP_UNITS: float = 0.25

_KEYBOARD_ROWS: tuple[tuple[_KeyDef, ...], ...] = (
    (
        _KeyDef("Esc", "Esc", 1.1),
        _KeyDef("", "", 0.35),
        _KeyDef("F1", "F1", 1.0),
        _KeyDef("F2", "F2", 1.0),
        _KeyDef("F3", "F3", 1.0),
        _KeyDef("F4", "F4", 1.0),
        _KeyDef("", "", 0.25),
        _KeyDef("F5", "F5", 1.0),
        _KeyDef("F6", "F6", 1.0),
        _KeyDef("F7", "F7", 1.0),
        _KeyDef("F8", "F8", 1.0),
        _KeyDef("", "", 0.25),
        _KeyDef("F9", "F9", 1.0),
        _KeyDef("F10", "F10", 1.0),
        _KeyDef("F11", "F11", 1.0),
        _KeyDef("F12", "F12", 1.0),
        _KeyDef("", "", 0.35),
        _KeyDef("Del", "Del", 1.2),
    ),
    (
        _KeyDef("`", "`", 1.0),
        _KeyDef("1", "1", 1.0),
        _KeyDef("2", "2", 1.0),
        _KeyDef("3", "3", 1.0),
        _KeyDef("4", "4", 1.0),
        _KeyDef("5", "5", 1.0),
        _KeyDef("6", "6", 1.0),
        _KeyDef("7", "7", 1.0),
        _KeyDef("8", "8", 1.0),
        _KeyDef("9", "9", 1.0),
        _KeyDef("0", "0", 1.0),
        _KeyDef("-", "-", 1.0),
        _KeyDef("=", "=", 1.0),
        _KeyDef("Backspace", "Bksp", 1.9),
    ),
    (
        _KeyDef("Tab", "Tab", 1.45),
        _KeyDef("Q", "Q", 1.0),
        _KeyDef("W", "W", 1.0),
        _KeyDef("E", "E", 1.0),
        _KeyDef("R", "R", 1.0),
        _KeyDef("T", "T", 1.0),
        _KeyDef("Y", "Y", 1.0),
        _KeyDef("U", "U", 1.0),
        _KeyDef("I", "I", 1.0),
        _KeyDef("O", "O", 1.0),
        _KeyDef("P", "P", 1.0),
        _KeyDef("[", "[", 1.0),
        _KeyDef("]", "]", 1.0),
        _KeyDef("\\", "\\", 1.45),
    ),
    (
        _KeyDef("Caps", "Caps", 1.7),
        _KeyDef("A", "A", 1.0),
        _KeyDef("S", "S", 1.0),
        _KeyDef("D", "D", 1.0),
        _KeyDef("F", "F", 1.0),
        _KeyDef("G", "G", 1.0),
        _KeyDef("H", "H", 1.0),
        _KeyDef("J", "J", 1.0),
        _KeyDef("K", "K", 1.0),
        _KeyDef("L", "L", 1.0),
        _KeyDef(";", ";", 1.0),
        _KeyDef("'", "'", 1.0),
        _KeyDef("Return", "Enter", 2.2),
    ),
    (
        _KeyDef("Shift", "Shift", 2.2),
        _KeyDef("Z", "Z", 1.0),
        _KeyDef("X", "X", 1.0),
        _KeyDef("C", "C", 1.0),
        _KeyDef("V", "V", 1.0),
        _KeyDef("B", "B", 1.0),
        _KeyDef("N", "N", 1.0),
        _KeyDef("M", "M", 1.0),
        _KeyDef(",", ",", 1.0),
        _KeyDef(".", ".", 1.0),
        _KeyDef("/", "/", 1.0),
        _KeyDef("Shift", "Shift", 2.7),
    ),
    (
        _KeyDef("Ctrl", "Ctrl", 1.5),
        _KeyDef("Alt", "Alt", 1.3),
        _KeyDef("Space", "Space", 7.2),
        _KeyDef("Alt", "Alt", 1.3),
        _KeyDef("Ctrl", "Ctrl", 1.5),
        _KeyDef("", "", 0.35),
        _KeyDef("Left", "←", 0.9),
        _KeyDef("Up", "↑", 0.9),
        _KeyDef("Down", "↓", 0.9),
        _KeyDef("Right", "→", 0.9),
    ),
)

_MODIFIER_DECOR_TOKENS: frozenset[str] = frozenset({"Ctrl", "Shift", "Alt", "Caps"})


@dataclass(frozen=True, slots=True)
class _KeyVisualState:
    status: str  # "available" | "bound" | "conflict"
    entries: tuple[tuple[KeybindSpec, str], ...]


class KeyboardMapWidget(QWidget):
    """Visual keyboard highlighting available, bound, and conflicting keybinds."""

    key_filter_clicked = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("KeyboardMapWidget")
        self.setProperty("_pyto_dynamic_tooltip", True)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(206)
        self._key_states: dict[str, _KeyVisualState] = {}
        self._key_rects: list[tuple[_KeyDef, QRectF]] = []
        self._hovered_token: str = ""
        self._selected_key: str = ""

    def sizeHint(self) -> QSize:
        return QSize(680, 214)

    def minimumSizeHint(self) -> QSize:
        return QSize(520, 198)

    def set_keybind_state(
        self,
        bindings: Mapping[KeybindAction, str],
        conflicts: Mapping[KeybindAction, tuple[KeybindAction, ...]],
        *,
        scope_filter: Optional[KeybindScope] = None,
        selected_key: str = "",
    ) -> None:
        """Recomputes per-key visual states and repaints the keyboard."""
        self._selected_key = selected_key
        grouped: dict[str, list[tuple[KeybindSpec, str, bool]]] = {}
        for spec in list_keybind_specs():
            if scope_filter is not None and spec.scope != scope_filter and not spec.is_app_wide:
                continue
            seq: str = bindings.get(spec.action, spec.default_sequence)
            token: str = extract_base_key_token(seq)
            if not token:
                continue
            is_conflict: bool = spec.action in conflicts
            grouped.setdefault(token, []).append(
                (spec, format_key_display(seq), is_conflict)
            )

        states: dict[str, _KeyVisualState] = {}
        for token, rows in grouped.items():
            has_conflict: bool = any(r[2] for r in rows)
            status: str = "conflict" if has_conflict else "bound"
            entries: tuple[tuple[KeybindSpec, str], ...] = tuple(
                (spec, disp) for spec, disp, _ in rows
            )
            states[token] = _KeyVisualState(status=status, entries=entries)

        self._key_states = states
        self.update()

    def key_status(self, token: str) -> str:
        """Returns `'available'`, `'bound'`, or `'conflict'` for `token`."""
        state: Optional[_KeyVisualState] = self._key_states.get(token)
        return state.status if state is not None else "available"

    def tooltip_for_key(self, token: str) -> str:
        """Returns the descriptive hover tooltip text for `token`."""
        if not token or token in _MODIFIER_DECOR_TOKENS:
            return ""
        state: Optional[_KeyVisualState] = self._key_states.get(token)
        if state is None or not state.entries:
            return f"{token}: Available (click to filter)"
        header: str = f"{token} — {len(state.entries)} binding(s)"
        if state.status == "conflict":
            header += " [CONFLICT]"
        lines: list[str] = [header]
        for spec, disp in state.entries:
            lines.append(f"• {disp}: {spec.label} ({spec.scope.value})")
        lines.append("Click to filter actions using this key.")
        return "\n".join(lines)

    def _compute_layout(self) -> list[tuple[_KeyDef, QRectF]]:
        pad_x: float = 8.0
        pad_y: float = 8.0
        row_gap: float = 5.0
        key_gap: float = 4.0

        row_widths: list[float] = [
            sum(k.width_units for k in row) for row in _KEYBOARD_ROWS
        ]
        # Account for widest row + key gaps
        max_units: float = max(row_widths)
        max_gaps: int = max(len(row) for row in _KEYBOARD_ROWS) - 1
        avail_w: float = max(200.0, self.width() - (pad_x * 2.0))
        unit_w: float = (avail_w - (max_gaps * key_gap)) / max(1.0, max_units)
        avail_h: float = max(120.0, self.height() - (pad_y * 2.0))
        row_count: int = len(_KEYBOARD_ROWS)
        key_h: float = (avail_h - ((row_count - 1) * row_gap)) / row_count

        rects: list[tuple[_KeyDef, QRectF]] = []
        y: float = pad_y
        for row_idx, row in enumerate(_KEYBOARD_ROWS):
            # Center rows slightly relative to max_units
            row_total_w: float = (
                sum(k.width_units for k in row) * unit_w
                + max(0, len(row) - 1) * key_gap
            )
            x: float = pad_x + max(0.0, (avail_w - row_total_w) * 0.5)
            h: float = key_h * (0.82 if row_idx == 0 else 1.0)
            y_draw: float = y + (key_h - h) * 0.5
            for kdef in row:
                kw: float = kdef.width_units * unit_w
                if kdef.token:
                    rects.append((kdef, QRectF(x, y_draw, kw, h)))
                x += kw + key_gap
            y += key_h + row_gap
        return rects

    def paintEvent(self, event: QPaintEvent) -> None:
        pal: ThemePalette = get_active_palette()
        self._key_rects = self._compute_layout()

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # Panel backdrop
        bg = QColor(pal.card_bg)
        border = QColor(pal.card_border)
        painter.setPen(QPen(border, 1.0))
        painter.setBrush(bg)
        painter.drawRoundedRect(
            QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 6.0, 6.0
        )

        key_font = QFont(self.font())
        key_font.setPixelSize(10)
        badge_font = QFont(self.font())
        badge_font.setPixelSize(8)
        badge_font.setBold(True)

        for kdef, rect in self._key_rects:
            is_decor: bool = kdef.token in _MODIFIER_DECOR_TOKENS
            state: Optional[_KeyVisualState] = (
                None if is_decor else self._key_states.get(kdef.token)
            )
            status: str = state.status if state is not None else "available"
            is_hovered: bool = bool(kdef.token and kdef.token == self._hovered_token)
            is_selected: bool = bool(kdef.token and kdef.token == self._selected_key)

            if status == "conflict":
                fill = QColor(pal.badge_danger_bg)
                stroke = QColor(pal.badge_danger_border)
                fg = QColor(pal.badge_danger_text)
                key_font.setBold(True)
            elif status == "bound":
                fill = QColor(pal.badge_info_bg)
                stroke = QColor(pal.accent)
                fg = QColor(pal.badge_info_text)
                key_font.setBold(True)
            else:
                fill = QColor(pal.input_bg)
                stroke = QColor(pal.accent if is_hovered else pal.input_border)
                fg = QColor(pal.helper_text if is_decor else pal.text_base)
                key_font.setBold(False)

            if is_decor:
                fill = fill.darker(108) if QColor(pal.bg_base).lightness() < 128 else fill.darker(103)

            pen_w: float = 2.0 if (is_selected or is_hovered) else 1.0
            if is_selected:
                stroke = QColor(pal.accent)

            painter.setBrush(fill)
            painter.setPen(QPen(stroke, pen_w))
            painter.drawRoundedRect(rect, 4.0, 4.0)

            painter.setFont(key_font)
            painter.setPen(fg)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, kdef.label)

            # Small count dot when multiple bindings share this base key
            if state is not None and len(state.entries) > 1:
                badge_text: str = str(len(state.entries))
                badge_rect = QRectF(rect.right() - 12.0, rect.top() + 1.0, 11.0, 11.0)
                badge_bg = QColor(
                    pal.danger_icon if status == "conflict" else pal.accent
                )
                painter.setBrush(badge_bg)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(badge_rect)
                painter.setFont(badge_font)
                painter.setPen(QColor("#ffffff"))
                painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, badge_text)

        painter.end()

    def _hit_test(self, pos: QPoint) -> str:
        pf: QPoint | QPointF = pos.toPointF() if hasattr(pos, "toPointF") else pos
        for kdef, rect in self._key_rects:
            if rect.contains(pf):
                return kdef.token
        return ""

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        token: str = self._hit_test(event.position().toPoint())
        if token != self._hovered_token:
            self._hovered_token = token
            self.setCursor(
                Qt.CursorShape.PointingHandCursor
                if (token and token not in _MODIFIER_DECOR_TOKENS)
                else Qt.CursorShape.ArrowCursor
            )
            self.update()
        if token and token not in _MODIFIER_DECOR_TOKENS:
            CustomToolTipManager.get().show_tip(
                self,
                self.tooltip_for_key(token),
                event.globalPosition().toPoint(),
            )
        else:
            CustomToolTipManager.get().hide_tip()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            token: str = self._hit_test(event.position().toPoint())
            if token and token not in _MODIFIER_DECOR_TOKENS:
                next_key: str = "" if token == self._selected_key else token
                self._selected_key = next_key
                self.key_filter_clicked.emit(next_key)
                self.update()
                event.accept()
                return
        super().mousePressEvent(event)

    def leaveEvent(self, event: object) -> None:
        CustomToolTipManager.get().hide_tip()
        if self._hovered_token:
            self._hovered_token = ""
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.update()
