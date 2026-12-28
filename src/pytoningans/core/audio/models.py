"""Data models and enums for the optional PyToNingans audio subsystem."""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum, unique


@unique
class AudioCategory(StrEnum):
    """Logical mixer categories controlled independently in Settings."""

    SYSTEM = "system"
    SFX = "sfx"
    UI = "ui"


@unique
class SystemSound(StrEnum):
    """Built-in lightweight WAV cues bundled in `assets/audio/`."""

    STARTUP_CHIME = "startup_chime"
    NOTIFICATION_BELL = "notification_bell"
    WARNING_CHIME = "warning_chime"
    UI_CLICK = "ui_click"


@dataclass(frozen=True, slots=True, kw_only=True)
class AudioCacheStats:
    """Snapshot of the optional audio engine's runtime cache and voice usage."""

    enabled: bool
    backend_available: bool
    cached_sounds: int
    pooled_voices: int
    active_voices: int
    estimated_bytes: int
