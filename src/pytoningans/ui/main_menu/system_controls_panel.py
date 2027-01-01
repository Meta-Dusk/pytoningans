from __future__ import annotations

from typing import Optional

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QPushButton, QLabel, QFrame, QHBoxLayout,
    QGridLayout,
)
from PySide6.QtCore import Signal

from ...utils import request_application_quit
from ..theme import apply_theme_with_loading, get_active_theme_name
from ...core.settings import SettingsManager


class SystemControlsPanel(QWidget):
    """Panel managing mod hub, mod settings, settings dialog, theme, and shutdown."""

    open_hub_requested = Signal()
    open_browser_requested = Signal()
    open_mod_settings_requested = Signal()
    open_settings_requested = Signal()
    open_console_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._setup_ui()
        SettingsManager.get().settings_changed.connect(self._sync_debug_visibility)
        self._sync_debug_visibility()
        self.refresh_theme()

    def _create_separator(self) -> QFrame:
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine); sep.setObjectName("MenuSeparator")
        return sep

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(8)

        # Mod Management and Settings Section
        mod_label = QLabel("Management and Settings:")
        mod_label.setObjectName("SectionHeader")
        layout.addWidget(mod_label)

        mgmt_grid = QGridLayout()
        mgmt_grid.setSpacing(8)

        self.browse_btn = QPushButton("Mod Browser")
        self.browse_btn.setToolTip(
            "Explore, install, and rate community mods and modpacks"
        )
        self.browse_btn.clicked.connect(self.open_browser_requested.emit)

        self.manage_btn = QPushButton("Manage Mods")
        self.manage_btn.setToolTip("Open the local Mod Manager Hub")
        self.manage_btn.clicked.connect(self.open_hub_requested.emit)

        self.mod_settings_btn = QPushButton("Mod Settings")
        self.mod_settings_btn.setToolTip(
            "Open custom settings and actions provided by active mods and modpacks"
        )
        self.mod_settings_btn.clicked.connect(self.open_mod_settings_requested.emit)

        self.settings_btn = QPushButton("Settings")
        self.settings_btn.setToolTip(
            "Configure application preferences, combat visuals, and developer settings"
        )
        self.settings_btn.clicked.connect(self.open_settings_requested.emit)

        mgmt_grid.addWidget(self.browse_btn, 0, 0)
        mgmt_grid.addWidget(self.manage_btn, 0, 1)
        mgmt_grid.addWidget(self.mod_settings_btn, 1, 0)
        mgmt_grid.addWidget(self.settings_btn, 1, 1)
        layout.addLayout(mgmt_grid)

        self.console_btn = QPushButton("Developer Console")
        self.console_btn.setToolTip(
            "Open the timestamped log viewer and command console"
        )
        self.console_btn.clicked.connect(self.open_console_requested.emit)
        layout.addWidget(self.console_btn)

        layout.addWidget(self._create_separator())

        # System Controls Section
        sys_layout = QHBoxLayout(); sys_layout.setSpacing(8)

        self.theme_btn = QPushButton("Switch to Light Mode")
        self.theme_btn.clicked.connect(self._toggle_theme)

        self.shutdown_btn = QPushButton("Shutdown")
        self.shutdown_btn.setObjectName("DangerBtn")
        self.shutdown_btn.setToolTip("Completely quit PyToNingans")
        self.shutdown_btn.clicked.connect(request_application_quit)

        sys_layout.addWidget(self.theme_btn, stretch=1)
        sys_layout.addWidget(self.shutdown_btn, stretch=1)
        layout.addLayout(sys_layout)

    def _sync_debug_visibility(self) -> None:
        self.console_btn.setVisible(SettingsManager.get().settings.enable_debug_mode)

    def refresh_theme(self) -> None:
        is_dark: bool = get_active_theme_name().lower() != "light"
        self.theme_btn.setText(
            "Switch to Light Mode" if is_dark else "Switch to Dark Mode"
        )

    def _toggle_theme(self) -> None:
        next_theme: str = (
            "light" if get_active_theme_name().lower() != "light" else "dark"
        )
        apply_theme_with_loading(next_theme, anchor=self.window())
        self.refresh_theme()

