"""
Tools menu, summary strip controls, theme toggle, and update check mixin for `MainMenu`.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional, cast

from PySide6.QtWidgets import QMenu
from shiboken6 import isValid

from ...core.audio import AudioManager
from ...core.logging import LogLevel, LogManager
from ...core.mod_manager.modpack import ModPackRegistry
from ...core.settings import SettingsManager
from ...core.updater import UpdateCheckResult, UpdateCheckStatus
from ...utils import track_worker
from ..theme import (
    UiIcon,
    apply_button_icon,
    apply_theme_with_loading,
    get_active_palette,
    get_active_theme_name,
    get_themed_icon,
)
from ..tutorial import TutorialManager

if TYPE_CHECKING:
    from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QTabWidget, QWidget
    from ...core.entity_manager import EntityManager
    from ..settings_dialog import SettingsTab
    from ..updater import UpdateCheckWorker
    from .live_controls_panel import LiveControlsPanel


class _MainMenuControlsMixin:
    """Provides dropdown menu construction, summary strip actions, and update checks."""

    if TYPE_CHECKING:
        manager: EntityManager
        menu_btn: QPushButton
        strip_mute_btn: QPushButton
        strip_pause_btn: QPushButton
        strip_alive_lbl: QLabel
        strip_dead_lbl: QLabel
        strip_struct_lbl: QLabel
        strip_item_lbl: QLabel
        tabs: QTabWidget
        _live_tab_idx: int
        live_controls_panel: LiveControlsPanel
        update_banner: QFrame
        update_banner_lbl: QLabel
        _latest_update_result: Optional[UpdateCheckResult]
        _update_check_worker: Optional[UpdateCheckWorker]

        def open_browser(self) -> None: ...
        def _open_hub(self) -> None: ...
        def open_mod_settings(self) -> None: ...
        def open_settings(self, *, tab: Optional[SettingsTab] = None) -> None: ...
        def open_update_dialog(
            self,
            result: Optional[UpdateCheckResult] = None,
            *,
            auto_check: bool = True,
        ) -> None: ...
        def open_help(self, topic_id: Optional[str] = None) -> None: ...
        def show_tutorial_welcome(self) -> None: ...
        def open_console(self) -> None: ...
        def request_shutdown(self) -> None: ...
        def _adjust_size_if_needed(self) -> None: ...

    def _build_tools_menu(self) -> QMenu:
        parent = cast("QWidget", self)
        menu = QMenu(parent)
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

        self._populate_mod_tools_submenu(menu)

        settings_act = menu.addAction(
            get_themed_icon(UiIcon.SETTINGS, size=16), "Settings"
        )
        settings_act.triggered.connect(lambda: self.open_settings())

        updates_act = menu.addAction(
            get_themed_icon(UiIcon.UPDATE, size=16), "Check for Updates"
        )
        updates_act.triggered.connect(lambda: self.open_update_dialog())

        help_act = menu.addAction(
            get_themed_icon(UiIcon.HELP, size=16), "Help and Docs"
        )
        help_act.triggered.connect(lambda: self.open_help())

        tutorials_menu = TutorialManager.get().build_tours_menu(
            menu,
            on_show_welcome=self.show_tutorial_welcome,
        )
        tutorials_menu.setTitle("Interactive Tutorials")
        tutorials_menu.setIcon(get_themed_icon(UiIcon.COMPASS, size=16))
        menu.addMenu(tutorials_menu)

        if SettingsManager.get().settings.enable_debug_mode:
            console_act = menu.addAction(
                get_themed_icon(UiIcon.FILE_CODE, size=16), "Developer Console"
            )
            console_act.triggered.connect(self.open_console)

        menu.addSeparator()
        is_dark: bool = get_active_theme_name().lower() != "light"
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

    def _populate_mod_tools_submenu(self, menu: QMenu) -> None:
        ModPackRegistry.set_entity_manager(self.manager)
        pack_actions: list[tuple[str, str, list[Any]]] = []
        for pack_id, pack in ModPackRegistry.get_all_packs().items():
            actions = pack.get_menu_actions()
            if actions:
                pack_actions.append((pack_id, pack.name, actions))
        if not pack_actions:
            return

        def _invoke(pack_id: str, label: str, cb: Any) -> None:
            try:
                cb()
            except Exception as exc:
                LogManager.get().log(
                    LogLevel.ERROR,
                    f"[ModTools] Action '{label}' in '{pack_id}' failed: {exc}",
                )

        tools_menu = QMenu("Mod Tools", menu)
        tools_menu.setIcon(get_themed_icon(UiIcon.COMPASS, size=16))
        if len(pack_actions) == 1:
            pack_id, _, actions = pack_actions[0]
            for act in actions:
                label_text: str = str(act.label).replace("&", "&&")
                qact = tools_menu.addAction(label_text)
                if act.tooltip:
                    qact.setToolTip(act.tooltip)
                qact.triggered.connect(
                    lambda _checked=False, pid=pack_id, lbl=act.label, fn=act.callback: _invoke(
                        pid, lbl, fn
                    )
                )
        else:
            for pack_id, pack_name, actions in sorted(
                pack_actions, key=lambda item: item[1].lower()
            ):
                sub = QMenu(pack_name.replace("&", "&&"), tools_menu)
                for act in actions:
                    label_text = str(act.label).replace("&", "&&")
                    qact = sub.addAction(label_text)
                    if act.tooltip:
                        qact.setToolTip(act.tooltip)
                    qact.triggered.connect(
                        lambda _checked=False, pid=pack_id, lbl=act.label, fn=act.callback: _invoke(
                            pid, lbl, fn
                        )
                    )
                tools_menu.addMenu(sub)
        menu.addMenu(tools_menu)

    def _show_tools_menu(self) -> None:
        menu = self._build_tools_menu()
        menu.exec(self.menu_btn.mapToGlobal(self.menu_btn.rect().bottomLeft()))

    def _toggle_theme(self) -> None:
        next_theme = "light" if get_active_theme_name().lower() != "light" else "dark"
        apply_theme_with_loading(next_theme, anchor=cast("QWidget", self))

    def _on_strip_toggle_pause(self) -> None:
        self.manager.toggle_pause()
        self._refresh_live_summary()

    def _on_strip_toggle_mute(self) -> None:
        sm = SettingsManager.get()
        sm.update_settings(audio_muted=not sm.settings.audio_muted)
        self._sync_mute_button()

    def _show_mute_context_menu(self, pos: object) -> None:
        parent = cast("QWidget", self)
        menu = QMenu(parent)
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
        from ..settings_dialog import SettingsTab

        audio_cfg_act.triggered.connect(
            lambda: self.open_settings(tab=SettingsTab.Audio)
        )
        menu.exec(
            self.strip_mute_btn.mapToGlobal(self.strip_mute_btn.rect().bottomLeft())
        )

    def _sync_mute_button(self) -> None:
        self_widget = cast("QWidget", self)
        if not isValid(self_widget) or not isValid(self.strip_mute_btn):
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
        from ..updater import UpdateCheckWorker

        worker = UpdateCheckWorker()
        self._update_check_worker = worker
        self_widget = cast("QWidget", self)

        def _on_done(result: object) -> None:
            if not isValid(self_widget) or not isinstance(result, UpdateCheckResult):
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
