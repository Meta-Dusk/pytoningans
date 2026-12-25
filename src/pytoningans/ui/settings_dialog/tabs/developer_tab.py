"""Developer and Debugging tab for SettingsDialog."""
from __future__ import annotations

import os, shutil, subprocess, sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from shiboken6 import isValid
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from pytoningans.core.logging import LogManager
from pytoningans.core.mod_manager import get_local_api_version, sync_mods_api
from pytoningans.core.settings import SettingsManager
from ...mod_browser.async_workers import AdminCheckWorker, StoragePurgeWorker
from ...mod_browser.client import ModBrowserClient
from ...mod_browser.supabase_client import SupabaseClient
from pytoningans.utils import (
    formatted_size,
    get_app_version,
    get_base_path,
    get_logs_directory,
    get_mods_directory,
    get_settings_path,
)
from ..helpers import create_separator
from .base_tab import BaseSettingsTab

if TYPE_CHECKING:
    from pytoningans.core.settings import AppSettings


_ACTIVE_WORKERS: set[QThread] = set()


class DeveloperTab(BaseSettingsTab):
    """Tab exposing Developer Mode, console/logging, catalog tools, and API sync."""

    open_console_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._alive: bool = True
        self._admin_check_in_flight: bool = False
        self._purge_in_flight: bool = False
        self._active_check_worker: Optional[AdminCheckWorker] = None
        self._active_purge_worker: Optional[StoragePurgeWorker] = None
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

        if self._active_check_worker is not None:
            try:
                self._active_check_worker.check_completed.disconnect()
            except (RuntimeError, TypeError):
                pass
            self._active_check_worker = None
            self._admin_check_in_flight = False

        if self._active_purge_worker is not None:
            try:
                self._active_purge_worker.purge_completed.disconnect()
            except (RuntimeError, TypeError):
                pass
            self._active_purge_worker = None
            self._purge_in_flight = False

    def _on_external_settings_changed(self) -> None:
        if not self._alive or not isValid(self) or not isValid(self.show_fps_cb):
            return
        show_fps: bool = SettingsManager.get().settings.show_fps
        if self.show_fps_cb.isChecked() != show_fps:
            self._is_loading = True
            self.show_fps_cb.setChecked(show_fps)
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

        # Admin-only Supabase Storage cleanup controls
        self.admin_cloud_box = QWidget()
        admin_cloud_layout = QVBoxLayout(self.admin_cloud_box)
        admin_cloud_layout.setContentsMargins(0, 6, 0, 0)
        admin_cloud_layout.setSpacing(6)
        admin_cloud_layout.addWidget(create_separator())

        cloud_label = QLabel("Supabase Storage (Admin):")
        cloud_label.setObjectName("SectionHeader")
        admin_cloud_layout.addWidget(cloud_label)

        cloud_helper = QLabel(
            "Deletes old mod/modpack version archives from Supabase Storage, "
            "keeping only the latest version of each mod."
        )
        cloud_helper.setObjectName("HelperText")
        cloud_helper.setWordWrap(True)
        admin_cloud_layout.addWidget(cloud_helper)

        self.purge_storage_btn = QPushButton("Purge Old Cloud Mod Versions")
        self.purge_storage_btn.setToolTip(
            "Permanently removes superseded mod/modpack .zip files from Supabase Storage (admins only)."
        )
        self.purge_storage_btn.clicked.connect(self._on_purge_old_cloud_versions)
        admin_cloud_layout.addWidget(self.purge_storage_btn)

        self.admin_cloud_box.setVisible(False)
        actions_layout.addWidget(self.admin_cloud_box)

        dev_layout.addWidget(self.dev_actions_box)
        dev_layout.addStretch()

    def load_values(self, settings: AppSettings) -> None:
        self._is_loading = True
        self.debug_mode_cb.setChecked(settings.enable_debug_mode)
        self.dev_actions_box.setEnabled(settings.enable_debug_mode)
        self.show_fps_cb.setChecked(settings.show_fps)
        self.file_logging_cb.setChecked(settings.enable_file_logging)
        self.max_log_files_spin.setValue(settings.max_log_files)
        self._is_loading = False
        QTimer.singleShot(0, self._deferred_refresh)

    def _deferred_refresh(self) -> None:
        if not self._alive or not isValid(self):
            return
        self._refresh_logs_storage_label()
        self._refresh_api_version_label()
        self._check_admin_access()

    def collect_values(self) -> dict[str, Any]:
        return {
            "enable_debug_mode": self.debug_mode_cb.isChecked(),
            "enable_file_logging": self.file_logging_cb.isChecked(),
            "max_log_files": self.max_log_files_spin.value(),
            "show_fps": self.show_fps_cb.isChecked(),
        }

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

    def _on_debug_mode_toggled(self, checked: bool) -> None:
        self.dev_actions_box.setEnabled(checked)

    def _on_load_seed_catalog(self) -> None:
        client = ModBrowserClient(get_base_path() / "mods")
        added: int = client.load_seed_catalog()
        QMessageBox.information(
            self, "Demo Catalog Loaded",
            f"Successfully injected {added} demo/seed mods into your local catalog cache.",
        )

    def _on_clear_catalog_cache(self) -> None:
        client = ModBrowserClient(get_base_path() / "mods")
        client.clear_catalog_cache()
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

    @staticmethod
    def _resolve_vscode_executable() -> Optional[str]:
        code_exe: Optional[str] = shutil.which("code")
        if code_exe is None and sys.platform == "win32":
            code_exe = shutil.which("code.cmd")
        if code_exe is not None:
            return code_exe

        if sys.platform == "win32":
            env_roots = [
                (os.environ.get("LOCALAPPDATA", ""), Path("Programs/Microsoft VS Code/bin/code.cmd")),
                (os.environ.get("ProgramFiles", ""), Path("Microsoft VS Code/bin/code.cmd")),
                (os.environ.get("ProgramFiles(x86)", ""), Path("Microsoft VS Code/bin/code.cmd")),
            ]
            for root, rel in env_roots:
                if not root:
                    continue
                candidate = Path(root) / rel
                if candidate.is_file():
                    return str(candidate)
        return None

    def _open_mods_in_vscode(self) -> None:
        mods_dir: Path = get_mods_directory()
        code_exe: Optional[str] = self._resolve_vscode_executable()
        if code_exe is None:
            QMessageBox.warning(
                self,
                "VS Code Not Found",
                "Could not locate the Visual Studio Code CLI ('code').\n"
                "Make sure VS Code is installed and added to your system PATH.",
            )
            return
        try:
            if sys.platform == "win32":
                subprocess.Popen(
                    [code_exe, str(mods_dir)],
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
            else:
                subprocess.Popen([code_exe, str(mods_dir)])
        except Exception as e:
            QMessageBox.warning(
                self,
                "Failed to Open VS Code",
                f"Could not launch Visual Studio Code: {e}",
            )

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
            QMessageBox.warning(self, "Modding API Error", f"Failed to update modding API: {e}")

    def _check_admin_access(self) -> None:
        cloud = SupabaseClient()
        if not cloud.is_configured:
            self.admin_cloud_box.setVisible(False)
            return
        if self._admin_check_in_flight:
            return
        self._admin_check_in_flight = True
        worker = AdminCheckWorker(cloud, parent=None)
        self._active_check_worker = worker
        _ACTIVE_WORKERS.add(worker)

        def _on_checked(is_admin: bool) -> None:
            if (
                not self._alive or
                not isValid(self) or
                not isValid(self.admin_cloud_box)
            ):
                return
            self._admin_check_in_flight = False
            self._active_check_worker = None
            self.admin_cloud_box.setVisible(is_admin)

        def _on_finished() -> None:
            _ACTIVE_WORKERS.discard(worker)
            worker.deleteLater()

        worker.check_completed.connect(_on_checked)
        worker.finished.connect(_on_finished)
        worker.start()

    def _on_purge_old_cloud_versions(self) -> None:
        if self._purge_in_flight:
            return
        reply: QMessageBox.StandardButton = QMessageBox.warning(
            self,
            "Purge Old Cloud Mod Versions?",
            "This will permanently delete all older .zip archives in Supabase Storage "
            "and keep only each mod's latest release.\n\n"
            "Do you want to continue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        self._purge_in_flight = True
        self.purge_storage_btn.setEnabled(False)
        self.purge_storage_btn.setText("Purging Old Versions...")

        worker = StoragePurgeWorker(SupabaseClient(), parent=None)
        self._active_purge_worker = worker
        _ACTIVE_WORKERS.add(worker)

        def _on_purged(ok: bool, msg: str, _stats: dict[str, Any]) -> None:
            if (
                not self._alive or
                not isValid(self) or
                not isValid(self.purge_storage_btn)
            ):
                return
            self._purge_in_flight = False
            self._active_purge_worker = None
            self.purge_storage_btn.setEnabled(True)
            self.purge_storage_btn.setText("Purge Old Cloud Mod Versions")
            if ok:
                QMessageBox.information(self, "Supabase Storage Purge", msg)
            else:
                QMessageBox.warning(self, "Supabase Storage Purge", msg)

        def _on_finished() -> None:
            _ACTIVE_WORKERS.discard(worker)
            worker.deleteLater()

        worker.purge_completed.connect(_on_purged)
        worker.finished.connect(_on_finished)
        worker.start()
