"""Global manager for HintPopups and contextual `F1` tip/help resolution."""
from __future__ import annotations

import time
from typing import TYPE_CHECKING, Callable, Optional

from PySide6.QtCore import QEvent, QObject, QPoint, QRect
from PySide6.QtGui import QCursor, QKeyEvent, QKeySequence
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QKeySequenceEdit,
    QLabel,
    QWidget,
)
from shiboken6 import isValid

from ...core.audio import AudioManager, SystemSound
from ...core.keybinds import KeybindAction, KeybindManager
from ..tool_tip import CustomToolTipManager
from .models import HintSpec, clean_hint_title, hint_spec_from_text
from .popup import HintPopup
from .widgets import (
    HELP_TOPIC_PROPERTY,
    HINT_SPEC_PROPERTY,
    HINT_WRAPPER_PROPERTY,
    HintButton,
)

if TYPE_CHECKING:
    from PySide6.QtCore import QCoreApplication

type HelpOpener = Callable[[Optional[str]], None]

_TOGGLE_DEBOUNCE_S: float = 0.2


class HintManager(QObject):
    """Singleton coordinating `HintPopup` display and global `F1` contextual help."""

    DEFAULT_HINT_KEY: str = "F1"
    _instance: Optional[HintManager] = None

    def __init__(self) -> None:
        super().__init__()
        self._popup: Optional[HintPopup] = None
        self._help_opener: Optional[HelpOpener] = None
        self._last_anchor_id: int = 0
        self._last_hide_time: float = 0.0
        self._suppress_hide_debounce: bool = False

    @classmethod
    def get(cls) -> HintManager:
        if cls._instance is None:
            cls._instance = HintManager()
        return cls._instance

    def get_hint_key_sequence(self) -> QKeySequence:
        """Returns the active shortcut sequence for contextual hints."""
        return KeybindManager.get().get_qkeysequence(KeybindAction.CONTEXT_HINT)

    def set_help_opener(self, opener: Optional[HelpOpener]) -> None:
        """Registers the callback used by `Help & Docs` links and `F1` fallback."""
        self._help_opener = opener

    def open_help(self, topic_id: Optional[str] = None) -> None:
        if self._help_opener is not None:
            self._help_opener(topic_id)

    def _on_popup_hidden(self) -> None:
        if not self._suppress_hide_debounce:
            self._last_hide_time = time.monotonic()

    def _ensure_popup(self) -> HintPopup:
        if self._popup is None or not isValid(self._popup):
            popup = HintPopup(on_hidden=self._on_popup_hidden)
            popup.open_help_requested.connect(self._on_popup_help_requested)
            self._popup = popup
        return self._popup

    def _on_popup_help_requested(self, topic_id: str) -> None:
        self._last_hide_time = 0.0
        self.open_help(topic_id or None)

    @property
    def is_popup_visible(self) -> bool:
        return (
            self._popup is not None
            and isValid(self._popup)
            and self._popup.isVisible()
        )

    @staticmethod
    def _anchor_global_rect(anchor: QWidget) -> QRect:
        top_left: QPoint = anchor.mapToGlobal(QPoint(0, 0))
        return QRect(top_left, anchor.size())

    def show_for_widget(self, anchor: QWidget, spec: HintSpec) -> None:
        """Shows the hint popup anchored cleanly next to `anchor`."""
        if not isValid(anchor):
            return
        CustomToolTipManager.get().hide_tip()
        popup: HintPopup = self._ensure_popup()
        self._last_anchor_id = id(anchor)
        popup.show_for(
            spec,
            self._anchor_global_rect(anchor),
            allow_help_link=(self._help_opener is not None),
        )
        AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)

    def toggle_for_widget(self, anchor: QWidget, spec: HintSpec) -> None:
        """Toggles the hint popup closed when re-clicking the same `HintButton`."""
        if not isValid(anchor):
            return
        anchor_id: int = id(anchor)
        if self.is_popup_visible and self._last_anchor_id == anchor_id:
            self.hide_popup()
            return
        if (
            self._last_anchor_id == anchor_id
            and (time.monotonic() - self._last_hide_time) < _TOGGLE_DEBOUNCE_S
        ):
            return
        self.show_for_widget(anchor, spec)

    def hide_popup(self) -> None:
        """Hides the active hint popup if visible."""
        if self._popup is not None and isValid(self._popup) and self._popup.isVisible():
            self._suppress_hide_debounce = True
            try:
                self._popup.hide()
            finally:
                self._suppress_hide_debounce = False
            self._last_hide_time = 0.0

    @staticmethod
    def _find_window_help_topic(widget: Optional[QWidget]) -> Optional[str]:
        if widget is None or not isValid(widget):
            return None
        win: Optional[QWidget] = widget.window()
        if win is None or not isValid(win):
            return None
        raw_topic: object = win.property(HELP_TOPIC_PROPERTY)
        if isinstance(raw_topic, str) and raw_topic.strip():
            return raw_topic.strip()
        return None

    @staticmethod
    def _derive_title_for_widget(widget: QWidget) -> str:
        acc_name: str = widget.accessibleName().strip()
        if acc_name:
            return clean_hint_title(acc_name, fallback="Control Tip")
        if isinstance(widget, (QAbstractButton, QLabel)):
            text: str = widget.text().strip()
            if text and len(text) <= 48:
                return clean_hint_title(text, fallback="Control Tip")
        return "Control Tip"

    def resolve_widget_hint(
        self, widget: Optional[QWidget]
    ) -> Optional[tuple[QWidget, HintSpec]]:
        """Resolves the nearest structured hint or tooltip for `widget`."""
        if widget is None or not isValid(widget):
            return None
        top_window: Optional[QWidget] = widget.window()
        win_topic: Optional[str] = self._find_window_help_topic(widget)
        cur: Optional[QWidget] = widget

        while cur is not None and isValid(cur):
            if isinstance(cur, HintButton):
                return cur, cur.hint_spec

            attached: object = cur.property(HINT_SPEC_PROPERTY)
            if isinstance(attached, HintSpec):
                return cur, attached

            parent_w: Optional[QWidget] = cur.parentWidget()
            if (
                parent_w is not None and
                isValid(parent_w) and
                bool(parent_w.property(HINT_WRAPPER_PROPERTY))
            ):
                sibling_btn: Optional[HintButton] = parent_w.findChild(HintButton)
                if sibling_btn is not None and isValid(sibling_btn):
                    return sibling_btn, sibling_btn.hint_spec

            tip_text: str = cur.toolTip().strip()
            if tip_text:
                spec: HintSpec = hint_spec_from_text(
                    self._derive_title_for_widget(cur),
                    tip_text,
                    category="Quick Tip",
                    help_topic=win_topic,
                )
                return cur, spec

            if cur is top_window:
                break
            cur = parent_w

        return None

    def trigger_contextual_hint(
        self, *, candidate: Optional[QWidget] = None
    ) -> bool:
        """Shows a tip popup for the hovered/focused control, or opens Help & Docs."""
        if self.is_popup_visible:
            self.hide_popup()
            return True

        target: Optional[QWidget] = candidate
        if target is None:
            hovered: Optional[QWidget] = QApplication.widgetAt(QCursor.pos())
            if hovered is not None and isValid(hovered):
                target = hovered
            else:
                focused: Optional[QWidget] = QApplication.focusWidget()
                if focused is not None and isValid(focused):
                    target = focused

        resolved: Optional[tuple[QWidget, HintSpec]] = self.resolve_widget_hint(target)
        if resolved is not None:
            anchor, spec = resolved
            self.show_for_widget(anchor, spec)
            return True

        active_win: Optional[QWidget] = (
            target.window()
            if (target is not None and isValid(target))
            else QApplication.activeWindow()
        )
        topic_id: Optional[str] = self._find_window_help_topic(active_win)
        if self._help_opener is not None:
            self.open_help(topic_id)
            return True
        return False

    def _is_tutorial_active(self) -> bool:
        try:
            from ..tutorial.manager import TutorialManager

            return TutorialManager.get().is_active
        except ImportError:
            return False

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() != QEvent.Type.KeyPress:
            return False
        if not isinstance(event, QKeyEvent):
            return False
        if event.isAutoRepeat():
            return False

        km: KeybindManager = KeybindManager.get()
        if km.is_recording:
            return False
        if not km.matches_key_event(KeybindAction.CONTEXT_HINT, event):
            return False

        focused: Optional[QWidget] = QApplication.focusWidget()
        if isinstance(focused, QKeySequenceEdit):
            return False
        if self._is_tutorial_active():
            return False

        # Ignore keys destined for menus or already-open HintPopup (handled by popup itself).
        if self.is_popup_visible:
            self.hide_popup()
            return True

        candidate: Optional[QWidget] = None
        if isinstance(watched, QWidget) and isValid(watched):
            hovered: Optional[QWidget] = QApplication.widgetAt(QCursor.pos())
            if hovered is not None and isValid(hovered):
                candidate = hovered
            else:
                candidate = focused or watched

        return self.trigger_contextual_hint(candidate=candidate)


def install_global_hint_filter(app: Optional[QApplication] = None) -> HintManager:
    """Installs the global `F1` contextual Hint & Help event filter idempotently."""
    manager: HintManager = HintManager.get()
    target_app: Optional[QCoreApplication] = app or QApplication.instance()
    if isinstance(target_app, QApplication) and not getattr(
        target_app, "_pyto_hint_filter_installed", False
    ):
        target_app.installEventFilter(manager)
        setattr(target_app, "_pyto_hint_filter_installed", True)
    return manager
