"""Creator Profile & Cloud Accounts tab for SettingsDialog."""
from __future__ import annotations

import html
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QMetaObject, QObject, QUrl
from PySide6.QtGui import QDesktopServices, QIcon
from shiboken6 import isValid
from PySide6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayoutItem,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ...mod_browser.auth import AuthManager
from ...mod_browser.components.auth_dialog import AuthDialog
from ...theme import IconLabel, UiIcon, apply_button_icon, get_active_palette
from pytoningans.core.validation import (
    MAX_CREATOR_BIO_LEN,
    MAX_CREATOR_HANDLE_LEN,
    sanitize_github_username,
    validate_creator_bio,
    validate_creator_handle,
)
from pytoningans.utils import (
    AvatarLabel,
    get_avatar_cache_dir,
    get_github_icon,
    get_google_icon,
    run_async_task,
)
from ..helpers import create_separator
from .base_tab import BaseSettingsTab

if TYPE_CHECKING:
    from PySide6.QtGui import QAction
    from pytoningans.core.settings import AppSettings
    from ...mod_browser.auth import UserProfile
    from ...theme.tokens import ThemePalette


class ProfileTab(BaseSettingsTab):
    """Tab managing creator handle, bio, avatar, and GitHub/Google OAuth accounts."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._alive: bool = True
        self._saving_profile: bool = False
        self.destroyed.connect(self._mark_destroyed)
        self._setup_ui()
        self._auth_state_connection: Optional[QMetaObject.Connection] = (
            AuthManager.get().auth_state_changed.connect(
                self._on_auth_state_changed
            )
        )

    def _mark_destroyed(self) -> None:
        self._alive = False

    def _on_auth_state_changed(self, _user: Optional[UserProfile]) -> None:
        if not self._alive or not isValid(self):
            return
        self.update_profile_status_ui()

    def _setup_ui(self) -> None:
        profile_layout = QVBoxLayout(self)
        profile_layout.setContentsMargins(12, 12, 12, 12)
        profile_layout.setSpacing(10)

        profile_info = QLabel(
            "Manage your creator handle and community account.\n"
            "Your creator name is automatically assigned when authoring or publishing mods."
        )
        profile_info.setObjectName("HelperText")
        profile_info.setWordWrap(True)
        profile_layout.addWidget(profile_info)
        profile_layout.addWidget(create_separator())

        # Account Status Badge Card with Circular Avatar
        p = get_active_palette()
        self.profile_status_card = QFrame()
        self.profile_status_card.setFrameShape(QFrame.Shape.StyledPanel)
        self.profile_status_card.setStyleSheet(f"""
            QFrame {{
                background-color: {p.action_row_bg};
                border: 1px solid {p.action_row_border};
                border-radius: 6px;
            }}
        """)
        card_layout = QHBoxLayout(self.profile_status_card)
        card_layout.setContentsMargins(12, 10, 12, 10)
        card_layout.setSpacing(12)

        # Dynamic Circular Avatar Widget
        self.avatar_lbl = AvatarLabel(size=56, border_color="#89b4fa", border_width=2)
        card_layout.addWidget(self.avatar_lbl)

        # Status text, handle, badges, and avatar picture controls
        status_text_layout = QVBoxLayout()
        status_text_layout.setSpacing(3)

        name_badge_layout = QHBoxLayout()
        name_badge_layout.setSpacing(6)
        self.profile_name_title = QLabel("Creator: Modder")
        self.profile_name_title.setStyleSheet(
            f"font-size: 13px; font-weight: bold; color: {p.text_base};"
        )
        name_badge_layout.addWidget(self.profile_name_title)

        self.badges_layout = QHBoxLayout()
        self.badges_layout.setSpacing(4)
        name_badge_layout.addLayout(self.badges_layout)
        name_badge_layout.addStretch()
        status_text_layout.addLayout(name_badge_layout)

        self.profile_account_status = QLabel("Offline Local Profile (No Cloud Sync)")
        self.profile_account_status.setStyleSheet(
            f"font-size: 11px; color: {p.helper_text};"
        )
        status_text_layout.addWidget(self.profile_account_status)

        # Avatar picture action buttons
        avatar_btn_row = QHBoxLayout()
        avatar_btn_row.setSpacing(6)
        self.change_avatar_btn = QPushButton("Change Picture...")
        self.change_avatar_btn.setObjectName("SecondaryBtn")
        self.change_avatar_btn.setStyleSheet("padding: 2px 8px; font-size: 10px;")
        self.change_avatar_btn.clicked.connect(self._on_change_avatar_clicked)
        avatar_btn_row.addWidget(self.change_avatar_btn)

        self.reset_avatar_btn = QPushButton("Reset Picture")
        self.reset_avatar_btn.setStyleSheet(
            f"padding: 2px 8px; font-size: 10px; color: {p.helper_text};"
        )
        self.reset_avatar_btn.clicked.connect(self._on_reset_avatar_clicked)
        avatar_btn_row.addWidget(self.reset_avatar_btn)
        avatar_btn_row.addStretch()
        status_text_layout.addLayout(avatar_btn_row)

        card_layout.addLayout(status_text_layout, stretch=1)

        self.auth_action_btn = QPushButton("Connect Cloud")
        self.auth_action_btn.setObjectName("SecondaryBtn")
        self.auth_action_btn.clicked.connect(self._on_profile_auth_action)
        card_layout.addWidget(self.auth_action_btn)

        profile_layout.addWidget(self.profile_status_card)

        # Connected Services & Verification Card
        conn_header = QLabel("Connected Accounts and Verification:")
        conn_header.setObjectName("SectionHeader")
        profile_layout.addWidget(conn_header)

        self.conn_card = QFrame()
        self.conn_card.setStyleSheet(f"""
            QFrame {{
                background-color: {p.action_row_bg};
                border: 1px solid {p.action_row_border};
                border-radius: 6px;
                padding: 4px;
            }}
        """)
        conn_layout = QVBoxLayout(self.conn_card)
        conn_layout.setContentsMargins(10, 8, 10, 8)
        conn_layout.setSpacing(8)

        # GitHub row
        gh_row = QHBoxLayout()
        gh_row.setSpacing(10)
        gh_icon_lbl = QLabel()
        gh_icon_lbl.setPixmap(get_github_icon().pixmap(18, 18))
        gh_row.addWidget(gh_icon_lbl)
        gh_title = QLabel("GitHub Account:")
        gh_title.setStyleSheet(
            f"font-weight: bold; font-size: 12px; color: {p.text_base}; min-width: 105px;"
        )
        gh_row.addWidget(gh_title)

        self.gh_status_lbl = QLabel("Not connected")
        self.gh_status_lbl.setStyleSheet(f"font-size: 11px; color: {p.helper_text};")
        gh_row.addWidget(self.gh_status_lbl, stretch=1)

        self.gh_action_btn = QPushButton("Connect GitHub")
        self.gh_action_btn.setStyleSheet("padding: 3px 10px; font-size: 11px;")
        self.gh_action_btn.clicked.connect(self._on_github_action_clicked)
        gh_row.addWidget(self.gh_action_btn)
        conn_layout.addLayout(gh_row)

        line_sep = QFrame()
        line_sep.setFrameShape(QFrame.Shape.HLine)
        line_sep.setStyleSheet(f"background-color: {p.menu_separator}; max-height: 1px;")
        conn_layout.addWidget(line_sep)

        # Google row
        google_row = QHBoxLayout()
        google_row.setSpacing(10)
        google_icon_lbl = QLabel()
        google_icon_lbl.setPixmap(get_google_icon().pixmap(18, 18))
        google_row.addWidget(google_icon_lbl)
        google_title = QLabel("Google Account:")
        google_title.setStyleSheet(
            f"font-weight: bold; font-size: 12px; color: {p.text_base}; min-width: 105px;"
        )
        google_row.addWidget(google_title)

        self.google_status_lbl = QLabel("Not connected")
        self.google_status_lbl.setStyleSheet(f"font-size: 11px; color: {p.helper_text};")
        google_row.addWidget(self.google_status_lbl, stretch=1)

        self.google_action_btn = QPushButton("Connect Google")
        self.google_action_btn.setStyleSheet("padding: 3px 10px; font-size: 11px;")
        self.google_action_btn.clicked.connect(self._on_google_action_clicked)
        google_row.addWidget(self.google_action_btn)
        conn_layout.addLayout(google_row)

        profile_layout.addWidget(self.conn_card)
        profile_layout.addWidget(create_separator())

        # Form: Creator Name / Handle & Bio
        name_form = QFormLayout()
        name_form.setSpacing(8)
        self.creator_name_input = QLineEdit()
        self.creator_name_input.setMaxLength(MAX_CREATOR_HANDLE_LEN)
        self.creator_name_input.setPlaceholderText("e.g. MetaDusk, RetroGamer...")
        name_form.addRow("Creator Handle:", self.creator_name_input)

        bio_col = QVBoxLayout()
        bio_col.setContentsMargins(0, 0, 0, 0)
        bio_col.setSpacing(2)
        self.creator_bio_input = QLineEdit()
        self.creator_bio_input.setMaxLength(MAX_CREATOR_BIO_LEN)
        self.creator_bio_input.setPlaceholderText("e.g. Pixel artist and idler sandbox modder")
        self.creator_bio_input.textChanged.connect(self._update_bio_counter)
        bio_col.addWidget(self.creator_bio_input)

        self.bio_counter_lbl = QLabel(f"0 / {MAX_CREATOR_BIO_LEN}")
        self.bio_counter_lbl.setStyleSheet(
            f"font-size: 10px; color: {p.helper_text};"
        )
        bio_col.addWidget(self.bio_counter_lbl)
        name_form.addRow("Bio / Tagline:", bio_col)

        profile_layout.addLayout(name_form)

        # Save profile button
        btn_box = QHBoxLayout()
        self.save_profile_btn = QPushButton("Save Profile")
        self.save_profile_btn.setObjectName("SuccessBtn")
        self.save_profile_btn.setToolTip("Persist your creator handle across all mod editor tools")
        self.save_profile_btn.clicked.connect(self._save_profile)
        btn_box.addWidget(self.save_profile_btn)
        btn_box.addStretch()
        profile_layout.addLayout(btn_box)

        # Helper note
        tip_lbl = QLabel(
            "(?) Tip: Setting your creator handle here ensures you won't need to retype it "
            "each time you create a mod, modpack, or release update."
        )
        self._tip_lbl = tip_lbl
        tip_lbl.setStyleSheet(
            f"color: {get_active_palette().link_btn_text}; "
            "font-size: 11px; font-style: italic;"
        )
        tip_lbl.setWordWrap(True)
        profile_layout.addWidget(tip_lbl)

        profile_layout.addStretch()

    def _update_bio_counter(self, text: str) -> None:
        length: int = len(text)
        p: ThemePalette = get_active_palette()
        self.bio_counter_lbl.setText(f"{length} / {MAX_CREATOR_BIO_LEN}")
        if length >= MAX_CREATOR_BIO_LEN:
            color = p.danger_icon
        elif length >= int(MAX_CREATOR_BIO_LEN * 0.85):
            color = p.warning_icon
        else:
            color = p.helper_text
        self.bio_counter_lbl.setStyleSheet(f"font-size: 10px; color: {color};")

    def refresh_theme(self) -> None:
        """Re-applies themed colors to creator profile badges and tips."""
        self._tip_lbl.setStyleSheet(
            f"color: {get_active_palette().link_btn_text}; "
            "font-size: 11px; font-style: italic;"
        )
        self._update_bio_counter(self.creator_bio_input.text())
        self.update_profile_status_ui()

    def load_values(self, settings: AppSettings) -> None:
        self._is_loading = True
        auth: AuthManager = AuthManager.get()
        self.creator_name_input.setText(auth.get_creator_name())
        self.creator_bio_input.setText(auth.get_creator_bio())
        self._update_bio_counter(self.creator_bio_input.text())
        self.update_profile_status_ui()
        self._is_loading = False

    def cleanup(self) -> None:
        self._alive = False
        conn = self._auth_state_connection
        if conn is not None:
            self._auth_state_connection = None
            QObject.disconnect(conn)

    def update_profile_status_ui(self) -> None:
        auth: AuthManager = AuthManager.get()
        user: Optional[UserProfile] = auth.current_user
        name: str = auth.get_creator_name()
        initial: str = name[0].upper() if name else "M"

        # Update dynamic avatar
        avatar_source: Optional[str] = auth.get_creator_avatar()
        self.avatar_lbl.set_avatar(avatar_source, initial=initial)

        # Clear existing badges
        while self.badges_layout.count():
            item: Optional[QLayoutItem] = self.badges_layout.takeAt(0)
            if item is None:
                continue
            w: Optional[QWidget] = item.widget()
            if w is None:
                continue
            w.hide()
            w.setParent(None)
            w.deleteLater()

        self.profile_name_title.setText(f"Creator: {name}")

        badges: list[str] = user.badges if user is not None else []
        is_dev: bool = user.is_developer if user is not None else False
        p: ThemePalette = get_active_palette()

        if is_dev:
            self.avatar_lbl.set_border_color(p.dev_accent)
            dev_badge = IconLabel(
                "Developer",
                icon_name=UiIcon.STAR,
                icon_size=10,
                icon_color_token="dev_accent",
                spacing=4,
            )
            dev_badge.setToolTip("Recognized PyToNingans Core Developer and Maintainer")
            dev_badge.setStyleSheet(
                f"IconLabel {{ background-color: {p.dev_bg}; "
                f"border: 1px solid {p.dev_accent}; border-radius: 4px; padding: 2px 6px; }}"
            )
            dev_badge.set_text_style(
                f"color: {p.dev_accent}; font-size: 10px; font-weight: bold;"
            )
            self.badges_layout.addWidget(dev_badge)

        if "Verified Creator" in badges:
            verified_badge = IconLabel(
                "Verified Creator",
                icon_name=UiIcon.CHECK,
                icon_size=10,
                icon_color_token="verified_accent",
                spacing=4,
            )
            verified_badge.setToolTip("Authenticated community mod creator via OAuth")
            verified_badge.setStyleSheet(
                f"IconLabel {{ background-color: {p.verified_bg}; "
                f"border: 1px solid {p.verified_accent}; border-radius: 4px; padding: 2px 6px; }}"
            )
            verified_badge.set_text_style(
                f"color: {p.verified_accent}; font-size: 10px; font-weight: bold;"
            )
            self.badges_layout.addWidget(verified_badge)
        elif "Offline Creator" in badges or not auth.is_authenticated:
            self.avatar_lbl.set_border_color(p.accent)
            off_badge = IconLabel(
                "Offline Creator",
                icon_name=UiIcon.DOT,
                icon_size=9,
                icon_color_token="helper_text",
                spacing=4,
            )
            off_badge.setStyleSheet(
                f"IconLabel {{ background-color: {p.action_row_bg}; "
                f"border: 1px solid {p.input_border}; border-radius: 4px; padding: 2px 6px; }}"
            )
            off_badge.set_text_style(f"color: {p.helper_text}; font-size: 10px;")
            self.badges_layout.addWidget(off_badge)
        self.badges_layout.addStretch()

        # Update account status card
        if (
            auth.is_authenticated and
            auth.is_cloud_configured and
            user is not None and
            not user.id.startswith("local_")
        ):
            self.profile_account_status.setText(
                f"Cloud Account: {user.email} (via {user.display_provider})"
            )
            self.profile_account_status.setStyleSheet(
                f"font-size: 11px; color: {p.success_icon};"
            )
            self.auth_action_btn.setText("Account Options")
        elif auth.is_authenticated and user is not None:
            self.profile_account_status.setText(
                f"Offline Profile: {user.username} (Local)"
            )
            self.profile_account_status.setStyleSheet(
                f"font-size: 11px; color: {p.dev_accent};"
            )
            self.auth_action_btn.setText("Connect Cloud")
        else:
            self.profile_account_status.setText("Offline Local Profile (No Cloud Sync)")
            self.profile_account_status.setStyleSheet(
                f"font-size: 11px; color: {p.helper_text};"
            )
            self.auth_action_btn.setText("Connect Cloud")

        # Update Connected Services Card
        providers: list[str] = user.providers if user else []
        gh_user: Optional[str] = user.github_username if user else None
        goog_email: Optional[str] = user.google_email if user else None

        # GitHub row
        has_github: bool = (
            ("github" in providers) or
            (user is not None and user.primary_provider == "github") or
            bool(gh_user)
        )
        if has_github:
            safe_gh: Optional[str] = sanitize_github_username(gh_user)
            gh_display: str = html.escape(safe_gh or gh_user or "Linked", quote=True)
            self.gh_status_lbl.setText(
                f"Connected as <b>{gh_display}</b> "
                f"<span style='color: {p.success_icon};'>[Verified]</span>"
            )
            self.gh_status_lbl.setStyleSheet(
                f"font-size: 11px; color: {p.text_base};"
            )
            self.gh_action_btn.setText("View GitHub Profile")
            apply_button_icon(self.gh_action_btn, UiIcon.EXTERNAL_LINK, size=12)
            self.gh_action_btn.setToolTip(
                f"Open https://github.com/{safe_gh or ''} in default browser"
            )
            self.gh_action_btn.setEnabled(bool(safe_gh))
        else:
            self.gh_status_lbl.setText("Not connected")
            self.gh_status_lbl.setStyleSheet(f"font-size: 11px; color: {p.helper_text};")
            self.gh_action_btn.setText("Connect GitHub")
            self.gh_action_btn.setIcon(QIcon())
            self.gh_action_btn.setToolTip("Sign in / link your GitHub account")
            self.gh_action_btn.setEnabled(True)

        # Google row
        has_google: bool = (
            ("google" in providers) or
            (user is not None and user.primary_provider == "google")
        )
        if has_google:
            g_disp: str = html.escape(
                goog_email or (user.email if user is not None else "Linked"),
                quote=True,
            )
            self.google_status_lbl.setText(
                f"Connected ({g_disp}) "
                f"<span style='color: {p.success_icon};'>[Google Verified]</span>"
            )
            self.google_status_lbl.setStyleSheet(
                f"font-size: 11px; color: {p.text_base};"
            )
            self.google_action_btn.setText("Connected")
            apply_button_icon(
                self.google_action_btn,
                UiIcon.CHECK,
                size=12,
                color_token="success_icon",
            )
            self.google_action_btn.setEnabled(False)
        else:
            self.google_status_lbl.setText("Not connected")
            self.google_status_lbl.setStyleSheet(f"font-size: 11px; color: {p.helper_text};")
            self.google_action_btn.setText("Connect Google")
            self.google_action_btn.setIcon(QIcon())
            self.google_action_btn.setToolTip("Sign in / link your Google account")
            self.google_action_btn.setEnabled(True)

    def _on_change_avatar_clicked(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Select Profile Picture",
            dir="",
            filter="Images (*.png *.jpg *.jpeg *.webp *.bmp *.gif)",
        )
        if not file_path:
            return

        src = Path(file_path)
        if not src.is_file():
            return

        dest_dir: Path = get_avatar_cache_dir()
        dest_file: Path = dest_dir / f"custom_{src.stem}{src.suffix}"
        try:
            shutil.copyfile(src, dest_file)
            auth: AuthManager = AuthManager.get()
            username: str = self.creator_name_input.text().strip() or auth.get_creator_name()
            bio: str = self.creator_bio_input.text().strip()
            auth.update_profile(
                new_username=username,
                bio=bio,
                custom_avatar_path=str(dest_file),
                sync_cloud=False,
            )
            self.update_profile_status_ui()
            self._sync_profile_cloud_async(
                username,
                bio,
                success_title="Avatar Updated",
                success_msg="Custom profile picture saved and applied!",
                busy_btn=self.change_avatar_btn,
                busy_text="Syncing...",
            )
        except Exception as e:
            QMessageBox.warning(
                self, "Avatar Error", f"Failed to save profile picture: {e}"
            )

    def _on_reset_avatar_clicked(self) -> None:
        auth: AuthManager = AuthManager.get()
        username: str = self.creator_name_input.text().strip() or auth.get_creator_name()
        bio: str = self.creator_bio_input.text().strip()
        auth.update_profile(
            new_username=username,
            bio=bio,
            custom_avatar_path="",
            sync_cloud=False,
        )
        self.update_profile_status_ui()
        self._sync_profile_cloud_async(
            username,
            bio,
            success_title="Avatar Reset",
            success_msg=(
                "Custom picture removed. Restored account provider "
                "avatar / default badge."
            ),
            busy_btn=self.reset_avatar_btn,
            busy_text="Syncing...",
        )

    def _on_github_action_clicked(self) -> None:
        auth: AuthManager = AuthManager.get()
        user: Optional[UserProfile] = auth.current_user
        gh_user: Optional[str] = sanitize_github_username(
            user.github_username if user is not None else None
        )
        if user is not None and ("github" in user.providers or gh_user is not None):
            if gh_user is not None:
                QDesktopServices.openUrl(QUrl(f"https://github.com/{gh_user}"))
        else:
            success, msg = auth.start_github_oauth()
            if success:
                QMessageBox.information(self, "GitHub Sign-In", msg)
            else:
                QMessageBox.warning(self, "OAuth Error", msg)

    def _on_google_action_clicked(self) -> None:
        auth: AuthManager = AuthManager.get()
        user: Optional[UserProfile] = auth.current_user
        if not user or ("google" not in user.providers and not user.google_email):
            success, msg = auth.start_google_oauth()
            if success:
                QMessageBox.information(self, "Google Sign-In", msg)
            else:
                QMessageBox.warning(self, "OAuth Error", msg)

    def _sync_profile_cloud_async(
        self,
        username: str,
        bio: str,
        *,
        success_title: str,
        success_msg: str,
        busy_btn: Optional[QPushButton] = None,
        busy_text: str = "Saving...",
    ) -> None:
        auth: AuthManager = AuthManager.get()
        is_cloud_user: bool = (
            auth.is_authenticated and
            auth.is_cloud_configured and
            auth.current_user is not None and
            not auth.current_user.id.startswith("local_")
        )
        if not is_cloud_user:
            QMessageBox.information(self, success_title, success_msg)
            return

        orig_text: str = busy_btn.text() if busy_btn is not None else ""
        if busy_btn is not None:
            busy_btn.setEnabled(False)
            busy_btn.setText(busy_text)
        self._saving_profile = True

        def _on_success(_result: object) -> None:
            QMessageBox.information(self, success_title, success_msg)

        def _on_error(exc: Exception) -> None:
            QMessageBox.warning(
                self,
                success_title,
                f"{success_msg}\n\nNote: "
                f"Cloud sync could not complete right now ({exc}).",
            )

        def _on_finished() -> None:
            self._saving_profile = False
            if busy_btn is not None and isValid(busy_btn):
                busy_btn.setText(orig_text)
                busy_btn.setEnabled(True)

        run_async_task(
            lambda: auth.sync_profile_to_cloud(username, bio),
            on_success=_on_success,
            on_error=_on_error,
            on_finished=_on_finished,
            guard=self,
        )

    def _save_profile(self) -> None:
        if self._saving_profile:
            return
        auth: AuthManager = AuthManager.get()
        new_name: str = self.creator_name_input.text().strip() or "Modder"
        bio: str = self.creator_bio_input.text().strip()
        ok_h, msg_h = validate_creator_handle(new_name)
        if not ok_h:
            QMessageBox.warning(self, "Invalid Handle", msg_h)
            return
        ok_b, msg_b = validate_creator_bio(bio)
        if not ok_b:
            QMessageBox.warning(self, "Invalid Bio", msg_b)
            return
        ok, msg = auth.update_profile(new_name, bio=bio, sync_cloud=False)
        self.update_profile_status_ui()
        if not ok:
            QMessageBox.warning(self, "Profile", msg)
            return
        self._sync_profile_cloud_async(
            new_name.strip().replace(" ", "_"),
            bio,
            success_title="Profile Saved",
            success_msg=msg,
            busy_btn=self.save_profile_btn,
            busy_text="Saving...",
        )

    def _on_profile_auth_action(self) -> None:
        auth: AuthManager = AuthManager.get()
        if (
            auth.is_authenticated and
            auth.current_user is not None and
            not auth.current_user.id.startswith("local_")
        ):
            menu = QMenu(self)
            info_act: QAction = menu.addAction(f"Signed in as {auth.current_user.email}")
            info_act.setEnabled(False)
            menu.addSeparator()
            settings_act: QAction = menu.addAction("Cloud Server Settings")
            sign_out_act: QAction = menu.addAction("Sign Out")
            action: QAction = menu.exec(
                self.auth_action_btn.mapToGlobal(
                    self.auth_action_btn.rect().bottomLeft()
                )
            )
            if action == settings_act:
                dlg = AuthDialog(self)
                dlg.show_server_settings()
                dlg.exec()
            elif action == sign_out_act:
                auth.sign_out()
                self.update_profile_status_ui()
                QMessageBox.information(
                    self, "Signed Out", "You have signed out of your cloud account."
                )
        else:
            dlg = AuthDialog(self)
            dlg.exec()
            self.update_profile_status_ui()
