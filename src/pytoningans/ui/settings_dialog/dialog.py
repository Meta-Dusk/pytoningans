"""
PyToNingans - Application Settings Dialog
=========================================
Orchestrates modular category tabs for Creator Profile, Combat and Visuals,
Spawning, Developer Tools, and Discord Rich Presence with a fixed comfortable
initial size, per-tab scrolling, lazy tab materialization, and a custom resize grip.
"""
from __future__ import annotations

from enum import IntEnum, unique
from typing import TYPE_CHECKING, Any, Optional, cast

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
from ...utils import get_discord_icon
from ..hints import set_window_help_topic
from ..mod_editor.components import CustomSizeGrip
from ..theme import UiIcon, apply_button_icon
from ..title_bar import CustomTitleBar
from ..tutorial import TourId, TutorialManager, create_titlebar_tour_button
from .helpers import create_empty_tab_scroll
from .tabs.base_tab import BaseSettingsTab
from .tabs.profile_tab import ProfileTab

if TYPE_CHECKING:
    from PySide6.QtCore import QRect, QSize
    from PySide6.QtGui import QCloseEvent, QHideEvent, QResizeEvent, QScreen, QShowEvent
    from ...core.settings import AppSettings
    from .tabs.audio_tab import AudioTab
    from .tabs.combat_tab import CombatTab
    from .tabs.developer_tab import DeveloperTab
    from .tabs.discord_tab import DiscordTab
    from .tabs.graphics_tab import GraphicsTab
    from .tabs.keybinds_tab import KeybindsTab
    from .tabs.updates_tab import UpdatesTab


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
    Uses a fixed initial size with per-tab scrolling, lazy tab materialization,
    and a custom resize grip.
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
        self._tabs_by_id: dict[SettingsTab, BaseSettingsTab] = {}
        self._tab_scrolls: dict[SettingsTab, QScrollArea] = {}
        self._setup_ui()
        if not defer_initial_load:
            self._load_current_values()
            self._apply_initial_size()
            self._center_window()
            self._is_loading = False

    @property
    def _tab_widgets(self) -> list[BaseSettingsTab]:
        """Returns all currently materialized tab widgets in enum order."""
        return [
            self._tabs_by_id[tid]
            for tid in SettingsTab
            if tid in self._tabs_by_id
        ]

    @property
    def profile_tab(self) -> ProfileTab:
        return cast("ProfileTab", self.ensure_tab_loaded(SettingsTab.CreatorProfile))

    @property
    def combat_tab(self) -> CombatTab:
        return cast("CombatTab", self.ensure_tab_loaded(SettingsTab.Combat))

    @property
    def graphics_tab(self) -> GraphicsTab:
        return cast("GraphicsTab", self.ensure_tab_loaded(SettingsTab.Graphics))

    @property
    def audio_tab(self) -> AudioTab:
        return cast("AudioTab", self.ensure_tab_loaded(SettingsTab.Audio))

    @property
    def keybinds_tab(self) -> KeybindsTab:
        return cast("KeybindsTab", self.ensure_tab_loaded(SettingsTab.Keybinds))

    @property
    def developer_tab(self) -> DeveloperTab:
        return cast(
            "DeveloperTab", self.ensure_tab_loaded(SettingsTab.DeveloperAndDebugging)
        )

    @property
    def discord_tab(self) -> DiscordTab:
        return cast("DiscordTab", self.ensure_tab_loaded(SettingsTab.Discord))

    @property
    def updates_tab(self) -> UpdatesTab:
        return cast("UpdatesTab", self.ensure_tab_loaded(SettingsTab.Updates))

    def is_tab_loaded(self, tab_id: SettingsTab | int) -> bool:
        """Returns True if the given tab's widget tree has been materialized."""
        return SettingsTab(int(tab_id)) in self._tabs_by_id

    def _create_tab_widget(
        self, tab_id: SettingsTab, parent: QWidget
    ) -> BaseSettingsTab:
        if tab_id == SettingsTab.CreatorProfile:
            return ProfileTab(parent)
        if tab_id == SettingsTab.Combat:
            from .tabs.combat_tab import CombatTab

            return CombatTab(parent)
        if tab_id == SettingsTab.Graphics:
            from .tabs.graphics_tab import GraphicsTab

            return GraphicsTab(parent)
        if tab_id == SettingsTab.Audio:
            from .tabs.audio_tab import AudioTab

            return AudioTab(parent)
        if tab_id == SettingsTab.Keybinds:
            from .tabs.keybinds_tab import KeybindsTab

            return KeybindsTab(parent)
        if tab_id == SettingsTab.DeveloperAndDebugging:
            from .tabs.developer_tab import DeveloperTab

            dev_tab = DeveloperTab(parent)
            dev_tab.open_console_requested.connect(self.open_console_requested.emit)
            return dev_tab
        if tab_id == SettingsTab.Discord:
            from .tabs.discord_tab import DiscordTab

            return DiscordTab(parent)
        from .tabs.updates_tab import UpdatesTab

        upd_tab = UpdatesTab(parent)
        upd_tab.check_updates_requested.connect(self.check_updates_requested.emit)
        return upd_tab

    def ensure_tab_loaded(self, tab_id: SettingsTab | int) -> BaseSettingsTab:
        """Lazily constructs, attaches, and populates `tab_id` on first access."""
        tid: SettingsTab = SettingsTab(int(tab_id))
        existing: Optional[BaseSettingsTab] = self._tabs_by_id.get(tid)
        if existing is not None:
            return existing

        scroll: QScrollArea = self._tab_scrolls[tid]
        tab: BaseSettingsTab = self._create_tab_widget(tid, scroll.viewport())
        tab.setObjectName("SettingsTabContent")
        scroll.setWidget(tab)
        tab.values_changed.connect(self._on_values_changed)
        self._tabs_by_id[tid] = tab

        if not self._is_loading:
            prev_loading: bool = self._is_loading
            self._is_loading = True
            try:
                tab.load_values(self.settings_manager.settings)
                if tid == SettingsTab.Audio:
                    cast("AudioTab", tab).refresh_audio_cache_label()
            finally:
                self._is_loading = prev_loading
        return tab

    def refresh_materialized_tabs(self) -> None:
        """Refreshes dynamic labels on already-materialized tabs without forcing loads."""
        audio = self._tabs_by_id.get(SettingsTab.Audio)
        if audio is not None:
            cast("AudioTab", audio).refresh_audio_cache_label()
        developer = self._tabs_by_id.get(SettingsTab.DeveloperAndDebugging)
        if developer is not None:
            cast("DeveloperTab", developer).refresh_storage_labels()

    def finish_initial_load(self) -> None:
        """Completes deferred value loading, sizing, and centering."""
        self._load_current_values()
        self.refresh_materialized_tabs()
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

        content = QWidget(self)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(16, 14, 16, 14)
        content_layout.setSpacing(10)
        main_layout.addWidget(content)

        self.tabs = QTabWidget(content)
        content_layout.addWidget(self.tabs)

        tab_specs: tuple[tuple[SettingsTab, str, bool], ...] = (
            (SettingsTab.CreatorProfile, "Profile", False),
            (SettingsTab.Combat, "Combat", False),
            (SettingsTab.Graphics, "Graphics", False),
            (SettingsTab.Audio, "Audio", False),
            (SettingsTab.Keybinds, "Keybinds", False),
            (SettingsTab.DeveloperAndDebugging, "Developer", False),
            (SettingsTab.Discord, "Discord", True),
            (SettingsTab.Updates, "Updates", False),
        )
        for tid, label, use_discord_icon in tab_specs:
            scroll: QScrollArea = create_empty_tab_scroll(self.tabs)
            self._tab_scrolls[tid] = scroll
            if use_discord_icon:
                self.tabs.addTab(scroll, get_discord_icon(), label)
            else:
                self.tabs.addTab(scroll, label)

        # Materialize only the initial Profile tab upfront; others load on demand.
        self.ensure_tab_loaded(SettingsTab.CreatorProfile)
        self.tabs.currentChanged.connect(self._on_tab_changed)

        # Bottom Buttons: Reset Defaults and Close
        btn_layout = QHBoxLayout()
        self.reset_btn = QPushButton("Reset Defaults", content)
        self.reset_btn.setToolTip("Restore all settings back to original defaults")
        self.reset_btn.clicked.connect(self._on_reset_defaults)

        self.tutorials_btn = QPushButton("Interactive Tours", content)
        self.tutorials_btn.setToolTip(
            "Launch guided interactive tours for PyToNingans windows"
        )
        apply_button_icon(self.tutorials_btn, UiIcon.COMPASS, size=13)
        self.tutorials_btn.clicked.connect(self._show_tours_menu)

        self.close_btn = QPushButton("Close", content)
        self.close_btn.clicked.connect(self.close)

        btn_layout.addWidget(self.reset_btn)
        btn_layout.addWidget(self.tutorials_btn)
        btn_layout.addStretch()
        btn_layout.addWidget(self.close_btn)
        content_layout.addLayout(btn_layout)

        # Resize grip at the bottom-right corner
        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )

    def _on_tab_changed(self, index: int) -> None:
        if index < 0 or index >= len(SettingsTab):
            return
        tid: SettingsTab = SettingsTab(index)
        already_loaded: bool = tid in self._tabs_by_id
        tab: BaseSettingsTab = self.ensure_tab_loaded(tid)
        if already_loaded:
            if tid == SettingsTab.Audio:
                cast("AudioTab", tab).refresh_audio_cache_label()
            elif tid == SettingsTab.DeveloperAndDebugging:
                cast("DeveloperTab", tab).refresh_storage_labels()
        if self.isVisible():
            DiscordRPCManager.get().push_context(
                "settings_dialog",
                details="Application Settings",
                state=f"Configuring {self.tabs.tabText(index)}",
                widget=self,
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
        self.refresh_materialized_tabs()
        DiscordRPCManager.get().push_context(
            "settings_dialog",
            details="Application Settings",
            state=f"Configuring {self.tabs.tabText(self.tabs.currentIndex())}",
            widget=self,
        )

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        DiscordRPCManager.get().push_context(
            "settings_dialog",
            details="Application Settings",
            state=f"Configuring {self.tabs.tabText(self.tabs.currentIndex())}",
            widget=self,
        )

    def hideEvent(self, event: QHideEvent) -> None:
        DiscordRPCManager.get().pop_context("settings_dialog")
        super().hideEvent(event)

    def _cleanup_tabs(self) -> None:
        if self._cleaned_up: return
        self._cleaned_up = True
        for tab in self._tabs_by_id.values():
            tab.cleanup()

    def force_close(self) -> None:
        """Performs permanent shutdown and signal cleanup."""
        self._force_close = True
        self._cleanup_tabs()
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        """Hides when cached; disconnects external signals on permanent close."""
        DiscordRPCManager.get().pop_context("settings_dialog")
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

    def set_tab(self, tab: SettingsTab | int) -> None:
        """Set directly the current tab to display, materializing it on demand."""
        tid: SettingsTab = SettingsTab(int(tab))
        self.ensure_tab_loaded(tid)
        self.tabs.setCurrentIndex(int(tid))

    def _load_current_values(self) -> None:
        self._is_loading = True
        settings: AppSettings = self.settings_manager.settings
        for tab in self._tabs_by_id.values():
            tab.load_values(settings)
        self._is_loading = False

    def _on_values_changed(self) -> None:
        if self._is_loading:
            return

        merged: dict[str, Any] = {}
        for tab in self._tabs_by_id.values():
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
