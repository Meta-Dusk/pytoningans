"""Shared base state, window lifecycle, and loading helpers for ModBrowserDialog."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional, cast

from PySide6.QtCore import QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QDialog, QWidget

from ....core.discord_rpc import DiscordRPCManager
from ....core.settings import SettingsManager

if TYPE_CHECKING:
    from PySide6.QtCore import QRect, QThread
    from PySide6.QtGui import QCloseEvent, QResizeEvent, QScreen
    from PySide6.QtWidgets import QLabel, QProgressBar, QPushButton, QVBoxLayout

    from ....core.mod_manager import ModManager
    from ....core.mod_manager.dependencies import InstalledModVersion
    from ....core.settings import AppSettings
    from ...main_menu import MainMenu
    from ...mod_editor.components import CustomSizeGrip
    from ..auth import AuthManager
    from ..client import ModBrowserClient
    from ..components import FilterBarWidget, ModCardWidget
    from ..models import CommunityModItem
    from . import ModBrowserDialog


class ModBrowserDialogBase(QDialog):
    """Base QDialog storing shared widget references and window lifecycle methods."""

    mods_updated = Signal()

    mod_manager: ModManager
    main_menu: Optional[MainMenu]
    client: ModBrowserClient
    auth: AuthManager
    settings_manager: SettingsManager
    _active_workers: list[Any]
    _force_close: bool
    _initial_load_started: bool
    _render_generation: int
    _pending_render_items: list[CommunityModItem]
    _pending_render_installed: int
    _pending_render_total: int
    _pending_installed_versions: dict[str, InstalledModVersion]
    _cards: list[ModCardWidget]

    cloud_btn: QPushButton
    auth_btn: QPushButton
    refresh_btn: QPushButton
    collections_btn: QPushButton
    publish_btn: QPushButton
    debug_btn: QPushButton
    admin_verify_btn: QPushButton
    filter_bar: FilterBarWidget
    loading_widget: QWidget
    progress_bar: QProgressBar
    loading_status_lbl: QLabel
    cards_container: QWidget
    cards_layout: QVBoxLayout
    empty_label: QLabel
    count_label: QLabel
    grip: CustomSizeGrip

    def _dlg(self) -> ModBrowserDialog:
        """Returns `self` typed as the composed `ModBrowserDialog`."""
        return cast("ModBrowserDialog", self)

    @property
    def _settings(self) -> AppSettings:
        return self.settings_manager.settings

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )

    def prepare_for_show(self) -> None:
        """Restores RPC context and triggers deferred initial load on first open."""
        DiscordRPCManager.get().push_context(
            "mod_browser",
            details="Browsing Mods",
            state="Just Browsing",
            widget=self,
        )
        if not self._initial_load_started:
            QTimer.singleShot(0, self._dlg()._on_initial_load)

    def force_close(self) -> None:
        """Permanently closes the cached Mod Browser without destroying live workers."""
        self._force_close = True
        self._render_generation += 1
        self._pending_render_items.clear()
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        """Hides when cached; detaches tracked workers cleanly on permanent shutdown."""
        DiscordRPCManager.get().pop_context("mod_browser")
        if not self._force_close:
            self.hide()
            event.ignore()
            return
        self._render_generation += 1
        self._pending_render_items.clear()
        for worker in list(self._active_workers):
            for sig_name in ("sync_completed", "install_completed", "check_completed"):
                sig = getattr(worker, sig_name, None)
                if sig is None:
                    continue
                try:
                    sig.disconnect()
                except (RuntimeError, TypeError):
                    pass
        self._active_workers.clear()
        super().closeEvent(event)

    def _center_window(self) -> None:
        screen: QScreen = QGuiApplication.primaryScreen()
        if not screen:
            return
        screen_geom: QRect = screen.availableGeometry()
        window_geom: QRect = self.frameGeometry()
        window_geom.moveCenter(screen_geom.center())
        self.move(window_geom.topLeft())

    def _show_loading(self, text: str = "Loading...") -> None:
        """Displays the indeterminate loading progress bar and disables action buttons."""
        self.loading_status_lbl.setText(text)
        self.loading_widget.setVisible(True)
        self.refresh_btn.setEnabled(False)
        self.cloud_btn.setEnabled(False)

    def _hide_loading(self) -> None:
        """Hides the loading progress bar and re-enables action buttons."""
        self.loading_widget.setVisible(False)
        self.refresh_btn.setEnabled(True)
        self.cloud_btn.setEnabled(True)

    def _cleanup_worker(self, worker: QThread) -> None:
        """Safely removes a finished worker from the active workers registry."""
        if worker in self._active_workers:
            self._active_workers.remove(worker)
