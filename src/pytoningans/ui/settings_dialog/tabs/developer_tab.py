"""Developer and Debugging tab for SettingsDialog."""
from __future__ import annotations

import os, shutil, subprocess, sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pytoningans.core.mod_manager import get_local_api_version, sync_mods_api
from ...mod_browser.client import ModBrowserClient
from pytoningans.utils import (
    get_app_version,
    get_base_path,
    get_mods_directory,
    get_settings_path,
)
from ..helpers import create_separator
from .base_tab import BaseSettingsTab

if TYPE_CHECKING:
    from pytoningans.core.settings import AppSettings


class DeveloperTab(BaseSettingsTab):
    """Tab exposing Developer Mode, FPS overlay, catalog test tools, folders, and API sync."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._setup_ui()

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

        self.update_api_btn = QPushButton("Update Mods API")
        self.update_api_btn.setToolTip(
            "Syncs Documents/PyToNingans/mods/api/ with the current app's modding API"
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
        self._refresh_api_version_label()
        self._is_loading = False

    def collect_values(self) -> dict[str, Any]:
        return {
            "enable_debug_mode": self.debug_mode_cb.isChecked(),
            "show_fps": self.show_fps_cb.isChecked(),
        }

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
