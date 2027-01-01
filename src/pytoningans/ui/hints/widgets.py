"""Clickable hover-responsive `?` hint button and layout helper factories."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget
from shiboken6 import isValid

from ...core.keybinds import KeybindAction, KeybindManager
from ..theme import UiIcon, apply_button_icon
from ..ui_sounds import mark_silent_click

if TYPE_CHECKING:
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QEnterEvent
    from .models import HintSpec

HINT_SPEC_PROPERTY: str = "_pyto_hint_spec"
HELP_TOPIC_PROPERTY: str = "_pyto_help_topic_id"
HINT_WRAPPER_PROPERTY: str = "_pyto_hint_wrapper"


def attach_hint(widget: QWidget, spec: HintSpec) -> None:
    """Attaches a structured `HintSpec` to `widget` for `F1` contextual lookup."""
    widget.setProperty(HINT_SPEC_PROPERTY, spec)


def set_window_help_topic(window: QWidget, topic_id: str) -> None:
    """Registers the fallback Help & Docs topic opened when `F1` finds no tip."""
    window.setProperty(HELP_TOPIC_PROPERTY, topic_id)


class HintButton(QPushButton):
    """Clickable circular `?` button with hover highlight opening a `HintPopup`."""

    def __init__(
        self,
        spec: HintSpec,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__("", parent)
        self._hint_spec: HintSpec = spec
        self.setObjectName("HintIconBtn")
        self.setFixedSize(20, 20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName(f"Tip: {spec.title}")
        mark_silent_click(self)
        self._sync_tooltip()
        apply_button_icon(
            self,
            UiIcon.HELP,
            size=12,
            color_token="info_icon",
        )
        self.clicked.connect(self._on_clicked)

    @property
    def hint_spec(self) -> HintSpec:
        return self._hint_spec

    def set_hint_spec(self, spec: HintSpec) -> None:
        self._hint_spec = spec
        self.setAccessibleName(f"Tip: {spec.title}")
        self._sync_tooltip()

    def _sync_tooltip(self) -> None:
        key_label: str = KeybindManager.get().get_display_text(
            KeybindAction.CONTEXT_HINT
        )
        if key_label.lower() == "unbound":
            self.setToolTip(f"{self._hint_spec.title} — Click for tip")
        else:
            self.setToolTip(f"{self._hint_spec.title} — Click for tip (or press {key_label})")

    def _on_clicked(self) -> None:
        if not isValid(self):
            return
        from .manager import HintManager

        HintManager.get().toggle_for_widget(self, self._hint_spec)

    def enterEvent(self, event: QEnterEvent) -> None:
        self._sync_tooltip()
        apply_button_icon(
            self,
            UiIcon.HELP,
            size=12,
            color_token="accent",
        )
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        apply_button_icon(
            self,
            UiIcon.HELP,
            size=12,
            color_token="info_icon",
        )
        super().leaveEvent(event)


def create_hint_widget(
    widget: QWidget,
    spec: HintSpec,
    *,
    spacing: int = 5,
    parent: Optional[QWidget] = None,
) -> QWidget:
    """Pairs `widget` with a clickable `HintButton` and attaches `spec` for `F1`."""
    wrapper = QWidget(parent)
    wrapper.setProperty(HINT_WRAPPER_PROPERTY, True)
    layout = QHBoxLayout(wrapper)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(spacing)

    attach_hint(widget, spec)
    btn = HintButton(spec, wrapper)

    layout.addWidget(widget)
    layout.addWidget(btn)
    layout.addStretch()
    return wrapper


def create_section_header_with_hint(
    title: str,
    spec: HintSpec,
    *,
    parent: Optional[QWidget] = None,
) -> QWidget:
    """Creates a themed `SectionHeader` label paired with a clickable `HintButton`."""
    header_lbl = QLabel(title, parent)
    header_lbl.setObjectName("SectionHeader")
    return create_hint_widget(header_lbl, spec, spacing=6, parent=parent)
