"""Compact title-bar indicator tracking unread warnings and errors separately."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget
from shiboken6 import isValid

from ...core.audio import AudioManager, SystemSound
from ...core.logging import LogLevel, LogManager, LogRecord
from ..theme import UiIcon, get_active_palette, get_themed_pixmap

if TYPE_CHECKING:
    from PySide6.QtGui import QMouseEvent
    from ..theme import ThemePalette

_MAX_BADGE_COUNT = 99


def _format_count(count: int) -> str:
    return f"{_MAX_BADGE_COUNT}+" if count > _MAX_BADGE_COUNT else str(count)


def _make_badge_pill(
    icon_name: UiIcon, color: str, bg_rgba: str
) -> tuple[QWidget, QLabel, QLabel]:
    pill = QWidget()
    pill.setObjectName("NotificationPill")
    pill.setStyleSheet(
        f"QWidget#NotificationPill {{"
        f" background-color: {bg_rgba};"
        f" border: 1px solid {color};"
        f" border-radius: 4px;"
        f"}}"
    )
    pill_layout = QHBoxLayout(pill)
    pill_layout.setContentsMargins(5, 1, 5, 1)
    pill_layout.setSpacing(3)

    icon_lbl = QLabel()
    icon_lbl.setPixmap(get_themed_pixmap(icon_name, size=11, color=color))
    icon_lbl.setStyleSheet("background: transparent; border: none;")
    pill_layout.addWidget(icon_lbl)

    count_lbl = QLabel("0")
    count_lbl.setStyleSheet(
        f"color: {color}; font-size: 10px; font-weight: bold;"
        f" background: transparent; border: none;"
    )
    pill_layout.addWidget(count_lbl)
    return pill, icon_lbl, count_lbl


class NotificationIndicatorWidget(QWidget):
    """Clickable badge displaying distinct unread Error and Warning pills."""

    clicked = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._alive: bool = True
        self._connected: bool = False
        self._unread_errors: int = 0
        self._unread_warnings: int = 0
        self._latest_alert: str = ""
        self._setup_ui()
        self._seed_from_buffer()

        LogManager.get().record_emitted.connect(self._on_record_emitted)
        self._connected = True
        self.destroyed.connect(self.cleanup)

    @property
    def unread_errors(self) -> int:
        return self._unread_errors

    @property
    def unread_warnings(self) -> int:
        return self._unread_warnings

    def _setup_ui(self) -> None:
        self.setFixedHeight(24)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setObjectName("NotificationIndicator")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 0, 4, 0)
        layout.setSpacing(4)

        self._bell_lbl = QLabel()
        self._bell_lbl.setPixmap(
            get_themed_pixmap(
                UiIcon.BELL,
                size=13,
                color=get_active_palette().titlebar_btn_color,
            )
        )
        self._bell_lbl.setStyleSheet("background: transparent; border: none;")
        layout.addWidget(self._bell_lbl)

        p = get_active_palette()
        self._error_pill, self._error_icon_lbl, self._error_count_lbl = _make_badge_pill(
            UiIcon.ERROR_CIRCLE, p.danger_icon, p.badge_danger_bg
        )
        self._warn_pill, self._warn_icon_lbl, self._warn_count_lbl = _make_badge_pill(
            UiIcon.WARNING, p.warning_icon, p.badge_warning_bg
        )
        layout.addWidget(self._error_pill)
        layout.addWidget(self._warn_pill)
        self._refresh_display()

    def refresh_theme(self) -> None:
        """Re-tints the bell icon and unread error/warning pills for active theme."""
        p: ThemePalette = get_active_palette()
        self._bell_lbl.setPixmap(
            get_themed_pixmap(UiIcon.BELL, size=13, color=p.titlebar_btn_color)
        )
        for pill, icon_lbl, count_lbl, icon_name, color, bg in (
            (
                self._error_pill,
                self._error_icon_lbl,
                self._error_count_lbl,
                UiIcon.ERROR_CIRCLE,
                p.danger_icon,
                p.badge_danger_bg,
            ),
            (
                self._warn_pill,
                self._warn_icon_lbl,
                self._warn_count_lbl,
                UiIcon.WARNING,
                p.warning_icon,
                p.badge_warning_bg,
            ),
        ):
            pill.setStyleSheet(
                f"QWidget#NotificationPill {{ background-color: {bg}; "
                f"border: 1px solid {color}; border-radius: 4px; }}"
            )
            icon_lbl.setPixmap(get_themed_pixmap(icon_name, size=11, color=color))
            count_lbl.setStyleSheet(
                f"color: {color}; font-size: 10px; font-weight: bold; "
                "background: transparent; border: none;"
            )

    def _seed_from_buffer(self) -> None:
        for record in LogManager.get().get_records():
            match record.level:
                case LogLevel.ERROR:
                    self._unread_errors += 1
                    self._latest_alert = record.message.splitlines()[0]
                case LogLevel.WARN:
                    self._unread_warnings += 1
                    self._latest_alert = record.message.splitlines()[0]
        self._refresh_display()

    def _on_record_emitted(self, record: object) -> None:
        if not self._alive or not isValid(self):
            return
        if not isinstance(record, LogRecord):
            return
        if record.level == LogLevel.ERROR:
            self._unread_errors += 1
            AudioManager.get().play_system(
                SystemSound.WARNING_CHIME, cooldown_ms=400
            )
        elif record.level == LogLevel.WARN:
            self._unread_warnings += 1
            AudioManager.get().play_system(
                SystemSound.NOTIFICATION_BELL, cooldown_ms=400
            )
        else:
            return
        first_line: str = record.message.splitlines()[0] if record.message else ""
        self._latest_alert = f"[{record.level}] {first_line}"[:120]
        self._refresh_display()

    def _refresh_display(self) -> None:
        has_err: bool = self._unread_errors > 0
        has_warn: bool = self._unread_warnings > 0
        self._bell_lbl.setVisible(not has_err and not has_warn)
        self._error_pill.setVisible(has_err)
        self._warn_pill.setVisible(has_warn)

        if has_err:
            self._error_count_lbl.setText(_format_count(self._unread_errors))
        if has_warn:
            self._warn_count_lbl.setText(_format_count(self._unread_warnings))

        if not has_err and not has_warn:
            self.setToolTip("No unread warnings or errors. Click to view logs.")
            return

        parts: list[str] = []
        if has_err:
            suffix: str = "error" if self._unread_errors == 1 else "errors"
            parts.append(f"{self._unread_errors} unread {suffix}")
        if has_warn:
            suffix = "warning" if self._unread_warnings == 1 else "warnings"
            parts.append(f"{self._unread_warnings} unread {suffix}")
        summary: str = ", ".join(parts)
        if self._latest_alert:
            self.setToolTip(f"{summary}\nLatest: {self._latest_alert}")
        else:
            self.setToolTip(summary)

    def mark_all_read(self) -> None:
        """Clears unread error and warning counts and resets the indicator."""
        self._unread_errors = 0
        self._unread_warnings = 0
        self._latest_alert = ""
        if self._alive and isValid(self):
            self._refresh_display()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def cleanup(self) -> None:
        """Disconnects LogManager signal cleanly to prevent teardown errors."""
        self._alive = False
        if not self._connected:
            return
        self._connected = False
        try:
            LogManager.get().record_emitted.disconnect(self._on_record_emitted)
        except (RuntimeError, TypeError):
            pass
