"""Dedicated Notifications and Log Viewer window for Errors, Warnings, and log files."""
from __future__ import annotations

import html
from typing import TYPE_CHECKING, Callable, Optional

from PySide6.QtCore import QMetaObject, QObject, QUrl, Qt
from PySide6.QtGui import QDesktopServices, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from ...core.logging import LogLevel, LogManager, LogRecord
from ...utils.paths import get_logs_directory
from ..mod_editor.components import CustomSizeGrip
from ..theme import UiIcon, apply_button_icon, get_main_icon
from ..title_bar import CustomTitleBar

if TYPE_CHECKING:
    from pathlib import Path
    from PySide6.QtGui import QCloseEvent, QResizeEvent, QShowEvent

_MAX_LOG_FILE_BYTES: int = 512 * 1024
_MAX_FEED_BLOCKS: int = 1000

_LEVEL_COLORS: dict[LogLevel, str] = {
    LogLevel.DEBUG: "#c084fc",
    LogLevel.INFO: "#38bdf8",
    LogLevel.WARN: "#fbbf24",
    LogLevel.ERROR: "#f87171",
    LogLevel.QT: "#2dd4bf",
    LogLevel.CMD: "#4ade80",
    LogLevel.SYSTEM: "#818cf8",
}

_FILTER_ALERTS = "Errors and Warnings"
_FILTER_ERRORS = "Errors Only"
_FILTER_WARNINGS = "Warnings Only"
_FILTER_ALL = "All Session Logs"


def _format_record_html(record: LogRecord) -> str:
    color: str = _LEVEL_COLORS.get(record.level, "#e2e8f0")
    ts: str = html.escape(record.timestamp)
    lvl: str = html.escape(str(record.level))
    src: str = f" [{html.escape(record.source)}]" if record.source else ""
    msg: str = html.escape(record.message).replace("\n", "<br>")
    return (
        f'<span style="color:#64748b;">[{ts}]</span> '
        f'<span style="color:{color};font-weight:bold;">[{lvl}]</span>'
        f'<span style="color:#94a3b8;">{src}</span> {msg}'
    )


class NotificationsDialog(QWidget):
    """Non-blocking viewer separating live Error/Warning alerts and saved log files."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        on_mark_read: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(
            parent,
            windowTitle="Notifications and Logs",
            windowIcon=get_main_icon(),
        )
        self._alive: bool = True
        self._force_close: bool = False
        self._on_mark_read = on_mark_read
        self._error_count: int = 0
        self._warn_count: int = 0
        self._log_file_paths: list[Path] = []
        self._setup_ui()
        self._reload_feed()
        self._refresh_log_files()

        self._log_conn: Optional[QMetaObject.Connection] = (
            LogManager.get().record_emitted.connect(self._on_record_emitted)
        )

    def _setup_ui(self) -> None:
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setMinimumSize(640, 440)
        self.resize(760, 520)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.title_bar = CustomTitleBar(self, "Notifications and Logs")
        main_layout.addWidget(self.title_bar)

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(12, 10, 12, 12)
        body_layout.setSpacing(8)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_live_feed_tab(), "Live Feed")
        self.tabs.addTab(self._build_log_files_tab(), "Log Files")
        body_layout.addWidget(self.tabs, stretch=1)

        main_layout.addWidget(body, stretch=1)

        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )

    def _build_live_feed_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        self._err_summary_lbl = QLabel("Errors: 0")
        self._err_summary_lbl.setStyleSheet(
            "color: #f87171; font-weight: bold; padding: 2px 8px;"
            " border: 1px solid #f87171; border-radius: 4px;"
            " background-color: rgba(248, 113, 113, 0.14);"
        )
        self._warn_summary_lbl = QLabel("Warnings: 0")
        self._warn_summary_lbl.setStyleSheet(
            "color: #fbbf24; font-weight: bold; padding: 2px 8px;"
            " border: 1px solid #fbbf24; border-radius: 4px;"
            " background-color: rgba(251, 191, 36, 0.14);"
        )
        top_row.addWidget(self._err_summary_lbl)
        top_row.addWidget(self._warn_summary_lbl)
        top_row.addStretch()

        self.filter_combo = QComboBox()
        self.filter_combo.addItems(
            [_FILTER_ALERTS, _FILTER_ERRORS, _FILTER_WARNINGS, _FILTER_ALL]
        )
        self.filter_combo.currentIndexChanged.connect(lambda _: self._reload_feed())
        top_row.addWidget(self.filter_combo)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Filter messages...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setMinimumWidth(180)
        self.search_input.textChanged.connect(lambda _: self._reload_feed())
        top_row.addWidget(self.search_input)
        layout.addLayout(top_row)

        self.feed_view = QPlainTextEdit()
        self.feed_view.setReadOnly(True)
        self.feed_view.setMaximumBlockCount(_MAX_FEED_BLOCKS)
        self.feed_view.setPlaceholderText("No matching notifications in this session.")
        layout.addWidget(self.feed_view, stretch=1)

        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(8)

        mark_btn = QPushButton("Mark All Read")
        mark_btn.clicked.connect(self._handle_mark_read)
        copy_btn = QPushButton("Copy Visible")
        apply_button_icon(copy_btn, UiIcon.COPY, size=13)
        copy_btn.clicked.connect(self._copy_feed_text)
        clear_btn = QPushButton("Clear Feed")
        clear_btn.clicked.connect(self._clear_feed)
        folder_btn = QPushButton("Open Logs Folder")
        apply_button_icon(folder_btn, UiIcon.FOLDER, size=13)
        folder_btn.clicked.connect(self._open_logs_folder)

        bottom_row.addWidget(mark_btn)
        bottom_row.addWidget(copy_btn)
        bottom_row.addWidget(clear_btn)
        bottom_row.addStretch()
        bottom_row.addWidget(folder_btn)
        layout.addLayout(bottom_row)
        return page

    def _build_log_files_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        self.file_combo = QComboBox()
        self.file_combo.currentIndexChanged.connect(lambda _: self._load_selected_file())
        top_row.addWidget(self.file_combo, stretch=1)

        refresh_btn = QPushButton("Refresh")
        apply_button_icon(refresh_btn, UiIcon.REFRESH, size=13)
        refresh_btn.clicked.connect(self._refresh_log_files)
        top_row.addWidget(refresh_btn)

        open_ext_btn = QPushButton("Open Externally")
        apply_button_icon(open_ext_btn, UiIcon.EXTERNAL_LINK, size=13)
        open_ext_btn.clicked.connect(self._open_selected_file)
        top_row.addWidget(open_ext_btn)

        copy_file_btn = QPushButton("Copy File")
        apply_button_icon(copy_file_btn, UiIcon.COPY, size=13)
        copy_file_btn.clicked.connect(self._copy_file_text)
        top_row.addWidget(copy_file_btn)
        layout.addLayout(top_row)

        self.file_view = QPlainTextEdit()
        self.file_view.setReadOnly(True)
        self.file_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.file_view.setPlaceholderText("Select a log file to inspect.")
        layout.addWidget(self.file_view, stretch=1)
        return page

    def _matches_filter(self, record: LogRecord) -> bool:
        mode: str = self.filter_combo.currentText()
        if mode == _FILTER_ALERTS and record.level not in (LogLevel.ERROR, LogLevel.WARN):
            return False
        if mode == _FILTER_ERRORS and record.level != LogLevel.ERROR:
            return False
        if mode == _FILTER_WARNINGS and record.level != LogLevel.WARN:
            return False
        query: str = self.search_input.text().strip().lower()
        if not query:
            return True
        return (
            query in record.message.lower() or
            query in record.source.lower() or
            query in str(record.level).lower()
        )

    def _update_summary_badges(self) -> None:
        self._err_summary_lbl.setText(f"Errors: {self._error_count}")
        self._warn_summary_lbl.setText(f"Warnings: {self._warn_count}")

    def _reload_feed(self) -> None:
        records: list[LogRecord] = LogManager.get().get_records()
        self._error_count = sum(1 for r in records if r.level == LogLevel.ERROR)
        self._warn_count = sum(1 for r in records if r.level == LogLevel.WARN)
        self._update_summary_badges()

        self.feed_view.clear()
        for record in records:
            if self._matches_filter(record):
                self.feed_view.appendHtml(_format_record_html(record))
        self.feed_view.moveCursor(QTextCursor.MoveOperation.End)

    def _on_record_emitted(self, record: object) -> None:
        if not self._alive or not isValid(self) or not isinstance(record, LogRecord):
            return
        if record.level == LogLevel.ERROR:
            self._error_count += 1
            self._update_summary_badges()
        elif record.level == LogLevel.WARN:
            self._warn_count += 1
            self._update_summary_badges()

        if self._matches_filter(record):
            self.feed_view.appendHtml(_format_record_html(record))
            self.feed_view.moveCursor(QTextCursor.MoveOperation.End)

    def _refresh_log_files(self) -> None:
        logs_dir: Path = LogManager.get().logs_dir or get_logs_directory()
        self._log_file_paths.clear()
        self.file_combo.blockSignals(True)
        self.file_combo.clear()

        if logs_dir.is_dir():
            latest: Path = logs_dir / "latest.log"
            if latest.is_file():
                self._log_file_paths.append(latest)
                self.file_combo.addItem("latest.log (Current Session)")

            crashes: list[Path] = sorted(
                logs_dir.glob("crash_*.log"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for path in crashes:
                self._log_file_paths.append(path)
                self.file_combo.addItem(f"[CRASH] {path.name}")

            sessions: list[Path] = sorted(
                logs_dir.glob("pytoningans_*.log"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for path in sessions:
                self._log_file_paths.append(path)
                self.file_combo.addItem(path.name)

        self.file_combo.blockSignals(False)
        self._load_selected_file()

    def _selected_log_path(self) -> Optional[Path]:
        idx: int = self.file_combo.currentIndex()
        if 0 <= idx < len(self._log_file_paths):
            return self._log_file_paths[idx]
        return None

    def _load_selected_file(self) -> None:
        path: Optional[Path] = self._selected_log_path()
        if path is None or not path.is_file():
            self.file_view.clear()
            return
        try:
            size: int = path.stat().st_size
            with open(path, "rb") as fh:
                truncated = size > _MAX_LOG_FILE_BYTES
                if truncated:
                    fh.seek(-_MAX_LOG_FILE_BYTES, 2)
                raw = fh.read().decode("utf-8", errors="replace")
            if truncated:
                raw = (
                    f"... [Showing last {_MAX_LOG_FILE_BYTES // 1024} KB of "
                    f"{path.name}] ...\n{raw}"
                )
            self.file_view.setPlainText(raw)
            self.file_view.moveCursor(QTextCursor.MoveOperation.End)
        except OSError as exc:
            self.file_view.setPlainText(f"Failed to read log file: {exc}")

    def _handle_mark_read(self) -> None:
        if self._on_mark_read is not None:
            self._on_mark_read()

    def _copy_feed_text(self) -> None:
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self.feed_view.toPlainText())

    def _copy_file_text(self) -> None:
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self.file_view.toPlainText())

    def _clear_feed(self) -> None:
        LogManager.get().clear_buffer()
        self._reload_feed()
        self._handle_mark_read()

    def _open_logs_folder(self) -> None:
        logs_dir: Path = LogManager.get().logs_dir or get_logs_directory()
        logs_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(logs_dir)))

    def _open_selected_file(self) -> None:
        path: Optional[Path] = self._selected_log_path()
        if path is not None and path.is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._handle_mark_read()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )

    def prepare_for_show(self) -> None:
        """Refreshes log badge and marks unread notifications read on reopen."""
        self._handle_mark_read()

    def force_close(self) -> None:
        """Performs permanent shutdown and disconnects log signals."""
        self._force_close = True
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._force_close:
            self.hide()
            event.ignore()
            return
        self._alive = False
        conn = self._log_conn
        if conn is not None:
            self._log_conn = None
            QObject.disconnect(conn)
        super().closeEvent(event)
