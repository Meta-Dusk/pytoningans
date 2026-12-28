"""Optional lightweight WAV audio subsystem for PyToNingans."""
from __future__ import annotations

from .manager import (
    MAX_CACHED_SOUNDS,
    MAX_SOUND_FILE_BYTES,
    MAX_VOICES_PER_SOUND,
    AudioManager,
)
from .models import AudioCacheStats, AudioCategory, SystemSound

__all__ = [
    "AudioCacheStats",
    "AudioCategory",
    "AudioManager",
    "MAX_CACHED_SOUNDS",
    "MAX_SOUND_FILE_BYTES",
    "MAX_VOICES_PER_SOUND",
    "SystemSound",
]
