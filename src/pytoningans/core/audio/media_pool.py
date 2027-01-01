"""Bounded `QMediaPlayer` stream pool mixin for `AudioManager`."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QUrl
from shiboken6 import isValid

if TYPE_CHECKING:
    from collections import OrderedDict
    from pathlib import Path
    from PySide6.QtCore import QObject
    from PySide6.QtMultimedia import QAudioOutput, QMediaDevices, QMediaPlayer
    from .models import AudioCategory

MAX_MEDIA_PLAYERS: int = 8

type _MediaStreamKey = tuple[str, Optional[int], int]


@dataclass(slots=True)
class _MediaStreamEntry:
    path_key: str
    path: Path
    file_bytes: int
    player: QMediaPlayer
    output: QAudioOutput
    category: AudioCategory | str
    local_volume: float
    owner_id: Optional[int]
    loop: bool


class _MediaStreamPoolMixin:
    """Manages looping, non-WAV, and speed-adjusted `QMediaPlayer` streams."""

    if TYPE_CHECKING:
        _media_streams: OrderedDict[_MediaStreamKey, _MediaStreamEntry]
        _stream_seq: int
        _media_player_cls: Optional[type[QMediaPlayer]]
        _audio_output_cls: Optional[type[QAudioOutput]]
        _media_devices_cls: Optional[type[QMediaDevices]]
        _audio_host: Optional[QObject]

    @staticmethod
    def _dispose_media_stream(entry: _MediaStreamEntry) -> None:
        try:
            if isValid(entry.player):
                entry.player.stop()
                entry.player.deleteLater()
        except RuntimeError:
            pass
        try:
            if isValid(entry.output):
                entry.output.deleteLater()
        except RuntimeError:
            pass

    def _is_stream_playing(self, entry: _MediaStreamEntry) -> bool:
        if self._media_player_cls is None or not isValid(entry.player):
            return False
        try:
            media_player_state = self._media_player_cls.PlaybackState.PlayingState
            return entry.player.playbackState() == media_player_state
        except RuntimeError:
            return False

    def _play_media_stream(
        self,
        key: str,
        resolved: Path,
        file_bytes: int,
        *,
        category: AudioCategory | str,
        local_volume: float,
        eff_vol: float,
        loop: bool,
        allow_overlap: bool,
        playback_rate: float,
        owner_id: Optional[int],
    ) -> bool:
        if self._media_player_cls is None or self._audio_output_cls is None:
            return False

        reuse_key: Optional[_MediaStreamKey] = None
        if not allow_overlap or loop:
            for skey, s_entry in self._media_streams.items():
                if s_entry.path_key != key or s_entry.owner_id != owner_id:
                    continue
                reuse_key = skey
                break
        else:
            for skey, s_entry in self._media_streams.items():
                if s_entry.path_key != key or self._is_stream_playing(s_entry):
                    continue
                reuse_key = skey
                break

        entry: Optional[_MediaStreamEntry] = None
        if reuse_key is not None:
            self._media_streams.move_to_end(reuse_key)
            entry = self._media_streams[reuse_key]
            if not isValid(entry.player) or not isValid(entry.output):
                self._dispose_media_stream(entry)
                self._media_streams.pop(reuse_key, None)
                entry = None

        if entry is None:
            while len(self._media_streams) >= MAX_MEDIA_PLAYERS:
                evict_key: Optional[_MediaStreamKey] = None
                for cand_key, cand_entry in self._media_streams.items():
                    if not self._is_stream_playing(cand_entry):
                        evict_key = cand_key
                        break
                if evict_key is None:
                    evict_key = next(iter(self._media_streams.keys()))
                old_entry = self._media_streams.pop(evict_key)
                self._dispose_media_stream(old_entry)

            parent: Optional[QObject] = (
                self._audio_host
                if self._audio_host is not None and isValid(self._audio_host)
                else None
            )
            player = self._media_player_cls(parent)
            output = self._audio_output_cls(parent)
            if self._media_devices_cls is not None:
                default_dev = self._media_devices_cls.defaultAudioOutput()
                if not default_dev.isNull():
                    output.setDevice(default_dev)
            player.setAudioOutput(output)
            player.setSource(QUrl.fromLocalFile(str(resolved)))
            self._stream_seq += 1
            new_key = (key, owner_id, self._stream_seq)
            entry = _MediaStreamEntry(
                path_key=key,
                path=resolved,
                file_bytes=file_bytes,
                player=player,
                output=output,
                category=category,
                local_volume=local_volume,
                owner_id=owner_id,
                loop=loop,
            )
            self._media_streams[new_key] = entry

        try:
            entry.category = category
            entry.local_volume = local_volume
            entry.loop = loop
            entry.output.setMuted(False)
            entry.output.setVolume(eff_vol)
            loop_mode = (
                self._media_player_cls.Loops.Infinite
                if loop
                else self._media_player_cls.Loops.Once
            )
            entry.player.setLoops(loop_mode)
            entry.player.setPlaybackRate(playback_rate)
            entry.player.stop()
            entry.player.setPosition(0)
            entry.player.play()
            return True
        except RuntimeError:
            return False

    def stop_owned(self, owner_id: int) -> None:
        """Stops and releases any active media streams owned by `owner_id`."""
        to_remove = [
            skey
            for skey, entry in self._media_streams.items()
            if entry.owner_id == owner_id
        ]
        for skey in to_remove:
            entry = self._media_streams.pop(skey)
            self._dispose_media_stream(entry)
