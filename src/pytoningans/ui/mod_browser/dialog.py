"""
PyToNingans Mod Browser - Main Dialog Window
============================================
The core in-app interface for discovering, searching, inspecting, installing,
updating, rating, and publishing community mods and modpacks.
Integrates user accounts, offline fallback, and git-like release version management.
"""
from __future__ import annotations

import json, tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Optional, Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QIcon
from shiboken6 import isValid
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
    QWidget, QMessageBox, QFrame, QMenu, QProgressBar
)

from ...core.config_schema import CURRENT_CONFIG_VERSION
from ...core.constants import EntityType
from ...core.discord_rpc import DiscordRPCManager
from ...core.settings import SettingsManager
from ...utils import get_main_icon

from ...ui.theme import IconLabel, UiIcon, apply_button_icon, get_themed_icon, repolish
from ...ui.title_bar import CustomTitleBar
from ...ui.mod_editor.components import CustomSizeGrip
from ...ui.mod_inspector import ModInspectorDialog
from ...ui.settings_dialog import SettingsDialog, SettingsTab

from .auth import AuthManager, UserProfile
from .client import ModBrowserClient
from .models import CommunityModItem
from .async_workers import (
    AdminCheckWorker,
    CatalogSyncWorker,
    ModInstallWorker,
    track_worker,
)

from .components import (
    AuthDialog, ModCardWidget, FilterBarWidget, RatingDialog,
    PublishModDialog, VerificationDialog, UnpublishModDialog
)

if TYPE_CHECKING:
    from PySide6.QtCore import QThread, QRect
    from PySide6.QtGui import QCloseEvent, QResizeEvent, QScreen, QAction
    from ..main_menu import MainMenu
    from ...core.mod_manager import ModManager
    from ...core.settings import AppSettings

# TODO: Refactor ModBrowserDialog into different modules
class ModBrowserDialog(QDialog):
    """Full-featured community mod browser dialog window."""

    mods_updated = Signal()

    def __init__(
        self, mod_manager: ModManager, parent: Optional[QWidget] = None, *,
        main_menu: Optional[MainMenu] = None
    ) -> None:
        super().__init__(parent)
        self.mod_manager: ModManager = mod_manager
        self.main_menu: Optional[MainMenu] = main_menu
        self.client: ModBrowserClient = ModBrowserClient(self.mod_manager.mods_dir)
        self.auth: AuthManager = AuthManager.get()
        self.settings_manager: SettingsManager = SettingsManager.get()
        self._active_workers: list[Any] = []
        self._force_close: bool = False
        self._render_generation: int = 0
        self._pending_render_items: list[CommunityModItem] = []
        self._pending_render_installed: int = 0
        self._pending_render_total: int = 0

        self.setWindowTitle("Community Mod Browser")
        self.setWindowIcon(get_main_icon())
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.resize(940, 700); self.setMinimumSize(800, 540)

        self._cards: list[ModCardWidget] = []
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
        QTimer.singleShot(0, self._on_initial_load)

    def _on_initial_load(self) -> None:
        """Starts initial catalog sync and admin check after the window is shown."""
        self._update_admin_verify_visibility()
        self._refresh_catalog()
    
    @property
    def _settings(self) -> AppSettings:
        return self.settings_manager.settings

    def _setup_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0); main_layout.setSpacing(0)

        # Title bar with window controls
        self.title_bar = CustomTitleBar(self, "Community Mod Browser")
        main_layout.addWidget(self.title_bar)

        content = QWidget(self)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(16, 14, 16, 12); content_layout.setSpacing(12)

        # --- Primary Header and Actions Bar ---
        primary_layout = QHBoxLayout(); primary_layout.setSpacing(10)

        # Online Status Indicator and Cloud Connect Toggle
        self.status_badge = IconLabel(
            "Offline Catalog", icon_name=UiIcon.DOT, icon_size=10, icon_color="#38bdf8", spacing=5
        )
        self.status_badge.setObjectName("StatusBadgeOffline")
        primary_layout.addWidget(self.status_badge)

        self.cloud_btn = QPushButton("Connect to Cloud")
        self.cloud_btn.setObjectName("PrimaryBtn")
        self.cloud_btn.setToolTip("Connect to Supabase Cloud to view live community catalog")
        self.cloud_btn.clicked.connect(self._on_cloud_toggle_clicked)
        primary_layout.addWidget(self.cloud_btn)

        primary_layout.addStretch()

        # Creator Account / Sign-in Pill Button
        self.auth_btn = QPushButton("Sign In / Register")
        self.auth_btn.setObjectName("SecondaryBtn")
        self.auth_btn.clicked.connect(self._on_auth_btn_clicked)
        primary_layout.addWidget(self.auth_btn)

        # Refresh button
        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.setToolTip("Reload community catalog")
        self.refresh_btn.clicked.connect(self._refresh_catalog)
        primary_layout.addWidget(self.refresh_btn)

        # Publish Mod button
        self.publish_btn = QPushButton("Publish Mod/Pack")
        self.publish_btn.setToolTip("Package and publish your local mod or pack to the community")
        self.publish_btn.setObjectName("PrimaryBtn")
        self.publish_btn.clicked.connect(self._on_publish_clicked)
        primary_layout.addWidget(self.publish_btn)

        content_layout.addLayout(primary_layout)
        
        # --- Secondary Header and Actions Bar ---
        secondary_layout = QHBoxLayout()
        secondary_layout.setSpacing(10)
        
        # Debug Tools Menu Button (Visible only when Developer Mode is enabled in Settings)
        self.debug_btn = QPushButton("Debug")
        apply_button_icon(self.debug_btn, UiIcon.ARROW_DOWN, size=11)
        self.debug_btn.setObjectName("SecondaryBtn")
        self.debug_btn.setToolTip("Developer and Testing Tools")
        self.debug_btn.clicked.connect(self._on_debug_btn_clicked)
        secondary_layout.addWidget(self.debug_btn)
        
        # Admin Verification button (visible only to admins)
        self.admin_verify_btn = QPushButton("(Admin) Verify Mods")
        apply_button_icon(self.admin_verify_btn, UiIcon.ARROW_DOWN, size=11)
        self.admin_verify_btn.setObjectName("SecondaryBtn")
        self.admin_verify_btn.setToolTip("Review and approve/reject pending mod submissions")
        self.admin_verify_btn.clicked.connect(self._open_verification_panel)
        secondary_layout.addWidget(self.admin_verify_btn)
        
        content_layout.addLayout(secondary_layout)

        # --- Search and Filter Bar ---
        self.filter_bar = FilterBarWidget(self)
        self.filter_bar.filters_changed.connect(self._apply_filters)
        content_layout.addWidget(self.filter_bar)

        # --- Async Loading Indicator Bar ---
        self.loading_widget = QWidget(content)
        loading_layout = QVBoxLayout(self.loading_widget)
        loading_layout.setContentsMargins(0, 2, 0, 2); loading_layout.setSpacing(4)

        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("IndeterminateBar")
        self.progress_bar.setRange(0, 0); self.progress_bar.setFixedHeight(4)
        self.progress_bar.setTextVisible(False)
        loading_layout.addWidget(self.progress_bar)

        self.loading_status_lbl = QLabel("Connecting to community catalog...")
        self.loading_status_lbl.setStyleSheet("font-size: 11px; color: #89b4fa; font-style: italic;")
        loading_layout.addWidget(self.loading_status_lbl)

        self.loading_widget.setVisible(False)
        content_layout.addWidget(self.loading_widget)


        # --- Scrollable Mod Cards Area ---
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        self.cards_container = QWidget(self.scroll_area)
        self.cards_layout = QVBoxLayout(self.cards_container)
        self.cards_layout.setContentsMargins(0, 4, 0, 4); self.cards_layout.setSpacing(10)
        self.cards_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        # Empty state label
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

        # --- Footer Status Bar ---
        footer_layout = QHBoxLayout()
        self.count_label = QLabel("Loading community catalog...")
        self.count_label.setObjectName("HelperText")
        self.count_label.setStyleSheet("font-size: 11px;")
        footer_layout.addWidget(self.count_label)
        footer_layout.addStretch()

        close_btn = QPushButton("Close"); close_btn.clicked.connect(self.close)
        footer_layout.addWidget(close_btn)

        content_layout.addLayout(footer_layout)
        main_layout.addWidget(content)

        # Resize grip
        self.grip = CustomSizeGrip(self); self.grip.setFixedSize(16, 16)

    def _on_session_expired(self, reason: str) -> None:
        self._update_auth_ui(None)
        if self.isVisible():
            self.auth._store.last_expiry_reason = None
            QMessageBox.information(self, "Session Expired", reason)

    def _update_auth_ui(self, user: Optional[UserProfile]) -> None:
        """Updates the top bar account badge according to the current session."""
        creator: str = self.auth.get_creator_name()
        if user is not None and not user.id.startswith("local_"):
            if user.is_developer:
                self.auth_btn.setText(f"{user.username} (Dev)")
                apply_button_icon(self.auth_btn, UiIcon.STAR, size=12, color="#cba6f7")
                self.auth_btn.setObjectName("AuthBtnDev")
            else:
                self.auth_btn.setText(user.username)
                if "github" in user.providers or "google" in user.providers:
                    apply_button_icon(self.auth_btn, UiIcon.CHECK, size=12, color="#10b981")
                else:
                    self.auth_btn.setIcon(QIcon())
                self.auth_btn.setObjectName("AuthBtnUser")
        else:
            self.auth_btn.setText(f"{creator} (Profile)")
            self.auth_btn.setIcon(QIcon())
            self.auth_btn.setObjectName("AuthBtnProfile")
        repolish(self.auth_btn)

    def _on_auth_btn_clicked(self) -> None:
        """Opens user account options menu or launches Profile settings."""
        user: Optional[UserProfile] = self.auth.current_user
        menu = QMenu(self)

        profile_action: QAction = menu.addAction("Creator Profile")
        menu.addSeparator()

        sign_in_action: Optional[QAction] = None
        sign_out_action: Optional[QAction] = None

        if user is not None and not user.id.startswith("local_"):
            info_action: QAction = menu.addAction(f"Logged in with {user.display_provider}")
            info_action.setEnabled(False)
            email_action: QAction = menu.addAction(f"Account: {user.email}")
            email_action.setEnabled(False)
            if user.github_username:
                gh_action: QAction = menu.addAction(f"GitHub: {user.github_username}")
                gh_action.setEnabled(False)
            if user.is_developer:
                dev_action: QAction = menu.addAction(
                    get_themed_icon(UiIcon.STAR, size=13, color="#cba6f7"),
                    "Role: Core Developer",
                )
                dev_action.setEnabled(False)
            menu.addSeparator()
            settings_action: QAction = menu.addAction(
                get_themed_icon(UiIcon.CLOUD, size=13),
                "Cloud Connection Settings",
            )
            sign_out_action = menu.addAction("Sign Out")
        else:
            settings_action = menu.addAction(
                get_themed_icon(UiIcon.CLOUD, size=13),
                "Cloud Connection Settings",
            )
            sign_in_action = menu.addAction("Sign In / Register (Cloud)")

        action: QAction = menu.exec(self.auth_btn.mapToGlobal(self.auth_btn.rect().bottomLeft()))
        if action == profile_action:
            if self.main_menu is not None:
                self.main_menu.open_settings()
            else:
                settings_dlg = SettingsDialog(self)
                settings_dlg.set_tab(SettingsTab.CreatorProfile)
                result: int = settings_dlg.exec()
                print(f"Opened verification panel, returned: {QDialog.DialogCode(result).name}")
            self._update_auth_ui(self.auth.current_user)
        elif action == settings_action:
            dlg = AuthDialog(self)
            dlg.show_server_settings()
            dlg.exec()
        elif sign_out_action is not None and action == sign_out_action:
            self.auth.sign_out()
            self._update_auth_ui(None)
            QMessageBox.information(
                self, "Signed Out", "You have signed out of your cloud creator account."
            )
        elif sign_in_action is not None and action == sign_in_action:
            dlg = AuthDialog(self)
            dlg.exec()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height()
        )

    def prepare_for_show(self) -> None:
        """Restores RPC context when re-showing the cached Mod Browser dialog."""
        DiscordRPCManager.get().push_context(
            "mod_browser",
            details="Browsing Mods",
            state="Just Browsing",
            widget=self,
        )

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
        if not screen: return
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
        """Safely removes finished worker from active workers registry."""
        if worker in self._active_workers:
            self._active_workers.remove(worker)

    def _update_status_indicator(self) -> None:
        """Updates the status badge and cloud toggle button to reflect online/offline mode."""
        if self.client.is_online and self.client.cloud.is_configured:
            self.status_badge.setText("Cloud Sync Active")
            self.status_badge.set_icon(UiIcon.DOT, size=10, color="#10b981")
            self.status_badge.setObjectName("StatusBadgeOnline")
            self.cloud_btn.setText("Work Offline"); self.cloud_btn.setObjectName("SecondaryBtn")
            self.cloud_btn.setToolTip("Disconnect from cloud and switch to local offline catalog")
        else:
            self.status_badge.setText("Offline Catalog")
            self.status_badge.set_icon(UiIcon.DOT, size=10, color="#38bdf8")
            self.status_badge.setObjectName("StatusBadgeOffline")
            self.cloud_btn.setText("Connect to Cloud"); self.cloud_btn.setObjectName("PrimaryBtn")
            self.cloud_btn.setToolTip("Connect to Supabase Cloud to view live community catalog")

        self.status_badge.style().unpolish(self.status_badge)
        self.status_badge.style().polish(self.status_badge)
        self.cloud_btn.style().unpolish(self.cloud_btn)
        self.cloud_btn.style().polish(self.cloud_btn)

    def _on_cloud_toggle_clicked(self) -> None:
        """Toggles between Supabase Cloud live catalog and local offline catalog mode."""
        if self.client.is_online:
            self.client.go_offline()
            self._update_status_indicator()
            self._apply_filters()
        else:
            if not self.client.cloud.is_configured:
                dlg = AuthDialog(self)
                dlg.show_server_settings()
                dlg.exec()
                if not self.client.cloud.is_configured:
                    return
            self._start_cloud_sync()

    def _start_cloud_sync(self) -> None:
        """Asynchronously syncs community catalog from Supabase via background worker."""
        self._show_loading("Connecting to Supabase Cloud and syncing catalog...")
        worker = CatalogSyncWorker(self.client, parent=None)
        self._active_workers.append(worker)
        track_worker(worker)
        worker.sync_completed.connect(self._on_sync_completed)
        worker.finished.connect(lambda: self._cleanup_worker(worker))
        worker.start()

    def _on_sync_completed(self, success: bool, message: str, count: int) -> None:
        """Callback invoked when catalog synchronization completes."""
        if not isValid(self) or not isValid(self.loading_widget):
            return
        self._hide_loading()
        self._update_status_indicator()
        self._apply_filters()
        if not success:
            QMessageBox.warning(
                self, "Cloud Connection",
                f"Could not connect to Supabase Cloud:\n{message}\n\nRunning in offline catalog mode.",
            )

    def _refresh_catalog(self, *, clear_cache: bool = True) -> None:
        """Refreshes catalog entries either from live cloud or local offline storage."""
        if clear_cache:
            self.client.clear_catalog_cache()
        if self.client.is_online and self.client.cloud.is_configured:
            self._start_cloud_sync()
        else:
            self.client.go_offline()
            self._update_status_indicator()
            self._apply_filters()

    def _apply_filters(self) -> None:
        """Re-queries the client and updates the rendered card widgets."""
        query: str = self.filter_bar.query
        category: str = self.filter_bar.category
        sort_by: str = self.filter_bar.sort_by
        installed_only: bool = self.filter_bar.installed_only

        mod_items: list[CommunityModItem] = self.client.fetch_mods(
            query=query,
            category=category,
            sort_by=sort_by,
            installed_only=installed_only,
        )

        self._render_generation += 1
        gen: int = self._render_generation
        self._pending_render_items = []

        self.cards_container.setUpdatesEnabled(False)
        try:
            for card in self._cards:
                card.hide()
                self.cards_layout.removeWidget(card)
                card.deleteLater()
            self._cards.clear()

            if not mod_items:
                if self._settings.enable_debug_mode:
                    self.empty_label.setText(
                        "No mods found matching your search criteria.\n"
                        "(Developer Mode Active: Use 'Debug' above to load sample mods)"
                    )
                else:
                    self.empty_label.setText("No mods found matching your search criteria.")
                self.empty_label.setVisible(True)
                self.count_label.setText("0 mods found")
                return

            self.empty_label.setVisible(False)
            self._pending_render_items = list(mod_items)
            self._pending_render_total = len(mod_items)
            self._pending_render_installed = sum(
                1 for item in mod_items if item.is_installed
            )
            self.count_label.setText(
                f"Loading {self._pending_render_total} mods..."
            )
        finally:
            self.cards_container.setUpdatesEnabled(True)

        self._render_cards_batch(gen)

    def _render_cards_batch(self, gen: int, batch_size: int = 6) -> None:
        if (
            gen != self._render_generation or
            not isValid(self) or
            not isValid(self.cards_container)
        ):
            return

        chunk: list[CommunityModItem] = self._pending_render_items[:batch_size]
        del self._pending_render_items[:batch_size]
        if chunk:
            self.cards_container.setUpdatesEnabled(False)
            try:
                for mod_item in chunk:
                    card = ModCardWidget(
                        mod_item,
                        parent=self.cards_container,
                        online_mode=self._settings.online_mode,
                        mods_dir=self.mod_manager.mods_dir,
                    )
                    card.install_requested.connect(self._on_install_requested)
                    card.uninstall_requested.connect(self._on_uninstall_requested)
                    card.update_requested.connect(self._on_update_requested)
                    card.inspect_requested.connect(self._on_inspect_requested)
                    card.rate_requested.connect(self._on_rate_requested)
                    card.publish_requested.connect(self._on_card_publish_requested)
                    card.unpublish_requested.connect(self._on_unpublish_requested)

                    self.cards_layout.addWidget(card)
                    self._cards.append(card)
            finally:
                self.cards_container.setUpdatesEnabled(True)

        if self._pending_render_items:
            QTimer.singleShot(0, lambda g=gen: self._render_cards_batch(g))
        else:
            self.count_label.setText(
                f"Showing {self._pending_render_total} mods "
                f"({self._pending_render_installed} installed)"
            )

    def _on_card_publish_requested(self, item: CommunityModItem) -> None:
        """Opens publish dialog with this specific local mod/modpack preselected."""
        print(f"Attempting to publish mod: {item.id}")
        publish_dlg = PublishModDialog(
            self.mod_manager, self.client, self, selected_mod_id=item.id
        )
        if publish_dlg.exec() == QDialog.DialogCode.Accepted:
            self._apply_filters()

    def _on_install_requested(self, item: CommunityModItem) -> None:
        """Asynchronously installs a community mod or modpack package."""
        self._show_loading(f"Downloading and installing '{item.name}'...")
        worker = ModInstallWorker(self.client, item, action="install", parent=None)
        self._active_workers.append(worker)
        track_worker(worker)
        worker.install_completed.connect(self._on_install_completed)
        worker.finished.connect(lambda: self._cleanup_worker(worker))
        worker.start()

    def _on_update_requested(self, item: CommunityModItem) -> None:
        """Asynchronously updates an installed mod or modpack to the latest catalog release."""
        self._show_loading(f"Updating '{item.name}' to version {item.version}...")
        worker = ModInstallWorker(self.client, item, action="update", parent=None)
        self._active_workers.append(worker)
        track_worker(worker)
        worker.install_completed.connect(self._on_install_completed)
        worker.finished.connect(lambda: self._cleanup_worker(worker))
        worker.start()

    def _on_install_completed(self, success: bool, message: str, item: CommunityModItem) -> None:
        """Callback invoked when background download/install/update finishes."""
        if not isValid(self) or not isValid(self.loading_widget):
            return
        self._hide_loading()
        if success:
            QMessageBox.information(self, "Installation Complete", message)
            self._apply_filters()
            self.mods_updated.emit()
        else:
            QMessageBox.critical(self, "Installation Error", message)

    def _on_uninstall_requested(self, item: CommunityModItem) -> None:
        """Prompts and removes an installed mod or modpack."""
        confirm: QMessageBox.StandardButton = QMessageBox.question(
            self,
            "Confirm Uninstall",
            (
                f"Are you sure you want to uninstall '{item.name}'?\n"
                "This will remove its local files from your mods directory."
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return

        success, message = self.client.uninstall_mod(item)
        if success:
            QMessageBox.information(self, "Uninstalled", message)
            self._apply_filters()
            self.mods_updated.emit()
        else:
            QMessageBox.critical(self, "Uninstall Error", message)

    def _on_inspect_requested(self, item: CommunityModItem) -> None:
        """Inspects package file structure, source code, and AST safety audit."""
        target_dir: Path = self.mod_manager.mods_dir / item.id
        if target_dir.exists():
            dialog = ModInspectorDialog(target_dir, self)
            DiscordRPCManager.get().push_context(
                "mod_browser:inspect",
                details="Browsing Mods",
                state=f"Inspecting {item.name}",
                widget=dialog,
            )
            try:
                dialog.exec()
            finally:
                DiscordRPCManager.get().pop_context("mod_browser:inspect")
            return
        with tempfile.TemporaryDirectory() as temp_dir:
            preview_dir: Path = Path(temp_dir) / item.id
            preview_dir.mkdir(parents=True, exist_ok=True)

            if item.is_pack:
                (preview_dir / "pack.json").write_text(
                    json.dumps({
                        "id": item.id,
                        "name": item.name,
                        "version": item.version,
                        "author": item.author,
                        "description": item.description,
                    }, indent=2),
                    encoding="utf-8",
                )
                (preview_dir / "pack.py").write_text(
                    f'"""Shared controller for {item.name}."""\n'
                    "from pytoningans.core.api import BaseModPack, PackMenuAction\n\n"
                    "class PackController(BaseModPack):\n"
                    "    def on_pack_loaded(self) -> None:\n"
                    "        pass\n",
                    encoding="utf-8",
                )
                for entity_name in item.contained_entities:
                    slug: str = entity_name.lower().replace(" ", "_")
                    entity_path: Path = preview_dir / "entities" / slug
                    entity_path.mkdir(parents=True, exist_ok=True)
                    (entity_path / "config.json").write_text(
                        json.dumps({
                            "name": entity_name,
                            "entity_type": EntityType.ENTITY.value,
                            "version": CURRENT_CONFIG_VERSION,
                        }, indent=2),
                        encoding="utf-8",
                    )
                    self.client._create_placeholder_sprite(entity_path / "sprite_sheet.png")
            else:
                (preview_dir / "config.json").write_text(
                    json.dumps({
                        "name": item.name,
                        "entity_type": item.entity_type,
                        "version": CURRENT_CONFIG_VERSION,
                    }, indent=2),
                    encoding="utf-8",
                )
                self.client._create_placeholder_sprite(preview_dir / "sprite_sheet.png")

            dialog = ModInspectorDialog(preview_dir, self)
            DiscordRPCManager.get().push_context(
                "mod_browser:inspect",
                details="Browsing Mods",
                state=f"Inspecting {item.name}",
                widget=dialog,
            )
            try:
                dialog.exec()
            finally:
                DiscordRPCManager.get().pop_context("mod_browser:inspect")

    def _on_rate_requested(self, item: CommunityModItem) -> None:
        """Opens rating dialog to submit a score."""
        rating_dlg = RatingDialog(item, self)
        if rating_dlg.exec() == QDialog.DialogCode.Accepted:
            score = float(rating_dlg.selected_rating)
            success, msg = self.client.rate_mod(item.id, score)
            if success:
                QMessageBox.information(self, "Rating Submitted", msg)
                self._apply_filters()
            else:
                QMessageBox.warning(self, "Rating Failed", msg)

    def _on_publish_clicked(self) -> None:
        """Opens the publish mod dialog, requiring creator account authentication."""
        if not self.auth.is_authenticated:
            auth_dlg = AuthDialog(self)
            if auth_dlg.exec() != QDialog.DialogCode.Accepted:
                return

        publish_dlg = PublishModDialog(self.mod_manager, self.client, self)
        if publish_dlg.exec() == QDialog.DialogCode.Accepted:
            self._refresh_catalog()
            self.mods_updated.emit()

    def _update_debug_visibility(self) -> None:
        """Toggles visibility of the debug tools menu based on developer settings."""
        self.debug_btn.setVisible(self._settings.enable_debug_mode)
        if not self._cards:
            self._apply_filters()
    
    def _update_admin_verify_visibility(self) -> None:
        """Asynchronously checks admin status and updates the admin verify button."""
        worker = AdminCheckWorker(self.client.cloud, parent=None)
        self._active_workers.append(worker)
        track_worker(worker)

        def _on_admin_checked(is_admin: bool) -> None:
            if not isValid(self) or not isValid(self.admin_verify_btn):
                return
            self.admin_verify_btn.setVisible(is_admin)

        worker.check_completed.connect(_on_admin_checked)
        worker.finished.connect(lambda: self._cleanup_worker(worker))
        worker.start()

    def _on_debug_btn_clicked(self) -> None:
        """Opens developer and testing tools popup menu."""
        menu = QMenu(self)
        title_action: QAction = menu.addAction("Developer and Testing Tools")
        title_action.setEnabled(False)
        menu.addSeparator()

        seed_action: QAction = menu.addAction("Load Demo / Seed Catalog")
        seed_action.setToolTip("Inject built-in demo mods into the catalog cache for offline testing")

        clear_cache_action: QAction = menu.addAction("Clear Local Catalog Cache")
        clear_cache_action.setToolTip("Wipe cached community items to test empty catalog state")

        menu.addSeparator()
        settings_action = menu.addAction("Configure Developer Settings...")

        action: QAction = menu.exec(self.debug_btn.mapToGlobal(self.debug_btn.rect().bottomLeft()))
        if action == seed_action:
            added: int = self.client.load_seed_catalog()
            self._apply_filters()
            QMessageBox.information(
                self, "Demo Catalog Loaded", f"Injected {added} demo mods into your local catalog."
            )
        elif action == clear_cache_action:
            self.client.clear_catalog_cache()
            self._apply_filters()
            QMessageBox.information(
                self, "Cache Cleared", "Local community catalog cache has been reset."
            )
        elif action == settings_action:
            if self.main_menu is not None:
                self.main_menu.open_settings()
            else:
                settings_dlg = SettingsDialog(self)
                settings_dlg.set_tab(SettingsTab.DeveloperAndDebugging)
                result: int = settings_dlg.exec()
                print(f"Opened settings panel, returned: {QDialog.DialogCode(result).name}")
    
    def _open_verification_panel(self) -> None:
        """Opens the verification dialog, available to only the admins."""
        verification_dlg = VerificationDialog(self.client, self)
        result: int = verification_dlg.exec()
        print(f"Opened verification panel, returned: {QDialog.DialogCode(result).name}")
        self._apply_filters()
    
    def _on_unpublish_requested(self, mod_item: CommunityModItem) -> None:
        """Opens the unpublish modal dialog."""
        unpublish_dlg = UnpublishModDialog(mod_item, self)
        result: int = unpublish_dlg.exec()
        print(f"Opened unpublish panel, returned: {QDialog.DialogCode(result).name}")
        if result != QDialog.DialogCode.Accepted: return
        
        success, msg = self.client.unpublish_mod(mod_item.id)
        print(f"[unpublish_request] {msg}")
        mod_pack_type: str = "Modpack" if mod_item.is_pack else "Mod"
        
        if success:
            QMessageBox.information(self, f"Unpublished {mod_pack_type}", msg)
            self._refresh_catalog()
        else:
            QMessageBox.critical(self, f"Failed to Unpublish {mod_pack_type}", msg)
    