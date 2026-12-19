from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QSystemTrayIcon, QMenu, QApplication
from PySide6.QtGui import QAction

from ..ui.main_menu import MainMenu
from ..ui.theme.icons import get_icon, get_tray_quit_icon, get_tray_show_icon
from ..core.constants import APP_CONFIG

if TYPE_CHECKING:
    from PySide6.QtGui import QIcon


class AppTray(QSystemTrayIcon):
    def __init__(self, main_menu: MainMenu, icon_name: str = "app") -> None:
        icon: QIcon = get_icon(icon_name)
        super().__init__(icon)
        
        self.main_menu: MainMenu = main_menu
        self.setToolTip(APP_CONFIG.name)
        self._setup_menu()

    def _setup_menu(self) -> None:
        menu: QMenu = QMenu()
        menu.setStyleSheet("QMenu { icon-size: 48px; }")
        
        show_icon: QIcon = get_tray_show_icon()
        show_action: QAction = QAction("Show Control Panel", menu, icon=show_icon)
        show_action.triggered.connect(self._show_menu)
        menu.addAction(show_action)
        
        menu.addSeparator()
        
        quit_icon: QIcon = get_tray_quit_icon()
        quit_action: QAction = QAction("Quit PyToNingans", menu, icon=quit_icon)
        quit_action.triggered.connect(QApplication.quit)
        menu.addAction(quit_action)
        
        self.setContextMenu(menu)

    def _show_menu(self) -> None:
        self.main_menu.showNormal()
        self.main_menu.activateWindow()