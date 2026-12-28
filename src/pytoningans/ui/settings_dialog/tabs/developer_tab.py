"""Developer and Debugging tab for SettingsDialog."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from shiboken6 import isValid
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ....core.audio import AudioManager, SystemSound
from ....core.logging import LogManager
from ....core.mod_manager import get_local_api_version, sync_mods_api
from ....core.settings import ScreenshotSaveMode, SettingsManager
from ...mod_browser.client import ModBrowserClient
from ....utils import (
    clear_app_caches,
    formatted_size,
    get_app_version,
    get_base_path,
    get_cache_storage_stats,
    get_logs_directory,
    get_mods_directory,
    get_screenshots_directory,
    get_settings_path,
    open_folder_in_vscode,
)
from ..helpers import create_separator
from .base_tab import BaseSettingsTab

if TYPE_CHECKING:
    from ....core.settings import AppSettings


class DeveloperTab(BaseSettingsTab):
    """Tab exposing Developer Mode, console/logging, catalog tools, and API sync."""

    open_console_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._alive: bool = True
        self.destroyed.connect(self._mark_destroyed)
        self._setup_ui()
        SettingsManager.get().settings_changed.connect(self._on_external_settings_changed)

    def _mark_destroyed(self) -> None:
        self._alive = False
        self.cleanup()

    def cleanup(self) -> None:
        self._alive = False
        try:
            SettingsManager.get().settings_changed.disconnect(
                self._on_external_settings_changed
            )
        except (RuntimeError, TypeError):
            pass

    def _on_external_settings_changed(self) -> None:
        if not self._alive or not isValid(self) or not isValid(self.show_fps_cb):
            return
        cfg = SettingsManager.get().settings
        self._is_loading = True
        if self.show_fps_cb.isChecked() != cfg.show_fps:
            self.show_fps_cb.setChecked(cfg.show_fps)
        if isValid(self.audio_muted_cb) and self.audio_muted_cb.isChecked() != cfg.audio_muted:
            self.audio_muted_cb.setChecked(cfg.audio_muted)
        self._is_loading = False

    def _setup_ui(self) -> None:
        dev_layout = QVBoxLayout(self)
        dev_layout.setContentsMargins(12, 12, 12, 12)
        dev_layout.setSpacing(10)

        dev_info = QLabel(
            "Developer tools, diagnostic overlays, and testing catalog controls.\n"
            "Enable to unlock debug menus across the application."
        )
        dev_info.setObjectName("HelperText")
        dev_info.setWordWrap(True)
        dev_layout.addWidget(dev_info)
        dev_layout.addWidget(create_separator())

        self.debug_mode_cb = QCheckBox("Enable Developer Mode")
        self.debug_mode_cb.setToolTip(
            "Displays the Debug menu in the Mod Browser and unlocks diagnostic testing tools."
        )
        self.debug_mode_cb.toggled.connect(self._notify_values_changed)
        self.debug_mode_cb.toggled.connect(self._on_debug_mode_toggled)
        dev_layout.addWidget(self.debug_mode_cb)

        self.show_fps_cb = QCheckBox("Show FPS / System Stats Overlay")
        self.show_fps_cb.setToolTip(
            "Displays a draggable FPS counter overlay on the desktop.\n"
            "Shows live frame-rate and active entity count."
        )
        self.show_fps_cb.toggled.connect(self._notify_values_changed)
        dev_layout.addWidget(self.show_fps_cb)

        self.file_logging_cb = QCheckBox("Save Console Logs to File")
        self.file_logging_cb.setToolTip(
            "Saves timestamped session logs to Documents/PyToNingans/logs."
        )
        self.file_logging_cb.toggled.connect(self._notify_values_changed)
        dev_layout.addWidget(self.file_logging_cb)

        log_limit_row = QHBoxLayout()
        log_limit_row.setSpacing(8)
        log_limit_lbl = QLabel("Max Kept Session Logs:")
        log_limit_row.addWidget(log_limit_lbl)

        self.max_log_files_spin = QSpinBox()
        self.max_log_files_spin.setRange(1, 100)
        self.max_log_files_spin.setSuffix(" files")
        self.max_log_files_spin.setToolTip(
            "Maximum number of archived session log files kept on disk."
        )
        self.max_log_files_spin.valueChanged.connect(self._on_max_log_files_changed)
        log_limit_row.addWidget(self.max_log_files_spin)
        log_limit_row.addStretch()
        dev_layout.addLayout(log_limit_row)

        self.logs_storage_lbl = QLabel("Logs: 0 files (0 B)")
        self.logs_storage_lbl.setObjectName("HelperText")
        self.logs_storage_lbl.setWordWrap(True)
        dev_layout.addWidget(self.logs_storage_lbl)

        log_clear_row = QHBoxLayout()
        log_clear_row.setSpacing(8)
        self.clear_session_logs_btn = QPushButton("Clear Session Logs")
        self.clear_session_logs_btn.setToolTip(
            "Deletes archived session logs and resets latest.log (keeps crash logs)."
        )
        self.clear_session_logs_btn.clicked.connect(self._on_clear_session_logs)
        log_clear_row.addWidget(self.clear_session_logs_btn)

        self.clear_crash_logs_btn = QPushButton("Clear Crash Logs")
        self.clear_crash_logs_btn.setToolTip(
            "Deletes saved crash_*.log files (keeps session logs)."
        )
        self.clear_crash_logs_btn.clicked.connect(self._on_clear_crash_logs)
        log_clear_row.addWidget(self.clear_crash_logs_btn)
        dev_layout.addLayout(log_clear_row)

        self.cache_storage_lbl = QLabel("Cache: 0 files (0 B)")
        self.cache_storage_lbl.setObjectName("HelperText")
        self.cache_storage_lbl.setWordWrap(True)
        dev_layout.addWidget(self.cache_storage_lbl)

        cache_clear_row = QHBoxLayout()
        cache_clear_row.setSpacing(8)
        self.clear_all_cache_btn = QPushButton("Clear App Cache")
        self.clear_all_cache_btn.setToolTip(
            "Deletes cached thumbnails, downloaded avatars, update installers, "
            "and catalog metadata (keeps settings, mods, collections, and custom avatar)."
        )
        self.clear_all_cache_btn.clicked.connect(self._on_clear_app_cache)
        cache_clear_row.addWidget(self.clear_all_cache_btn)
        cache_clear_row.addStretch()
        dev_layout.addLayout(cache_clear_row)

        dev_layout.addWidget(create_separator())

        self.window_screenshots_cb = QCheckBox(
            "Show Window Screenshot Button in Title Bar"
        )
        self.window_screenshots_cb.setToolTip(
            "Adds a camera button to window title bars for clean captures "
            "(auto-hides the button during capture; right-click for delayed capture, "
            "Save As, or Copy)."
        )
        self.window_screenshots_cb.toggled.connect(self._notify_values_changed)
        self.window_screenshots_cb.toggled.connect(self._on_window_screenshots_toggled)
        dev_layout.addWidget(self.window_screenshots_cb)

        screenshot_row = QHBoxLayout()
        screenshot_row.setSpacing(8)
        screenshot_row.addWidget(QLabel("Screenshot Action:"))

        self.screenshot_mode_combo = QComboBox()
        self.screenshot_mode_combo.addItem(
            "Save PNG to Screenshots folder", ScreenshotSaveMode.SAVE_FILE.value
        )
        self.screenshot_mode_combo.addItem(
            "Save PNG and copy to clipboard", ScreenshotSaveMode.SAVE_AND_COPY.value
        )
        self.screenshot_mode_combo.addItem(
            "Copy to clipboard only", ScreenshotSaveMode.COPY_ONLY.value
        )
        self.screenshot_mode_combo.addItem(
            "Always ask where to save (Save As...)", ScreenshotSaveMode.ASK_SAVE_AS.value
        )
        self.screenshot_mode_combo.currentIndexChanged.connect(
            self._notify_values_changed
        )
        screenshot_row.addWidget(self.screenshot_mode_combo, stretch=1)

        self.open_screenshots_btn = QPushButton("Open Folder")
        self.open_screenshots_btn.setToolTip("Opens Documents/PyToNingans/screenshots")
        self.open_screenshots_btn.clicked.connect(self._open_screenshots_dir)
        screenshot_row.addWidget(self.open_screenshots_btn)
        dev_layout.addLayout(screenshot_row)

        dev_layout.addWidget(create_separator())

        # Optional Audio Engine
        audio_header = QLabel("Audio Engine (Optional):")
        audio_header.setObjectName("SectionHeader")
        dev_layout.addWidget(audio_header)

        audio_note = QLabel(
            "Disable to release all audio memory and skip initializing QtMultimedia."
        )
        audio_note.setObjectName("HelperText")
        audio_note.setWordWrap(True)
        dev_layout.addWidget(audio_note)

        audio_checks_row = QHBoxLayout()
        audio_checks_row.setSpacing(12)
        self.enable_audio_cb = QCheckBox("Enable Optional Audio Engine")
        self.enable_audio_cb.setToolTip(
            "Turns the lightweight WAV audio engine on or off globally."
        )
        self.enable_audio_cb.toggled.connect(self._on_enable_audio_toggled)
        audio_checks_row.addWidget(self.enable_audio_cb)

        self.audio_muted_cb = QCheckBox("Mute All Audio")
        self.audio_muted_cb.setToolTip("Silences all audio without unloading the engine.")
        self.audio_muted_cb.toggled.connect(self._notify_values_changed)
        audio_checks_row.addWidget(self.audio_muted_cb)
        audio_checks_row.addStretch()
        dev_layout.addLayout(audio_checks_row)

        def _make_vol_row(label_text: str) -> tuple[QLabel, QSlider, QLabel, QHBoxLayout]:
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
            return lbl, slider, val_lbl, row

        master_lbl, self.master_vol_slider, self.master_vol_val_lbl, master_row = _make_vol_row(
            "Master Volume:"
        )
        ui_lbl, self.ui_vol_slider, self.ui_vol_val_lbl, ui_row = _make_vol_row(
            "System and UI Volume:"
        )
        sfx_lbl, self.sfx_vol_slider, self.sfx_vol_val_lbl, sfx_row = _make_vol_row(
            "Mod SFX Volume:"
        )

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

        audio_labels: tuple[QLabel, ...] = (master_lbl, ui_lbl, sfx_lbl, voices_lbl)
        max_audio_lbl_w: int = max(lbl.sizeHint().width() for lbl in audio_labels) + 12
        for lbl in audio_labels:
            lbl.setFixedWidth(max_audio_lbl_w)

        dev_layout.addLayout(master_row)
        dev_layout.addLayout(ui_row)
        dev_layout.addLayout(sfx_row)
        dev_layout.addLayout(voices_row)

        self.audio_cache_lbl = QLabel("Audio Cache: 0 sounds, 0 voices (0 B)")
        self.audio_cache_lbl.setObjectName("HelperText")
        self.audio_cache_lbl.setWordWrap(True)
        dev_layout.addWidget(self.audio_cache_lbl)

        audio_btn_row = QHBoxLayout()
        audio_btn_row.setSpacing(8)
        self.test_audio_btn = QPushButton("Test Chime")
        self.test_audio_btn.setToolTip("Plays the built-in notification bell sound.")
        self.test_audio_btn.clicked.connect(self._on_test_audio_clicked)
        audio_btn_row.addWidget(self.test_audio_btn)

        self.clear_audio_cache_btn = QPushButton("Clear Audio Cache")
        self.clear_audio_cache_btn.setToolTip(
            "Stops playback and releases all cached QSoundEffect voices from memory."
        )
        self.clear_audio_cache_btn.clicked.connect(self._on_clear_audio_cache)
        audio_btn_row.addWidget(self.clear_audio_cache_btn)

        self.open_audio_dir_btn = QPushButton("Open Audio Folder")
        self.open_audio_dir_btn.setToolTip("Opens assets/audio in File Explorer.")
        self.open_audio_dir_btn.clicked.connect(self._open_audio_dir)
        audio_btn_row.addWidget(self.open_audio_dir_btn)
        audio_btn_row.addStretch()
        dev_layout.addLayout(audio_btn_row)

        dev_layout.addWidget(create_separator())

        self.open_console_btn = QPushButton("Open Developer Console")
        self.open_console_btn.setToolTip(
            "Open the in-app timestamped log viewer and command console."
        )
        self.open_console_btn.clicked.connect(self.open_console_requested.emit)
        dev_layout.addWidget(self.open_console_btn)

        # Developer Quick Actions Box
        self.dev_actions_box = QWidget()
        actions_layout = QVBoxLayout(self.dev_actions_box)
        actions_layout.setContentsMargins(0, 8, 0, 0)
        actions_layout.setSpacing(8)

        act_label = QLabel("Catalog Testing Tools:")
        act_label.setObjectName("SectionHeader")
        actions_layout.addWidget(act_label)

        btn_row_1 = QHBoxLayout()
        btn_row_1.setSpacing(8)
        self.seed_catalog_btn = QPushButton("Load Demo / Seed Catalog")
        self.seed_catalog_btn.setToolTip("Inject built-in demo items into the local catalog cache for testing")
        self.seed_catalog_btn.clicked.connect(self._on_load_seed_catalog)
        btn_row_1.addWidget(self.seed_catalog_btn)

        self.clear_cache_btn = QPushButton("Clear Catalog Cache")
        self.clear_cache_btn.setToolTip("Wipe cached community items to test empty catalog state")
        self.clear_cache_btn.clicked.connect(self._on_clear_catalog_cache)
        btn_row_1.addWidget(self.clear_cache_btn)
        actions_layout.addLayout(btn_row_1)

        actions_layout.addWidget(create_separator())

        dir_label = QLabel("Quick Folder Access:")
        dir_label.setObjectName("SectionHeader")
        actions_layout.addWidget(dir_label)

        btn_row_2 = QHBoxLayout()
        btn_row_2.setSpacing(8)
        self.open_data_btn = QPushButton("Open App Data Folder")
        self.open_data_btn.clicked.connect(self._open_app_data_dir)
        btn_row_2.addWidget(self.open_data_btn)

        self.open_assets_btn = QPushButton("Open Local Assets Folder")
        self.open_assets_btn.clicked.connect(self._open_assets_dir)
        btn_row_2.addWidget(self.open_assets_btn)
        actions_layout.addLayout(btn_row_2)

        btn_row_3 = QHBoxLayout()
        btn_row_3.setSpacing(8)
        self.open_mods_vscode_btn = QPushButton("Open Mods Folder in VS Code")
        self.open_mods_vscode_btn.setToolTip(
            "Opens Documents/PyToNingans/mods directly in Visual Studio Code"
        )
        self.open_mods_vscode_btn.clicked.connect(self._open_mods_in_vscode)
        btn_row_3.addWidget(self.open_mods_vscode_btn)

        self.open_logs_btn = QPushButton("Open Logs Folder")
        self.open_logs_btn.setToolTip("Opens Documents/PyToNingans/logs")
        self.open_logs_btn.clicked.connect(self._open_logs_dir)
        btn_row_3.addWidget(self.open_logs_btn)
        actions_layout.addLayout(btn_row_3)

        actions_layout.addWidget(create_separator())

        api_label = QLabel("Modding API:")
        api_label.setObjectName("SectionHeader")
        actions_layout.addWidget(api_label)

        api_row = QHBoxLayout()
        api_row.setSpacing(8)
        self.api_version_lbl = QLabel("")
        self.api_version_lbl.setObjectName("HelperText")
        api_row.addWidget(self.api_version_lbl, stretch=1)

        self.update_api_btn = QPushButton("Update / Reset Mods API")
        self.update_api_btn.setToolTip(
            "Syncs or restores Documents/PyToNingans/mods/api/ to a clean copy of this app's bundled modding API."
        )
        self.update_api_btn.clicked.connect(self._on_update_mods_api)
        api_row.addWidget(self.update_api_btn)
        actions_layout.addLayout(api_row)

        dev_layout.addWidget(self.dev_actions_box)
        dev_layout.addStretch()

    def load_values(self, settings: AppSettings) -> None:
        self._is_loading = True
        self.debug_mode_cb.setChecked(settings.enable_debug_mode)
        self.dev_actions_box.setEnabled(settings.enable_debug_mode)
        self.show_fps_cb.setChecked(settings.show_fps)
        self.file_logging_cb.setChecked(settings.enable_file_logging)
        self.max_log_files_spin.setValue(settings.max_log_files)
        self.window_screenshots_cb.setChecked(settings.enable_window_screenshots)
        self.screenshot_mode_combo.setEnabled(settings.enable_window_screenshots)
        mode_idx: int = self.screenshot_mode_combo.findData(
            settings.screenshot_save_mode
        )
        self.screenshot_mode_combo.setCurrentIndex(mode_idx if mode_idx >= 0 else 0)
        self.enable_audio_cb.setChecked(settings.enable_audio)
        self.audio_muted_cb.setChecked(settings.audio_muted)
        self.master_vol_slider.setValue(round(settings.audio_master_volume * 100))
        self.ui_vol_slider.setValue(round(settings.audio_ui_volume * 100))
        self.sfx_vol_slider.setValue(round(settings.audio_sfx_volume * 100))
        self.max_voices_spin.setValue(settings.audio_max_voices)
        self._sync_audio_controls_enabled(settings.enable_audio)
        self._is_loading = False
        QTimer.singleShot(0, self._deferred_refresh)

    def refresh_storage_labels(self) -> None:
        """Immediately refreshes log, app cache, audio cache, and local API labels."""
        if not self._alive or not isValid(self):
            return
        self._refresh_logs_storage_label()
        self._refresh_cache_storage_label()
        self._refresh_audio_cache_label()
        self._refresh_api_version_label()

    def _deferred_refresh(self) -> None:
        self.refresh_storage_labels()

    def collect_values(self) -> dict[str, Any]:
        return {
            "enable_debug_mode": self.debug_mode_cb.isChecked(),
            "enable_file_logging": self.file_logging_cb.isChecked(),
            "max_log_files": self.max_log_files_spin.value(),
            "show_fps": self.show_fps_cb.isChecked(),
            "enable_window_screenshots": self.window_screenshots_cb.isChecked(),
            "screenshot_save_mode": str(
                self.screenshot_mode_combo.currentData()
                or ScreenshotSaveMode.SAVE_FILE.value
            ),
            "enable_audio": self.enable_audio_cb.isChecked(),
            "audio_muted": self.audio_muted_cb.isChecked(),
            "audio_master_volume": round(self.master_vol_slider.value() / 100.0, 2),
            "audio_ui_volume": round(self.ui_vol_slider.value() / 100.0, 2),
            "audio_sfx_volume": round(self.sfx_vol_slider.value() / 100.0, 2),
            "audio_max_voices": self.max_voices_spin.value(),
        }

    def _sync_audio_controls_enabled(self, enabled: bool) -> None:
        for widget in (
            self.audio_muted_cb,
            self.master_vol_slider,
            self.ui_vol_slider,
            self.sfx_vol_slider,
            self.max_voices_spin,
            self.test_audio_btn,
        ):
            widget.setEnabled(enabled)

    def _on_enable_audio_toggled(self, checked: bool) -> None:
        self._sync_audio_controls_enabled(checked)
        self._notify_values_changed()
        self._refresh_audio_cache_label()

    def _refresh_audio_cache_label(self) -> None:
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

    def _on_test_audio_clicked(self) -> None:
        AudioManager.get().sync_with_settings()
        AudioManager.get().play_system(SystemSound.NOTIFICATION_BELL, cooldown_ms=0)
        self._refresh_audio_cache_label()

    def _on_clear_audio_cache(self) -> None:
        cleared, freed = AudioManager.get().clear_cache()
        self._refresh_audio_cache_label()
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

    def _on_window_screenshots_toggled(self, checked: bool) -> None:
        self.screenshot_mode_combo.setEnabled(checked)

    def _open_screenshots_dir(self) -> None:
        screenshots_dir: Path = get_screenshots_directory()
        screenshots_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(screenshots_dir)))

    def _on_max_log_files_changed(self, _value: int) -> None:
        self._notify_values_changed()
        self._refresh_logs_storage_label()

    def _refresh_logs_storage_label(self) -> None:
        stats = LogManager.get().get_logs_storage_stats()
        sess_size: str = formatted_size(stats.session_bytes)
        crash_size: str = formatted_size(stats.crash_bytes)
        self.logs_storage_lbl.setText(
            f"Logs: {stats.session_count} session ({sess_size}) "
            f"| {stats.crash_count} crash ({crash_size})"
        )
        self.clear_session_logs_btn.setEnabled(stats.session_count > 0)
        self.clear_crash_logs_btn.setEnabled(stats.crash_count > 0)

    def _on_clear_session_logs(self) -> None:
        reply: QMessageBox.StandardButton = QMessageBox.question(
            self,
            "Clear Session Logs",
            "Delete all archived session logs and reset latest.log?\n"
            "Crash logs will be kept.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        removed: int = LogManager.get().clear_session_logs()
        self._refresh_logs_storage_label()
        QMessageBox.information(
            self,
            "Session Logs Cleared",
            f"Deleted {removed} session log {'file' if removed == 1 else 'files'}.",
        )

    def _on_clear_crash_logs(self) -> None:
        reply: QMessageBox.StandardButton = QMessageBox.question(
            self,
            "Clear Crash Logs",
            "Delete all saved crash_*.log files?\n"
            "Session logs will be kept.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        removed: int = LogManager.get().clear_crash_logs()
        self._refresh_logs_storage_label()
        QMessageBox.information(
            self,
            "Crash Logs Cleared",
            f"Deleted {removed} crash log {'file' if removed == 1 else 'files'}.",
        )

    def _refresh_cache_storage_label(self) -> None:
        stats = get_cache_storage_stats()
        file_word: str = "file" if stats.total_count == 1 else "files"
        self.cache_storage_lbl.setText(
            f"Cache: {stats.total_count} {file_word} ({formatted_size(stats.total_bytes)}) "
            f"— Media: {formatted_size(stats.media_bytes)} "
            f"| Updates: {formatted_size(stats.updates_bytes)} "
            f"| Catalog: {formatted_size(stats.metadata_bytes)}"
        )
        self.clear_all_cache_btn.setEnabled(stats.total_count > 0)

    def _on_clear_app_cache(self) -> None:
        reply: QMessageBox.StandardButton = QMessageBox.question(
            self,
            "Clear App Cache",
            "Delete all cached thumbnails, downloaded avatars, update installers, "
            "and catalog metadata?\n\n"
            "Your settings, mods, collections, logs, and custom avatar will be kept.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        removed, freed = clear_app_caches()
        self._refresh_cache_storage_label()
        file_word: str = "file" if removed == 1 else "files"
        QMessageBox.information(
            self,
            "App Cache Cleared",
            f"Deleted {removed} cached {file_word} ({formatted_size(freed)} freed).",
        )

    def _on_debug_mode_toggled(self, checked: bool) -> None:
        self.dev_actions_box.setEnabled(checked)

    def _on_load_seed_catalog(self) -> None:
        client = ModBrowserClient(get_base_path() / "mods")
        added: int = client.load_seed_catalog()
        self._refresh_cache_storage_label()
        QMessageBox.information(
            self, "Demo Catalog Loaded",
            f"Successfully injected {added} demo/seed mods into your local catalog cache.",
        )

    def _on_clear_catalog_cache(self) -> None:
        client = ModBrowserClient(get_base_path() / "mods")
        client.clear_catalog_cache()
        self._refresh_cache_storage_label()
        QMessageBox.information(
            self, "Cache Reset",
            "Local community catalog cache has been cleared.",
        )

    def _open_app_data_dir(self) -> None:
        data_dir: Path = get_settings_path().parent
        data_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(data_dir)))

    def _open_assets_dir(self) -> None:
        mods_dir: Path = get_base_path() / "assets"
        mods_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(mods_dir)))

    def _open_logs_dir(self) -> None:
        logs_dir: Path = get_logs_directory()
        logs_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(logs_dir)))

    def _open_mods_in_vscode(self) -> None:
        ok, msg = open_folder_in_vscode(get_mods_directory())
        if not ok:
            QMessageBox.warning(self, "VS Code Not Found", msg)

    def _refresh_api_version_label(self) -> None:
        api_dir: Path = get_mods_directory() / "api"
        app_ver: str = get_app_version()
        if not api_dir.exists():
            local_status = "Not installed"
        else:
            local_ver: Optional[str] = get_local_api_version(api_dir)
            local_status = f"v{local_ver}" if local_ver else "Unversioned"
        self.api_version_lbl.setText(f"Local API: {local_status} (App: v{app_ver})")

    def _on_update_mods_api(self) -> None:
        mods_dir: Path = get_mods_directory()
        app_ver: str = get_app_version()
        try:
            status, msg = sync_mods_api(mods_dir, app_ver)
            if status == "needs_confirm":
                reply: QMessageBox.StandardButton = QMessageBox.warning(
                    self,
                    "Overwrite Local Modding API?",
                    msg,
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                    QMessageBox.StandardButton.Cancel,
                )
                if reply != QMessageBox.StandardButton.Yes:
                    return
                _, msg = sync_mods_api(mods_dir, app_ver, force_overwrite=True)

            self._refresh_api_version_label()
            QMessageBox.information(self, "Modding API", msg)
        except Exception as e:
            QMessageBox.warning(
                self, "Modding API Error", f"Failed to update modding API: {e}"
            )
