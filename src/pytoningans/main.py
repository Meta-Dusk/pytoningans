from __future__ import annotations

import sys, signal, os, traceback
from pathlib import Path
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from types import TracebackType

def log_uncaught_exceptions(
    exc_type: type[BaseException],
    exc_value: BaseException,
    exc_traceback: Optional[TracebackType]
) -> None:
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        return
    log_path: Path = Path(sys.executable).parent / "startup_crash.log"
    with open(log_path, "w", encoding="utf-8") as f:
        f.write("=== UNHANDLED CRASH LOG ===\n")
        traceback.print_exception(exc_type, exc_value, exc_traceback, file=f)

sys.excepthook = log_uncaught_exceptions

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QIcon, QFontDatabase, QFont
from PySide6.QtCore import Qt

from pytoningans.core.constants import APP_CONFIG, EntityType
from pytoningans.core.discord_rpc import DiscordRPCManager
from pytoningans.core.mod_manager import ModManager
from pytoningans.core.entity_manager import EntityManager
from pytoningans.core.settings import SettingsManager
from pytoningans.ui.main_menu import MainMenu
from pytoningans.ui.tray_menu import AppTray
from pytoningans.ui.theme import DARK_THEME
from pytoningans.ui.tool_tip import install_global_tooltip_filter
from pytoningans.utils import get_mods_directory, get_asset_path, StrictClickWheelFilter


def main() -> None:
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    
    os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "1"
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.Round
    )
    
    app: QApplication = QApplication(sys.argv)
    install_global_tooltip_filter(app)
    
    app.installEventFilter(StrictClickWheelFilter(app))
    
    app.setApplicationName(APP_CONFIG.name)
    app.setQuitOnLastWindowClosed(False)
    app.setStyleSheet(DARK_THEME)
    window_icon = QIcon(get_asset_path("assets/icon.ico").as_posix())
    app.setWindowIcon(window_icon)
    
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
    
    # Initialize Mod Manager
    mods_dir: Path = get_mods_directory()
    mod_manager: ModManager = ModManager(mods_dir.as_posix())
    
    available_mods: dict[str, tuple[str, str]] = mod_manager.get_available_mods_with_type()
    if available_mods:
        # Prefer loading an entity mod on launch if available; fallback to the first entry
        initial_mod: str = next(
            (
                folder for folder,
                (_, entity_type) in available_mods.items()
                if entity_type == EntityType.ENTITY
            ),
            next(iter(available_mods))
        )
        mod_manager.load_mod(initial_mod)
        
    # Initialize optional Discord Rich Presence (offline-first: only connects if enabled)
    discord_rpc: DiscordRPCManager = DiscordRPCManager.get()
    SettingsManager.get().settings_changed.connect(discord_rpc.sync_with_settings)
    app.aboutToQuit.connect(discord_rpc.shutdown)
    discord_rpc.sync_with_settings()

    # Initialize UI
    entity_manager: EntityManager = EntityManager(mod_manager)
    menu: MainMenu = MainMenu(entity_manager)
    menu.show()
    
    tray: AppTray = AppTray(menu)
    tray.show()
    
    sys.exit(app.exec())

if __name__ == '__main__':
    main()