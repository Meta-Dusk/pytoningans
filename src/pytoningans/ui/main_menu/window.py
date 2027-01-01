from __future__ import annotations

import weakref
from typing import Any, Optional, TYPE_CHECKING

from PySide6.QtCore import QMetaObject, QObject, Qt, QTimer
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ...core.keybinds import KeybindAction, KeybindManager
from ...core.settings import SettingsManager
from ...core.updater import UpdateCheckResult
from ...utils import get_main_icon
from ..hints import HintManager, set_window_help_topic
from ..mod_editor.components import CustomSizeGrip
from ..notifications import NotificationIndicatorWidget
from ..theme import UiIcon, apply_button_icon, get_themed_pixmap
from ..title_bar import CustomTitleBar
from ..tutorial import TourId, TutorialManager, create_titlebar_tour_button
from ..ui_sounds import mark_silent_click
from .controls_mixin import _MainMenuControlsMixin
from .dialogs_mixin import PreloadProgressCallback, _MainMenuDialogsMixin
from .live_controls_panel import LiveControlsPanel
from .spawn_panel import SpawnPanel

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
    from ..developer_console import DeveloperConsoleDialog
    from ..help_dialog import HelpDialog
    from ..mod_browser import ModBrowserDialog
    from ..mod_manager_hub import ModManagerHub
    from ..mod_settings_dialog import ModSettingsDialog
    from ..notifications import NotificationsDialog
    from ..settings_dialog import SettingsDialog
    from ..updater import AppUpdateDialog, UpdateCheckWorker

__all__ = ["MainMenu", "PreloadProgressCallback"]


class MainMenu(_MainMenuDialogsMixin, _MainMenuControlsMixin, QWidget):
    """Compact Control Panel with Spawn view, Live summary strip, and Menu dropdown."""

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
        self.update_dialog: Optional[AppUpdateDialog] = None
        self.help_dialog: Optional[HelpDialog] = None
        self._latest_update_result: Optional[UpdateCheckResult] = None
        self._update_check_worker: Optional[UpdateCheckWorker] = None
        self._preload_queue: list[tuple[str, Any]] = []
        self._preload_timer: Optional[QTimer] = None
        self._preload_cancelled: bool = False
        self._preload_started: bool = False
        self._setup_ui()

    def _setup_ui(self) -> None:
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.title_bar: CustomTitleBar = CustomTitleBar(self, "Control Panel")
        self.menu_btn = QPushButton("Menu", self.title_bar)
        self.menu_btn.setObjectName("TitleBarMenuBtn")
        self.menu_btn.setFixedHeight(26)
        self.menu_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.menu_btn.setToolTip("Open tools, settings, theme, and shutdown menu")
        apply_button_icon(self.menu_btn, UiIcon.ARROW_DOWN, size=10)
        self.menu_btn.clicked.connect(self._show_tools_menu)
        self.title_bar.add_action_widget(self.menu_btn)

        self.notification_indicator = NotificationIndicatorWidget(self.title_bar)
        self.notification_indicator.clicked.connect(self.open_notifications)
        self.title_bar.add_action_widget(self.notification_indicator)
        self.title_bar.add_action_widget(
            create_titlebar_tour_button(self, TourId.CONTROL_PANEL)
        )
        main_layout.addWidget(self.title_bar)

        content_widget = QWidget(self)
        content_layout = QVBoxLayout(content_widget)
        content_layout.setContentsMargins(10, 8, 10, 10)
        content_layout.setSpacing(8)

        # Compact always-visible live summary strip
        summary_frame = QFrame(content_widget)
        summary_frame.setObjectName("ActionRow")
        summary_layout = QHBoxLayout(summary_frame)
        summary_layout.setContentsMargins(8, 4, 6, 4)
        summary_layout.setSpacing(10)

        self.strip_alive_lbl = QLabel("Alive: 0")
        self.strip_alive_lbl.setObjectName("StatAliveLabel")
        self.strip_dead_lbl = QLabel("Dead: 0")
        self.strip_dead_lbl.setObjectName("StatDeadLabel")
        self.strip_struct_lbl = QLabel("Structs: 0")
        self.strip_struct_lbl.setObjectName("StatStructLabel")
        self.strip_item_lbl = QLabel("Items: 0")
        self.strip_item_lbl.setObjectName("StatItemLabel")

        summary_layout.addWidget(self.strip_alive_lbl)
        summary_layout.addWidget(self.strip_dead_lbl)
        summary_layout.addWidget(self.strip_struct_lbl)
        summary_layout.addWidget(self.strip_item_lbl)
        summary_layout.addStretch()

        self.strip_mute_btn = QPushButton("", summary_frame)
        self.strip_mute_btn.setObjectName("RowBtn")
        self.strip_mute_btn.setFixedSize(26, 22)
        self.strip_mute_btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.strip_mute_btn.customContextMenuRequested.connect(
            self._show_mute_context_menu
        )
        mark_silent_click(self.strip_mute_btn)
        self.strip_mute_btn.clicked.connect(self._on_strip_toggle_mute)
        summary_layout.addWidget(self.strip_mute_btn)

        self.strip_pause_btn = QPushButton("", summary_frame)
        self.strip_pause_btn.setObjectName("RowBtn")
        self.strip_pause_btn.setFixedSize(26, 22)
        self.strip_pause_btn.setToolTip("Pause or resume simulation")
        apply_button_icon(self.strip_pause_btn, UiIcon.PAUSE, size=11)
        self.strip_pause_btn.clicked.connect(self._on_strip_toggle_pause)
        summary_layout.addWidget(self.strip_pause_btn)
        content_layout.addWidget(summary_frame)

        # Hidden-by-default update notification banner
        self.update_banner = QFrame(content_widget)
        self.update_banner.setObjectName("SecurityInfo")
        banner_layout = QHBoxLayout(self.update_banner)
        banner_layout.setContentsMargins(8, 5, 6, 5)
        banner_layout.setSpacing(6)

        upd_icon_lbl = QLabel(self.update_banner)
        upd_icon_lbl.setPixmap(
            get_themed_pixmap(UiIcon.UPDATE, size=14, color="#60a5fa")
        )
        upd_icon_lbl.setStyleSheet("background: transparent; border: none;")
        banner_layout.addWidget(upd_icon_lbl)

        self.update_banner_lbl = QLabel("Update available", self.update_banner)
        self.update_banner_lbl.setObjectName("StatusTitle")
        banner_layout.addWidget(self.update_banner_lbl, stretch=1)

        view_upd_btn = QPushButton("View Update", self.update_banner)
        view_upd_btn.setObjectName("RowBtn")
        view_upd_btn.clicked.connect(
            lambda: self.open_update_dialog(
                self._latest_update_result, auto_check=False
            )
        )
        banner_layout.addWidget(view_upd_btn)

        dismiss_upd_btn = QPushButton("", self.update_banner)
        dismiss_upd_btn.setObjectName("RowBtn")
        dismiss_upd_btn.setFixedSize(24, 22)
        dismiss_upd_btn.setToolTip("Dismiss banner for this session")
        apply_button_icon(dismiss_upd_btn, UiIcon.CROSS, size=10)
        dismiss_upd_btn.clicked.connect(self._hide_update_banner)
        banner_layout.addWidget(dismiss_upd_btn)

        self.update_banner.setVisible(False)
        content_layout.addWidget(self.update_banner)

        # Compact 2-tab body: Spawn (default) and Live Controls
        self.tabs = QTabWidget(content_widget)

        spawn_page = QWidget(self.tabs)
        spawn_layout = QVBoxLayout(spawn_page)
        spawn_layout.setContentsMargins(8, 8, 8, 8)
        spawn_layout.setSpacing(6)
        self.spawn_panel = SpawnPanel(self.manager, spawn_page)
        self.spawn_panel.size_change_requested.connect(self._adjust_size_if_needed)
        spawn_layout.addWidget(self.spawn_panel)
        spawn_layout.addStretch()

        live_scroll = QScrollArea(self.tabs)
        live_scroll.setWidgetResizable(True)
        live_scroll.setFrameShape(QFrame.Shape.NoFrame)
        live_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        live_scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
        )
        live_scroll.viewport().setAutoFillBackground(False)
        live_inner = QWidget(live_scroll)
        live_layout = QVBoxLayout(live_inner)
        live_layout.setContentsMargins(8, 8, 8, 8)
        live_layout.setSpacing(6)
        self.live_controls_panel = LiveControlsPanel(self.manager, live_inner)
        live_layout.addWidget(self.live_controls_panel)
        live_layout.addStretch()
        live_scroll.setWidget(live_inner)

        self.tabs.addTab(spawn_page, "Spawn")
        self._live_tab_idx: int = self.tabs.addTab(live_scroll, "Live Controls")
        content_layout.addWidget(self.tabs, stretch=1)

        main_layout.addWidget(content_widget, stretch=1)

        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)

        min_hint: QSize = self.minimumSizeHint()
        hint: QSize = self.sizeHint()
        self.setMinimumSize(
            max(500, min_hint.width()),
            max(440, min_hint.height()),
        )
        self.resize(
            max(510, hint.width()),
            max(480, hint.height(), min_hint.height()),
        )

        self.stats_timer = QTimer(self)
        self.stats_timer.timeout.connect(self._refresh_live_summary)
        if self.isVisible():
            self.stats_timer.start(500)
        self._mute_settings_conn: Optional[QMetaObject.Connection] = (
            SettingsManager.get().settings_changed.connect(self._on_main_settings_changed)
        )
        self._sync_mute_button()
        self._refresh_live_summary()
        set_window_help_topic(self, "builtin:quickstart")
        self._pause_shortcut = QShortcut(self)
        self._pause_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._pause_shortcut.activated.connect(self._on_strip_toggle_pause)
        self._mute_shortcut = QShortcut(self)
        self._mute_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._mute_shortcut.activated.connect(self._on_strip_toggle_mute)
        self._settings_shortcut = QShortcut(self)
        self._settings_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._settings_shortcut.activated.connect(lambda: self.open_settings())
        self._sync_keybind_shortcuts()
        self._register_global_helpers()

    def _sync_keybind_shortcuts(self) -> None:
        km: KeybindManager = KeybindManager.get()
        self._pause_shortcut.setKey(km.get_qkeysequence(KeybindAction.TOGGLE_PAUSE))
        self._mute_shortcut.setKey(km.get_qkeysequence(KeybindAction.TOGGLE_MUTE))
        self._settings_shortcut.setKey(km.get_qkeysequence(KeybindAction.OPEN_SETTINGS))

    def _register_global_helpers(self) -> None:
        menu_ref: weakref.ref[MainMenu] = weakref.ref(self)

        def _open_help(topic_id: Optional[str] = None) -> None:
            menu = menu_ref()
            if menu is not None:
                menu.open_help(topic_id)

        HintManager.get().set_help_opener(_open_help)

        tm: TutorialManager = TutorialManager.get()
        for tid in TourId:
            def _make_opener(tour_id: TourId):
                def _opener() -> Optional[QWidget]:
                    menu = menu_ref()
                    if menu is None:
                        return None
                    return menu._open_window_for_tour(tour_id)

                return _opener

            tm.register_window_opener(tid, _make_opener(tid))

    def _on_main_settings_changed(self) -> None:
        self._sync_mute_button()
        self._sync_keybind_shortcuts()
        if (
            SettingsManager.get().settings.preload_menus_on_startup and
            not self._preload_started and
            not self._preload_cancelled and
            self.isVisible()
        ):
            self.start_idle_menu_prewarming()

    def _adjust_size_if_needed(self) -> None:
        """Expands the window when dynamic banners (like Outdated warnings) appear."""
        hint: QSize = self.sizeHint()
        min_hint: QSize = self.minimumSizeHint()
        target_w: int = max(self.width(), hint.width(), min_hint.width())
        target_h: int = max(self.height(), hint.height(), min_hint.height())
        if target_w != self.width() or target_h != self.height():
            self.resize(target_w, target_h)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self.manager.spawning_system.is_active and (
            event.key() == Qt.Key.Key_Escape
            or KeybindManager.get().matches_key_event(
                KeybindAction.CANCEL_INTERACTIVE, event
            )
        ):
            self.manager.spawning_system.cancel_all()
            event.accept()
            return
        super().keyPressEvent(event)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._refresh_live_summary()
        if not self.stats_timer.isActive():
            self.stats_timer.start(500)

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self.stats_timer.stop()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )

    def closeEvent(self, event: QCloseEvent) -> None:
        self.cancel_idle_menu_prewarming()
        conn = self._mute_settings_conn
        if conn is not None:
            self._mute_settings_conn = None
            QObject.disconnect(conn)
        self.notification_indicator.cleanup()
        super().closeEvent(event)
