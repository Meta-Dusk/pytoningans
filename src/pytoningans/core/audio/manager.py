"""Optional lazy-loaded QtMultimedia sound-effect manager with bounded LRU pooling."""
from __future__ import annotations

import os, time
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import QObject, QUrl
from PySide6.QtWidgets import QApplication
from shiboken6 import isValid

from ...utils import get_asset_path
from ..settings import SettingsManager
from .models import AudioCacheStats, AudioCategory, SystemSound

if TYPE_CHECKING:
    from ..settings import AppSettings

MAX_CACHED_SOUNDS: int = 32
MAX_VOICES_PER_SOUND: int = 3
MAX_SOUND_FILE_BYTES: int = 10 * 1024 * 1024


@dataclass(slots=True)
class _CachedSoundEntry:
    path: Path
    file_bytes: int
    voices: list[Any] = field(default_factory=list)


class AudioManager:
    """Lightweight optional WAV playback engine with zero overhead when disabled."""

    _instance: Optional[AudioManager] = None

    def __init__(self) -> None:
        self._enabled: bool = True
        self._muted: bool = False
        self._ui_sounds_enabled: bool = True
        self._master_volume: float = 0.6
        self._sfx_volume: float = 1.0
        self._ui_volume: float = 1.0
        self._max_voices: int = 8

        self._backend_probed: bool = False
        self._backend_available: bool = False
        self._sound_effect_cls: Optional[type[Any]] = None
        self._media_devices_cls: Optional[type[Any]] = None
        self._status_enum: Optional[Any] = None
        self._audio_host: Optional[QObject] = None
        self._media_devices: Optional[Any] = None

        self._cache: OrderedDict[str, _CachedSoundEntry] = OrderedDict()
        self._last_played: dict[str, float] = {}
        self.sync_with_settings()

    @classmethod
    def get(cls) -> AudioManager:
        """Returns the process-wide AudioManager singleton."""
        if cls._instance is None:
            cls._instance = AudioManager()
        return cls._instance

    @property
    def is_enabled(self) -> bool:
        """True when the optional audio engine is enabled in Settings."""
        return self._enabled

    @property
    def is_ui_sounds_enabled(self) -> bool:
        """True when UI click sounds can play right now."""
        return self._enabled and not self._muted and self._ui_sounds_enabled

    def sync_with_settings(self, settings: Optional[AppSettings] = None) -> None:
        """Synchronizes runtime flags and mixer volumes from AppSettings."""
        cfg: AppSettings = (
            settings if settings is not None else SettingsManager.get().settings
        )
        was_enabled: bool = self._enabled
        self._enabled = bool(cfg.enable_audio)
        self._muted = bool(cfg.audio_muted)
        self._ui_sounds_enabled = bool(cfg.enable_ui_sounds)
        self._master_volume = max(0.0, min(1.0, float(cfg.audio_master_volume)))
        self._sfx_volume = max(0.0, min(1.0, float(cfg.audio_sfx_volume)))
        self._ui_volume = max(0.0, min(1.0, float(cfg.audio_ui_volume)))
        self._max_voices = max(1, min(32, int(cfg.audio_max_voices)))

        if not self._enabled and (was_enabled or self._cache):
            self.clear_cache()
        elif self._muted:
            self.stop_all()

    def _on_audio_outputs_changed(self) -> None:
        """Resets cached voices when Windows audio output devices change."""
        self.clear_cache()
        self._backend_probed = False
        self._backend_available = False

    def _ensure_backend(self) -> bool:
        if not self._enabled:
            return False
        if self._backend_probed:
            return self._backend_available
        self._backend_probed = True

        if os.environ.get("QT_QPA_PLATFORM", "").strip().lower() == "offscreen":
            self._backend_available = False
            return False

        try:
            from PySide6.QtMultimedia import QMediaDevices, QSoundEffect

            if QMediaDevices.defaultAudioOutput().isNull():
                self._backend_available = False
                return False

            self._sound_effect_cls = QSoundEffect
            self._media_devices_cls = QMediaDevices
            self._status_enum = QSoundEffect.Status

            app = QApplication.instance()
            if self._audio_host is None or not isValid(self._audio_host):
                self._audio_host = QObject(app) if app is not None else QObject()
            if self._media_devices is None or not isValid(self._media_devices):
                self._media_devices = QMediaDevices(self._audio_host)
                self._media_devices.audioOutputsChanged.connect(
                    self._on_audio_outputs_changed
                )

            self._backend_available = True
            return True
        except (ImportError, RuntimeError, OSError):
            self._backend_available = False
            return False

    def _effective_volume(self, category: AudioCategory | str, volume: float) -> float:
        cat_str: str = str(category).strip().lower()
        cat_vol: float = (
            self._sfx_volume if cat_str == AudioCategory.SFX.value else self._ui_volume
        )
        local_vol: float = max(0.0, min(1.0, float(volume)))
        return max(0.0, min(1.0, self._master_volume * cat_vol * local_vol))

    def _count_active_voices(self) -> int:
        active: int = 0
        for entry in self._cache.values():
            for voice in entry.voices:
                if self._safe_is_playing(voice):
                    active += 1
        return active

    @staticmethod
    def _dispose_voices(voices: list[Any]) -> None:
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
    def _safe_is_playing(voice: Any) -> bool:
        try:
            return bool(voice.isPlaying())
        except RuntimeError:
            return False

    def _safe_status(self, voice: Any) -> Any:
        try:
            return voice.status()
        except RuntimeError:
            return None

    def _is_status_loading(self, voice: Any) -> bool:
        return (
            self._status_enum is not None and
            self._safe_status(voice) == self._status_enum.Loading
        )

    def _is_status_error(self, voice: Any) -> bool:
        return (
            self._status_enum is not None and
            self._safe_status(voice) == self._status_enum.Error
        )

    def _prune_bad_voices(self, entry: _CachedSoundEntry) -> None:
        kept: list[Any] = []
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

    def _create_voice(self, path: Path) -> Optional[Any]:
        if self._sound_effect_cls is None:
            return None
        try:
            parent: Optional[QObject] = (
                self._audio_host
                if self._audio_host is not None and isValid(self._audio_host)
                else None
            )
            voice = self._sound_effect_cls(parent)
            if self._media_devices_cls is not None:
                default_dev = self._media_devices_cls.defaultAudioOutput()
                if not default_dev.isNull():
                    voice.setAudioDevice(default_dev)
            voice.setLoopCount(1)
            voice.setMuted(False)

            def _on_status_changed(v: Any = voice, p: Path = path) -> None:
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
                    pending_vol = v.property("_pyto_pending_vol")
                    if pending_vol is not None:
                        v.setVolume(float(pending_vol))
                    if not self._safe_is_playing(v):
                        v.setMuted(False)
                        v.play()

            voice.statusChanged.connect(_on_status_changed)
            voice.setSource(QUrl.fromLocalFile(str(path)))
            return voice
        except (RuntimeError, OSError):
            return None

    def _acquire_voice(self, key: str, path: Path, file_bytes: int) -> Optional[Any]:
        entry: Optional[_CachedSoundEntry] = self._cache.get(key)
        if entry is not None:
            self._cache.move_to_end(key)
            self._prune_bad_voices(entry)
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

    def play_file(
        self,
        path: Path | str,
        *,
        category: AudioCategory | str = AudioCategory.SFX,
        volume: float = 1.0,
        cooldown_ms: int = 45,
    ) -> bool:
        """Plays a validated local `.wav` sound effect if enabled and within limits."""
        if not self._enabled or self._muted:
            return False

        eff_vol: float = self._effective_volume(category, volume)
        if eff_vol <= 0.001:
            return False

        sound_path: Path = Path(path)
        if sound_path.suffix.lower() != ".wav" or not sound_path.is_file():
            return False

        try:
            resolved: Path = sound_path.resolve()
            file_bytes: int = resolved.stat().st_size
        except OSError:
            return False

        if file_bytes <= 0 or file_bytes > MAX_SOUND_FILE_BYTES:
            return False

        key: str = str(resolved).lower()
        now: float = time.monotonic()
        if cooldown_ms > 0:
            last_ts: float = self._last_played.get(key, -1.0)
            if last_ts >= 0.0 and (now - last_ts) * 1000.0 < cooldown_ms:
                return False

        if not self._ensure_backend():
            return False

        voice = self._acquire_voice(key, resolved, file_bytes)
        if voice is None:
            return False

        try:
            voice.setMuted(False)
            voice.setVolume(eff_vol)
            if self._is_status_loading(voice):
                voice.setProperty("_pyto_pending_play", True)
                voice.setProperty("_pyto_pending_vol", eff_vol)
                voice.play()
            else:
                voice.setProperty("_pyto_pending_play", False)
                if self._safe_is_playing(voice):
                    voice.stop()
                voice.play()
        except RuntimeError:
            return False

        self._last_played[key] = now
        return True

    def play_system(
        self,
        sound: SystemSound | str,
        *,
        volume: float = 1.0,
        cooldown_ms: int = 80,
    ) -> bool:
        """Plays a built-in system cue from `assets/audio/<name>.wav`."""
        name: str = str(sound).strip().lower()
        if not name or "/" in name or "\\" in name or ".." in name:
            return False
        wav_path: Path = get_asset_path(f"assets/audio/{name}.wav")
        return self.play_file(
            wav_path,
            category=AudioCategory.SYSTEM,
            volume=volume,
            cooldown_ms=cooldown_ms,
        )

    def play_ui_click(
        self,
        *,
        volume: float = 0.75,
        cooldown_ms: int = 55,
    ) -> bool:
        """Plays the subtle built-in UI click cue if UI sounds are enabled."""
        if not self.is_ui_sounds_enabled:
            return False
        wav_path: Path = get_asset_path(f"assets/audio/{SystemSound.UI_CLICK.value}.wav")
        return self.play_file(
            wav_path,
            category=AudioCategory.UI,
            volume=volume,
            cooldown_ms=cooldown_ms,
        )

    def play_mod_sound(
        self,
        mod_dir: Path | str,
        sound_rel_path: str,
        *,
        category: AudioCategory | str = AudioCategory.SFX,
        volume: float = 1.0,
        cooldown_ms: int = 45,
    ) -> bool:
        """Plays a mod-owned `.wav` sound after enforcing directory boundary safety."""
        rel: str = sound_rel_path.strip()
        if not rel:
            return False
        try:
            base: Path = Path(mod_dir).resolve()
            candidate: Path = (base / rel).resolve()
            if not candidate.is_relative_to(base):
                return False
        except OSError:
            return False
        return self.play_file(
            candidate,
            category=category,
            volume=volume,
            cooldown_ms=cooldown_ms,
        )

    def stop_all(self) -> None:
        """Immediately stops all active pooled sound-effect voices."""
        for entry in self._cache.values():
            for voice in entry.voices:
                try:
                    voice.setProperty("_pyto_pending_play", False)
                    voice.stop()
                except RuntimeError:
                    continue

    def clear_cache(self) -> tuple[int, int]:
        """Stops and releases all cached QSoundEffect voices. Returns `(sounds, bytes)`."""
        cleared_sounds: int = len(self._cache)
        freed_bytes: int = sum(entry.file_bytes for entry in self._cache.values())
        for entry in self._cache.values():
            self._dispose_voices(entry.voices)
        self._cache.clear()
        self._last_played.clear()
        return cleared_sounds, freed_bytes

    def get_cache_stats(self) -> AudioCacheStats:
        """Returns current runtime cache occupancy and active voice telemetry."""
        pooled_voices: int = 0
        active_voices: int = 0
        estimated_bytes: int = 0
        for entry in self._cache.values():
            estimated_bytes += entry.file_bytes
            pooled_voices += len(entry.voices)
            for voice in entry.voices:
                if self._safe_is_playing(voice):
                    active_voices += 1
        return AudioCacheStats(
            enabled=self._enabled,
            backend_available=self._backend_available,
            cached_sounds=len(self._cache),
            pooled_voices=pooled_voices,
            active_voices=active_voices,
            estimated_bytes=estimated_bytes,
        )

    def shutdown(self) -> None:
        """Cleanly stops playback and releases cached audio resources on app exit."""
        self.clear_cache()
        if self._media_devices is not None and isValid(self._media_devices):
            try:
                self._media_devices.audioOutputsChanged.disconnect(
                    self._on_audio_outputs_changed
                )
            except (RuntimeError, TypeError):
                pass
            self._media_devices.deleteLater()
        self._media_devices = None
        if self._audio_host is not None and isValid(self._audio_host):
            self._audio_host.deleteLater()
        self._audio_host = None
        self._sound_effect_cls = None
        self._media_devices_cls = None
        self._status_enum = None
        self._backend_probed = False
        self._backend_available = False
