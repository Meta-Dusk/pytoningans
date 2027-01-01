"""Developer and Debugging tab for SettingsDialog."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from shiboken6 import isValid
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ....core.logging import LogManager
from ....core.mod_manager import get_local_api_version, sync_mods_api
from ....core.settings import ScreenshotSaveMode, SettingsManager
from ...mod_browser.client import ModBrowserClient
from ...hints import HintSpec, create_hint_widget
from ...theme import PillGroupWidget, PillTone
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
    run_async_task,
)
from ..helpers import create_separator
from .base_tab import BaseSettingsTab

if TYPE_CHECKING:
    from PySide6.QtCore import QMetaObject
    from ....core.logging import LogsStorageStats
    from ....core.settings import AppSettings
    from ....utils.cache import CacheStorageStats


@dataclass(frozen=True, slots=True, kw_only=True)
class _DevStorageSnapshot:
    log_stats: LogsStorageStats
    cache_stats: CacheStorageStats
    local_api_status: str
    app_ver: str


class DeveloperTab(BaseSettingsTab):
    """Tab exposing Developer Mode, console/logging, catalog tools, and API sync."""

    open_console_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._alive: bool = True
        self._storage_scan_gen: int = 0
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
        conn: Optional[QMetaObject.Connection] = self._settings_conn
        if conn is not None:
            self._settings_conn = None
            QObject.disconnect(conn)

    def _on_external_settings_changed(self) -> None:
        if (
            not self._alive
            or not isValid(self)
            or not isValid(self.show_fps_cb)
            or not isValid(self.show_fps_verbose_cb)
        ):
            return
        cfg = SettingsManager.get().settings
        self._is_loading = True
        if self.show_fps_cb.isChecked() != cfg.show_fps:
            self.show_fps_cb.setChecked(cfg.show_fps)
        if self.show_fps_verbose_cb.isChecked() != cfg.show_fps_verbose:
            self.show_fps_verbose_cb.setChecked(cfg.show_fps_verbose)
        self.show_fps_verbose_cb.setEnabled(cfg.show_fps)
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
            "Right-click the overlay to toggle Verbose Mode or hide it."
        )
        self.show_fps_cb.toggled.connect(self._on_show_fps_toggled)
        self.show_fps_cb.toggled.connect(self._notify_values_changed)
        dev_layout.addWidget(
            create_hint_widget(
                self.show_fps_cb,
                HintSpec(
                    title="System Stats Overlay",
                    summary=(
                        "Shows a compact draggable FPS overlay on your desktop, "
                        "or expands into Verbose Mode with TPS, entity counts, "
                        "particles, and Smart Acceleration status."
                    ),
                    tips=(
                        "Right-click the overlay at any time to toggle Verbose Mode or hide it.",
                    ),
                    category="Diagnostics",
                    help_topic="builtin:controls",
                ),
            )
        )

        verbose_row = QHBoxLayout()
        verbose_row.setContentsMargins(22, 0, 0, 0)
        self.show_fps_verbose_cb = QCheckBox(
            "Verbose System Stats (TPS, per-type counts, particles, accel)"
        )
        self.show_fps_verbose_cb.setToolTip(
            "Expands the floating stats overlay to show simulation TPS, living/dead "
            "entities, structures, items, particles, batched particles, emitters, "
            "and live Smart Acceleration status."
        )
        self.show_fps_verbose_cb.setEnabled(False)
        self.show_fps_verbose_cb.toggled.connect(self._notify_values_changed)
        verbose_row.addWidget(self.show_fps_verbose_cb)
        dev_layout.addLayout(verbose_row)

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

        self.logs_storage_pills = PillGroupWidget(
            self, h_spacing=5, v_spacing=3, hide_when_empty=False
        )
        self.logs_storage_pills.set_pills([("Logs: 0 files (0 B)", PillTone.MUTED)])
        dev_layout.addWidget(self.logs_storage_pills)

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

        self.cache_storage_pills = PillGroupWidget(
            self, h_spacing=5, v_spacing=3, hide_when_empty=False
        )
        self.cache_storage_pills.set_pills([("Cache: 0 files (0 B)", PillTone.MUTED)])
        dev_layout.addWidget(self.cache_storage_pills)

        cache_clear_row = QHBoxLayout()
        cache_clear_row.setSpacing(8)
        self.clear_all_cache_btn = QPushButton("Clear App Cache")
        self.clear_all_cache_btn.setToolTip(
            "Deletes cached thumbnails, downloaded avatars, update installers, "
            "theme styles, startup catalog cache, and catalog metadata "
            "(keeps settings, mods, collections, and custom avatar)."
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
        self.show_fps_verbose_cb.setChecked(settings.show_fps_verbose)
        self.show_fps_verbose_cb.setEnabled(settings.show_fps)
        self.file_logging_cb.setChecked(settings.enable_file_logging)
        self.max_log_files_spin.setValue(settings.max_log_files)
        self.window_screenshots_cb.setChecked(settings.enable_window_screenshots)
        self.screenshot_mode_combo.setEnabled(settings.enable_window_screenshots)
        mode_idx: int = self.screenshot_mode_combo.findData(
            settings.screenshot_save_mode
        )
        self.screenshot_mode_combo.setCurrentIndex(mode_idx if mode_idx >= 0 else 0)
        self._is_loading = False
        QTimer.singleShot(0, self._deferred_refresh)

    def refresh_storage_labels(self) -> None:
        """Asynchronously refreshes log, app cache, and local API storage labels."""
        if not self._alive or not isValid(self):
            return
        self._storage_scan_gen += 1
        gen: int = self._storage_scan_gen
        avatar_path: str = SettingsManager.get().settings.creator_avatar_path

        def _collect() -> _DevStorageSnapshot:
            log_stats = LogManager.get().get_logs_storage_stats()
            cache_stats = get_cache_storage_stats(preserve_avatar_path=avatar_path)
            api_dir: Path = get_mods_directory() / "api"
            app_ver: str = get_app_version()
            if not api_dir.exists():
                local_status = "Not installed"
            else:
                local_ver: Optional[str] = get_local_api_version(api_dir)
                local_status = f"v{local_ver}" if local_ver else "Unversioned"
            return _DevStorageSnapshot(
                log_stats=log_stats,
                cache_stats=cache_stats,
                local_api_status=local_status,
                app_ver=app_ver,
            )

        def _on_success(snap: _DevStorageSnapshot) -> None:
            if gen != self._storage_scan_gen or not self._alive or not isValid(self):
                return
            self._apply_logs_storage_stats(snap.log_stats)
            self._apply_cache_storage_stats(snap.cache_stats)
            self.api_version_lbl.setText(
                f"Local API: {snap.local_api_status} (App: v{snap.app_ver})"
            )

        run_async_task(_collect, on_success=_on_success, guard=self)

    def _deferred_refresh(self) -> None:
        if not self._alive or not isValid(self):
            return
        self.refresh_storage_labels()

    def collect_values(self) -> dict[str, Any]:
        return {
            "enable_debug_mode": self.debug_mode_cb.isChecked(),
            "enable_file_logging": self.file_logging_cb.isChecked(),
            "max_log_files": self.max_log_files_spin.value(),
            "show_fps": self.show_fps_cb.isChecked(),
            "show_fps_verbose": self.show_fps_verbose_cb.isChecked(),
            "enable_window_screenshots": self.window_screenshots_cb.isChecked(),
            "screenshot_save_mode": str(
                self.screenshot_mode_combo.currentData()
                or ScreenshotSaveMode.SAVE_FILE.value
            ),
        }

    def _on_show_fps_toggled(self, checked: bool) -> None:
        self.show_fps_verbose_cb.setEnabled(checked)

    def _on_window_screenshots_toggled(self, checked: bool) -> None:
        self.screenshot_mode_combo.setEnabled(checked)

    def _open_screenshots_dir(self) -> None:
        screenshots_dir: Path = get_screenshots_directory()
        screenshots_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(screenshots_dir)))

    def _on_max_log_files_changed(self, _value: int) -> None:
        self._notify_values_changed()
        self._refresh_logs_storage_label()

    def _apply_logs_storage_stats(self, stats: LogsStorageStats) -> None:
        sess_size: str = formatted_size(stats.session_bytes)
        crash_size: str = formatted_size(stats.crash_bytes)
        self.logs_storage_pills.set_pills([
            (f"Logs: {stats.session_count} session ({sess_size})", PillTone.NEUTRAL),
            (
                f"Crash: {stats.crash_count} ({crash_size})",
                PillTone.WARNING if stats.crash_count > 0 else PillTone.MUTED,
            ),
        ])
        self.clear_session_logs_btn.setEnabled(stats.session_count > 0)
        self.clear_crash_logs_btn.setEnabled(stats.crash_count > 0)

    def _refresh_logs_storage_label(self) -> None:
        self._apply_logs_storage_stats(LogManager.get().get_logs_storage_stats())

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
        self.clear_session_logs_btn.setEnabled(False)

        def _on_success(removed: int) -> None:
            self.refresh_storage_labels()
            QMessageBox.information(
                self,
                "Session Logs Cleared",
                f"Deleted {removed} session log {'file' if removed == 1 else 'files'}.",
            )

        def _on_error(exc: Exception) -> None:
            self.clear_session_logs_btn.setEnabled(True)
            QMessageBox.warning(
                self, "Session Logs", f"Failed to clear session logs: {exc}"
            )

        run_async_task(
            LogManager.get().clear_session_logs,
            on_success=_on_success,
            on_error=_on_error,
            guard=self,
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
        self.clear_crash_logs_btn.setEnabled(False)

        def _on_success(removed: int) -> None:
            self.refresh_storage_labels()
            QMessageBox.information(
                self,
                "Crash Logs Cleared",
                f"Deleted {removed} crash log {'file' if removed == 1 else 'files'}.",
            )

        def _on_error(exc: Exception) -> None:
            self.clear_crash_logs_btn.setEnabled(True)
            QMessageBox.warning(
                self, "Crash Logs", f"Failed to clear crash logs: {exc}"
            )

        run_async_task(
            LogManager.get().clear_crash_logs,
            on_success=_on_success,
            on_error=_on_error,
            guard=self,
        )

    def _apply_cache_storage_stats(self, stats: CacheStorageStats) -> None:
        file_word: str = "file" if stats.total_count == 1 else "files"
        self.cache_storage_pills.set_pills([
            (
                f"Cache: {stats.total_count} {file_word} ({formatted_size(stats.total_bytes)})",
                PillTone.NEUTRAL,
            ),
            (f"Media: {formatted_size(stats.media_bytes)}", PillTone.MUTED),
            (f"Updates: {formatted_size(stats.updates_bytes)}", PillTone.MUTED),
            (f"Catalog: {formatted_size(stats.metadata_bytes)}", PillTone.MUTED),
        ])
        self.clear_all_cache_btn.setEnabled(stats.total_count > 0)

    def _refresh_cache_storage_label(self) -> None:
        self._apply_cache_storage_stats(get_cache_storage_stats())

    def _on_clear_app_cache(self) -> None:
        reply: QMessageBox.StandardButton = QMessageBox.question(
            self,
            "Clear App Cache",
            "Delete all cached thumbnails, downloaded avatars, update installers, "
            "theme styles, startup catalog cache, and catalog metadata?\n\n"
            "Your settings, mods, collections, logs, and custom avatar will be kept.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        self.clear_all_cache_btn.setEnabled(False)

        def _on_success(res: tuple[int, int]) -> None:
            removed, freed = res
            self.refresh_storage_labels()
            file_word: str = "file" if removed == 1 else "files"
            QMessageBox.information(
                self,
                "App Cache Cleared",
                f"Deleted {removed} cached {file_word} ({formatted_size(freed)} freed).",
            )

        def _on_error(exc: Exception) -> None:
            self.clear_all_cache_btn.setEnabled(True)
            QMessageBox.warning(
                self, "App Cache", f"Failed to clear app cache: {exc}"
            )

        avatar_path: str = SettingsManager.get().settings.creator_avatar_path

        run_async_task(
            lambda: clear_app_caches(preserve_avatar_path=avatar_path),
            on_success=_on_success,
            on_error=_on_error,
            guard=self,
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
