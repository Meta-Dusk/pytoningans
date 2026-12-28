"""Thread-safe log manager with timestamped terminal teeing and rotating log files."""
from __future__ import annotations

import faulthandler, sys, threading, traceback
from typing import TYPE_CHECKING, Optional, TextIO
from collections import deque
from datetime import datetime

from PySide6.QtCore import (
    QCoreApplication,
    QObject,
    QTimer,
    QtMsgType,
    Signal,
    qInstallMessageHandler,
)

from ...utils.paths import get_logs_directory
from .types import LogLevel, LogRecord, LogsStorageStats

if TYPE_CHECKING:
    from PySide6.QtCore import QMessageLogContext
    from types import TracebackType
    from pathlib import Path


_MAX_BUFFER_RECORDS: int = 1000
_MAX_SESSION_LOGS: int = 10

_ANSI_RESET: str = "\033[0m"
_ANSI_DIM: str = "\033[2m"
_ANSI_COLORS: dict[LogLevel, str] = {
    LogLevel.DEBUG: "\033[35m",
    LogLevel.INFO: "\033[36m",
    LogLevel.WARN: "\033[33m",
    LogLevel.ERROR: "\033[31m",
    LogLevel.QT: "\033[96m",
    LogLevel.CMD: "\033[32m",
    LogLevel.SYSTEM: "\033[94m",
}


def _infer_level(message: str, is_stderr: bool) -> LogLevel:
    lower: str = message.lstrip().lower()
    if is_stderr:
        if lower.startswith(("warning", "warn:")):
            return LogLevel.WARN
        return LogLevel.ERROR
    if lower.startswith(("error:", "exception", "traceback", "failed ")):
        return LogLevel.ERROR
    if lower.startswith(("warning:", "warn:")):
        return LogLevel.WARN
    if lower.startswith("[debug]"):
        return LogLevel.DEBUG
    return LogLevel.INFO


def _format_terminal_line(record: LogRecord, use_ansi: bool) -> str:
    plain: str = record.format_plain()
    if not use_ansi:
        return plain
    color: str = _ANSI_COLORS.get(record.level, "")
    src: str = (
        f" [{record.source}]"
        if record.source and record.source.strip().lower() != record.level.value.lower()
        else ""
    )
    return (
        f"{_ANSI_DIM}[{record.timestamp}]{_ANSI_RESET} "
        f"{color}[{record.level}]{_ANSI_RESET}{src} {record.message}"
    )


class _StreamTee:
    """Wraps sys.stdout / sys.stderr to tee complete lines into LogManager."""

    def __init__(
        self,
        manager: LogManager,
        original: Optional[TextIO],
        *,
        is_stderr: bool,
    ) -> None:
        self._manager: LogManager = manager
        self._original: Optional[TextIO] = original
        self._is_stderr: bool = is_stderr
        self._buffer: str = ""
        self._lock = threading.Lock()
        self.encoding: str = (
            str(original.encoding)
            if original is not None and getattr(original, "encoding", None)
            else "utf-8"
        )

    def write(self, s: str) -> int:
        if not s:
            return 0
        lines: list[str] = []
        with self._lock:
            self._buffer += s
            while "\n" in self._buffer:
                line, self._buffer = self._buffer.split("\n", 1)
                lines.append(line.rstrip("\r"))
        for line in lines:
            if line:
                self._manager._handle_stream_line(line, is_stderr=self._is_stderr)
        return len(s)

    def flush(self) -> None:
        pending: str = ""
        with self._lock:
            if self._buffer:
                pending = self._buffer.rstrip("\r\n")
                self._buffer = ""
        if pending:
            self._manager._handle_stream_line(pending, is_stderr=self._is_stderr)
        if self._original is not None:
            try:
                self._original.flush()
            except Exception:
                pass

    def writable(self) -> bool:
        return True

    def readable(self) -> bool:
        return False

    def isatty(self) -> bool:
        if self._original is None:
            return False
        try:
            return bool(self._original.isatty())
        except Exception:
            return False


class LogManager(QObject):
    """Central singleton managing console timestamps, ring buffer, and log files."""

    record_emitted = Signal(object)
    _instance: Optional[LogManager] = None

    def __init__(self) -> None:
        super().__init__()
        self._lock = threading.RLock()
        self._buffer: deque[LogRecord] = deque(maxlen=_MAX_BUFFER_RECORDS)
        self._pending_records: deque[LogRecord] = deque(maxlen=_MAX_BUFFER_RECORDS)
        self._flush_timer: Optional[QTimer] = None
        self._installed: bool = False
        self._in_emit: bool = False
        self._file_logging_enabled: bool = False
        self._max_log_files: int = _MAX_SESSION_LOGS
        self._logs_dir: Optional[Path] = None
        self._session_log_path: Optional[Path] = None
        self._latest_log_path: Optional[Path] = None
        self._fault_log_path: Optional[Path] = None
        self._session_fh: Optional[TextIO] = None
        self._latest_fh: Optional[TextIO] = None
        self._fault_fh: Optional[TextIO] = None
        self._orig_stdout: Optional[TextIO] = sys.stdout
        self._orig_stderr: Optional[TextIO] = sys.stderr
        self._stdout_tee: Optional[_StreamTee] = None
        self._stderr_tee: Optional[_StreamTee] = None
        self._orig_excepthook = sys.excepthook
        self._use_ansi_stdout: bool = False
        self._use_ansi_stderr: bool = False

    @classmethod
    def get(cls) -> LogManager:
        if cls._instance is None:
            cls._instance = LogManager()
        return cls._instance

    @property
    def current_log_path(self) -> Optional[Path]:
        return self._session_log_path

    @property
    def logs_dir(self) -> Optional[Path]:
        return self._logs_dir

    @property
    def file_logging_enabled(self) -> bool:
        return self._file_logging_enabled

    @property
    def max_log_files(self) -> int:
        return self._max_log_files

    def install(
        self,
        *,
        enable_file_logging: bool = True,
        max_log_files: int = _MAX_SESSION_LOGS,
        logs_dir: Optional[Path] = None,
    ) -> None:
        """Installs stdout/stderr tees, Qt message routing, and crash logging."""
        with self._lock:
            self._max_log_files = max(1, min(100, int(max_log_files)))
            if not self._installed:
                self._orig_stdout = sys.stdout
                self._orig_stderr = sys.stderr
                self._use_ansi_stdout = self._stream_supports_ansi(self._orig_stdout)
                self._use_ansi_stderr = self._stream_supports_ansi(self._orig_stderr)
                self._stdout_tee = _StreamTee(
                    self, self._orig_stdout, is_stderr=False
                )
                self._stderr_tee = _StreamTee(
                    self, self._orig_stderr, is_stderr=True
                )
                sys.stdout = self._stdout_tee  # type: ignore[assignment]
                sys.stderr = self._stderr_tee  # type: ignore[assignment]
                self._orig_excepthook = sys.excepthook
                sys.excepthook = self._handle_uncaught_exception
                qInstallMessageHandler(self._handle_qt_message)
                self._installed = True

            if logs_dir is not None:
                self._logs_dir = logs_dir
            self.set_file_logging_enabled(enable_file_logging)

        self._ensure_flush_timer()

    def _ensure_flush_timer(self) -> None:
        if self._flush_timer is not None:
            return
        if threading.current_thread() is not threading.main_thread():
            return
        if QCoreApplication.instance() is None:
            return
        timer = QTimer(self)
        timer.setInterval(50)
        timer.timeout.connect(self._flush_pending_records)
        timer.start()
        self._flush_timer = timer

    def _flush_pending_records(self) -> None:
        with self._lock:
            if not self._pending_records:
                return
            batch: list[LogRecord] = list(self._pending_records)
            self._pending_records.clear()
        for record in batch:
            try:
                self.record_emitted.emit(record)
            except RuntimeError:
                break

    def set_file_logging_enabled(
        self, enabled: bool, *, logs_dir: Optional[Path] = None
    ) -> None:
        """Enables or disables writing timestamped logs to disk."""
        with self._lock:
            if logs_dir is not None:
                self._logs_dir = logs_dir
            target_enabled = bool(enabled)
            if target_enabled == self._file_logging_enabled and (
                not target_enabled or self._session_fh is not None
            ):
                return
            self._file_logging_enabled = target_enabled
            if not target_enabled:
                self._close_log_files()
                return
            self._open_log_files()

    def _open_log_files(self) -> None:
        self._close_log_files()
        try:
            target_dir = self._logs_dir or get_logs_directory()
            target_dir.mkdir(parents=True, exist_ok=True)
            self._logs_dir = target_dir
            stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            self._session_log_path = target_dir / f"pytoningans_{stamp}.log"
            self._latest_log_path = target_dir / "latest.log"
        except OSError:
            self._close_log_files()
            return

        try:
            self._session_fh = open(
                self._session_log_path, "a", encoding="utf-8", buffering=1
            )
        except OSError:
            self._session_fh = None

        try:
            self._latest_fh = open(
                self._latest_log_path, "w", encoding="utf-8", buffering=1
            )
        except OSError:
            self._latest_fh = None

        try:
            self._fault_log_path = target_dir / f"crash_native_{stamp}.log"
            self._fault_fh = open(self._fault_log_path, "w", encoding="utf-8")
            faulthandler.enable(file=self._fault_fh, all_threads=True)
        except (OSError, RuntimeError, ValueError):
            self._fault_fh = None
            self._fault_log_path = None

        if self._session_fh is not None or self._latest_fh is not None:
            self._prune_old_logs(target_dir)

    def _close_log_files(self) -> None:
        if self._fault_fh is not None:
            try:
                faulthandler.disable()
            except Exception:
                pass
            try:
                self._fault_fh.flush()
                self._fault_fh.close()
            except Exception:
                pass
            fault_path: Optional[Path] = self._fault_log_path
            self._fault_fh = None
            self._fault_log_path = None
            if fault_path is not None:
                try:
                    if fault_path.is_file() and fault_path.stat().st_size == 0:
                        fault_path.unlink(missing_ok=True)
                except OSError:
                    pass
        for fh in (self._session_fh, self._latest_fh):
            if fh is None:
                continue
            try:
                fh.flush()
                fh.close()
            except Exception:
                pass
        self._session_fh = None
        self._latest_fh = None

    def set_max_log_files(
        self, limit: int, *, logs_dir: Optional[Path] = None
    ) -> None:
        """Updates max kept session logs and immediately prunes excess archives."""
        with self._lock:
            self._max_log_files = max(1, min(100, int(limit)))
            target_dir: Path = logs_dir or self._logs_dir or get_logs_directory()
            if target_dir.is_dir():
                self._prune_old_logs(target_dir)

    def get_logs_storage_stats(
        self, logs_dir: Optional[Path] = None
    ) -> LogsStorageStats:
        """Counts files and byte sizes separately for session and crash logs."""
        target_dir: Path = logs_dir or self._logs_dir or get_logs_directory()
        if not target_dir.is_dir():
            return LogsStorageStats(
                session_count=0, session_bytes=0, crash_count=0, crash_bytes=0
            )
        session_count: int = 0
        session_bytes: int = 0
        crash_count: int = 0
        crash_bytes: int = 0
        for entry in target_dir.iterdir():
            if not entry.is_file():
                continue
            try:
                size: int = entry.stat().st_size
            except OSError:
                continue
            if entry.name.startswith("crash_") and entry.suffix == ".log":
                crash_count += 1
                crash_bytes += size
            elif (
                entry.name == "latest.log"
                or (
                    entry.name.startswith("pytoningans_") and
                    entry.suffix == ".log"
                )
            ):
                session_count += 1
                session_bytes += size
        return LogsStorageStats(
            session_count=session_count,
            session_bytes=session_bytes,
            crash_count=crash_count,
            crash_bytes=crash_bytes,
        )

    def clear_session_logs(self, logs_dir: Optional[Path] = None) -> int:
        """Deletes session and `latest.log` files, preserving crash logs."""
        with self._lock:
            target_dir: Path = logs_dir or self._logs_dir or get_logs_directory()
            if not target_dir.is_dir():
                return 0
            self._close_log_files()
            removed: int = 0
            for entry in list(target_dir.iterdir()):
                if not entry.is_file():
                    continue
                is_session: bool = entry.name == "latest.log" or (
                    entry.name.startswith("pytoningans_") and
                    entry.suffix == ".log"
                )
                if not is_session:
                    continue
                try:
                    entry.unlink(missing_ok=True)
                    removed += 1
                except OSError:
                    pass
            if self._file_logging_enabled and logs_dir is None:
                self._open_log_files()
            elif self._file_logging_enabled and target_dir == self._logs_dir:
                self._open_log_files()
            return removed

    def clear_crash_logs(self, logs_dir: Optional[Path] = None) -> int:
        """Deletes `crash_*.log` files while preserving session logs."""
        with self._lock:
            target_dir: Path = logs_dir or self._logs_dir or get_logs_directory()
            if not target_dir.is_dir():
                return 0
            removed: int = 0
            for entry in list(target_dir.glob("crash_*.log")):
                if not entry.is_file():
                    continue
                try:
                    entry.unlink(missing_ok=True)
                    removed += 1
                except OSError:
                    pass
            return removed

    def _prune_old_logs(self, target_dir: Path) -> None:
        try:
            active_resolved: Optional[Path] = (
                self._session_log_path.resolve()
                if self._session_log_path is not None
                else None
            )
            archives: list[Path] = sorted(
                target_dir.glob("pytoningans_*.log"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for old_file in archives[self._max_log_files:]:
                if (
                    active_resolved is not None and
                    old_file.resolve() == active_resolved
                ):
                    continue
                try:
                    old_file.unlink(missing_ok=True)
                except OSError:
                    pass
        except OSError:
            pass

    @staticmethod
    def _stream_supports_ansi(stream: Optional[TextIO]) -> bool:
        if stream is None:
            return False
        try:
            return bool(stream.isatty())
        except Exception:
            return False

    def _handle_stream_line(self, line: str, *, is_stderr: bool) -> None:
        level = _infer_level(line, is_stderr=is_stderr)
        self.log(level, line, is_stderr=is_stderr)

    def _handle_qt_message(
        self,
        mode: QtMsgType,
        _context: QMessageLogContext,
        message: str,
    ) -> None:
        level: LogLevel = LogLevel.QT
        if mode in (QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
            level = LogLevel.ERROR
        elif mode == QtMsgType.QtWarningMsg:
            level = LogLevel.WARN
        self.log(
            level,
            message,
            source="" if level == LogLevel.QT else "Qt",
            is_stderr=(level == LogLevel.ERROR),
        )

    def _handle_uncaught_exception(
        self,
        exc_type: type[BaseException],
        exc_value: BaseException,
        exc_traceback: Optional[TracebackType],
    ) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            self._orig_excepthook(exc_type, exc_value, exc_traceback)
            return
        tb_text: str = "".join(
            traceback.format_exception(exc_type, exc_value, exc_traceback)
        )
        self.log(LogLevel.ERROR, f"UNHANDLED CRASH:\n{tb_text.rstrip()}", is_stderr=True)
        try:
            target_dir: Path = self._logs_dir or get_logs_directory()
            target_dir.mkdir(parents=True, exist_ok=True)
            stamp: str = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            crash_path: Path = target_dir / f"crash_{stamp}.log"
            crash_path.write_text(
                f"=== UNHANDLED CRASH LOG ===\n{tb_text}", encoding="utf-8"
            )
        except Exception:
            pass

    def log(
        self,
        level: LogLevel,
        message: str,
        *,
        source: str = "",
        is_stderr: bool = False,
    ) -> LogRecord:
        """Records, prints (timestamped), writes to file, and emits a LogRecord."""
        now_str: str = datetime.now().strftime("%H:%M:%S")
        record = LogRecord(
            timestamp=now_str,
            level=level,
            message=str(message),
            source=source,
        )
        with self._lock:
            if self._in_emit:
                return record
            self._in_emit = True
            try:
                self._buffer.append(record)
                plain_line = record.format_plain()
                self._write_original_stream(record, is_stderr=is_stderr)
                self._write_log_files(plain_line)
            finally:
                self._in_emit = False

        if threading.current_thread() is threading.main_thread():
            try:
                self.record_emitted.emit(record)
            except RuntimeError:
                pass
        else:
            with self._lock:
                self._pending_records.append(record)
        return record

    def _write_original_stream(self, record: LogRecord, *, is_stderr: bool) -> None:
        stream: Optional[TextIO] = self._orig_stderr if is_stderr else self._orig_stdout
        if stream is None:
            return
        use_ansi: bool = self._use_ansi_stderr if is_stderr else self._use_ansi_stdout
        try:
            stream.write(_format_terminal_line(record, use_ansi) + "\n")
            stream.flush()
        except Exception:
            pass

    def _write_log_files(self, plain_line: str) -> None:
        for fh in (self._session_fh, self._latest_fh):
            if fh is None:
                continue
            try:
                fh.write(plain_line + "\n")
            except Exception:
                pass

    def get_records(self) -> list[LogRecord]:
        with self._lock:
            return list(self._buffer)

    def clear_buffer(self) -> None:
        with self._lock:
            self._buffer.clear()

    def shutdown(self) -> None:
        """Flushes buffers, closes log files, and restores original streams."""
        if (
            self._flush_timer is not None and
            threading.current_thread() is threading.main_thread()
        ):
            self._flush_timer.stop()
            self._flush_timer = None
        with self._lock:
            if not self._installed:
                self._close_log_files()
                return
            self._pending_records.clear()
            if self._stdout_tee is not None:
                self._stdout_tee.flush()
            if self._stderr_tee is not None:
                self._stderr_tee.flush()
            sys.stdout = self._orig_stdout
            sys.stderr = self._orig_stderr
            sys.excepthook = self._orig_excepthook
            qInstallMessageHandler(None)
            self._close_log_files()
            self._installed = False


def install_logging(
    *,
    enable_file_logging: bool = True,
    max_log_files: int = _MAX_SESSION_LOGS,
    logs_dir: Optional[Path] = None,
) -> LogManager:
    """Convenience helper to install and return the global LogManager."""
    manager = LogManager.get()
    manager.install(
        enable_file_logging=enable_file_logging,
        max_log_files=max_log_files,
        logs_dir=logs_dir,
    )
    return manager
