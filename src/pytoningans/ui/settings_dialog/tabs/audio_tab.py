"""Audio settings tab for SettingsDialog."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import QMetaObject, QObject, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from ....core.audio import AudioManager, SystemSound
from ....core.settings import SettingsManager
from ....utils import formatted_size, get_base_path
from ...hints import HintSpec, create_section_header_with_hint
from ...ui_sounds import mark_silent_click
from ..helpers import create_separator
from .base_tab import BaseSettingsTab

if TYPE_CHECKING:
    from ....core.settings import AppSettings


@dataclass(frozen=True, slots=True, kw_only=True)
class _VolumeRowWidgets:
    """Bundle of widgets comprising a labeled volume slider row."""

    label: QLabel
    slider: QSlider
    value_label: QLabel
    layout: QHBoxLayout


class AudioTab(BaseSettingsTab):
    """
    Tab exposing optional audio engine, UI click sounds, mixer volumes, and previews.
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._alive: bool = True
        self._preview_buttons: list[QPushButton] = []
        self.destroyed.connect(self._mark_destroyed)
        self._setup_ui()
        self._settings_conn: Optional[QMetaObject.Connection] = (
            SettingsManager.get().settings_changed.connect(
                self._on_external_settings_changed
            )
        )

    def _mark_destroyed(self) -> None:
        self._alive = False
        self.cleanup()

    def cleanup(self) -> None:
        self._alive = False
        conn = self._settings_conn
        if conn is not None:
            self._settings_conn = None
            QObject.disconnect(conn)

    def _on_external_settings_changed(self) -> None:
        if not self._alive or not isValid(self) or not isValid(self.audio_muted_cb):
            return
        cfg = SettingsManager.get().settings
        self._is_loading = True
        if self.audio_muted_cb.isChecked() != cfg.audio_muted:
            self.audio_muted_cb.setChecked(cfg.audio_muted)
        self._is_loading = False

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        intro = QLabel(
            "Configure the optional WAV audio engine, UI interaction clicks, "
            "volume levels, and built-in system chimes."
        )
        intro.setObjectName("HelperText")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        layout.addWidget(create_separator())

        # Optional Audio Engine
        layout.addWidget(
            create_section_header_with_hint(
                "Audio Engine (Optional):",
                HintSpec(
                    title="Optional Audio Engine",
                    summary=(
                        "Controls the lazy-loaded QtMultimedia audio engine, UI click "
                        "sounds, and mixer channels."
                    ),
                    tips=(
                        "Disable completely to free audio memory and skip initializing QtMultimedia.",
                        "Use 'Mute All Audio' or the Control Panel speaker button to silence temporarily.",
                    ),
                    category="Audio",
                    help_topic="builtin:physics_limits",
                ),
            )
        )

        engine_note = QLabel(
            "Disable to release all audio memory and skip initializing QtMultimedia."
        )
        engine_note.setObjectName("HelperText")
        engine_note.setWordWrap(True)
        layout.addWidget(engine_note)

        self.enable_audio_cb = QCheckBox("Enable Optional Audio Engine")
        self.enable_audio_cb.setToolTip(
            "Turns the lightweight WAV audio engine on or off globally."
        )
        self.enable_audio_cb.toggled.connect(self._on_enable_audio_toggled)
        layout.addWidget(self.enable_audio_cb)

        self.audio_muted_cb = QCheckBox("Mute All Audio")
        self.audio_muted_cb.setToolTip(
            "Silences all audio without unloading the engine."
        )
        mark_silent_click(self.audio_muted_cb)
        self.audio_muted_cb.toggled.connect(self._notify_values_changed)
        layout.addWidget(self.audio_muted_cb)

        self.enable_ui_sounds_cb = QCheckBox("Enable UI Click Sounds")
        self.enable_ui_sounds_cb.setToolTip(
            "Plays a subtle click sound for buttons, checkboxes, tabs, "
            "dropdowns, and menu actions."
        )
        self.enable_ui_sounds_cb.toggled.connect(self._notify_values_changed)
        layout.addWidget(self.enable_ui_sounds_cb)

        layout.addWidget(create_separator())

        # Volume Mixer
        mixer_header = QLabel("Volume Mixer:")
        mixer_header.setObjectName("SectionHeader")
        layout.addWidget(mixer_header)

        def _make_vol_row(label_text: str) -> _VolumeRowWidgets:
            row = QHBoxLayout()
            row.setSpacing(8)
            lbl = QLabel(label_text)
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(0, 100)
            val_lbl = QLabel("100%")
            val_lbl.setMinimumWidth(42)
            val_lbl.setAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            slider.valueChanged.connect(lambda v, vl=val_lbl: vl.setText(f"{v}%"))
            slider.valueChanged.connect(self._notify_values_changed)
            row.addWidget(lbl)
            row.addWidget(slider, stretch=1)
            row.addWidget(val_lbl)
            return _VolumeRowWidgets(
                label=lbl,
                slider=slider,
                value_label=val_lbl,
                layout=row,
            )

        master_row = _make_vol_row("Master Volume:")
        self.master_vol_slider = master_row.slider
        self.master_vol_val_lbl = master_row.value_label

        ui_row = _make_vol_row("System and UI Volume:")
        self.ui_vol_slider = ui_row.slider
        self.ui_vol_val_lbl = ui_row.value_label

        sfx_row = _make_vol_row("Mod SFX Volume:")
        self.sfx_vol_slider = sfx_row.slider
        self.sfx_vol_val_lbl = sfx_row.value_label

        music_row = _make_vol_row("Music Volume:")
        self.music_vol_slider = music_row.slider
        self.music_vol_val_lbl = music_row.value_label

        voices_row = QHBoxLayout()
        voices_row.setSpacing(8)
        voices_lbl = QLabel("Max Simultaneous Voices:")
        self.max_voices_spin = QSpinBox()
        self.max_voices_spin.setRange(1, 32)
        self.max_voices_spin.setSuffix(" voices")
        self.max_voices_spin.setToolTip(
            "Maximum overlapping sound effects allowed at once (1-32)."
        )
        self.max_voices_spin.valueChanged.connect(self._notify_values_changed)
        voices_row.addWidget(voices_lbl)
        voices_row.addWidget(self.max_voices_spin)
        voices_row.addStretch()

        self._mixer_labels: tuple[QLabel, ...] = (
            master_row.label,
            ui_row.label,
            sfx_row.label,
            music_row.label,
            voices_lbl,
        )
        self._update_mixer_label_widths()

        layout.addLayout(master_row.layout)
        layout.addLayout(ui_row.layout)
        layout.addLayout(sfx_row.layout)
        layout.addLayout(music_row.layout)
        layout.addLayout(voices_row)

        layout.addWidget(create_separator())

        # System Sound Previews
        preview_header = QLabel("System Sound Previews:")
        preview_header.setObjectName("SectionHeader")
        layout.addWidget(preview_header)

        def _make_preview_btn(
            text: str, sound: SystemSound, tooltip: str
        ) -> QPushButton:
            btn = QPushButton(text)
            btn.setToolTip(tooltip)
            mark_silent_click(btn)
            btn.clicked.connect(
                lambda _c=False, s=sound: self._on_preview_system_sound(s)
            )
            self._preview_buttons.append(btn)
            return btn

        preview_row_1 = QHBoxLayout()
        preview_row_1.setSpacing(8)
        self.test_startup_btn = _make_preview_btn(
            "Test Startup",
            SystemSound.STARTUP_CHIME,
            "Plays the startup chime sound.",
        )
        self.test_shutdown_btn = _make_preview_btn(
            "Test Shutdown",
            SystemSound.SHUTDOWN_CHIME,
            "Plays the shutdown chime sound.",
        )
        self.test_click_btn = _make_preview_btn(
            "Test UI Click",
            SystemSound.UI_CLICK,
            "Plays the subtle UI interaction click sound.",
        )
        preview_row_1.addWidget(self.test_startup_btn)
        preview_row_1.addWidget(self.test_shutdown_btn)
        preview_row_1.addWidget(self.test_click_btn)
        preview_row_1.addStretch()
        layout.addLayout(preview_row_1)

        preview_row_2 = QHBoxLayout()
        preview_row_2.setSpacing(8)
        self.test_notification_btn = _make_preview_btn(
            "Test Notification",
            SystemSound.NOTIFICATION_BELL,
            "Plays the notification bell chime.",
        )
        self.test_warning_btn = _make_preview_btn(
            "Test Warning",
            SystemSound.WARNING_CHIME,
            "Plays the warning/error alert chime.",
        )
        preview_row_2.addWidget(self.test_notification_btn)
        preview_row_2.addWidget(self.test_warning_btn)
        preview_row_2.addStretch()
        layout.addLayout(preview_row_2)

        preview_row_3 = QHBoxLayout()
        preview_row_3.setSpacing(8)
        self.test_create_btn = _make_preview_btn(
            "Test Create",
            SystemSound.ACTION_CREATE,
            "Plays the cue used when creating a mod, animation, or sound.",
        )
        self.test_edit_btn = _make_preview_btn(
            "Test Edit / Save",
            SystemSound.ACTION_EDIT,
            "Plays the cue used when saving or renaming items.",
        )
        self.test_delete_btn = _make_preview_btn(
            "Test Delete",
            SystemSound.ACTION_DELETE,
            "Plays the cue used when deleting a mod, animation, or sound.",
        )
        preview_row_3.addWidget(self.test_create_btn)
        preview_row_3.addWidget(self.test_edit_btn)
        preview_row_3.addWidget(self.test_delete_btn)
        preview_row_3.addStretch()
        layout.addLayout(preview_row_3)

        layout.addWidget(create_separator())

        # Audio Cache and Assets
        cache_header = QLabel("Audio Cache and Assets:")
        cache_header.setObjectName("SectionHeader")
        layout.addWidget(cache_header)

        self.audio_cache_lbl = QLabel("Audio Cache: 0 sounds, 0 voices (0 B)")
        self.audio_cache_lbl.setObjectName("HelperText")
        self.audio_cache_lbl.setWordWrap(True)
        layout.addWidget(self.audio_cache_lbl)

        cache_btn_row = QHBoxLayout()
        cache_btn_row.setSpacing(8)
        self.stop_all_audio_btn = QPushButton("Stop All Sounds")
        self.stop_all_audio_btn.setToolTip(
            "Immediately stops all active SFX voices, music loops, and previews."
        )
        self.stop_all_audio_btn.clicked.connect(AudioManager.get().stop_all)
        cache_btn_row.addWidget(self.stop_all_audio_btn)

        self.clear_audio_cache_btn = QPushButton("Clear Audio Cache")
        self.clear_audio_cache_btn.setToolTip(
            "Stops playback and releases all cached QSoundEffect voices from memory."
        )
        self.clear_audio_cache_btn.clicked.connect(self._on_clear_audio_cache)
        cache_btn_row.addWidget(self.clear_audio_cache_btn)

        self.open_audio_dir_btn = QPushButton("Open Audio Folder")
        self.open_audio_dir_btn.setToolTip("Opens assets/audio in File Explorer.")
        self.open_audio_dir_btn.clicked.connect(self._open_audio_dir)
        cache_btn_row.addWidget(self.open_audio_dir_btn)
        cache_btn_row.addStretch()
        layout.addLayout(cache_btn_row)

        layout.addStretch()

    def _update_mixer_label_widths(self) -> None:
        max_w: int = max(lbl.sizeHint().width() for lbl in self._mixer_labels) + 12
        for lbl in self._mixer_labels:
            lbl.setFixedWidth(max_w)

    def load_values(self, settings: AppSettings) -> None:
        self._is_loading = True
        self.enable_audio_cb.setChecked(settings.enable_audio)
        self.audio_muted_cb.setChecked(settings.audio_muted)
        self.enable_ui_sounds_cb.setChecked(settings.enable_ui_sounds)
        self.master_vol_slider.setValue(round(settings.audio_master_volume * 100))
        self.ui_vol_slider.setValue(round(settings.audio_ui_volume * 100))
        self.sfx_vol_slider.setValue(round(settings.audio_sfx_volume * 100))
        self.music_vol_slider.setValue(round(settings.audio_music_volume * 100))
        self.max_voices_spin.setValue(settings.audio_max_voices)
        self._sync_audio_controls_enabled(settings.enable_audio)
        self._update_mixer_label_widths()
        self._is_loading = False
        QTimer.singleShot(0, self.refresh_audio_cache_label)

    def collect_values(self) -> dict[str, Any]:
        return {
            "enable_audio": self.enable_audio_cb.isChecked(),
            "audio_muted": self.audio_muted_cb.isChecked(),
            "enable_ui_sounds": self.enable_ui_sounds_cb.isChecked(),
            "audio_master_volume": round(self.master_vol_slider.value() / 100.0, 2),
            "audio_ui_volume": round(self.ui_vol_slider.value() / 100.0, 2),
            "audio_sfx_volume": round(self.sfx_vol_slider.value() / 100.0, 2),
            "audio_music_volume": round(self.music_vol_slider.value() / 100.0, 2),
            "audio_max_voices": self.max_voices_spin.value(),
        }

    def _sync_audio_controls_enabled(self, enabled: bool) -> None:
        for widget in (
            self.audio_muted_cb,
            self.enable_ui_sounds_cb,
            self.master_vol_slider,
            self.ui_vol_slider,
            self.sfx_vol_slider,
            self.music_vol_slider,
            self.max_voices_spin,
            self.stop_all_audio_btn,
            *self._preview_buttons,
        ):
            widget.setEnabled(enabled)

    def _on_enable_audio_toggled(self, checked: bool) -> None:
        self._sync_audio_controls_enabled(checked)
        self._notify_values_changed()
        self.refresh_audio_cache_label()

    def refresh_audio_cache_label(self) -> None:
        """Refreshes cached sound/voice counts and Clear Audio Cache button state."""
        if not self._alive or not isValid(self) or not isValid(self.audio_cache_lbl):
            return
        stats = AudioManager.get().get_cache_stats()
        state: str = "Enabled" if stats.enabled else "Disabled"
        snd_word: str = "sound" if stats.cached_sounds == 1 else "sounds"
        voice_word: str = "voice" if stats.pooled_voices == 1 else "voices"
        self.audio_cache_lbl.setText(
            f"Audio Cache ({state}): {stats.cached_sounds} {snd_word}, "
            f"{stats.pooled_voices} {voice_word} "
            f"({formatted_size(stats.estimated_bytes)})"
        )
        self.clear_audio_cache_btn.setEnabled(stats.cached_sounds > 0)

    def _on_preview_system_sound(self, sound: SystemSound) -> None:
        AudioManager.get().sync_with_settings()
        AudioManager.get().play_system(sound, cooldown_ms=0)
        self.refresh_audio_cache_label()

    def _on_clear_audio_cache(self) -> None:
        cleared, freed = AudioManager.get().clear_cache()
        self.refresh_audio_cache_label()
        snd_word: str = "sound" if cleared == 1 else "sounds"
        QMessageBox.information(
            self,
            "Audio Cache Cleared",
            f"Released {cleared} cached {snd_word} ({formatted_size(freed)} freed).",
        )

    def _open_audio_dir(self) -> None:
        audio_dir: Path = get_base_path() / "assets" / "audio"
        audio_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(audio_dir)))
