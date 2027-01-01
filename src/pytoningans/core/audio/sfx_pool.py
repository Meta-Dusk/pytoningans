"""Bounded LRU `QSoundEffect` voice pool mixin for `AudioManager`."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QUrl
from shiboken6 import isValid

if TYPE_CHECKING:
    from collections import OrderedDict
    from pathlib import Path
    from PySide6.QtCore import QObject
    from PySide6.QtMultimedia import QMediaDevices, QSoundEffect

MAX_CACHED_SOUNDS: int = 32
MAX_VOICES_PER_SOUND: int = 3


@dataclass(slots=True)
class _CachedSoundEntry:
    path: Path
    file_bytes: int
    voices: list[QSoundEffect] = field(default_factory=list)


class _SfxVoicePoolMixin:
    """Manages LRU-cached low-latency `QSoundEffect` voice pools."""

    if TYPE_CHECKING:
        _cache: OrderedDict[str, _CachedSoundEntry]
        _max_voices: int
        _sound_effect_cls: Optional[type[QSoundEffect]]
        _media_devices_cls: Optional[type[QMediaDevices]]
        _status_enum: Optional[type[QSoundEffect.Status]]
        _audio_host: Optional[QObject]

    def _count_active_voices(self) -> int:
        active: int = 0
        for entry in self._cache.values():
            for voice in entry.voices:
                if self._safe_is_playing(voice):
                    active += 1
        return active

    @staticmethod
    def _dispose_voices(voices: list[QSoundEffect]) -> None:
        for voice in voices:
            try:
                voice.stop()
                voice.deleteLater()
            except RuntimeError:
                continue
        voices.clear()

    def _evict_lru_if_needed(self, keep_key: str) -> None:
        while len(self._cache) >= MAX_CACHED_SOUNDS:
            evict_key: Optional[str] = None
            for candidate_key, candidate_entry in self._cache.items():
                if candidate_key == keep_key:
                    continue
                if not any(self._safe_is_playing(v) for v in candidate_entry.voices):
                    evict_key = candidate_key
                    break
            if evict_key is None:
                for candidate_key in self._cache.keys():
                    if candidate_key != keep_key:
                        evict_key = candidate_key
                        break
            if evict_key is None:
                break
            entry: _CachedSoundEntry = self._cache.pop(evict_key)
            self._dispose_voices(entry.voices)

    @staticmethod
    def _safe_is_playing(voice: QSoundEffect) -> bool:
        try:
            return bool(voice.isPlaying())
        except RuntimeError:
            return False

    def _safe_status(self, voice: QSoundEffect) -> Optional[QSoundEffect.Status]:
        try:
            return voice.status()
        except RuntimeError:
            return None

    def _is_status_loading(self, voice: QSoundEffect) -> bool:
        return (
            self._status_enum is not None and
            self._safe_status(voice) == self._status_enum.Loading
        )

    def _is_status_error(self, voice: QSoundEffect) -> bool:
        return (
            self._status_enum is not None and
            self._safe_status(voice) == self._status_enum.Error
        )

    def _prune_bad_voices(self, entry: _CachedSoundEntry) -> None:
        kept: list[QSoundEffect] = []
        for voice in entry.voices:
            bad: bool = False
            try:
                if self._is_status_error(voice) or voice.source().isEmpty():
                    bad = True
            except RuntimeError:
                bad = True
            if bad:
                try:
                    voice.stop()
                    voice.deleteLater()
                except RuntimeError:
                    pass
            else:
                kept.append(voice)
        entry.voices = kept

    def _steal_global_voice(self, keep_key: str) -> None:
        for candidate_key, candidate_entry in self._cache.items():
            if candidate_key == keep_key:
                continue
            for voice in candidate_entry.voices:
                if self._is_status_loading(voice):
                    continue
                if self._safe_is_playing(voice):
                    try:
                        voice.stop()
                    except RuntimeError:
                        pass
                    return

    def _create_voice(self, path: Path) -> Optional[QSoundEffect]:
        if self._sound_effect_cls is None:
            return None
        try:
            parent: Optional[QObject] = (
                self._audio_host
                if self._audio_host is not None and isValid(self._audio_host)
                else None
            )
            voice: QSoundEffect = self._sound_effect_cls(parent)
            if self._media_devices_cls is not None:
                default_dev = self._media_devices_cls.defaultAudioOutput()
                if not default_dev.isNull():
                    voice.setAudioDevice(default_dev)
            voice.setLoopCount(1)
            voice.setMuted(False)

            def _on_status_changed(v: QSoundEffect = voice, p: Path = path) -> None:
                if not isValid(v):
                    return
                st = self._safe_status(v)
                if self._status_enum is None:
                    return
                if st == self._status_enum.Error:
                    from ..logging import LogLevel, LogManager

                    LogManager.get().log(
                        LogLevel.WARN,
                        f"[Audio] Failed to decode WAV: {p.name}",
                    )
                    v.setProperty("_pyto_pending_play", False)
                elif st == self._status_enum.Ready and bool(
                    v.property("_pyto_pending_play")
                ):
                    v.setProperty("_pyto_pending_play", False)
                    pending_vol: object = v.property("_pyto_pending_vol")
                    if isinstance(pending_vol, (int, float)):
                        v.setVolume(float(pending_vol))
                    if not self._safe_is_playing(v):
                        v.setMuted(False)
                        v.play()

            voice.statusChanged.connect(_on_status_changed)
            voice.setSource(QUrl.fromLocalFile(str(path)))
            return voice
        except (RuntimeError, OSError):
            return None

    def _acquire_voice(
        self,
        key: str,
        path: Path,
        file_bytes: int,
        *,
        allow_overlap: bool = True,
    ) -> Optional[QSoundEffect]:
        entry: Optional[_CachedSoundEntry] = self._cache.get(key)
        if entry is not None:
            self._cache.move_to_end(key)
            self._prune_bad_voices(entry)
            if not allow_overlap:
                for voice in entry.voices:
                    if (
                        not self._is_status_loading(voice) and
                        self._safe_is_playing(voice)
                    ):
                        return voice
                for voice in entry.voices:
                    if not self._is_status_loading(voice):
                        return voice
            else:
                for voice in entry.voices:
                    if self._is_status_loading(voice):
                        continue
                    if not self._safe_is_playing(voice):
                        return voice
                if len(entry.voices) >= MAX_VOICES_PER_SOUND:
                    # Steal oldest non-loading voice so playback never permanently stalls
                    for idx, voice in enumerate(entry.voices):
                        if not self._is_status_loading(voice):
                            stolen = entry.voices.pop(idx)
                            entry.voices.append(stolen)
                            return stolen
                    return None
        else:
            self._evict_lru_if_needed(keep_key=key)
            entry = _CachedSoundEntry(path=path, file_bytes=file_bytes)
            self._cache[key] = entry

        if self._count_active_voices() >= self._max_voices:
            self._steal_global_voice(keep_key=key)

        voice = self._create_voice(path)
        if voice is None:
            return None

        entry.voices.append(voice)
        return voice
