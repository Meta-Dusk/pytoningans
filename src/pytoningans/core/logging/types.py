"""Data types and aliases for the PyToNingans logging and console command system."""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum, unique
from typing import Callable, Optional


@unique
class LogLevel(StrEnum):
    """Severity or category tags for timestamped console and file logs."""

    DEBUG = "DEBUG"
    INFO = "INFO"
    WARN = "WARN"
    ERROR = "ERROR"
    QT = "QT"
    CMD = "CMD"
    SYSTEM = "SYSTEM"


@dataclass(frozen=True, slots=True, kw_only=True)
class LogRecord:
    """Single formatted log entry stored in memory and emitted to listeners."""

    timestamp: str
    level: LogLevel
    message: str
    source: str = ""

    def format_plain(self) -> str:
        prefix = f"[{self.timestamp}] [{self.level}]"
        if self.source:
            return f"{prefix} [{self.source}] {self.message}"
        return f"{prefix} {self.message}"


type LogListener = Callable[[LogRecord], None]
type CommandHandler = Callable[[list[str]], str]
type OptionalArgCompleter = Optional[Callable[[list[str]], list[str]]]


@dataclass(frozen=True, slots=True, kw_only=True)
class CommandSpec:
    """Definition of a command registered in the Developer Console."""

    name: str
    usage: str
    description: str
    handler: CommandHandler
    completer: OptionalArgCompleter = None
