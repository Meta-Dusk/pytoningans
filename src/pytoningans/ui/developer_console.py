"""Dedicated in-app Developer Console with timestamped logs and command autocomplete."""
from __future__ import annotations

import html
from typing import TYPE_CHECKING, Callable, Optional, cast

from PySide6.QtCore import QEvent, QMetaObject, QObject, QStringListModel, QUrl, Qt
from PySide6.QtGui import QDesktopServices, QTextCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QCompleter,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..core.logging import (
    CLOSE_CONSOLE_SENTINEL,
    CLS_SENTINEL,
    CommandRegistry,
    LogLevel,
    LogManager,
    LogRecord,
    build_default_command_registry,
)
from ..utils.paths import get_logs_directory
from .mod_editor.components import CustomSizeGrip
from .theme import get_active_palette, get_main_icon
from .title_bar import CustomTitleBar

if TYPE_CHECKING:
    from PySide6.QtGui import QCloseEvent, QKeyEvent, QResizeEvent, QShowEvent
    from PySide6.QtWidgets import QAbstractItemView
    from pathlib import Path
    from .theme import ThemePalette
    from ..core.entity_manager import EntityManager


_LEVEL_COLORS: dict[LogLevel, str] = {
    LogLevel.DEBUG: "#c084fc",
    LogLevel.INFO: "#38bdf8",
    LogLevel.WARN: "#fbbf24",
    LogLevel.ERROR: "#f87171",
    LogLevel.QT: "#2dd4bf",
    LogLevel.CMD: "#4ade80",
    LogLevel.SYSTEM: "#818cf8",
}

type OptionalHistoryHandler = Optional[Callable[[], list[str]]]


class _CommandInput(QLineEdit):
    """Command line edit supporting Tab autocomplete and Up/Down command history."""

    def __init__(
        self,
        registry: CommandRegistry,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._registry: CommandRegistry = registry
        self._history: list[str] = []
        self._history_idx: int = 0
        self._tab_matches: list[str] = []
        self._tab_idx: int = -1

        self._model = QStringListModel(registry.names(), self)
        self._completer = QCompleter(self._model, self)
        self._completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._completer.setFilterMode(Qt.MatchFlag.MatchStartsWith)
        self._completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.setCompleter(self._completer)
        self.textEdited.connect(self._on_text_edited)

    def push_history(self, cmd: str) -> None:
        if cmd and (not self._history or self._history[-1] != cmd):
            self._history.append(cmd)
        self._history_idx = len(self._history)
        self._tab_matches.clear()
        self._tab_idx = -1

    def _on_text_edited(self, text: str) -> None:
        self._tab_matches.clear()
        self._tab_idx = -1
        matches: list[str] = self._registry.get_completions(text)
        self._model.setStringList(matches)
        self._completer.setCompletionPrefix(text)
        if matches and text.strip():
            self._completer.complete()

    def event(self, event: QEvent) -> bool:
        """Intercept Tab / Backtab before QWidget focus navigation runs."""
        if event.type() == QEvent.Type.KeyPress:
            key_event: QKeyEvent = cast("QKeyEvent", event)
            key: int = key_event.key()
            if key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
                self._handle_tab_complete(reverse=(key == Qt.Key.Key_Backtab))
                return True
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        popup: Optional[QAbstractItemView] = self._completer.popup()
        popup_visible: bool = popup is not None and popup.isVisible()
        if not popup_visible:
            key: int = event.key()
            if key == Qt.Key.Key_Up:
                self._navigate_history(-1)
                event.accept()
                return
            if key == Qt.Key.Key_Down:
                self._navigate_history(1)
                event.accept()
                return
        super().keyPressEvent(event)

    def _handle_tab_complete(self, *, reverse: bool = False) -> None:
        if not self._tab_matches:
            self._tab_matches = self._registry.get_completions(self.text())
            self._tab_idx = -1
        if not self._tab_matches:
            return
        step: int = -1 if reverse else 1
        self._tab_idx = (self._tab_idx + step) % len(self._tab_matches)
        chosen: str = self._tab_matches[self._tab_idx]
        self.setText(chosen)
        self.setCursorPosition(len(chosen))
        self._model.setStringList(self._tab_matches)
        if len(self._tab_matches) == 1:
            popup: Optional[QAbstractItemView] = self._completer.popup()
            if popup is not None:
                popup.hide()

    def _navigate_history(self, delta: int) -> None:
        if not self._history:
            return
        new_idx: int = max(0, min(len(self._history), self._history_idx + delta))
        self._history_idx = new_idx
        if new_idx >= len(self._history):
            self.clear()
            return
        cmd: str = self._history[new_idx]
        self.setText(cmd)
        self.setCursorPosition(len(cmd))


class DeveloperConsoleDialog(QWidget):
    """Frameless Developer Console displaying live timestamped logs and commands."""

    def __init__(
        self,
        entity_manager: EntityManager,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(
            parent,
            windowTitle="Developer Console",
            windowIcon=get_main_icon(),
        )
        self.entity_manager: EntityManager = entity_manager
        self.log_manager: LogManager = LogManager.get()
        self._force_close: bool = False
        self.registry: CommandRegistry = build_default_command_registry(entity_manager)
        self._records: list[LogRecord] = []
        self._setup_ui()
        self._load_existing_logs()
        self._log_conn: Optional[QMetaObject.Connection] = (
            self.log_manager.record_emitted.connect(self._on_record_emitted)
        )

    def _setup_ui(self) -> None:
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.resize(780, 500)
        self.setMinimumSize(540, 340)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.title_bar = CustomTitleBar(self, "Developer Console")
        root.addWidget(self.title_bar)

        body = QWidget(self)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(8)

        # Top toolbar
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        self.level_combo = QComboBox(body)
        self.level_combo.addItem("All Levels", "")
        for lvl in LogLevel:
            self.level_combo.addItem(lvl.value, lvl.value)
        self.level_combo.currentIndexChanged.connect(self._rebuild_view)
        toolbar.addWidget(self.level_combo)

        self.search_input = QLineEdit(body)
        self.search_input.setPlaceholderText("Filter logs...")
        self.search_input.textChanged.connect(self._rebuild_view)
        toolbar.addWidget(self.search_input, stretch=1)

        self.autoscroll_cb = QCheckBox("Auto-scroll", body)
        self.autoscroll_cb.setChecked(True)
        toolbar.addWidget(self.autoscroll_cb)

        self.clear_btn = QPushButton("Clear", body)
        self.clear_btn.setObjectName("CompactSecondaryBtn")
        self.clear_btn.clicked.connect(self._clear_view)
        toolbar.addWidget(self.clear_btn)

        self.open_logs_btn = QPushButton("Open Logs", body)
        self.open_logs_btn.setObjectName("CompactSecondaryBtn")
        self.open_logs_btn.setToolTip("Open Documents/PyToNingans/logs folder")
        self.open_logs_btn.clicked.connect(self._open_logs_folder)
        toolbar.addWidget(self.open_logs_btn)
        layout.addLayout(toolbar)

        # Output log view
        self.output_view = QPlainTextEdit(body)
        self.output_view.setReadOnly(True)
        self.output_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        p: ThemePalette = get_active_palette()
        self.output_view.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {p.input_bg}; color: {p.text_base}; "
            f"border: 1px solid {p.input_border}; border-radius: 6px; padding: 6px; }}"
        )
        layout.addWidget(self.output_view, stretch=1)

        # Command bar
        cmd_row = QHBoxLayout()
        cmd_row.setSpacing(6)

        prompt_lbl = QLabel(">", body)
        prompt_lbl.setStyleSheet("color: #4ade80; font-weight: bold;")
        cmd_row.addWidget(prompt_lbl)

        self.cmd_input = _CommandInput(self.registry, body)
        self.cmd_input.setPlaceholderText("Enter command (Tab to autocomplete)...")
        self.cmd_input.returnPressed.connect(self._run_command)
        self.cmd_input.textChanged.connect(self._update_hint)
        cmd_row.addWidget(self.cmd_input, stretch=1)

        self.run_btn = QPushButton("Run", body)
        self.run_btn.setObjectName("PrimaryBtn")
        self.run_btn.clicked.connect(self._run_command)
        cmd_row.addWidget(self.run_btn)
        layout.addLayout(cmd_row)

        self.hint_label = QLabel("", body)
        self.hint_label.setObjectName("MutedHintLabel")
        self.hint_label.setWordWrap(True)
        layout.addWidget(self.hint_label)
        self._update_hint("")

        root.addWidget(body, stretch=1)
        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)

    def _load_existing_logs(self) -> None:
        self._records = self.log_manager.get_records()
        self._rebuild_view()

    def _matches_filter(self, record: LogRecord) -> bool:
        selected_level = str(self.level_combo.currentData() or "")
        if selected_level and record.level.value != selected_level:
            return False
        query: str = self.search_input.text().strip().lower()
        if query:
            haystack = f"{record.level.value} {record.source} {record.message}".lower()
            if query not in haystack:
                return False
        return True

    def _format_html(self, record: LogRecord) -> str:
        color: str = _LEVEL_COLORS.get(record.level, get_active_palette().text_base)
        ts_html: str = html.escape(f"[{record.timestamp}]")
        lvl_html: str = html.escape(f"[{record.level.value}]")
        src_html: str = (
            f" <span style='color:#94a3b8;'>[{html.escape(record.source)}]</span>"
            if record.source
            else ""
        )
        msg_html: str = html.escape(record.message).replace("\n", "<br>")
        return (
            f"<span style='color:#6c7086;'>{ts_html}</span> "
            f"<span style='color:{color};font-weight:bold;'>{lvl_html}</span>"
            f"{src_html} {msg_html}"
        )

    def _append_record(self, record: LogRecord) -> None:
        self.output_view.appendHtml(self._format_html(record))
        if self.autoscroll_cb.isChecked():
            cursor: QTextCursor = self.output_view.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            self.output_view.setTextCursor(cursor)

    def _rebuild_view(self) -> None:
        self.output_view.setUpdatesEnabled(False)
        try:
            self.output_view.clear()
            for record in self._records:
                if self._matches_filter(record):
                    self.output_view.appendHtml(self._format_html(record))
        finally:
            self.output_view.setUpdatesEnabled(True)
        if self.autoscroll_cb.isChecked():
            cursor = self.output_view.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            self.output_view.setTextCursor(cursor)

    def _on_record_emitted(self, record: object) -> None:
        if not isinstance(record, LogRecord):
            return
        self._records.append(record)
        if len(self._records) > 1000:
            self._records = self._records[-1000:]
        if self._matches_filter(record):
            self._append_record(record)

    def _update_hint(self, text: str) -> None:
        self.hint_label.setText(self.registry.get_hint(text))

    def _run_command(self) -> None:
        raw: str = self.cmd_input.text().strip()
        if not raw:
            return
        self.cmd_input.push_history(raw)
        self.cmd_input.clear()
        self.log_manager.log(LogLevel.CMD, f"> {raw}")
        ok, output = self.registry.execute(raw)
        if output == CLS_SENTINEL:
            self._clear_view()
            return
        if output == CLOSE_CONSOLE_SENTINEL:
            self.close()
            return
        if output:
            level = LogLevel.INFO if ok else LogLevel.WARN
            self.log_manager.log(level, output, source="Console")
        self.cmd_input.setFocus()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.cmd_input.setFocus()

    def _clear_view(self) -> None:
        self._records.clear()
        self.output_view.clear()

    def _open_logs_folder(self) -> None:
        target: Path = self.log_manager.logs_dir or get_logs_directory()
        target.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )

    def force_close(self) -> None:
        """Performs permanent shutdown and disconnects log signals."""
        self._force_close = True
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._force_close:
            self.hide()
            event.ignore()
            return
        conn = self._log_conn
        if conn is not None:
            self._log_conn = None
            QObject.disconnect(conn)
        super().closeEvent(event)
