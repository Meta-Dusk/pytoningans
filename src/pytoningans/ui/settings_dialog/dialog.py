"""
PyToNingans - Application Settings Dialog
=========================================
Orchestrates modular category tabs for Creator Profile, Combat & Visuals,
Spawning, Developer Tools, and Discord Rich Presence with automatic content-based
resizing, responsive scrolling, and a custom resize grip.
"""
from __future__ import annotations

from enum import IntEnum, unique
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ...core.discord_rpc import DiscordRPCManager
from ...core.settings import SettingsManager
from ..mod_editor.components import CustomSizeGrip
from ..title_bar import CustomTitleBar
from ...utils import get_discord_icon
from .helpers import wrap_tab_in_scroll
from .tabs import (
    BaseSettingsTab,
    CombatTab,
    DeveloperTab,
    DiscordTab,
    ProfileTab,
    SpawningTab,
)

if TYPE_CHECKING:
    from PySide6.QtCore import QRect, QSize
    from PySide6.QtGui import QCloseEvent, QResizeEvent, QScreen
    from ...core.settings import AppSettings


@unique
class SettingsTab(IntEnum):
    CreatorProfile = 0
    CombatAndVisuals = 1
    SpawningAndEnvironment = 2
    DeveloperAndDebugging = 3
    Discord = 4


class SettingsDialog(QDialog):
    """
    Central settings dialog allowing users to customize:
    - Creator profile and cloud/OAuth accounts
    - Real-time combat visual feedback and indicators
    - Spawning behaviors and desktop environment boundaries
    - Developer / debug mode and offline catalog fixtures
    - Optional Discord Rich Presence
    Dynamically auto-resizes to fit content with a custom resize grip.
    """

    open_console_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.settings_manager: SettingsManager = SettingsManager.get()
        self._is_loading: bool = True
        self._tab_widgets: list[BaseSettingsTab] = []
        self._setup_ui()
        self._load_current_values()
        self._center_window()
        self._is_loading = False

    def _setup_ui(self) -> None:
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setMinimumSize(400, 440)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.title_bar = CustomTitleBar(
            self, "Application Settings", can_minimize=False, can_maximize=True
        )
        main_layout.addWidget(self.title_bar)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(16, 14, 16, 14)
        content_layout.setSpacing(10)

        self.tabs = QTabWidget()
        self.tabs.currentChanged.connect(lambda _: self.adjust_size_for_content())

        self.profile_tab = ProfileTab(self)
        self.combat_tab = CombatTab(self)
        self.spawning_tab = SpawningTab(self)
        self.developer_tab = DeveloperTab(self)
        self.developer_tab.open_console_requested.connect(
            self.open_console_requested.emit
        )
        self.discord_tab = DiscordTab(self)

        self._tab_widgets = [
            self.profile_tab,
            self.combat_tab,
            self.spawning_tab,
            self.developer_tab,
            self.discord_tab,
        ]

        self.tabs.addTab(wrap_tab_in_scroll(self.profile_tab), "Profile")
        self.tabs.addTab(wrap_tab_in_scroll(self.combat_tab), "Combat and Visuals")
        self.tabs.addTab(wrap_tab_in_scroll(self.spawning_tab), "Spawning")
        self.tabs.addTab(wrap_tab_in_scroll(self.developer_tab), "Developer")
        self.tabs.addTab(wrap_tab_in_scroll(self.discord_tab), get_discord_icon(), "Discord")

        for tab in self._tab_widgets:
            tab.values_changed.connect(self._on_values_changed)

        content_layout.addWidget(self.tabs)

        # Bottom Buttons: Reset Defaults and Close
        btn_layout = QHBoxLayout()
        self.reset_btn = QPushButton("Reset Defaults")
        self.reset_btn.setToolTip("Restore all settings back to original defaults")
        self.reset_btn.clicked.connect(self._on_reset_defaults)

        self.close_btn = QPushButton("Close")
        self.close_btn.clicked.connect(self.close)

        btn_layout.addWidget(self.reset_btn)
        btn_layout.addStretch()
        btn_layout.addWidget(self.close_btn)
        content_layout.addLayout(btn_layout)

        main_layout.addWidget(content)

        # Resize grip at the bottom-right corner
        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )

    def adjust_size_for_content(self) -> None:
        """
        Dynamically computes required dimensions to display all content
        comfortably without clipping.
        """
        max_tab_w: int = 0
        max_tab_h: int = 0
        for i in range(self.tabs.count()):
            tab_widget: Optional[QWidget] = self.tabs.widget(i)
            if tab_widget is None:
                continue
            tab: QWidget = tab_widget
            inner: Optional[QWidget] = tab.widget() if isinstance(tab, QScrollArea) else tab

            if inner is None:
                continue
            hint: QSize = inner.sizeHint()
            max_tab_w = max(max_tab_w, hint.width())
            max_tab_h = max(max_tab_h, hint.height())

        #? Title bar (32) + Tabs header (~38) + Padding/Margins (~32) +
        #? Bottom buttons (~48) + Extra breathing room
        target_w: int = max(self.width(), 460, max_tab_w + 48)
        target_h: int = max(self.height(), 520, max_tab_h + 170)

        screen: Optional[QScreen] = QGuiApplication.primaryScreen()
        if screen is not None:
            avail_geom: QRect = screen.availableGeometry()
            target_w = min(target_w, int(avail_geom.width() * 0.9))
            target_h = min(target_h, int(avail_geom.height() * 0.9))

        if target_w != self.width() or target_h != self.height():
            self.resize(target_w, target_h)

        if hasattr(self, "grip"):
            self.grip.move(
                self.width() - self.grip.width(),
                self.height() - self.grip.height(),
            )

    def _center_window(self) -> None:
        """Centers the dialog window on the primary screen."""
        screen: Optional[QScreen] = QGuiApplication.primaryScreen()
        if screen is None:
            return
        screen_geom: QRect = screen.availableGeometry()
        window_geom: QRect = self.frameGeometry()
        window_geom.moveCenter(screen_geom.center())
        self.move(window_geom.topLeft())

    def closeEvent(self, event: QCloseEvent) -> None:
        """
        Disconnects external signals across tabs to prevent
        callbacks on deleted C++ objects.
        """
        for tab in self._tab_widgets:
            tab.cleanup()
        super().closeEvent(event)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )

    def set_tab(self, tab: SettingsTab) -> None:
        """Set directly the current tab to display."""
        self.tabs.setCurrentIndex(tab)

    def _load_current_values(self) -> None:
        self._is_loading = True
        settings: AppSettings = self.settings_manager.settings
        for tab in self._tab_widgets:
            tab.load_values(settings)
        self._is_loading = False

    def _on_values_changed(self) -> None:
        if self._is_loading:
            return

        merged: dict[str, Any] = {}
        for tab in self._tab_widgets:
            merged.update(tab.collect_values())

        self.settings_manager.update_settings(**merged)
        DiscordRPCManager.get().sync_with_settings()

    def _on_reset_defaults(self) -> None:
        self._is_loading = True
        self.settings_manager.reset_to_defaults()
        self._load_current_values()
        self._is_loading = False
        DiscordRPCManager.get().sync_with_settings()
        QMessageBox.information(
            self, "Settings Reset",
            "All application settings restored to defaults."
        )
