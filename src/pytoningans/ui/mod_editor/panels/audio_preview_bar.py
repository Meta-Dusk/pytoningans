"""Compact seekable audio preview player bar for the Mod Editor Sound Effects panel."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from PySide6.QtCore import QMetaObject, QObject, Qt, QUrl
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from ....core.audio import AudioManager, silence_ffmpeg_verbose_logs
from ....core.settings import SettingsManager
from ...theme import UiIcon, apply_button_icon
from ...ui_sounds import mark_silent_click


def _format_ms(ms: int) -> str:
    total_sec: int = max(0, int(ms) // 1000)
    minutes: int = total_sec // 60
    seconds: int = total_sec % 60
    return f"{minutes}:{seconds:02d}"


@dataclass(frozen=True, slots=True, kw_only=True)
class AudioPreviewRequest:
    """Playback parameters for previewing a mod audio file."""

    path: Path
    volume: float = 1.0
    loop: bool = False
    playback_rate: float = 1.0


type PreviewRequestProvider = Callable[[], Optional[AudioPreviewRequest]]


class AudioPreviewBar(QFrame):
    """
    Mini player with Play/Pause, Stop, interactive seek bar, elapsed time,
    and state badge.
    """

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        on_play_requested: Optional[PreviewRequestProvider] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("ActionRow")
        self._on_play_requested = on_play_requested
        self._alive: bool = True
        self._track_path: Optional[Path] = None
        self._volume: float = 1.0
        self._loop: bool = False
        self._playback_rate: float = 1.0
        self._user_seeking: bool = False
        self._player: Optional[Any] = None
        self._output: Optional[Any] = None
        self._player_cls: Optional[type[Any]] = None
        self._setup_ui()

        AudioManager.get().register_stop_listener(self.stop)
        self._settings_conn: Optional[QMetaObject.Connection] = (
            SettingsManager.get().settings_changed.connect(self._sync_output_volume)
        )
        self.destroyed.connect(self._on_destroyed)

    def _on_destroyed(self) -> None:
        self._alive = False
        self.cleanup()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(4)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        self.track_lbl = QLabel("No audio selected")
        self.track_lbl.setObjectName("HelperText")
        top_row.addWidget(self.track_lbl, stretch=1)

        self.state_lbl = QLabel("Stopped")
        self.state_lbl.setObjectName("HelperText")
        self.state_lbl.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        top_row.addWidget(self.state_lbl)
        layout.addLayout(top_row)

        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(6)

        self.play_pause_btn = QPushButton("")
        self.play_pause_btn.setFixedSize(28, 26)
        self.play_pause_btn.setToolTip("Play / Pause audio preview")
        mark_silent_click(self.play_pause_btn)
        apply_button_icon(self.play_pause_btn, UiIcon.PLAY, size=11)
        self.play_pause_btn.clicked.connect(self.toggle_play_pause)
        self.play_pause_btn.setEnabled(False)
        ctrl_row.addWidget(self.play_pause_btn)

        self.stop_btn = QPushButton("")
        self.stop_btn.setFixedSize(28, 26)
        self.stop_btn.setToolTip("Stop audio preview")
        apply_button_icon(self.stop_btn, UiIcon.STOP, size=10)
        self.stop_btn.clicked.connect(self.stop)
        self.stop_btn.setEnabled(False)
        ctrl_row.addWidget(self.stop_btn)

        self.seek_slider = QSlider(Qt.Orientation.Horizontal)
        self.seek_slider.setRange(0, 0)
        self.seek_slider.setEnabled(False)
        self.seek_slider.setToolTip("Seek preview playback position")
        self.seek_slider.sliderPressed.connect(self._on_seek_started)
        self.seek_slider.sliderReleased.connect(self._on_seek_finished)
        self.seek_slider.sliderMoved.connect(self._on_seek_moved)
        ctrl_row.addWidget(self.seek_slider, stretch=1)

        self.time_lbl = QLabel("0:00 / 0:00")
        self.time_lbl.setObjectName("HelperText")
        self.time_lbl.setMinimumWidth(86)
        self.time_lbl.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        ctrl_row.addWidget(self.time_lbl)

        layout.addLayout(ctrl_row)

    def _ensure_player(self) -> bool:
        if self._player is not None and isValid(self._player):
            return True
        if os.environ.get("QT_QPA_PLATFORM", "").strip().lower() == "offscreen":
            return False
        try:
            silence_ffmpeg_verbose_logs()
            from PySide6.QtMultimedia import (
                QAudioOutput,
                QMediaDevices,
                QMediaPlayer,
            )

            if QMediaDevices.defaultAudioOutput().isNull():
                return False
            self._player_cls = QMediaPlayer
            self._player = QMediaPlayer(self)
            self._output = QAudioOutput(self)
            self._output.setDevice(QMediaDevices.defaultAudioOutput())
            self._player.setAudioOutput(self._output)
            self._player.positionChanged.connect(self._on_position_changed)
            self._player.durationChanged.connect(self._on_duration_changed)
            self._player.playbackStateChanged.connect(self._on_state_changed)
            self._sync_output_volume()
            return True
        except (ImportError, RuntimeError, OSError):
            return False

    def _effective_volume(self) -> float:
        cfg = SettingsManager.get().settings
        if not cfg.enable_audio or cfg.audio_muted:
            return 0.0
        cat_vol: float = (
            cfg.audio_music_volume if self._loop else cfg.audio_sfx_volume
        )
        return max(
            0.0,
            min(1.0, float(cfg.audio_master_volume) * float(cat_vol) * self._volume),
        )

    def _sync_output_volume(self) -> None:
        if not self._alive or self._output is None or not isValid(self._output):
            return
        cfg = SettingsManager.get().settings
        self._output.setMuted(bool(cfg.audio_muted or not cfg.enable_audio))
        self._output.setVolume(self._effective_volume())

    def set_track_enabled(self, enabled: bool, label: Optional[str] = None) -> None:
        """Updates whether the preview bar can start playback."""
        if not self._alive or not isValid(self):
            return
        self.play_pause_btn.setEnabled(enabled)
        if label is not None:
            self.track_lbl.setText(label)

    def load_track(
        self,
        path: Optional[Path],
        *,
        volume: float = 1.0,
        loop: bool = False,
        playback_rate: float = 1.0,
        autoplay: bool = False,
    ) -> None:
        """Loads an audio file into the preview player without leaking old playback."""
        if not self._alive or not isValid(self):
            return
        self._volume = max(0.0, min(1.0, float(volume)))
        self._loop = bool(loop)
        self._playback_rate = max(0.25, min(2.5, float(playback_rate)))
        self._track_path = path

        if path is None or not path.is_file():
            self.stop()
            self.track_lbl.setText("No audio selected")
            self.play_pause_btn.setEnabled(False)
            self.stop_btn.setEnabled(False)
            self.seek_slider.setRange(0, 0)
            self.seek_slider.setEnabled(False)
            self.time_lbl.setText("0:00 / 0:00")
            self._update_state_badge("Stopped")
            return

        self.track_lbl.setText(path.name)
        self.play_pause_btn.setEnabled(True)
        if self._ensure_player() and self._player is not None:
            self._player.stop()
            self._player.setSource(QUrl.fromLocalFile(str(path.resolve())))
            self._apply_player_params()
            if autoplay:
                self._player.play()
        elif autoplay:
            self._update_state_badge("Unavailable")

    def _apply_player_params(self) -> None:
        if self._player is None or not isValid(self._player) or self._player_cls is None:
            return
        self._sync_output_volume()
        loop_mode = (
            self._player_cls.Loops.Infinite
            if self._loop
            else self._player_cls.Loops.Once
        )
        self._player.setLoops(loop_mode)
        self._player.setPlaybackRate(self._playback_rate)

    def set_live_params(
        self,
        *,
        volume: float,
        loop: bool,
        playback_rate: float,
    ) -> None:
        """Applies volume, loop mode, and playback speed changes in real time."""
        self._volume = max(0.0, min(1.0, float(volume)))
        self._loop = bool(loop)
        self._playback_rate = max(0.25, min(2.5, float(playback_rate)))
        self._apply_player_params()
        if (
            self._player is not None and
            isValid(self._player) and
            self._player_cls is not None
        ):
            if self._player.playbackState() == self._player_cls.PlaybackState.PlayingState:
                self._update_state_badge("Looping" if self._loop else "Playing")

    def toggle_play_pause(self) -> None:
        """Toggles between playing and paused states."""
        if not self._alive or not isValid(self):
            return
        if (
            self._ensure_player() and
            self._player is not None and
            self._player_cls is not None
        ):
            state = self._player.playbackState()
            if state == self._player_cls.PlaybackState.PlayingState:
                self._player.pause()
                return
            if state == self._player_cls.PlaybackState.PausedState:
                self._apply_player_params()
                self._player.play()
                return

        if self._on_play_requested is not None:
            req: Optional[AudioPreviewRequest] = self._on_play_requested()
            if req is not None:
                self.load_track(
                    req.path,
                    volume=req.volume,
                    loop=req.loop,
                    playback_rate=req.playback_rate,
                    autoplay=True,
                )
                return

        if self._track_path is not None and self._track_path.is_file():
            self.load_track(
                self._track_path,
                volume=self._volume,
                loop=self._loop,
                playback_rate=self._playback_rate,
                autoplay=True,
            )

    def stop(self) -> None:
        """Stops preview playback and resets the seek bar to 0:00."""
        if not self._alive or not isValid(self):
            return
        if self._player is not None and isValid(self._player):
            try:
                self._player.stop()
                self._player.setPosition(0)
            except RuntimeError:
                pass
        self.seek_slider.setValue(0)
        duration: int = self.seek_slider.maximum()
        self.time_lbl.setText(f"0:00 / {_format_ms(duration)}")
        apply_button_icon(self.play_pause_btn, UiIcon.PLAY, size=11)
        self.stop_btn.setEnabled(False)
        self._update_state_badge("Stopped")

    def _update_state_badge(self, text: str) -> None:
        if self._alive and isValid(self.state_lbl):
            self.state_lbl.setText(text)

    def _on_seek_started(self) -> None:
        self._user_seeking = True

    def _on_seek_moved(self, pos_ms: int) -> None:
        duration: int = self.seek_slider.maximum()
        self.time_lbl.setText(f"{_format_ms(pos_ms)} / {_format_ms(duration)}")

    def _on_seek_finished(self) -> None:
        self._user_seeking = False
        if self._player is not None and isValid(self._player):
            self._player.setPosition(self.seek_slider.value())

    def _on_position_changed(self, pos_ms: int) -> None:
        if not self._alive or not isValid(self) or self._user_seeking:
            return
        duration: int = self.seek_slider.maximum()
        if duration > 0:
            self.seek_slider.setValue(max(0, min(duration, pos_ms)))
        self.time_lbl.setText(f"{_format_ms(pos_ms)} / {_format_ms(duration)}")

    def _on_duration_changed(self, duration_ms: int) -> None:
        if not self._alive or not isValid(self):
            return
        dur: int = max(0, int(duration_ms))
        self.seek_slider.setRange(0, dur)
        self.seek_slider.setEnabled(dur > 0)
        self.time_lbl.setText(
            f"{_format_ms(self.seek_slider.value())} / {_format_ms(dur)}"
        )

    def _on_state_changed(self, state: Any) -> None:
        if not self._alive or not isValid(self) or self._player_cls is None:
            return
        if state == self._player_cls.PlaybackState.PlayingState:
            apply_button_icon(self.play_pause_btn, UiIcon.PAUSE, size=11)
            self.stop_btn.setEnabled(True)
            self._update_state_badge("Looping" if self._loop else "Playing")
        elif state == self._player_cls.PlaybackState.PausedState:
            apply_button_icon(self.play_pause_btn, UiIcon.PLAY, size=11)
            self.stop_btn.setEnabled(True)
            self._update_state_badge("Paused")
        else:
            apply_button_icon(self.play_pause_btn, UiIcon.PLAY, size=11)
            self.stop_btn.setEnabled(False)
            self._update_state_badge("Stopped")

    def cleanup(self) -> None:
        """Stops playback, disconnects global listeners, and disposes the player."""
        self._alive = False
        AudioManager.get().unregister_stop_listener(self.stop)
        conn = self._settings_conn
        if conn is not None:
            self._settings_conn = None
            QObject.disconnect(conn)
        if self._player is not None and isValid(self._player):
            try:
                self._player.stop()
                self._player.deleteLater()
            except RuntimeError:
                pass
        self._player = None
        if self._output is not None and isValid(self._output):
            try:
                self._output.deleteLater()
            except RuntimeError:
                pass
        self._output = None
