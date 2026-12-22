"""Global keyboard focus navigation filter (`Tab -> Enter/Return` activation)."""
from __future__ import annotations

from typing import TYPE_CHECKING, cast, Optional

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QLineEdit,
    QPlainTextEdit,
    QTextEdit,
)

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget
    from PySide6.QtGui import QKeyEvent


class KeyboardFocusNavFilter(QObject):
    """Activates focused buttons and comboboxes when pressing Enter or Return."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() != QEvent.Type.KeyPress:
            return False

        key_event = cast("QKeyEvent", event)
        if key_event.key() not in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            return False

        if key_event.modifiers() not in (
            Qt.KeyboardModifier.NoModifier,
            Qt.KeyboardModifier.KeypadModifier,
        ):
            return False

        focused: Optional[QWidget] = QApplication.focusWidget()
        if focused is None or not focused.isEnabled():
            return False

        if isinstance(
            focused, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox)
        ):
            return False

        if isinstance(focused, QAbstractButton):
            focused.click()
            return True

        if isinstance(focused, QComboBox):
            focused.showPopup()
            return True

        return False


def install_global_focus_nav_filter(app: QApplication) -> KeyboardFocusNavFilter:
    """Installs the app-wide `Tab -> Enter` activation filter."""
    nav_filter = KeyboardFocusNavFilter(app)
    app.installEventFilter(nav_filter)
    return nav_filter
