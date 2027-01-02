"""Child dialog orchestration, startup preloading, and shutdown mixin for `MainMenu`."""
from __future__ import annotations

from typing import TYPE_CHECKING, Callable, Optional, cast

from PySide6.QtCore import QTimer
from shiboken6 import isValid

from ...core.logging import LogLevel, LogManager
from ...core.settings import SettingsManager
from ...utils import request_application_quit
from ..hints import HintManager
from ..loading_screen import StartupLoadingScreen, run_with_loading
from ..tutorial import TourId, TutorialManager

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget
    from ...core.entity_manager import EntityManager
    from ...core.updater import UpdateCheckResult
    from ..developer_console import DeveloperConsoleDialog
    from ..help_dialog import HelpDialog
    from ..mod_browser import ModBrowserDialog
    from ..mod_manager_hub import ModManagerHub
    from ..mod_settings_dialog import ModSettingsDialog
    from ..notifications import NotificationIndicatorWidget, NotificationsDialog
    from ..settings_dialog import SettingsDialog, SettingsTab
    from ..updater import AppUpdateDialog
    from .spawn_panel import SpawnPanel
    from .window import MainMenu

type PreloadProgressCallback = Callable[[int, int, str], None]
type _PreloadStep = tuple[str, Callable[[], None]]


class _MainMenuDialogsMixin:
    """Manages cached child dialogs, lazy loading overlays, preloading, and shutdown."""

    if TYPE_CHECKING:
        manager: EntityManager
        spawn_panel: SpawnPanel
        hub_window: Optional[ModManagerHub]
        browser_dialog: Optional[ModBrowserDialog]
        mod_settings_dialog: Optional[ModSettingsDialog]
        settings_dialog: Optional[SettingsDialog]
        console_dialog: Optional[DeveloperConsoleDialog]
        notifications_dialog: Optional[NotificationsDialog]
        update_dialog: Optional[AppUpdateDialog]
        help_dialog: Optional[HelpDialog]
        notification_indicator: NotificationIndicatorWidget
        _latest_update_result: Optional[UpdateCheckResult]
        _preload_queue: list[_PreloadStep]
        _preload_timer: Optional[QTimer]
        _preload_cancelled: bool
        _preload_started: bool

        def _hide_update_banner(self) -> None: ...
        def _on_update_version_skipped(self, skipped_ver: str) -> None: ...
        def hide(self) -> None: ...

    def _on_external_mods_updated(self) -> None:
        self.spawn_panel.refresh_spawn_list(force_refresh=False)
        if self.hub_window is not None:
            self.hub_window.mark_dirty()

    def _build_preload_steps(self) -> tuple[_PreloadStep, ...]:
        parent = cast("QWidget", self)
        menu = cast("MainMenu", self)

        def _preload_settings() -> None:
            if self.settings_dialog is not None:
                return
            from ..settings_dialog import SettingsDialog

            dlg = SettingsDialog(parent, defer_initial_load=True)
            dlg.open_console_requested.connect(self.open_console)
            dlg.check_updates_requested.connect(lambda: self.open_update_dialog())
            dlg.finish_initial_load()
            self.settings_dialog = dlg

        def _preload_mod_settings() -> None:
            if self.mod_settings_dialog is not None:
                return
            from ..mod_settings_dialog import ModSettingsDialog

            dlg = ModSettingsDialog(self.manager, parent, defer_initial_refresh=True)
            dlg.refresh_panels()
            self.mod_settings_dialog = dlg

        def _preload_hub() -> None:
            if self.hub_window is not None:
                return
            from ..mod_manager_hub import ModManagerHub

            hub = ModManagerHub(menu, defer_initial_refresh=True)
            hub.mods_updated.connect(
                lambda: self.spawn_panel.refresh_spawn_list(force_refresh=False)
            )
            hub._refresh_list()
            self.hub_window = hub

        def _preload_editor() -> None:
            if self.hub_window is not None:
                self.hub_window.preload_editor()

        def _preload_browser() -> None:
            if self.browser_dialog is not None:
                return
            from ..mod_browser import ModBrowserDialog

            dlg = ModBrowserDialog(
                self.manager.mod_manager, main_menu=menu, defer_initial_load=True
            )
            dlg.mods_updated.connect(self._on_external_mods_updated)
            self.browser_dialog = dlg

        return (
            ("Application Settings", _preload_settings),
            ("Mod Settings", _preload_mod_settings),
            ("Mod Manager Hub", _preload_hub),
            ("Mod Editor", _preload_editor),
            ("Mod Browser", _preload_browser),
            ("Mod Selector", self.spawn_panel.preload_picker),
        )

    def preload_heavy_menus(
        self,
        on_progress: Optional[PreloadProgressCallback] = None,
    ) -> None:
        """Synchronously preloads heavy child dialogs hidden (legacy/tests)."""
        steps: tuple[_PreloadStep, ...] = self._build_preload_steps()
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

    def start_idle_menu_prewarming(self, *, step_interval_ms: int = 120) -> None:
        """Preloads heavy dialogs one-by-one during idle ticks after launch."""
        if (
            self._preload_started or
            self._preload_cancelled or
            not SettingsManager.get().settings.preload_menus_on_startup
        ):
            return
        self._preload_started = True
        self._preload_queue = list(self._build_preload_steps())
        if self._preload_timer is None:
            timer = QTimer(cast("QWidget", self))
            timer.setInterval(max(16, int(step_interval_ms)))
            timer.timeout.connect(self._run_next_preload_step)
            self._preload_timer = timer
        self._preload_timer.start()

    def _run_next_preload_step(self) -> None:
        if (
            self._preload_cancelled or
            not isValid(cast("QWidget", self)) or
            not SettingsManager.get().settings.preload_menus_on_startup or
            not self._preload_queue
        ):
            if self._preload_timer is not None and isValid(self._preload_timer):
                self._preload_timer.stop()
            return
        label, fn = self._preload_queue.pop(0)
        try:
            fn()
        except Exception as e:
            LogManager.get().log(
                LogLevel.WARN,
                f"[Preload] Failed to prewarm {label}: {e}",
            )
        if not self._preload_queue and self._preload_timer is not None:
            self._preload_timer.stop()

    def cancel_idle_menu_prewarming(self) -> None:
        """Stops any pending post-startup menu prewarming timer."""
        self._preload_cancelled = True
        self._preload_queue.clear()
        if self._preload_timer is not None and isValid(self._preload_timer):
            self._preload_timer.stop()

    def _run_with_loading(
        self,
        title: str,
        detail: str,
        work: Callable[[StartupLoadingScreen], None],
    ) -> None:
        run_with_loading(title, detail, work)

    def _open_hub(self) -> None:
        menu = cast("MainMenu", self)
        if self.hub_window is None:
            def _init_hub(loader: StartupLoadingScreen) -> None:
                from ..mod_manager_hub import ModManagerHub

                hub = ModManagerHub(menu, defer_initial_refresh=True)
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
        parent = cast("QWidget", self)
        if self.mod_settings_dialog is None:
            def _init_mod_settings(loader: StartupLoadingScreen) -> None:
                from ..mod_settings_dialog import ModSettingsDialog

                dlg = ModSettingsDialog(self.manager, parent, defer_initial_refresh=True)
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
        parent = cast("QWidget", self)
        if self.settings_dialog is None:
            def _init_settings(loader: StartupLoadingScreen) -> None:
                from ..settings_dialog import SettingsDialog

                dlg = SettingsDialog(parent, defer_initial_load=True)
                dlg.open_console_requested.connect(self.open_console)
                dlg.check_updates_requested.connect(lambda: self.open_update_dialog())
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
        menu = cast("MainMenu", self)
        if self.browser_dialog is None:
            def _init_browser(loader: StartupLoadingScreen) -> None:
                from ..mod_browser import ModBrowserDialog

                dlg = ModBrowserDialog(
                    self.manager.mod_manager, main_menu=menu, defer_initial_load=True
                )
                dlg.mods_updated.connect(self._on_external_mods_updated)
                loader.set_progress(
                    75, "Opening Mod Browser...", "Loading local and cached mods..."
                )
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
        parent = cast("QWidget", self)
        if self.console_dialog is None:
            from ..developer_console import DeveloperConsoleDialog

            self.console_dialog = DeveloperConsoleDialog(self.manager, parent)
            self.console_dialog.show()
        elif not self.console_dialog.isVisible():
            self.console_dialog.show()
        else:
            self.console_dialog.raise_()
            self.console_dialog.activateWindow()

    def open_notifications(self) -> None:
        parent = cast("QWidget", self)
        mark_fn: Callable[[], None] = self.notification_indicator.mark_all_read
        if callable(mark_fn):
            mark_fn()
        if self.notifications_dialog is None:
            from ..notifications import NotificationsDialog

            self.notifications_dialog = NotificationsDialog(
                parent,
                on_mark_read=(
                    cast(Callable, mark_fn)
                    if callable(mark_fn) else None
                ),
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
        parent = cast("QWidget", self)
        if self.update_dialog is None:
            def _init_updates(loader: StartupLoadingScreen) -> None:
                from ..updater import AppUpdateDialog

                dlg = AppUpdateDialog(parent)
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

    def open_help(self, topic_id: Optional[str] = None) -> None:
        """Opens the cached offline-first Help and Documentation dialog."""
        parent = cast("QWidget", self)
        if self.help_dialog is None:
            def _init_help(loader: StartupLoadingScreen) -> None:
                from ..help_dialog import HelpDialog

                dlg = HelpDialog(parent)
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

    def maybe_show_first_launch_tutorial(self) -> None:
        """Displays the welcome tour prompt once on first launch."""
        self_widget = cast("QWidget", self)
        if (
            not isValid(self_widget) or
            not self_widget.isVisible() or
            SettingsManager.get().settings.tutorial_completed
        ):
            return
        self.show_tutorial_welcome()

    def show_tutorial_welcome(self) -> None:
        """Shows the Welcome & Interactive Tour launcher dialog."""
        from ..tutorial import TutorialWelcomeDialog

        parent = cast("QWidget", self)
        dlg = TutorialWelcomeDialog(parent)
        accepted: bool = dlg.exec() == dlg.DialogCode.Accepted
        sm = SettingsManager.get()
        if not sm.settings.tutorial_completed:
            sm.update_settings(tutorial_completed=True)
        if accepted and dlg.start_requested:
            self.start_tutorial(dlg.selected_tour_id)

    def start_tutorial(self, tour_id: TourId = TourId.CONTROL_PANEL) -> bool:
        """Starts the requested interactive tour, opening its target window if needed."""
        return TutorialManager.get().start_tour(tour_id)

    def _open_window_for_tour(self, tour_id: TourId) -> Optional[QWidget]:
        """Ensures the window corresponding to `tour_id` is open and returns it."""
        menu_widget = cast("QWidget", self)
        if tour_id == TourId.CONTROL_PANEL:
            if not menu_widget.isVisible():
                menu_widget.show()
            return menu_widget
        if tour_id == TourId.MOD_MANAGER_HUB:
            self._open_hub()
            return self.hub_window
        if tour_id == TourId.MOD_EDITOR:
            self._open_hub()
            if self.hub_window is not None:
                return self.hub_window.open_editor_for_tour()
            return None
        if tour_id == TourId.SPRITE_EDITOR:
            self._open_hub()
            if self.hub_window is not None:
                return self.hub_window.open_sprite_editor_for_tour()
            return None
        if tour_id == TourId.MOD_BROWSER:
            self.open_browser()
            return self.browser_dialog
        if tour_id == TourId.SETTINGS:
            self.open_settings()
            return self.settings_dialog
        if tour_id == TourId.MOD_SETTINGS:
            self.open_mod_settings()
            return self.mod_settings_dialog
        return None

    def shutdown_dialogs(self) -> None:
        """Permanently closes all cached dialogs and cleans up child resources."""
        TutorialManager.get().stop()
        HintManager.get().hide_popup()
        self.cancel_idle_menu_prewarming()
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

    def _on_console_destroyed(self) -> None:
        self.console_dialog = None

    def _on_settings_tab_requested(self, tab: SettingsTab) -> None:
        from ..settings_dialog import SettingsTab as _SettingsTab

        if SettingsManager.get().settings.enable_debug_mode or tab != _SettingsTab.DeveloperAndDebugging:
            self.open_settings(tab=tab)
