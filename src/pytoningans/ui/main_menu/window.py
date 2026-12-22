from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from PySide6.QtWidgets import QWidget, QVBoxLayout, QFrame, QHBoxLayout
from PySide6.QtCore import Qt, QTimer

from ..mod_manager_hub import ModManagerHub
from ..mod_browser import ModBrowserDialog
from ..mod_settings_dialog import ModSettingsDialog
from ..developer_console import DeveloperConsoleDialog
from ..notifications import NotificationIndicatorWidget, NotificationsDialog
from ..settings_dialog import SettingsDialog
from ..title_bar import CustomTitleBar
from ..mod_editor.components import CustomSizeGrip

from .spawn_panel import SpawnPanel
from .live_controls_panel import LiveControlsPanel
from .system_controls_panel import SystemControlsPanel

from ...utils import get_main_icon

if TYPE_CHECKING:
    from PySide6.QtCore import QSize
    from PySide6.QtGui import (
        QCloseEvent,
        QHideEvent,
        QKeyEvent,
        QResizeEvent,
        QShowEvent,
    )
    from ...core.entity_manager import EntityManager


class MainMenu(QWidget):
    """The central control panel window for PyToNingans, assembling modular control panels."""

    def __init__(self, manager: EntityManager) -> None:
        super().__init__(
            windowTitle="Control Panel", windowIcon=get_main_icon()
        )
        self.manager: EntityManager = manager
        self.hub_window: Optional[ModManagerHub] = None
        self.browser_dialog: Optional[ModBrowserDialog] = None
        self.mod_settings_dialog: Optional[ModSettingsDialog] = None
        self.settings_dialog: Optional[SettingsDialog] = None
        self.console_dialog: Optional[DeveloperConsoleDialog] = None
        self.notifications_dialog: Optional[NotificationsDialog] = None
        self._setup_ui()

    def _create_vertical_separator(self) -> QFrame:
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.VLine)
        sep.setObjectName("MenuSeparatorV")
        return sep

    def _setup_ui(self) -> None:
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)

        main_layout: QVBoxLayout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0); main_layout.setSpacing(0)

        self.title_bar: CustomTitleBar = CustomTitleBar(self, "Control Panel")
        self.notification_indicator = NotificationIndicatorWidget(self.title_bar)
        self.notification_indicator.clicked.connect(self.open_notifications)
        self.title_bar.add_action_widget(self.notification_indicator)
        main_layout.addWidget(self.title_bar)

        content_widget = QWidget()
        content_layout = QHBoxLayout(content_widget)
        content_layout.setContentsMargins(14, 12, 14, 14); content_layout.setSpacing(14)

        # Left Pane: Spawning and Interactive Placement
        self.spawn_panel = SpawnPanel(self.manager, self)
        self.spawn_panel.size_change_requested.connect(self._adjust_size_if_needed)
        content_layout.addWidget(self.spawn_panel, stretch=1)

        # Vertical Separator Divider
        content_layout.addWidget(self._create_vertical_separator())

        # Right Pane: Live Controls, Global Actions, Management and Settings
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(0, 0, 0, 0); right_layout.setSpacing(8)

        self.live_controls_panel = LiveControlsPanel(self.manager, right_widget)
        right_layout.addWidget(self.live_controls_panel)

        self.system_controls_panel = SystemControlsPanel(right_widget)
        self.system_controls_panel.open_browser_requested.connect(self.open_browser)
        self.system_controls_panel.open_hub_requested.connect(self._open_hub)
        self.system_controls_panel.open_mod_settings_requested.connect(self.open_mod_settings)
        self.system_controls_panel.open_settings_requested.connect(self.open_settings)
        self.system_controls_panel.open_console_requested.connect(self.open_console)
        right_layout.addWidget(self.system_controls_panel)

        right_layout.addStretch()
        content_layout.addWidget(right_widget, stretch=1)

        main_layout.addWidget(content_widget)

        self.grip = CustomSizeGrip(self); self.grip.setFixedSize(16, 16)

        # Dynamic layout sizing
        self.setMinimumSize(self.minimumSizeHint())
        self.resize(self.sizeHint())

        self.stats_timer = QTimer(self)
        self.stats_timer.timeout.connect(self.live_controls_panel.update_stats)
        if self.isVisible():
            self.stats_timer.start(500)

    def _adjust_size_if_needed(self) -> None:
        """Dynamically adjusts window size if content constraints exceed current dimensions."""
        hint: QSize = self.sizeHint()
        min_hint: QSize = self.minimumSizeHint()
        target_w: int = max(self.width(), hint.width(), min_hint.width())
        target_h: int = max(self.height(), hint.height(), min_hint.height())
        if target_w != self.width() or target_h != self.height():
            self.resize(target_w, target_h)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape and self.manager.spawning_system.is_active:
            self.manager.spawning_system.cancel_all()
            event.accept()
            return
        super().keyPressEvent(event)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.live_controls_panel.update_stats()
        if not self.stats_timer.isActive():
            self.stats_timer.start(500)

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self.stats_timer.stop()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height()
        )

    def _open_hub(self) -> None:
        if self.hub_window is None or not self.hub_window.isVisible():
            self.hub_window = ModManagerHub(self)
            self.hub_window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            self.hub_window.destroyed.connect(self._on_hub_destroyed)
            self.hub_window.mods_updated.connect(
                lambda: self.spawn_panel.refresh_spawn_list(force_refresh=False)
            )
            self.hub_window.show()
        else:
            self.hub_window.activateWindow()

    def _on_hub_destroyed(self) -> None:
        self.hub_window = None

    def open_mod_settings(self) -> None:
        if self.mod_settings_dialog is None or not self.mod_settings_dialog.isVisible():
            self.mod_settings_dialog = ModSettingsDialog(self.manager, self)
            self.mod_settings_dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            self.mod_settings_dialog.destroyed.connect(self._on_mod_settings_destroyed)
            self.mod_settings_dialog.show()
        else:
            self.mod_settings_dialog.refresh_panels()
            self.mod_settings_dialog.activateWindow()

    def _on_mod_settings_destroyed(self) -> None:
        self.mod_settings_dialog = None

    def open_settings(self) -> None:
        if self.settings_dialog is None or not self.settings_dialog.isVisible():
            self.settings_dialog = SettingsDialog(self)
            self.settings_dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            self.settings_dialog.open_console_requested.connect(self.open_console)
            self.settings_dialog.destroyed.connect(self._on_settings_destroyed)
            self.settings_dialog.show()
        else:
            self.settings_dialog.activateWindow()

    def _on_settings_destroyed(self) -> None:
        self.settings_dialog = None

    def open_browser(self) -> None:
        if self.browser_dialog is None or not self.browser_dialog.isVisible():
            self.browser_dialog = ModBrowserDialog(self.manager.mod_manager, main_menu=self)
            self.browser_dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            self.browser_dialog.destroyed.connect(self._on_browser_destroyed)
            self.browser_dialog.mods_updated.connect(
                lambda: self.spawn_panel.refresh_spawn_list(force_refresh=False)
            )
            self.browser_dialog.show()
        else:
            self.browser_dialog.activateWindow()

    def _on_browser_destroyed(self) -> None:
        self.browser_dialog = None

    def open_console(self) -> None:
        if self.console_dialog is None or not self.console_dialog.isVisible():
            self.console_dialog = DeveloperConsoleDialog(self.manager, self)
            self.console_dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            self.console_dialog.destroyed.connect(self._on_console_destroyed)
            self.console_dialog.show()
        else:
            self.console_dialog.activateWindow()

    def open_notifications(self) -> None:
        self.notification_indicator.mark_all_read()
        if self.notifications_dialog is None or not self.notifications_dialog.isVisible():
            self.notifications_dialog = NotificationsDialog(
                self,
                on_mark_read=self.notification_indicator.mark_all_read,
            )
            self.notifications_dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            self.notifications_dialog.destroyed.connect(self._on_notifications_destroyed)
            self.notifications_dialog.show()
        else:
            self.notifications_dialog.activateWindow()

    def _on_notifications_destroyed(self) -> None:
        self.notifications_dialog = None

    def closeEvent(self, event: QCloseEvent) -> None:
        self.notification_indicator.cleanup()
        super().closeEvent(event)

    def _on_console_destroyed(self) -> None:
        self.console_dialog = None
