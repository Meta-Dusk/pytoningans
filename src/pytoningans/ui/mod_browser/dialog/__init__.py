"""
PyToNingans Mod Browser - Main Dialog Window
============================================
The core in-app interface for discovering, searching, inspecting, installing,
updating, rating, and publishing GitHub-hosted community mods and modpacks.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ....core.discord_rpc import DiscordRPCManager
from ....core.settings import SettingsManager
from ....utils import get_main_icon
from ...hints import set_window_help_topic
from ...mod_editor.components import CustomSizeGrip
from ...title_bar import CustomTitleBar
from ...tutorial import TourId, create_titlebar_tour_button
from ..auth import AuthManager
from ..client import ModBrowserClient
from ..components import FilterBarWidget
from .actions_mixin import ModBrowserActionsMixin
from .base import ModBrowserDialogBase
from .header_mixin import ModBrowserHeaderMixin

if TYPE_CHECKING:
    from ....core.mod_manager import ModManager
    from ...main_menu import MainMenu


class ModBrowserDialog(
    ModBrowserHeaderMixin,
    ModBrowserActionsMixin,
    ModBrowserDialogBase,
):
    """Full-featured community mod browser dialog window."""

    def __init__(
        self,
        mod_manager: ModManager,
        parent: Optional[QWidget] = None,
        *,
        main_menu: Optional[MainMenu] = None,
        defer_initial_load: bool = False,
    ) -> None:
        super().__init__(parent)
        self.mod_manager = mod_manager
        self.main_menu = main_menu
        self.client = ModBrowserClient(self.mod_manager.mods_dir)
        self.auth = AuthManager.get()
        self.settings_manager = SettingsManager.get()
        self._active_workers = []
        self._force_close = False
        self._initial_load_started = False
        self._render_generation = 0
        self._pending_render_items = []
        self._pending_render_installed = 0
        self._pending_render_total = 0
        self._pending_installed_versions = {}
        self._cards = []

        self.setWindowTitle("Community Mod Browser")
        self.setWindowIcon(get_main_icon())
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.resize(940, 700)
        self.setMinimumSize(800, 540)

        self._setup_ui()

        self.auth.auth_state_changed.connect(self._update_auth_ui)
        self.auth.session_expired.connect(self._on_session_expired)
        self.auth.check_session_validity()
        self._update_auth_ui(self.auth.current_user)
        if self.auth._store.last_expiry_reason:
            expiry_notice: str = self.auth._store.last_expiry_reason
            self.auth._store.last_expiry_reason = None
            QMessageBox.information(self, "Session Expired", expiry_notice)

        self.settings_manager.settings_changed.connect(self._update_debug_visibility)

        self.debug_btn.setVisible(self._settings.enable_debug_mode)
        self.admin_verify_btn.setVisible(False)
        self._update_status_indicator()
        self._center_window()

        if self.client.is_online and self.client.cloud.is_configured:
            self._show_loading("Connecting to Supabase Cloud and syncing catalog...")

        DiscordRPCManager.get().push_context(
            "mod_browser",
            details="Browsing Mods",
            state="Just Browsing",
            widget=self,
        )
        if not defer_initial_load:
            QTimer.singleShot(0, self._on_initial_load)

    def _on_initial_load(self) -> None:
        """Starts initial catalog sync and admin check after the window is shown."""
        if self._initial_load_started:
            return
        self._initial_load_started = True
        self._update_admin_verify_visibility()
        self._refresh_catalog()

    def _setup_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.title_bar = CustomTitleBar(self, "Community Mod Browser")
        self.title_bar.add_action_widget(
            create_titlebar_tour_button(self, TourId.MOD_BROWSER)
        )
        set_window_help_topic(self, "builtin:mod_manager")
        main_layout.addWidget(self.title_bar)

        content = QWidget(self)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(16, 14, 16, 12)
        content_layout.setSpacing(12)

        content_layout.addLayout(self._build_header_bar())

        self.filter_bar = FilterBarWidget(self)
        self.filter_bar.filters_changed.connect(self._apply_filters)
        content_layout.addWidget(self.filter_bar)

        self.loading_widget = QWidget(content)
        loading_layout = QVBoxLayout(self.loading_widget)
        loading_layout.setContentsMargins(0, 2, 0, 2)
        loading_layout.setSpacing(4)

        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("IndeterminateBar")
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setFixedHeight(4)
        self.progress_bar.setTextVisible(False)
        loading_layout.addWidget(self.progress_bar)

        self.loading_status_lbl = QLabel("Connecting to community catalog...")
        self.loading_status_lbl.setStyleSheet(
            "font-size: 11px; color: #89b4fa; font-style: italic;"
        )
        loading_layout.addWidget(self.loading_status_lbl)

        self.loading_widget.setVisible(False)
        content_layout.addWidget(self.loading_widget)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        self.cards_container = QWidget(self.scroll_area)
        self.cards_layout = QVBoxLayout(self.cards_container)
        self.cards_layout.setContentsMargins(0, 4, 0, 4)
        self.cards_layout.setSpacing(10)
        self.cards_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.empty_label = QLabel(
            "No mods found matching your search criteria.", self.cards_container
        )
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setStyleSheet(
            "color: #6c7086; font-size: 13px; font-style: italic; margin-top: 40px;"
        )
        self.empty_label.setVisible(False)
        self.cards_layout.addWidget(self.empty_label)

        self.scroll_area.setWidget(self.cards_container)
        content_layout.addWidget(self.scroll_area, stretch=1)

        footer_layout = QHBoxLayout()
        self.count_label = QLabel("Loading community catalog...")
        self.count_label.setObjectName("HelperText")
        self.count_label.setStyleSheet("font-size: 11px;")
        footer_layout.addWidget(self.count_label)
        footer_layout.addStretch()

        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.close)
        footer_layout.addWidget(close_btn)

        content_layout.addLayout(footer_layout)
        main_layout.addWidget(content)

        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)

    def refresh_theme(self) -> None:
        """Re-applies themed colors and rebuilds rendered cards on theme switch."""
        from ...theme import get_active_palette

        p = get_active_palette()
        self.loading_status_lbl.setStyleSheet(
            f"font-size: 11px; color: {p.link_btn_text}; font-style: italic;"
        )
        self.empty_label.setStyleSheet(
            f"color: {p.helper_text}; font-size: 13px; "
            "font-style: italic; margin-top: 40px;"
        )
        self._update_status_indicator()
        self._update_auth_ui(self.auth.current_user)
        if self._cards or self.isVisible():
            self._apply_filters()


__all__ = ["ModBrowserDialog"]
