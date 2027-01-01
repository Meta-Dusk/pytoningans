"""
PyToNingans - Application Settings Dialog
=========================================
Orchestrates modular category tabs for Creator Profile, Combat and Visuals,
Spawning, Developer Tools, and Discord Rich Presence with a fixed comfortable
initial size, per-tab scrolling, and a custom resize grip.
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
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ...core.discord_rpc import DiscordRPCManager
from ...core.settings import SettingsManager
from ..hints import set_window_help_topic
from ..mod_editor.components import CustomSizeGrip
from ..theme import UiIcon, apply_button_icon
from ..title_bar import CustomTitleBar
from ..tutorial import TourId, TutorialManager, create_titlebar_tour_button
from ...utils import get_discord_icon
from .helpers import wrap_tab_in_scroll
from .tabs import (
    AudioTab,
    BaseSettingsTab,
    CombatTab,
    DeveloperTab,
    DiscordTab,
    GraphicsTab,
    KeybindsTab,
    ProfileTab,
    UpdatesTab,
)

if TYPE_CHECKING:
    from PySide6.QtCore import QRect, QSize
    from PySide6.QtGui import QCloseEvent, QResizeEvent, QScreen
    from ...core.settings import AppSettings


@unique
class SettingsTab(IntEnum):
    CreatorProfile = 0
    Combat = 1
    Graphics = 2
    Audio = 3
    Keybinds = 4
    DeveloperAndDebugging = 5
    Discord = 6
    Updates = 7


class SettingsDialog(QDialog):
    """
    Central settings dialog allowing users to customize:
    - Creator profile and cloud/OAuth accounts
    - Real-time combat visual feedback and indicators
    - Optional audio engine, UI click sounds, mixer, and system chimes
    - Developer / debug mode and offline catalog fixtures
    - Optional Discord Rich Presence
    - Offline-first GitHub Releases update checks
    Uses a fixed initial size with per-tab scrolling and a custom resize grip.
    """

    open_console_requested = Signal()
    check_updates_requested = Signal()

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        defer_initial_load: bool = False,
    ) -> None:
        super().__init__(parent)
        self.settings_manager: SettingsManager = SettingsManager.get()
        self._is_loading: bool = True
        self._force_close: bool = False
        self._cleaned_up: bool = False
        self._tab_widgets: list[BaseSettingsTab] = []
        self._setup_ui()
        if not defer_initial_load:
            self._load_current_values()
            self._apply_initial_size()
            self._center_window()
            self._is_loading = False

    def finish_initial_load(self) -> None:
        """Completes deferred value loading, storage refreshes, sizing, and centering."""
        self._load_current_values()
        self.audio_tab.refresh_audio_cache_label()
        self.developer_tab.refresh_storage_labels()
        self._apply_initial_size()
        self._center_window()
        self._is_loading = False

    def _setup_ui(self) -> None:
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setMinimumSize(480, 440)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.title_bar = CustomTitleBar(
            self, "Application Settings", can_minimize=False, can_maximize=True
        )
        self.title_bar.add_action_widget(
            create_titlebar_tour_button(self, TourId.SETTINGS)
        )
        set_window_help_topic(self, "builtin:physics_limits")
        main_layout.addWidget(self.title_bar)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(16, 14, 16, 14)
        content_layout.setSpacing(10)

        self.tabs = QTabWidget()

        self.profile_tab = ProfileTab(self)
        self.combat_tab = CombatTab(self)
        self.graphics_tab = GraphicsTab(self)
        self.audio_tab = AudioTab(self)
        self.keybinds_tab = KeybindsTab(self)
        self.developer_tab = DeveloperTab(self)
        self.developer_tab.open_console_requested.connect(
            self.open_console_requested.emit
        )
        self.discord_tab = DiscordTab(self)
        self.updates_tab = UpdatesTab(self)
        self.updates_tab.check_updates_requested.connect(
            self.check_updates_requested.emit
        )

        self._tab_widgets = [
            self.profile_tab,
            self.combat_tab,
            self.graphics_tab,
            self.audio_tab,
            self.keybinds_tab,
            self.developer_tab,
            self.discord_tab,
            self.updates_tab,
        ]

        self.tabs.addTab(wrap_tab_in_scroll(self.profile_tab), "Profile")
        self.tabs.addTab(wrap_tab_in_scroll(self.combat_tab), "Combat")
        self.tabs.addTab(wrap_tab_in_scroll(self.graphics_tab), "Graphics")
        self.tabs.addTab(wrap_tab_in_scroll(self.audio_tab), "Audio")
        self.tabs.addTab(wrap_tab_in_scroll(self.keybinds_tab), "Keybinds")
        self.tabs.addTab(wrap_tab_in_scroll(self.developer_tab), "Developer")
        self.tabs.addTab(wrap_tab_in_scroll(self.discord_tab), get_discord_icon(), "Discord")
        self.tabs.addTab(wrap_tab_in_scroll(self.updates_tab), "Updates")

        for tab in self._tab_widgets:
            tab.values_changed.connect(self._on_values_changed)

        content_layout.addWidget(self.tabs)

        # Bottom Buttons: Reset Defaults and Close
        btn_layout = QHBoxLayout()
        self.reset_btn = QPushButton("Reset Defaults")
        self.reset_btn.setToolTip("Restore all settings back to original defaults")
        self.reset_btn.clicked.connect(self._on_reset_defaults)

        self.tutorials_btn = QPushButton("Interactive Tours")
        self.tutorials_btn.setToolTip(
            "Launch guided interactive tours for PyToNingans windows"
        )
        apply_button_icon(self.tutorials_btn, UiIcon.COMPASS, size=13)
        self.tutorials_btn.clicked.connect(self._show_tours_menu)

        self.close_btn = QPushButton("Close")
        self.close_btn.clicked.connect(self.close)

        btn_layout.addWidget(self.reset_btn)
        btn_layout.addWidget(self.tutorials_btn)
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

    def _apply_initial_size(self) -> None:
        """
        Sizes the dialog once on open to match the Profile tab's natural
        dimensions so taller tabs (Graphics, Developer) scroll cleanly inside
        their QScrollArea. Switching tabs never resizes the dialog.
        """
        profile_hint: QSize = self.profile_tab.sizeHint()
        tab_bar_w: int = self.tabs.tabBar().sizeHint().width()
        target_w: int = max(760, tab_bar_w + 56, profile_hint.width() + 72)
        target_h: int = max(560, profile_hint.height() + 150)

        screen: Optional[QScreen] = QGuiApplication.primaryScreen()
        if screen is not None:
            avail_geom: QRect = screen.availableGeometry()
            target_w = min(target_w, int(avail_geom.width() * 0.85))
            target_h = min(target_h, int(avail_geom.height() * 0.82))

        self.setMinimumSize(min(target_w, 680), 440)
        self.resize(target_w, target_h)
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

    def prepare_for_show(self) -> None:
        """Reloads settings state before re-showing the cached dialog."""
        self._load_current_values()
        self.audio_tab.refresh_audio_cache_label()

    def _cleanup_tabs(self) -> None:
        if self._cleaned_up: return
        self._cleaned_up = True
        for tab in self._tab_widgets:
            tab.cleanup()

    def force_close(self) -> None:
        """Performs permanent shutdown and signal cleanup."""
        self._force_close = True
        self._cleanup_tabs()
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        """Hides when cached; disconnects external signals on permanent close."""
        if not self._force_close:
            self.hide()
            event.ignore()
            return
        self._cleanup_tabs()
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

    def _show_tours_menu(self) -> None:
        menu = TutorialManager.get().build_tours_menu(
            self.tutorials_btn,
            current_tour_id=TourId.SETTINGS,
            current_window=self,
        )
        menu.exec(
            self.tutorials_btn.mapToGlobal(self.tutorials_btn.rect().topLeft())
        )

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
