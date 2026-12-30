from __future__ import annotations

from typing import Callable, Optional, TYPE_CHECKING

from PySide6.QtCore import QMetaObject, QObject, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from ...core.audio import AudioManager
from ...core.logging import LogLevel, LogManager
from ...core.settings import SettingsManager
from ...core.updater import UpdateCheckResult, UpdateCheckStatus
from ...utils import get_main_icon, request_application_quit, track_worker
from ..developer_console import DeveloperConsoleDialog
from ..help_dialog import HelpDialog
from ..loading_screen import StartupLoadingScreen, run_with_loading
from ..mod_browser import ModBrowserDialog
from ..mod_editor.components import CustomSizeGrip
from ..mod_manager_hub import ModManagerHub
from ..mod_settings_dialog import ModSettingsDialog
from ..notifications import NotificationIndicatorWidget, NotificationsDialog
from ..settings_dialog import SettingsDialog, SettingsTab
from ..theme import (
    UiIcon,
    apply_button_icon,
    apply_theme,
    get_active_palette,
    get_active_theme_name,
    get_themed_icon,
    get_themed_pixmap,
)
from ..title_bar import CustomTitleBar
from ..ui_sounds import mark_silent_click
from ..updater import AppUpdateDialog, UpdateCheckWorker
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


type PreloadProgressCallback = Callable[[int, int, str], None]
type _PreloadStep = tuple[str, Callable[[], None]]

# TODO: Refactor the MainMenu to be more modular or have mixins!
class MainMenu(QWidget):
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
            SettingsManager.get().settings_changed.connect(self._sync_mute_button)
        )
        self._sync_mute_button()
        self._refresh_live_summary()
        self._help_shortcut = QShortcut(
            QKeySequence("F1"),
            self,
            self.open_help,
            context=Qt.ShortcutContext.WindowShortcut,
        )

    def _build_tools_menu(self) -> QMenu:
        menu = QMenu(self)
        browser_act = menu.addAction(
            get_themed_icon(UiIcon.CLOUD, size=16), "Mod Browser"
        )
        browser_act.triggered.connect(self.open_browser)

        hub_act = menu.addAction(
            get_themed_icon(UiIcon.PACK, size=16), "Manage Mods"
        )
        hub_act.triggered.connect(self._open_hub)

        mod_settings_act = menu.addAction(
            get_themed_icon(UiIcon.STAR, size=16), "Mod Settings"
        )
        mod_settings_act.triggered.connect(self.open_mod_settings)

        settings_act = menu.addAction(
            get_themed_icon(UiIcon.SETTINGS, size=16), "Settings"
        )
        settings_act.triggered.connect(self.open_settings)

        updates_act = menu.addAction(
            get_themed_icon(UiIcon.UPDATE, size=16), "Check for Updates"
        )
        updates_act.triggered.connect(lambda: self.open_update_dialog())

        help_act = menu.addAction(
            get_themed_icon(UiIcon.HELP, size=16), "Help and Docs"
        )
        help_act.triggered.connect(lambda: self.open_help())

        if SettingsManager.get().settings.enable_debug_mode:
            console_act = menu.addAction(
                get_themed_icon(UiIcon.FILE_CODE, size=16), "Developer Console"
            )
            console_act.triggered.connect(self.open_console)

        menu.addSeparator()
        is_dark = get_active_theme_name().lower() != "light"
        theme_label = "Switch to Light Mode" if is_dark else "Switch to Dark Mode"
        theme_icon = UiIcon.SUN if is_dark else UiIcon.MOON
        theme_act = menu.addAction(
            get_themed_icon(theme_icon, size=16), theme_label
        )
        theme_act.triggered.connect(self._toggle_theme)

        menu.addSeparator()
        quit_act = menu.addAction(
            get_themed_icon(
                UiIcon.POWER,
                size=16,
                color=get_active_palette().danger_icon,
            ),
            "Shutdown",
        )
        quit_act.triggered.connect(self.request_shutdown)
        return menu

    def _show_tools_menu(self) -> None:
        menu = self._build_tools_menu()
        menu.exec(self.menu_btn.mapToGlobal(self.menu_btn.rect().bottomLeft()))

    def _toggle_theme(self) -> None:
        next_theme = "light" if get_active_theme_name().lower() != "light" else "dark"
        apply_theme(next_theme)

    def _on_strip_toggle_pause(self) -> None:
        self.manager.toggle_pause()
        self._refresh_live_summary()

    def _on_strip_toggle_mute(self) -> None:
        sm = SettingsManager.get()
        sm.update_settings(audio_muted=not sm.settings.audio_muted)
        self._sync_mute_button()

    def _show_mute_context_menu(self, pos: object) -> None:
        menu = QMenu(self)
        cfg = SettingsManager.get().settings
        muted: bool = bool(cfg.audio_muted)
        mute_act = menu.addAction(
            get_themed_icon(
                UiIcon.VOLUME_ON if muted else UiIcon.VOLUME_OFF, size=15
            ),
            "Unmute All Audio" if muted else "Mute All Audio",
        )
        mute_act.setEnabled(bool(cfg.enable_audio))
        mute_act.triggered.connect(self._on_strip_toggle_mute)

        stop_act = menu.addAction(
            get_themed_icon(UiIcon.STOP, size=14), "Stop All Sounds"
        )
        stop_act.setEnabled(bool(cfg.enable_audio))
        stop_act.triggered.connect(AudioManager.get().stop_all)

        menu.addSeparator()
        audio_cfg_act = menu.addAction(
            get_themed_icon(UiIcon.SETTINGS, size=15), "Audio Settings..."
        )
        audio_cfg_act.triggered.connect(
            lambda: self.open_settings(tab=SettingsTab.Audio)
        )
        menu.exec(
            self.strip_mute_btn.mapToGlobal(self.strip_mute_btn.rect().bottomLeft())
        )

    def _sync_mute_button(self) -> None:
        if not isValid(self) or not isValid(self.strip_mute_btn):
            return
        cfg = SettingsManager.get().settings
        enabled: bool = bool(cfg.enable_audio)
        muted: bool = bool(cfg.audio_muted)
        self.strip_mute_btn.setEnabled(enabled)
        apply_button_icon(
            self.strip_mute_btn,
            UiIcon.VOLUME_OFF if (muted or not enabled) else UiIcon.VOLUME_ON,
            size=12,
        )
        if not enabled:
            self.strip_mute_btn.setToolTip(
                "Audio engine disabled (enable in Settings -> Audio)"
            )
        elif muted:
            self.strip_mute_btn.setToolTip(
                "Unmute audio (Right-click for audio actions)"
            )
        else:
            self.strip_mute_btn.setToolTip(
                "Mute audio (Right-click for audio actions)"
            )

    def _refresh_live_summary(self) -> None:
        self.live_controls_panel.update_stats()
        total_entities: int = len(self.manager.active_entities)
        dead: int = sum(1 for e in self.manager.active_entities if e.is_dead)
        alive: int = total_entities - dead
        structs: int = len(self.manager.active_structures)
        items: int = len(self.manager.active_items)
        total: int = total_entities + structs + items

        self.strip_alive_lbl.setText(f"Alive: {alive}")
        self.strip_dead_lbl.setText(f"Dead: {dead}")
        self.strip_struct_lbl.setText(f"Structs: {structs}")
        self.strip_item_lbl.setText(f"Items: {items}")

        is_paused: bool = self.manager.is_paused
        apply_button_icon(
            self.strip_pause_btn,
            UiIcon.PLAY if is_paused else UiIcon.PAUSE,
            size=11,
        )
        self.strip_pause_btn.setToolTip(
            "Resume simulation" if is_paused else "Pause simulation"
        )
        self._sync_mute_button()
        tab_title = f"Live Controls ({total})" if total > 0 else "Live Controls"
        self.tabs.setTabText(self._live_tab_idx, tab_title)

    def _adjust_size_if_needed(self) -> None:
        """Expands the window when dynamic banners (like Outdated warnings) appear."""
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

    def _on_external_mods_updated(self) -> None:
        self.spawn_panel.refresh_spawn_list(force_refresh=False)
        if self.hub_window is not None:
            self.hub_window.mark_dirty()

    def preload_heavy_menus(
        self,
        on_progress: Optional[PreloadProgressCallback] = None,
    ) -> None:
        """Preloads heavy child dialogs hidden during startup for instant menu opens."""

        def _preload_settings() -> None:
            if self.settings_dialog is not None:
                return
            dlg = SettingsDialog(self, defer_initial_load=True)
            dlg.open_console_requested.connect(self.open_console)
            dlg.check_updates_requested.connect(lambda: self.open_update_dialog())
            dlg.finish_initial_load()
            self.settings_dialog = dlg

        def _preload_mod_settings() -> None:
            if self.mod_settings_dialog is not None:
                return
            dlg = ModSettingsDialog(self.manager, self, defer_initial_refresh=True)
            dlg.refresh_panels()
            self.mod_settings_dialog = dlg

        def _preload_hub() -> None:
            if self.hub_window is not None:
                return
            hub = ModManagerHub(self, defer_initial_refresh=True)
            hub.mods_updated.connect(
                lambda: self.spawn_panel.refresh_spawn_list(force_refresh=False)
            )
            hub._refresh_list()
            self.hub_window = hub

        def _preload_browser() -> None:
            if self.browser_dialog is not None:
                return
            dlg = ModBrowserDialog(
                self.manager.mod_manager, main_menu=self, defer_initial_load=True
            )
            dlg.mods_updated.connect(self._on_external_mods_updated)
            dlg._on_initial_load()
            self.browser_dialog = dlg

        def _preload_editor() -> None:
            if self.hub_window is not None:
                self.hub_window.preload_editor()

        steps: tuple[_PreloadStep, ...] = (
            ("Application Settings", _preload_settings),
            ("Mod Settings", _preload_mod_settings),
            ("Mod Manager Hub", _preload_hub),
            ("Mod Editor", _preload_editor),
            ("Mod Browser", _preload_browser),
            ("Mod Selector", self.spawn_panel.preload_picker),
        )
        total: int = len(steps)
        for idx, (label, fn) in enumerate(steps, start=1):
            if on_progress is not None:
                on_progress(idx, total, label)
            try:
                fn()
            except Exception as e:
                LogManager.get().log(
                    LogLevel.WARN,
                    f"[Preload] Failed to preload {label}: {e}",
                )

    def _run_with_loading(
        self,
        title: str,
        detail: str,
        work: Callable[[StartupLoadingScreen], None],
    ) -> None:
        run_with_loading(title, detail, work)

    def _open_hub(self) -> None:
        if self.hub_window is None:
            def _init_hub(loader: StartupLoadingScreen) -> None:
                hub = ModManagerHub(self, defer_initial_refresh=True)
                hub.mods_updated.connect(
                    lambda: self.spawn_panel.refresh_spawn_list(force_refresh=False)
                )
                loader.set_progress(
                    60, "Opening Mod Manager Hub...", "Scanning installed mods..."
                )
                hub._refresh_list()
                loader.set_progress(100, "Opening Mod Manager Hub...", "Ready!")
                self.hub_window = hub

            self._run_with_loading(
                "Opening Mod Manager Hub...",
                "Initializing workspace...",
                _init_hub,
            )
            if self.hub_window is not None:
                self.hub_window.show()
        elif not self.hub_window.isVisible():
            hub = self.hub_window
            if hub._is_dirty:
                def _reload_hub(loader: StartupLoadingScreen) -> None:
                    loader.set_progress(
                        50, "Refreshing Mod Manager Hub...", "Rescanning mods..."
                    )
                    hub.prepare_for_show(refresh_if_dirty=True)
                    loader.set_progress(100, "Refreshing Mod Manager Hub...", "Ready!")

                self._run_with_loading(
                    "Refreshing Mod Manager Hub...",
                    "Checking for mod changes...",
                    _reload_hub,
                )
            else:
                hub.prepare_for_show(refresh_if_dirty=False)
            hub.show()
        else:
            self.hub_window.raise_()
            self.hub_window.activateWindow()

    def _on_hub_destroyed(self) -> None:
        self.hub_window = None

    def open_mod_settings(self) -> None:
        if self.mod_settings_dialog is None:
            def _init_mod_settings(loader: StartupLoadingScreen) -> None:
                dlg = ModSettingsDialog(self.manager, self, defer_initial_refresh=True)
                loader.set_progress(
                    65, "Opening Mod Settings...", "Building mod panels..."
                )
                dlg.refresh_panels()
                loader.set_progress(100, "Opening Mod Settings...", "Ready!")
                self.mod_settings_dialog = dlg

            self._run_with_loading(
                "Opening Mod Settings...",
                "Loading mod settings panels...",
                _init_mod_settings,
            )
            if self.mod_settings_dialog is not None:
                self.mod_settings_dialog.show()
        elif not self.mod_settings_dialog.isVisible():
            self.mod_settings_dialog.refresh_panels(rescan=False)
            self.mod_settings_dialog.show()
        else:
            self.mod_settings_dialog.refresh_panels(rescan=False)
            self.mod_settings_dialog.raise_()
            self.mod_settings_dialog.activateWindow()

    def _on_mod_settings_destroyed(self) -> None:
        self.mod_settings_dialog = None

    def open_settings(self, *, tab: Optional[SettingsTab] = None) -> None:
        if self.settings_dialog is None:
            def _init_settings(loader: StartupLoadingScreen) -> None:
                dlg = SettingsDialog(self, defer_initial_load=True)
                dlg.open_console_requested.connect(self.open_console)
                dlg.check_updates_requested.connect(
                    lambda: self.open_update_dialog()
                )
                loader.set_progress(
                    65,
                    "Opening Application Settings...",
                    "Loading preferences and storage stats...",
                )
                dlg.finish_initial_load()
                loader.set_progress(100, "Opening Application Settings...", "Ready!")
                self.settings_dialog = dlg

            self._run_with_loading(
                "Opening Application Settings...",
                "Building settings tabs...",
                _init_settings,
            )
            if self.settings_dialog is not None:
                if tab is not None:
                    self.settings_dialog.set_tab(tab)
                self.settings_dialog.show()
                self.settings_dialog.raise_()
                self.settings_dialog.activateWindow()
        elif not self.settings_dialog.isVisible():
            self.settings_dialog.prepare_for_show()
            self.settings_dialog.audio_tab.refresh_audio_cache_label()
            self.settings_dialog.developer_tab.refresh_storage_labels()
            if tab is not None:
                self.settings_dialog.set_tab(tab)
            self.settings_dialog.show()
        else:
            if tab is not None:
                self.settings_dialog.set_tab(tab)
            self.settings_dialog.raise_()
            self.settings_dialog.activateWindow()

    def _on_settings_destroyed(self) -> None:
        self.settings_dialog = None

    def open_browser(self) -> None:
        if self.browser_dialog is None:
            def _init_browser(loader: StartupLoadingScreen) -> None:
                dlg = ModBrowserDialog(
                    self.manager.mod_manager, main_menu=self, defer_initial_load=True
                )
                dlg.mods_updated.connect(self._on_external_mods_updated)
                loader.set_progress(75, "Opening Mod Browser...", "Loading local and cached mods...")
                dlg._on_initial_load()
                loader.set_progress(100, "Opening Mod Browser...", "Ready!")
                self.browser_dialog = dlg

            self._run_with_loading(
                "Opening Mod Browser...",
                "Preparing catalog...",
                _init_browser,
            )
            if self.browser_dialog is not None:
                self.browser_dialog.show()
        elif not self.browser_dialog.isVisible():
            self.browser_dialog.prepare_for_show()
            self.browser_dialog.show()
        else:
            self.browser_dialog.raise_()
            self.browser_dialog.activateWindow()

    def _on_browser_destroyed(self) -> None:
        self.browser_dialog = None

    def open_console(self) -> None:
        if self.console_dialog is None:
            self.console_dialog = DeveloperConsoleDialog(self.manager, self)
            self.console_dialog.show()
        elif not self.console_dialog.isVisible():
            self.console_dialog.show()
        else:
            self.console_dialog.raise_()
            self.console_dialog.activateWindow()

    def open_notifications(self) -> None:
        self.notification_indicator.mark_all_read()
        if self.notifications_dialog is None:
            self.notifications_dialog = NotificationsDialog(
                self,
                on_mark_read=self.notification_indicator.mark_all_read,
            )
            self.notifications_dialog.show()
        elif not self.notifications_dialog.isVisible():
            self.notifications_dialog.prepare_for_show()
            self.notifications_dialog.show()
        else:
            self.notifications_dialog.raise_()
            self.notifications_dialog.activateWindow()

    def _on_notifications_destroyed(self) -> None:
        self.notifications_dialog = None

    def open_update_dialog(
        self,
        result: Optional[UpdateCheckResult] = None,
        *,
        auto_check: bool = True,
    ) -> None:
        """Opens the cached App Updates dialog and optionally checks GitHub."""
        if self.update_dialog is None:
            def _init_updates(loader: StartupLoadingScreen) -> None:
                dlg = AppUpdateDialog(self)
                dlg.version_skipped.connect(self._on_update_version_skipped)
                loader.set_progress(75, "Opening App Updates...", "Checking status...")
                dlg.prepare_for_show(result=result, auto_check=auto_check)
                loader.set_progress(100, "Opening App Updates...", "Ready!")
                self.update_dialog = dlg

            self._run_with_loading(
                "Opening App Updates...",
                "Preparing release viewer...",
                _init_updates,
            )
        else:
            self.update_dialog.prepare_for_show(result=result, auto_check=auto_check)
        if self.update_dialog is not None and not self.update_dialog.isVisible():
            self.update_dialog.show()
        elif self.update_dialog is not None:
            self.update_dialog.raise_()
            self.update_dialog.activateWindow()

    def _hide_update_banner(self) -> None:
        self.update_banner.setVisible(False)

    def _on_update_version_skipped(self, skipped_ver: str) -> None:
        if (
            self._latest_update_result is not None and
            self._latest_update_result.latest_version == skipped_ver
        ):
            self._hide_update_banner()

    def maybe_check_updates_on_startup(self) -> None:
        """Runs a silent background check only if the user opted in via Settings."""
        if not SettingsManager.get().settings.check_updates_on_startup:
            return
        self.check_for_updates_background(respect_skipped=True)

    def check_for_updates_background(self, *, respect_skipped: bool = True) -> None:
        """Checks GitHub Releases on a detached worker and shows a banner if newer."""
        if self._update_check_worker is not None:
            return
        worker = UpdateCheckWorker()
        self._update_check_worker = worker

        def _on_done(result: object) -> None:
            if not isValid(self) or not isinstance(result, UpdateCheckResult):
                return
            self._latest_update_result = result
            if result.status != UpdateCheckStatus.UPDATE_AVAILABLE:
                return
            skipped: str = SettingsManager.get().settings.skipped_update_version
            if respect_skipped and skipped and skipped == result.latest_version:
                return
            LogManager.get().log(
                LogLevel.INFO,
                f"[Updater] Update available: v{result.latest_version} "
                f"(current: v{result.current_version}).",
            )
            self.update_banner_lbl.setText(
                f"Update available: v{result.latest_version}"
            )
            self.update_banner.setVisible(True)
            self._adjust_size_if_needed()

        def _on_finished() -> None:
            self._update_check_worker = None

        worker.check_completed.connect(_on_done)
        worker.finished.connect(_on_finished)
        track_worker(worker)
        worker.start()

    def open_help(self, topic_id: Optional[str] = None) -> None:
        """Opens the cached offline-first Help and Documentation dialog."""
        if self.help_dialog is None:
            def _init_help(loader: StartupLoadingScreen) -> None:
                dlg = HelpDialog(self)
                loader.set_progress(
                    70, "Opening Help and Docs...", "Loading documentation catalog..."
                )
                dlg.prepare_for_show(topic_id=topic_id)
                loader.set_progress(100, "Opening Help and Docs...", "Ready!")
                self.help_dialog = dlg

            self._run_with_loading(
                "Opening Help and Docs...",
                "Preparing offline guides...",
                _init_help,
            )
        else:
            self.help_dialog.prepare_for_show(topic_id=topic_id)
        if self.help_dialog is not None and not self.help_dialog.isVisible():
            self.help_dialog.show()
        elif self.help_dialog is not None:
            self.help_dialog.raise_()
            self.help_dialog.activateWindow()

    def shutdown_dialogs(self) -> None:
        """Permanently closes all cached dialogs and cleans up child resources."""
        for child in (
            self.hub_window,
            self.browser_dialog,
            self.mod_settings_dialog,
            self.settings_dialog,
            self.console_dialog,
            self.notifications_dialog,
            self.update_dialog,
            self.help_dialog,
        ):
            if child is not None and isValid(child):
                child.force_close()
                child.deleteLater()
        self.hub_window = None
        self.browser_dialog = None
        self.mod_settings_dialog = None
        self.settings_dialog = None
        self.console_dialog = None
        self.notifications_dialog = None
        self.update_dialog = None
        self.help_dialog = None
        if isValid(self.spawn_panel):
            self.spawn_panel.cleanup()

    def request_shutdown(self) -> None:
        """Closes all cached windows and quits the application on first request."""
        self.shutdown_dialogs()
        self.hide()
        request_application_quit()

    def closeEvent(self, event: QCloseEvent) -> None:
        conn = self._mute_settings_conn
        if conn is not None:
            self._mute_settings_conn = None
            QObject.disconnect(conn)
        self.notification_indicator.cleanup()
        super().closeEvent(event)

    def _on_console_destroyed(self) -> None:
        self.console_dialog = None
