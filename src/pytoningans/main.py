from __future__ import annotations

import sys, signal, os
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFontDatabase, QFont
from PySide6.QtCore import QEvent, Qt, QTimer
from shiboken6 import isValid

from pytoningans.core.audio import AudioManager, SystemSound
from pytoningans.core.constants import APP_CONFIG, EntityType
from pytoningans.core.logging import LogLevel, LogManager, install_logging
from pytoningans.core.settings import SettingsManager
from pytoningans.ui.focus_nav import install_global_focus_nav_filter
from pytoningans.ui.hints import install_global_hint_filter
from pytoningans.ui.ui_animations import install_global_ui_motion_filter
from pytoningans.ui.ui_sounds import install_global_ui_sound_filter
from pytoningans.ui.loading_screen import StartupLoadingScreen
from pytoningans.ui.theme import apply_theme, get_main_icon
from pytoningans.ui.tool_tip import install_global_tooltip_filter
from pytoningans.utils import (
    StrictClickWheelFilter,
    get_asset_path,
    get_mods_directory,
    handle_post_exit_restart,
    wait_for_active_workers,
)

if TYPE_CHECKING:
    from pytoningans.ui.main_menu import MainMenu


def _close_open_windows(menu: MainMenu) -> None:
    """
    Closes all cached child dialogs, remaining top-level widgets, and the main window.
    """
    if isValid(menu):
        menu.shutdown_dialogs()
        menu.close()
    for widget in list(QApplication.topLevelWidgets()):
        if not isValid(widget): continue
        widget.hide()
        widget.close()
        widget.deleteLater()


def main() -> None:
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    
    os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "1"
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.Round
    )
    
    app: QApplication = QApplication(sys.argv)
    install_global_tooltip_filter(app)
    install_global_hint_filter(app)
    install_global_focus_nav_filter(app)
    install_global_ui_sound_filter(app)
    install_global_ui_motion_filter(app)
    
    app.installEventFilter(StrictClickWheelFilter(app))
    
    app.setApplicationName(APP_CONFIG.name)
    app.setQuitOnLastWindowClosed(False)

    settings_manager: SettingsManager = SettingsManager.get()
    log_manager: LogManager = install_logging(
        enable_file_logging=settings_manager.settings.enable_file_logging,
        max_log_files=settings_manager.settings.max_log_files,
    )

    def _sync_log_settings() -> None:
        log_manager.set_file_logging_enabled(
            settings_manager.settings.enable_file_logging
        )
        log_manager.set_max_log_files(settings_manager.settings.max_log_files)

    settings_manager.settings_changed.connect(_sync_log_settings)
    app.aboutToQuit.connect(log_manager.shutdown)
    audio_manager: AudioManager = AudioManager.get()
    audio_manager.sync_with_settings(settings_manager.settings)
    settings_manager.settings_changed.connect(audio_manager.sync_with_settings)
    app.aboutToQuit.connect(audio_manager.shutdown)
    log_manager.log(
        LogLevel.SYSTEM,
        f"Starting {APP_CONFIG.name}...",
    )

    apply_theme("dark")
    app.setWindowIcon(get_main_icon())
    
    font_path: str = get_asset_path("assets/ui/PixelCode.otf").as_posix()
    font_id: int = QFontDatabase.addApplicationFont(font_path)
    
    if font_id < 0:
        print(f"Warning: Failed to load custom font from {font_path}")
    else:
        font_families: list[str] = QFontDatabase.applicationFontFamilies(font_id)
        
        default_font = QFont(font_families[0])
        default_font.setPixelSize(14)
        default_font.setStyleStrategy(QFont.StyleStrategy.PreferBitmap)
        default_font.setKerning(True)
        default_font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
        default_font.setStyleHint(QFont.StyleHint.Monospace)
        
        app.setFont(default_font)
    
    loading: StartupLoadingScreen = StartupLoadingScreen()
    if settings_manager.settings.enable_startup_animation:
        loading.play_intro()
    else:
        loading.show()
    try:
        loading.set_progress(5, "Loading core subsystems...")
        from pytoningans.core.discord_rpc import DiscordRPCManager
        from pytoningans.core.entity_manager import EntityManager
        from pytoningans.core.mod_manager import ModManager
        from pytoningans.ui.main_menu import MainMenu
        from pytoningans.ui.tray_menu import AppTray

        # Initialize Mod Manager
        mods_dir: Path = get_mods_directory()
        loading.set_progress(10, "Initializing mod workspace...", str(mods_dir))
        mod_manager: ModManager = ModManager(mods_dir.as_posix())

        def _on_mod_progress(idx: int, total: int, label: str) -> None:
            pct: int = 20 + int((idx / max(1, total)) * 55)
            loading.set_progress(
                pct,
                "Loading mods and modpacks...",
                f"{label} ({idx}/{total})",
            )

        enabled_entries = mod_manager.get_detailed_mod_list(
            on_progress=_on_mod_progress
        )
        if enabled_entries:
            initial_entry = next(
                (e for e in enabled_entries if e.entity_type == EntityType.ENTITY),
                enabled_entries[0],
            )
            loading.set_progress(
                80,
                "Loading initial mod...",
                initial_entry.display_name,
            )
            mod_manager.load_mod(initial_entry.mod_id)

        # Initialize optional Discord Rich Presence (offline-first)
        loading.set_progress(90, "Preparing desktop worlds and UI...")
        discord_rpc: DiscordRPCManager = DiscordRPCManager.get()
        SettingsManager.get().settings_changed.connect(
            discord_rpc.sync_with_settings
        )
        app.aboutToQuit.connect(discord_rpc.shutdown)
        discord_rpc.sync_with_settings()

        # Initialize UI
        entity_manager: EntityManager = EntityManager(mod_manager)
        menu: MainMenu = MainMenu(entity_manager)
        tray: AppTray = AppTray(menu)
        if settings_manager.settings.preload_menus_on_startup:
            def _on_preload_progress(idx: int, total: int, label: str) -> None:
                pct: int = 90 + int((idx / max(1, total)) * 9)
                loading.set_progress(
                    pct,
                    "Preloading heavy menus...",
                    f"{label} ({idx}/{total})",
                )

            menu.preload_heavy_menus(on_progress=_on_preload_progress)
        loading.set_progress(100, "Ready!")
    finally:
        loading.finish()

    menu.show()
    tray.show()
    QTimer.singleShot(120, lambda: audio_manager.play_system(SystemSound.STARTUP_CHIME))
    QTimer.singleShot(450, menu.maybe_show_first_launch_tutorial)
    QTimer.singleShot(1500, menu.maybe_check_updates_on_startup)

    exit_code: int = app.exec()
    tray.hide()
    tray.deleteLater()
    _close_open_windows(menu)
    entity_manager.shutdown()
    audio_manager.shutdown()
    discord_rpc.shutdown()
    wait_for_active_workers(1500)
    log_manager.shutdown()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    final_code: int = handle_post_exit_restart(exit_code)
    sys.exit(final_code)

if __name__ == '__main__':
    main()