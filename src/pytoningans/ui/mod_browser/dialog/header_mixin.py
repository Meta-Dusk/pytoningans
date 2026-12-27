"""Header bars, account menu, cloud status, debug tools, and admin verification."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QMenu,
    QMessageBox,
    QPushButton,
)
from shiboken6 import isValid

from ...settings_dialog import SettingsDialog, SettingsTab
from ...theme import IconLabel, UiIcon, apply_button_icon, get_themed_icon, repolish
from ..async_workers import AdminCheckWorker, track_worker
from ..components import AuthDialog, VerificationDialog
from .base import ModBrowserDialogBase

if TYPE_CHECKING:
    from PySide6.QtGui import QAction

    from ..auth import UserProfile


class ModBrowserHeaderMixin(ModBrowserDialogBase):
    """Builds and manages the primary/secondary header bars of ModBrowserDialog."""

    def _build_primary_bar(self) -> QHBoxLayout:
        dlg = self._dlg()
        primary_layout = QHBoxLayout()
        primary_layout.setSpacing(10)

        self.status_badge = IconLabel(
            "Offline Catalog",
            icon_name=UiIcon.DOT,
            icon_size=10,
            icon_color="#38bdf8",
            spacing=5,
        )
        self.status_badge.setObjectName("StatusBadgeOffline")
        primary_layout.addWidget(self.status_badge)

        self.cloud_btn = QPushButton("Connect to Cloud")
        self.cloud_btn.setObjectName("PrimaryBtn")
        self.cloud_btn.setToolTip(
            "Connect to Supabase Cloud to view live community catalog"
        )
        self.cloud_btn.clicked.connect(self._on_cloud_toggle_clicked)
        primary_layout.addWidget(self.cloud_btn)

        primary_layout.addStretch()

        self.auth_btn = QPushButton("Sign In / Register")
        self.auth_btn.setObjectName("SecondaryBtn")
        self.auth_btn.clicked.connect(self._on_auth_btn_clicked)
        primary_layout.addWidget(self.auth_btn)

        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.setToolTip("Reload community catalog")
        self.refresh_btn.clicked.connect(dlg._refresh_catalog)
        primary_layout.addWidget(self.refresh_btn)

        self.collections_btn = QPushButton("Collections")
        apply_button_icon(self.collections_btn, UiIcon.FLAT_LIST, size=13)
        self.collections_btn.setToolTip(
            "Browse, save, and publish community mod collections"
        )
        self.collections_btn.clicked.connect(self._on_collections_clicked)
        primary_layout.addWidget(self.collections_btn)

        self.publish_btn = QPushButton("Publish Mod/Pack")
        self.publish_btn.setToolTip(
            "Publish your GitHub-hosted mod or pack to the community"
        )
        self.publish_btn.setObjectName("PrimaryBtn")
        self.publish_btn.clicked.connect(dlg._on_publish_clicked)
        primary_layout.addWidget(self.publish_btn)

        return primary_layout

    def _build_secondary_bar(self) -> QHBoxLayout:
        secondary_layout = QHBoxLayout()
        secondary_layout.setSpacing(10)

        self.debug_btn = QPushButton("Debug")
        apply_button_icon(self.debug_btn, UiIcon.ARROW_DOWN, size=11)
        self.debug_btn.setObjectName("SecondaryBtn")
        self.debug_btn.setToolTip("Developer and Testing Tools")
        self.debug_btn.clicked.connect(self._on_debug_btn_clicked)
        secondary_layout.addWidget(self.debug_btn)

        self.admin_verify_btn = QPushButton("(Admin) Verify Mods")
        apply_button_icon(self.admin_verify_btn, UiIcon.ARROW_DOWN, size=11)
        self.admin_verify_btn.setObjectName("SecondaryBtn")
        self.admin_verify_btn.setToolTip(
            "Review and approve/reject pending mod submissions"
        )
        self.admin_verify_btn.clicked.connect(self._open_verification_panel)
        secondary_layout.addWidget(self.admin_verify_btn)

        return secondary_layout

    def _on_collections_clicked(self) -> None:
        """Opens Mod Collections dialog directly on the Community Collections tab."""
        from ...mod_collections import ModCollectionsDialog

        dlg = ModCollectionsDialog(
            self.mod_manager,
            main_menu=self.main_menu,
            initial_tab=1,
            parent=self,
        )
        dlg.collections_applied.connect(self._dlg()._apply_filters)
        dlg.collections_applied.connect(self.mods_updated.emit)
        dlg.exec()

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
                    apply_button_icon(
                        self.auth_btn, UiIcon.CHECK, size=12, color="#10b981"
                    )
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
            info_action: QAction = menu.addAction(
                f"Logged in with {user.display_provider}"
            )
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

        action: QAction = menu.exec(
            self.auth_btn.mapToGlobal(self.auth_btn.rect().bottomLeft())
        )
        if action == profile_action:
            if self.main_menu is not None:
                self.main_menu.open_settings()
            else:
                settings_dlg = SettingsDialog(self)
                settings_dlg.set_tab(SettingsTab.CreatorProfile)
                result: int = settings_dlg.exec()
                print(
                    f"Opened settings panel, returned: {QDialog.DialogCode(result).name}"
                )
            self._update_auth_ui(self.auth.current_user)
        elif action == settings_action:
            dlg = AuthDialog(self)
            dlg.show_server_settings()
            dlg.exec()
        elif sign_out_action is not None and action == sign_out_action:
            self.auth.sign_out()
            self._update_auth_ui(None)
            QMessageBox.information(
                self,
                "Signed Out",
                "You have signed out of your cloud creator account.",
            )
        elif sign_in_action is not None and action == sign_in_action:
            AuthDialog(self).exec()

    def _update_status_indicator(self) -> None:
        """Updates the status badge and cloud toggle button for online/offline mode."""
        if self.client.is_online and self.client.cloud.is_configured:
            self.status_badge.setText("Cloud Sync Active")
            self.status_badge.set_icon(UiIcon.DOT, size=10, color="#10b981")
            self.status_badge.setObjectName("StatusBadgeOnline")
            self.cloud_btn.setText("Work Offline")
            self.cloud_btn.setObjectName("SecondaryBtn")
            self.cloud_btn.setToolTip(
                "Disconnect from cloud and switch to local offline catalog"
            )
        else:
            self.status_badge.setText("Offline Catalog")
            self.status_badge.set_icon(UiIcon.DOT, size=10, color="#38bdf8")
            self.status_badge.setObjectName("StatusBadgeOffline")
            self.cloud_btn.setText("Connect to Cloud")
            self.cloud_btn.setObjectName("PrimaryBtn")
            self.cloud_btn.setToolTip(
                "Connect to Supabase Cloud to view live community catalog"
            )

        repolish(self.status_badge)
        repolish(self.cloud_btn)

    def _on_cloud_toggle_clicked(self) -> None:
        """Toggles between Supabase Cloud live catalog and local offline mode."""
        dlg = self._dlg()
        if self.client.is_online:
            self.client.go_offline()
            self._update_status_indicator()
            dlg._apply_filters()
            return

        if not self.client.cloud.is_configured:
            auth_dlg = AuthDialog(self)
            auth_dlg.show_server_settings()
            auth_dlg.exec()
            if not self.client.cloud.is_configured:
                return
        dlg._start_cloud_sync()

    def _update_debug_visibility(self) -> None:
        """Toggles visibility of the debug tools menu based on developer settings."""
        self.debug_btn.setVisible(self._settings.enable_debug_mode)
        if not self._cards:
            self._dlg()._apply_filters()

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
        dlg = self._dlg()
        menu = QMenu(self)
        title_action: QAction = menu.addAction("Developer and Testing Tools")
        title_action.setEnabled(False)
        menu.addSeparator()

        seed_action: QAction = menu.addAction("Load Demo / Seed Catalog")
        seed_action.setToolTip(
            "Inject built-in demo mods into the catalog cache for offline testing"
        )

        clear_cache_action: QAction = menu.addAction("Clear Local Catalog Cache")
        clear_cache_action.setToolTip(
            "Wipe cached community items to test empty catalog state"
        )

        menu.addSeparator()
        settings_action = menu.addAction("Configure Developer Settings...")

        action: QAction = menu.exec(
            self.debug_btn.mapToGlobal(self.debug_btn.rect().bottomLeft())
        )
        if action == seed_action:
            added: int = self.client.load_seed_catalog()
            dlg._apply_filters()
            QMessageBox.information(
                self,
                "Demo Catalog Loaded",
                f"Injected {added} demo mods into your local catalog.",
            )
        elif action == clear_cache_action:
            self.client.clear_catalog_cache()
            dlg._apply_filters()
            QMessageBox.information(
                self,
                "Cache Cleared",
                "Local community catalog cache has been reset.",
            )
        elif action == settings_action:
            if self.main_menu is not None:
                self.main_menu.open_settings()
            else:
                settings_dlg = SettingsDialog(self)
                settings_dlg.set_tab(SettingsTab.DeveloperAndDebugging)
                result: int = settings_dlg.exec()
                print(
                    f"Opened settings panel, returned: {QDialog.DialogCode(result).name}"
                )

    def _open_verification_panel(self) -> None:
        """Opens the admin verification dialog."""
        verification_dlg = VerificationDialog(self.client, self)
        result: int = verification_dlg.exec()
        print(
            f"Opened verification panel, returned: {QDialog.DialogCode(result).name}"
        )
        self._dlg()._apply_filters()
