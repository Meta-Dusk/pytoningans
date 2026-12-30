"""Data models and enums for the optional PyToNingans audio subsystem."""
from __future__ import annotations

import random
from dataclasses import dataclass
from enum import StrEnum, unique
from typing import Optional


SUPPORTED_AUDIO_EXTENSIONS: frozenset[str] = frozenset(
    {".wav", ".ogg", ".mp3", ".flac"}
)


@unique
class AudioCategory(StrEnum):
    """Logical mixer categories controlled independently in Settings."""

    SYSTEM = "system"
    SFX = "sfx"
    UI = "ui"
    MUSIC = "music"


@unique
class SystemSound(StrEnum):
    """Built-in lightweight WAV cues bundled in `assets/audio/`."""

    STARTUP_CHIME = "startup_chime"
    SHUTDOWN_CHIME = "shutdown_chime"
    NOTIFICATION_BELL = "notification_bell"
    WARNING_CHIME = "warning_chime"
    UI_CLICK = "ui_click"
    ACTION_CREATE = "action_create"
    ACTION_DELETE = "action_delete"
    ACTION_EDIT = "action_edit"


@unique
class ModSoundEvent(StrEnum):
    """Standard mod lifecycle/interaction sound events mapped in `config.json`."""

    SPAWN = "spawn"
    CLICK = "click"
    DRAG = "drag"
    INTERACT = "interact"
    ATTACK = "attack"
    HURT = "hurt"
    DEATH = "death"
    REVIVE = "revive"
    USE = "use"
    PICKUP = "pickup"
    DROP = "drop"
    BOUNCE = "bounce"


@dataclass(frozen=True, slots=True, kw_only=True)
class ModSoundBinding:
    """Normalized sound binding for a single mod sound config."""

    files: tuple[str, ...]
    volume: float = 1.0
    cooldown_ms: int = 45
    loop: bool = False
    allow_overlap: bool = True
    playback_rate: float = 1.0
    playback_rate_variance: float = 0.0
    weights: tuple[float, ...] = ()

    def effective_weights(self) -> tuple[float, ...]:
        """Returns positive relative selection weights aligned with `self.files`."""
        count: int = len(self.files)
        if count == 0:
            return ()
        out: list[float] = []
        for idx in range(count):
            raw_w: float = self.weights[idx] if idx < len(self.weights) else 1.0
            out.append(float(raw_w) if raw_w > 0.0 else 1.0)
        return tuple(out)

    def pick_file(self) -> Optional[str]:
        """Selects an audio file from `self.files` honoring relative `weights`."""
        if not self.files:
            return None
        if len(self.files) == 1:
            return self.files[0]
        return random.choices(self.files, weights=self.effective_weights(), k=1)[0]


@dataclass(frozen=True, slots=True, kw_only=True)
class AudioCacheStats:
    """Snapshot of the optional audio engine's runtime cache and voice usage."""

    enabled: bool
    backend_available: bool
    cached_sounds: int
    pooled_voices: int
    active_voices: int
    estimated_bytes: int
