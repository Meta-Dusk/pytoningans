"""Optional lazy-loaded QtMultimedia sound-effect manager with bounded LRU pooling."""
from __future__ import annotations

import os, time
from collections import OrderedDict
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Optional

from PySide6.QtCore import QMetaObject, QObject
from PySide6.QtWidgets import QApplication
from shiboken6 import isValid

from ...utils import get_asset_path
from ..settings import SettingsManager
from .ffmpeg_log import silence_ffmpeg_verbose_logs
from .media_pool import (
    MAX_MEDIA_PLAYERS,
    _MediaStreamEntry,
    _MediaStreamKey,
    _MediaStreamPoolMixin,
)
from .models import (
    SUPPORTED_AUDIO_EXTENSIONS,
    AudioCacheStats,
    AudioCategory,
    SystemSound,
)
from .sfx_pool import (
    MAX_CACHED_SOUNDS,
    MAX_VOICES_PER_SOUND,
    _CachedSoundEntry,
    _SfxVoicePoolMixin,
)

if TYPE_CHECKING:
    from PySide6.QtMultimedia import (
        QAudioOutput,
        QMediaDevices,
        QMediaPlayer,
        QSoundEffect,
    )
    from ..settings import AppSettings

MAX_SOUND_FILE_BYTES: int = 10 * 1024 * 1024

type StopListener = Callable[[], None]

__all__ = [
    "AudioManager",
    "MAX_CACHED_SOUNDS",
    "MAX_MEDIA_PLAYERS",
    "MAX_SOUND_FILE_BYTES",
    "MAX_VOICES_PER_SOUND",
    "StopListener",
    "silence_ffmpeg_verbose_logs",
]


class AudioManager(_SfxVoicePoolMixin, _MediaStreamPoolMixin):
    """Lightweight optional audio playback engine with zero overhead when disabled."""

    _instance: Optional[AudioManager] = None

    def __init__(self) -> None:
        self._enabled: bool = True
        self._muted: bool = False
        self._ui_sounds_enabled: bool = True
        self._master_volume: float = 0.6
        self._sfx_volume: float = 1.0
        self._ui_volume: float = 1.0
        self._music_volume: float = 0.8
        self._max_voices: int = 8

        self._backend_probed: bool = False
        self._backend_available: bool = False
        self._sound_effect_cls: Optional[type[QSoundEffect]] = None
        self._media_devices_cls: Optional[type[QMediaDevices]] = None
        self._media_player_cls: Optional[type[QMediaPlayer]] = None
        self._audio_output_cls: Optional[type[QAudioOutput]] = None
        self._status_enum: Optional[type[QSoundEffect.Status]] = None
        self._audio_host: Optional[QObject] = None
        self._media_devices: Optional[QMediaDevices] = None
        self._audio_outputs_conn: Optional[QMetaObject.Connection] = None

        self._cache: OrderedDict[str, _CachedSoundEntry] = OrderedDict()
        self._media_streams: OrderedDict[_MediaStreamKey, _MediaStreamEntry] = (
            OrderedDict()
        )
        self._stream_seq: int = 0
        self._stop_listeners: list[StopListener] = []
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

    def register_stop_listener(self, callback: StopListener) -> None:
        """Registers a callback invoked whenever `stop_all()` is called."""
        if callback not in self._stop_listeners:
            self._stop_listeners.append(callback)

    def unregister_stop_listener(self, callback: StopListener) -> None:
        """Removes a previously registered `stop_all()` listener."""
        try:
            self._stop_listeners.remove(callback)
        except ValueError:
            pass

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
        self._music_volume = max(0.0, min(1.0, float(cfg.audio_music_volume)))
        self._max_voices = max(1, min(32, int(cfg.audio_max_voices)))

        if not self._enabled and (was_enabled or self._cache or self._media_streams):
            self.clear_cache()
        elif self._muted:
            self.stop_all()
        else:
            for stream in self._media_streams.values():
                if not isValid(stream.output):
                    continue
                stream.output.setMuted(self._muted)
                stream.output.setVolume(
                    self._effective_volume(stream.category, stream.local_volume)
                )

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
            silence_ffmpeg_verbose_logs()
            from PySide6.QtMultimedia import (
                QAudioOutput,
                QMediaDevices,
                QMediaPlayer,
                QSoundEffect,
            )

            if QMediaDevices.defaultAudioOutput().isNull():
                self._backend_available = False
                return False

            self._sound_effect_cls = QSoundEffect
            self._media_devices_cls = QMediaDevices
            self._media_player_cls = QMediaPlayer
            self._audio_output_cls = QAudioOutput
            self._status_enum = QSoundEffect.Status

            app = QApplication.instance()
            if self._audio_host is None or not isValid(self._audio_host):
                self._audio_host = QObject(app) if app is not None else QObject()
            if self._media_devices is None or not isValid(self._media_devices):
                self._media_devices = QMediaDevices(self._audio_host)
                self._audio_outputs_conn = (
                    self._media_devices.audioOutputsChanged.connect(
                        self._on_audio_outputs_changed
                    )
                )

            self._backend_available = True
            return True
        except (ImportError, RuntimeError, OSError):
            self._backend_available = False
            return False

    def _effective_volume(self, category: AudioCategory | str, volume: float) -> float:
        cat_str: str = str(category).strip().lower()
        if cat_str == AudioCategory.MUSIC.value:
            cat_vol: float = self._music_volume
        elif cat_str == AudioCategory.SFX.value:
            cat_vol = self._sfx_volume
        else:
            cat_vol = self._ui_volume
        local_vol: float = max(0.0, min(1.0, float(volume)))
        return max(0.0, min(1.0, self._master_volume * cat_vol * local_vol))

    def play_file(
        self,
        path: Path | str,
        *,
        category: AudioCategory | str = AudioCategory.SFX,
        volume: float = 1.0,
        cooldown_ms: int = 45,
        loop: bool = False,
        allow_overlap: bool = True,
        playback_rate: float = 1.0,
        owner_id: Optional[int] = None,
    ) -> bool:
        """Plays a validated local audio file if enabled and within limits."""
        if not self._enabled or self._muted:
            return False

        eff_vol: float = self._effective_volume(category, volume)
        if eff_vol <= 0.001:
            return False

        sound_path: Path = Path(path)
        suffix: str = sound_path.suffix.lower()
        if suffix not in SUPPORTED_AUDIO_EXTENSIONS or not sound_path.is_file():
            return False

        try:
            resolved: Path = sound_path.resolve()
            file_bytes: int = resolved.stat().st_size
        except OSError:
            return False

        if file_bytes <= 0 or file_bytes > MAX_SOUND_FILE_BYTES:
            return False

        rate: float = max(0.25, min(2.5, float(playback_rate)))
        key: str = str(resolved).lower()
        now: float = time.monotonic()
        if cooldown_ms > 0:
            last_ts: float = self._last_played.get(key, -1.0)
            if last_ts >= 0.0 and (now - last_ts) * 1000.0 < cooldown_ms:
                return False

        if not self._ensure_backend():
            return False

        use_media_stream: bool = (
            suffix != ".wav" or loop or abs(rate - 1.0) >= 0.01
        )
        if use_media_stream:
            ok: bool = self._play_media_stream(
                key,
                resolved,
                file_bytes,
                category=category,
                local_volume=volume,
                eff_vol=eff_vol,
                loop=loop,
                allow_overlap=allow_overlap,
                playback_rate=rate,
                owner_id=owner_id,
            )
            if ok:
                self._last_played[key] = now
            return ok

        voice = self._acquire_voice(
            key, resolved, file_bytes, allow_overlap=allow_overlap
        )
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

    def play_ui_action(
        self,
        sound: SystemSound,
        *,
        volume: float = 0.8,
        cooldown_ms: int = 70,
    ) -> bool:
        """
        Plays a contextual UI action cue (create/edit/delete) if UI sounds are enabled.
        """
        if not self.is_ui_sounds_enabled:
            return False
        wav_path: Path = get_asset_path(f"assets/audio/{sound.value}.wav")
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
        loop: bool = False,
        allow_overlap: bool = True,
        playback_rate: float = 1.0,
        owner_id: Optional[int] = None,
    ) -> bool:
        """Plays a mod-owned audio file after enforcing directory boundary safety."""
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
            loop=loop,
            allow_overlap=allow_overlap,
            playback_rate=playback_rate,
            owner_id=owner_id,
        )

    def stop_all(self) -> None:
        """
        Immediately stops all active SFX voices, media streams, and preview listeners.
        """
        for entry in self._cache.values():
            for voice in entry.voices:
                try:
                    voice.setProperty("_pyto_pending_play", False)
                    voice.stop()
                except RuntimeError:
                    continue
        for stream in self._media_streams.values():
            try:
                if isValid(stream.player):
                    stream.player.stop()
            except RuntimeError:
                continue
        for cb in list(self._stop_listeners):
            try:
                cb()
            except Exception:
                continue

    def clear_cache(self) -> tuple[int, int]:
        """Stops and releases all cached audio voices and streams. Returns `(sounds, bytes)`."""
        cleared_sounds: int = len(self._cache) + len(self._media_streams)
        freed_bytes: int = (
            sum(entry.file_bytes for entry in self._cache.values())
            + sum(stream.file_bytes for stream in self._media_streams.values())
        )
        for entry in self._cache.values():
            self._dispose_voices(entry.voices)
        self._cache.clear()
        for stream in self._media_streams.values():
            self._dispose_media_stream(stream)
        self._media_streams.clear()
        self._last_played.clear()
        return cleared_sounds, freed_bytes

    def get_cache_stats(self) -> AudioCacheStats:
        """Returns current runtime cache occupancy and active voice telemetry."""
        pooled_voices: int = len(self._media_streams)
        active_voices: int = 0
        estimated_bytes: int = 0
        for entry in self._cache.values():
            estimated_bytes += entry.file_bytes
            pooled_voices += len(entry.voices)
            for voice in entry.voices:
                if self._safe_is_playing(voice):
                    active_voices += 1
        for stream in self._media_streams.values():
            estimated_bytes += stream.file_bytes
            if self._is_stream_playing(stream):
                active_voices += 1
        return AudioCacheStats(
            enabled=self._enabled,
            backend_available=self._backend_available,
            cached_sounds=len(self._cache) + len(self._media_streams),
            pooled_voices=pooled_voices,
            active_voices=active_voices,
            estimated_bytes=estimated_bytes,
        )

    def shutdown(self) -> None:
        """Cleanly stops playback and releases cached audio resources on app exit."""
        self.clear_cache()
        if self._media_devices is not None and isValid(self._media_devices):
            conn = self._audio_outputs_conn
            if conn is not None:
                self._audio_outputs_conn = None
                QObject.disconnect(conn)
            self._media_devices.deleteLater()
        self._media_devices = None
        if self._audio_host is not None and isValid(self._audio_host):
            self._audio_host.deleteLater()
        self._audio_host = None
        self._sound_effect_cls = None
        self._media_devices_cls = None
        self._media_player_cls = None
        self._audio_output_cls = None
        self._status_enum = None
        self._backend_probed = False
        self._backend_available = False
