"""Global UI click sound event filter for standard interactive Qt controls."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional, cast

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QApplication,
    QComboBox,
    QMenu,
    QTabBar,
    QWidget,
)
from shiboken6 import isValid

from ..core.audio import AudioManager

if TYPE_CHECKING:
    from PySide6.QtGui import QKeyEvent, QMouseEvent

SILENT_CLICK_PROPERTY: str = "_pyto_silent_click"


def mark_silent_click(widget: QWidget) -> None:
    """Marks a widget so global UI click SFX skips it (e.g. audio preview buttons)."""
    widget.setProperty(SILENT_CLICK_PROPERTY, True)


def _is_silent(widget: QWidget) -> bool:
    return bool(widget.property(SILENT_CLICK_PROPERTY))


def _find_interactive_button(widget: QWidget) -> Optional[QAbstractButton]:
    cur: Optional[QWidget] = widget
    for _ in range(3):
        if cur is None or not isValid(cur):
            return None
        if isinstance(cur, QAbstractButton):
            return cur
        cur = cur.parentWidget()
    return None


def _is_combobox_popup_viewport(widget: QWidget) -> bool:
    parent: Optional[QWidget] = widget.parentWidget()
    if (
        parent is None or
        not isValid(parent) or
        not isinstance(parent, QAbstractItemView)
    ):
        return False
    cur: Optional[QWidget] = parent.parentWidget()
    for _ in range(3):
        if cur is None or not isValid(cur):
            return False
        if isinstance(cur, QComboBox):
            return not _is_silent(cur)
        if cur.metaObject().className() == "QComboBoxPrivateContainer":
            return True
        cur = cur.parentWidget()
    return False


class UiClickSoundFilter(QObject):
    """Plays `ui_click.wav` on interactive widget clicks without consuming events."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        event_type: QEvent.Type = event.type()
        if event_type not in (QEvent.Type.MouseButtonPress, QEvent.Type.KeyPress):
            return False

        audio: AudioManager = AudioManager.get()
        if not audio.is_ui_sounds_enabled:
            return False

        if (
            not isinstance(watched, QWidget) or
            not isValid(watched) or
            not watched.isEnabled()
        ):
            return False

        if event_type == QEvent.Type.MouseButtonPress:
            mouse_event = cast("QMouseEvent", event)
            if mouse_event.button() != Qt.MouseButton.LeftButton:
                return False

            btn: Optional[QAbstractButton] = _find_interactive_button(watched)
            if btn is not None:
                if btn.isEnabled() and not _is_silent(btn):
                    audio.play_ui_click()
                return False

            if isinstance(watched, QTabBar):
                if (
                    not _is_silent(watched) and
                    watched.tabAt(mouse_event.position().toPoint()) >= 0
                ):
                    audio.play_ui_click()
                return False

            if isinstance(watched, QComboBox):
                if not _is_silent(watched):
                    audio.play_ui_click()
                return False

            if isinstance(watched, QMenu):
                if not _is_silent(watched):
                    action = watched.actionAt(mouse_event.position().toPoint())
                    if (
                        action is not None and
                        action.isEnabled() and
                        not action.isSeparator()
                    ):
                        audio.play_ui_click()
                return False

            if _is_combobox_popup_viewport(watched):
                audio.play_ui_click()
                return False

            return False

        key_event = cast("QKeyEvent", event)
        if key_event.key() not in (
            Qt.Key.Key_Space,
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
        ):
            return False

        if key_event.modifiers() not in (
            Qt.KeyboardModifier.NoModifier,
            Qt.KeyboardModifier.KeypadModifier,
        ):
            return False

        if watched is not QApplication.focusWidget():
            return False

        if (
            isinstance(watched, (QAbstractButton, QComboBox)) and
            not _is_silent(watched)
        ):
            audio.play_ui_click()

        return False


def install_global_ui_sound_filter(app: QApplication) -> UiClickSoundFilter:
    """Installs the app-wide UI click sound filter on `app`."""
    sound_filter = UiClickSoundFilter(app)
    app.installEventFilter(sound_filter)
    return sound_filter
