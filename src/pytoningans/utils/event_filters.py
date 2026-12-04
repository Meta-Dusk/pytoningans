import weakref
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QAbstractSpinBox, QComboBox, QWidget

if TYPE_CHECKING:
    from PySide6.QtCore import QPoint


class StrictClickWheelFilter(QObject):
    """
    A strict filter for forcing the value scrolling with the mouse wheel
    to only be enabled if the widget is left-clicked and hovered on first.

    Applies to the following widgets when installed:
    - `QSpinBox`
    - `QComboBox`

    **Example**:
    ```python
    app: QApplication = QApplication(sys.argv)
    app.installEventFilter(StrictClickWheelFilter(app))
    ```
    """
    TARGET_WIDGETS = (QAbstractSpinBox, QComboBox)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._unlocked_ref: Optional[weakref.ref[QWidget]] = None

    def _get_unlocked(self) -> Optional[QWidget]:
        return self._unlocked_ref() if self._unlocked_ref is not None else None

    def _lock(self) -> None:
        widget = self._get_unlocked()
        self._unlocked_ref = None
        if widget is not None and widget.hasFocus():
            widget.clearFocus()

    @classmethod
    def _find_target(cls, obj: Optional[QObject]) -> Optional[QWidget]:
        """Walk up parent widgets to catch internal QLineEdit or button children."""
        current: Optional[QObject] = obj
        while isinstance(current, QWidget):
            if isinstance(current, cls.TARGET_WIDGETS):
                return current
            current = current.parentWidget()
        return None

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if not isinstance(watched, QWidget): return False

        event_type: QEvent.Type = event.type()
        target: Optional[QWidget] = None

        # Strip WheelFocus as soon as any target widget is shown
        if event_type == QEvent.Type.Show and isinstance(
            watched, self.TARGET_WIDGETS
        ):
            if watched.focusPolicy() == Qt.FocusPolicy.WheelFocus:
                watched.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            return False

        # Unlock ONLY when the user explicitly clicks inside the widget
        if event_type == QEvent.Type.MouseButtonPress:
            target = self._find_target(watched)
            if target is not None:
                target.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
                target.setFocus(Qt.FocusReason.MouseFocusReason)
                self._unlocked_ref = weakref.ref(target)
            else:
                self._lock()
            return False

        # Relock when the cursor actually exits the widget's outer bounds
        if event_type == QEvent.Type.Leave:
            target = self._find_target(watched)
            if target is not None and target is self._get_unlocked():
                # Keep active if a QComboBox dropdown popup is currently open
                if isinstance(target, QComboBox) and target.view().isVisible():
                    return False

                # Ignore internal Leave events between child QLineEdit and spin buttons
                local_pos: QPoint = target.mapFromGlobal(QCursor.pos())
                if not target.rect().contains(local_pos):
                    self._lock()
            return False

        # Allow wheel cycling ONLY if this exact widget is currently unlocked
        if event_type == QEvent.Type.Wheel:
            target = self._find_target(watched)
            if target is not None:
                if target is self._get_unlocked() and target.hasFocus():
                    return False
                event.ignore()
                return True

            # Scrolling the parent view relocks any previously clicked widget
            self._lock()

        return super().eventFilter(watched, event)