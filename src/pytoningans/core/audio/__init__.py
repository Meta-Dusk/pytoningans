"""Optional lightweight WAV audio subsystem for PyToNingans."""
from __future__ import annotations

from .manager import (
    MAX_CACHED_SOUNDS,
    MAX_SOUND_FILE_BYTES,
    MAX_VOICES_PER_SOUND,
    AudioManager,
    silence_ffmpeg_verbose_logs,
)
from .mod_sounds import (
    parse_mod_sounds,
    parse_sound_mappings,
    play_mod_sound_event,
    serialize_mod_sounds,
)
from .models import (
    SUPPORTED_AUDIO_EXTENSIONS,
    AudioCacheStats,
    AudioCategory,
    ModSoundBinding,
    ModSoundEvent,
    SystemSound,
)

__all__ = [
    "AudioCacheStats",
    "AudioCategory",
    "AudioManager",
    "MAX_CACHED_SOUNDS",
    "MAX_SOUND_FILE_BYTES",
    "MAX_VOICES_PER_SOUND",
    "ModSoundBinding",
    "ModSoundEvent",
    "SUPPORTED_AUDIO_EXTENSIONS",
    "SystemSound",
    "parse_mod_sounds",
    "parse_sound_mappings",
    "play_mod_sound_event",
    "serialize_mod_sounds",
    "silence_ffmpeg_verbose_logs",
]
