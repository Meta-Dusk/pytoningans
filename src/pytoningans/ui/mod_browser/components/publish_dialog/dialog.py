"""
PyToNingans Mod Browser - Publish Modpack Dialog
================================================
Guides modders through publishing GitHub-hosted mods and modpacks with AST
security verification, manifest version stamping, optional repo preparation,
and thumbnail/banner/repository validation.
"""
from __future__ import annotations

import html
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from pytoningans.core.validation import (
    MAX_CHANGELOG_LEN,
    MAX_DESCRIPTION_LEN,
    MAX_VERSION_LEN,
)
from pytoningans.utils import formatted_size, get_main_icon, run_async_task

from ....mod_editor.components import CustomSizeGrip
from ....theme import UiIcon, get_active_palette, get_themed_icon, repolish
from ....title_bar import CustomTitleBar
from ...auth import AuthManager
from ...models import parse_semver
from ...thumbnails import validate_image_url_syntax
from ..auth_dialog import AuthDialog
from .base import PublishModDialogBase
from .folder_tools_mixin import PublishFolderToolsMixin
from .manifest_helper import (
    inspect_local_mod_for_publish,
    resolve_publish_target_dir,
    stamp_publish_version,
)
from .sections import (
    DEFAULT_BANNER_HELPER_TEXT,
    build_banner_section,
    build_github_repo_section,
    build_status_banners,
    build_thumbnail_section,
)
from .verification_mixin import PublishVerificationMixin

if TYPE_CHECKING:
    from pytoningans.core.mod_manager import ModManager, ModPack

    from ....theme import ThemePalette
    from ...client import ModBrowserClient
    from ...github_hosting import GitHubPackageVerification
    from ...models import CommunityModItem


class PublishModDialog(
    PublishVerificationMixin,
    PublishFolderToolsMixin,
    PublishModDialogBase,
):
    """Modal dialog for publishing a GitHub-hosted local mod or modpack."""

    def __init__(
        self,
        mod_manager: ModManager,
        client: Optional[ModBrowserClient] = None,
        parent: Optional[QWidget] = None,
        selected_mod_id: Optional[str] = None,
    ) -> None:
        super().__init__(parent)
        self.mod_manager = mod_manager
        self.client = client
        self.auth = AuthManager.get()
        self.selected_mod_id = selected_mod_id

        self._verified_repo = None
        self._verified_repo_input = ""
        self._repo_worker = None
        self._verified_icon_url = None
        self._icon_auto_filled = False
        self._thumb_worker = None
        self._verified_banner_url = None
        self._banner_auto_filled = False
        self._banner_worker = None
        self._security_scan_gen = 0
        self._verifier_lookup_gen = 0
        self._is_publishing = False

        self.setWindowTitle("Publish Mod or Modpack")
        self.setWindowIcon(get_main_icon())
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(640, 680)
        self.setMinimumSize(560, 520)

        if not self.auth.is_authenticated:
            AuthDialog(self).exec()

        self._setup_ui()
        self._populate_mods_dropdown()

    def _setup_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.title_bar = CustomTitleBar(self, "Publish to Community Mod Browser")
        main_layout.addWidget(self.title_bar)

        scroll_area = QScrollArea(self)
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        content = QWidget()
        content.setMinimumWidth(0)
        content.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)

        author_name: str = self.auth.get_creator_name()
        safe_author: str = html.escape(author_name, quote=True)
        banner_text: str = (
            f"Publishing as verified creator: <b>{safe_author}</b>"
            if self.auth.is_authenticated
            else f"Publishing as creator: <b>{safe_author}</b> (Offline / Local Mode)"
        )
        user_banner = QLabel(banner_text)
        user_banner.setObjectName("UserBanner")
        user_banner.setWordWrap(True)
        layout.addWidget(user_banner)

        self.mode_banner = QLabel("Publishing Mode: New Mod")
        self.mode_banner.setObjectName("ModeBanner")
        self.mode_banner.setWordWrap(True)
        layout.addWidget(self.mode_banner)

        layout.addWidget(QLabel("Select Local Mod or Pack to Publish:"))
        self.mod_combo = QComboBox()
        self.mod_combo.currentIndexChanged.connect(self._on_target_changed)
        layout.addWidget(self.mod_combo)

        p: ThemePalette = get_active_palette()
        layout.addWidget(QLabel("Creator Handle:"))
        self.author_input = QLineEdit(author_name)
        self.author_input.setReadOnly(True)
        self.author_input.setObjectName("ReadOnlyInput")
        if self.auth.is_signed_in_account:
            lock_tip: str = (
                "Locked to your signed-in account handle. "
                "Change your handle in Settings -> Profile."
            )
            self.author_input.setToolTip(lock_tip)
            lock_action = self.author_input.addAction(
                get_themed_icon(UiIcon.SHIELD, size=14, color=p.helper_text),
                QLineEdit.ActionPosition.TrailingPosition,
            )
            lock_action.setToolTip(lock_tip)
        else:
            self.author_input.setToolTip(
                "Uses your Profile creator handle from Settings -> Profile."
            )
        layout.addWidget(self.author_input)

        ver_row = QHBoxLayout()
        ver_row.addWidget(QLabel("Release Version:"))
        self.ver_hint_label = QLabel("(Must be higher than current)")
        self.ver_hint_label.setStyleSheet(
            f"color: {p.helper_text}; font-size: 10px; font-style: italic;"
        )
        ver_row.addWidget(self.ver_hint_label)
        ver_row.addStretch()
        layout.addLayout(ver_row)

        self.version_input = QLineEdit("1.0.0")
        self.version_input.setMaxLength(MAX_VERSION_LEN)
        layout.addWidget(self.version_input)

        cl_header = QHBoxLayout()
        cl_header.addWidget(QLabel("Release Notes / Changelog:"))
        cl_header.addStretch()
        self.changelog_counter_lbl = QLabel(f"0 / {MAX_CHANGELOG_LEN}")
        self.changelog_counter_lbl.setStyleSheet(
            f"color: {p.helper_text}; font-size: 10px;"
        )
        cl_header.addWidget(self.changelog_counter_lbl)
        layout.addLayout(cl_header)

        self.changelog_input = QTextEdit()
        self.changelog_input.setPlaceholderText("What's new in this release?")
        self.changelog_input.setToolTip(
            "e.g. Added idle dance animation, fixed collision hitbox"
        )
        self.changelog_input.setMaximumHeight(68)
        self.changelog_input.textChanged.connect(self._update_text_counters)
        layout.addWidget(self.changelog_input)

        desc_header = QHBoxLayout()
        desc_header.addWidget(QLabel("Description and Highlights:"))
        desc_header.addStretch()
        self.desc_counter_lbl = QLabel(f"0 / {MAX_DESCRIPTION_LEN}")
        self.desc_counter_lbl.setStyleSheet(
            f"color: {p.helper_text}; font-size: 10px;"
        )
        desc_header.addWidget(self.desc_counter_lbl)
        layout.addLayout(desc_header)

        self.desc_input = QTextEdit()
        self.desc_input.setPlaceholderText(
            "Describe your entity behavior, items, and animations..."
        )
        self.desc_input.setMaximumHeight(68)
        self.desc_input.textChanged.connect(self._update_text_counters)
        layout.addWidget(self.desc_input)

        thumb_widgets = build_thumbnail_section(layout)
        self.icon_url_preview = thumb_widgets.preview
        self.icon_url_input = thumb_widgets.url_input
        self.verify_url_btn = thumb_widgets.verify_btn
        self.icon_url_status = thumb_widgets.status_label
        self.icon_url_input.textChanged.connect(self._on_icon_url_edited)
        self.verify_url_btn.clicked.connect(self._on_verify_icon_url)

        banner_sec = build_banner_section(layout)
        self.banner_url_preview = banner_sec.preview
        self.banner_url_input = banner_sec.url_input
        self.verify_banner_btn = banner_sec.verify_btn
        self.banner_url_status = banner_sec.status_label
        self.banner_url_input.textChanged.connect(self._on_banner_url_edited)
        self.verify_banner_btn.clicked.connect(self._on_verify_banner_url)

        repo_widgets = build_github_repo_section(layout)
        self.repo_url_input = repo_widgets.url_input
        self.verify_repo_btn = repo_widgets.verify_btn
        self.prepare_folder_btn = repo_widgets.prepare_btn
        self.open_folder_btn = repo_widgets.open_folder_btn
        self.setup_guide_btn = repo_widgets.setup_guide_btn
        self.repo_status_label = repo_widgets.status_label
        self.repo_url_input.textChanged.connect(self._on_repo_url_edited)
        self.verify_repo_btn.clicked.connect(self._on_verify_repo_clicked)
        self.prepare_folder_btn.clicked.connect(self._on_prepare_mod_folder)
        self.open_folder_btn.clicked.connect(self._on_open_mod_folder)
        self.setup_guide_btn.clicked.connect(self._on_show_github_guide)

        banner_widgets = build_status_banners(layout)
        self.security_frame = banner_widgets.security_frame
        self.security_status_label = banner_widgets.security_label
        self.verification_frame = banner_widgets.verification_frame
        self.verification_status_label = banner_widgets.verification_label
        self.verification_info_label = banner_widgets.verification_info

        layout.addStretch()
        scroll_area.setWidget(content)
        main_layout.addWidget(scroll_area, stretch=1)

        footer_bar = QWidget(self)
        btn_layout = QHBoxLayout(footer_bar)
        btn_layout.setContentsMargins(16, 10, 16, 14)
        btn_layout.addStretch()

        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)

        self.publish_btn = QPushButton("Publish Listing")
        self.publish_btn.setObjectName("SuccessBtn")
        self.publish_btn.clicked.connect(self._on_publish_clicked)
        btn_layout.addWidget(self.publish_btn)
        main_layout.addWidget(footer_bar)

        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)
        self._position_grip()

    def _populate_mods_dropdown(self) -> None:
        self.mod_combo.clear()
        mods: dict[str, tuple[str, str]] = self.mod_manager.get_available_mods_with_type()
        packs: dict[str, ModPack] = self.mod_manager.get_available_packs()

        for pack_id, pack in packs.items():
            self.mod_combo.addItem(f"[PACK] {pack.name}", userData=pack_id)

        for mod_id, (name, ent_type) in mods.items():
            if ":" not in mod_id:
                self.mod_combo.addItem(
                    f"[{ent_type.capitalize()}] {name}", userData=mod_id
                )

        if self.mod_combo.count() == 0:
            self.mod_combo.addItem("No local mods found in mods folder", userData=None)
            self.publish_btn.setEnabled(False)
            return

        if self.selected_mod_id is not None:
            for idx in range(self.mod_combo.count()):
                if self.mod_combo.itemData(idx) == self.selected_mod_id:
                    self.mod_combo.setCurrentIndex(idx)
                    break
        self._on_target_changed()

    def _on_target_changed(self) -> None:
        target_id: Optional[str] = self.mod_combo.currentData()
        if not target_id:
            return

        target_dir: Optional[Path] = resolve_publish_target_dir(
            self.mod_manager.mods_dir, target_id
        )
        existing_item: Optional[CommunityModItem] = (
            self.client.get_mod_by_id(target_id) if self.client is not None else None
        )
        self._verified_repo = None
        self._verified_repo_input = ""
        self._icon_auto_filled = False
        self._banner_auto_filled = False

        if existing_item is not None:
            self.mode_banner.setText(
                f"Release Update Mode: Publishing new release for '{existing_item.name}'"
            )
            self.mode_banner.setObjectName("ModeBannerActive")
            self.desc_input.setPlainText(existing_item.description)
            self.icon_url_input.setText(existing_item.icon_url or "")
            existing_banner: str = (existing_item.preview_image_path or "").strip()
            self.banner_url_input.blockSignals(True)
            self.banner_url_input.setText(existing_banner)
            self.banner_url_input.blockSignals(False)
            self._verified_banner_url = existing_banner or None
            if existing_banner:
                self.banner_url_status.setStyleSheet(
                    "color: #10b981; font-size: 10px;"
                )
                self.banner_url_status.setText(
                    "Using existing catalog banner URL."
                )
                self._start_banner_worker(existing_banner, auto_detected=True)
            else:
                self.banner_url_preview.clear()
                self.banner_url_status.setStyleSheet(
                    "color: #888888; font-size: 10px;"
                )
                self.banner_url_status.setText(DEFAULT_BANNER_HELPER_TEXT)
            self.repo_url_input.setText(existing_item.repo_url or "")

            old_semver: tuple[int, ...] = parse_semver(existing_item.version)
            suggested_ver: str = f"{old_semver[0]}.{old_semver[1]}.{old_semver[2] + 1}"
            self.version_input.setText(suggested_ver)
            self.ver_hint_label.setText(
                f"(Current catalog version: v{existing_item.version})"
            )
            self.publish_btn.setText(f"Publish Release Update (v{suggested_ver})")
            self.publish_btn.setObjectName("InfoBtn")
            self._update_verification_status(existing_item)
        else:
            self.mode_banner.setText("Publishing Mode: New Mod Listing")
            self.mode_banner.setObjectName("ModeBanner")
            self.icon_url_input.clear()
            self.banner_url_input.clear()
            self._verified_banner_url = None
            self.repo_url_input.clear()
            self.version_input.setText("1.0.0")
            self.ver_hint_label.setText("(Initial release)")
            self.publish_btn.setText("Publish Listing")
            self.publish_btn.setObjectName("SuccessBtn")

            self.verification_frame.setObjectName("SecurityWarning")
            self.verification_status_label.setText("Verification Status: Pending")
            self.verification_info_label.setText(
                "New submissions require admin review before public visibility."
            )
            repolish(self.verification_frame)
            repolish(self.verification_status_label)

        repolish(self.mode_banner)
        repolish(self.publish_btn)
        self._apply_security_scan(target_dir)

    def _update_text_counters(self) -> None:
        p: ThemePalette = get_active_palette()
        cl_len: int = len(self.changelog_input.toPlainText())
        desc_len: int = len(self.desc_input.toPlainText())
        self.changelog_counter_lbl.setText(f"{cl_len} / {MAX_CHANGELOG_LEN}")
        self.desc_counter_lbl.setText(f"{desc_len} / {MAX_DESCRIPTION_LEN}")
        cl_color = (
            p.danger_icon
            if cl_len > MAX_CHANGELOG_LEN
            else (p.warning_icon if cl_len >= int(MAX_CHANGELOG_LEN * 0.9) else p.helper_text)
        )
        desc_color: str = (
            p.danger_icon
            if desc_len > MAX_DESCRIPTION_LEN
            else (
                p.warning_icon
                if desc_len >= int(MAX_DESCRIPTION_LEN * 0.9)
                else p.helper_text
            )
        )
        self.changelog_counter_lbl.setStyleSheet(
            f"color: {cl_color}; font-size: 10px;"
        )
        self.desc_counter_lbl.setStyleSheet(f"color: {desc_color}; font-size: 10px;")

    def _on_publish_clicked(self) -> None:
        target_id: Optional[str] = self.mod_combo.currentData()
        if target_id is None or self.client is None:
            return

        author: str = (
            self.auth.get_creator_name()
            if self.auth.is_signed_in_account
            else (self.author_input.text().strip() or "Modder")
        )
        version_str: str = self.version_input.text().strip() or "1.0.0"
        desc: str = self.desc_input.toPlainText().strip()
        changelog: str = self.changelog_input.toPlainText().strip()
        if len(desc) > MAX_DESCRIPTION_LEN:
            QMessageBox.warning(
                self,
                "Description Too Long",
                f"Description must be {MAX_DESCRIPTION_LEN} characters or fewer "
                f"(currently {len(desc)}).",
            )
            return
        if len(changelog) > MAX_CHANGELOG_LEN:
            QMessageBox.warning(
                self,
                "Changelog Too Long",
                f"Release notes must be {MAX_CHANGELOG_LEN} characters or fewer "
                f"(currently {len(changelog)}).",
            )
            return

        target_dir: Optional[Path] = resolve_publish_target_dir(
            self.mod_manager.mods_dir, target_id
        )
        if target_dir is None or not target_dir.exists():
            QMessageBox.critical(
                self, "Error", f"Target directory '{target_dir}' does not exist."
            )
            return

        info = inspect_local_mod_for_publish(target_dir)
        author_id: Optional[str] = (
            self.auth.current_user.id
            if (self.auth.is_signed_in_account and self.auth.current_user is not None)
            else None
        )
        stamp_publish_version(
            target_dir,
            is_pack=info.is_pack,
            version_str=version_str,
            author=author,
            description=desc,
            author_id=author_id,
        )

        icon_url: str = self.icon_url_input.text().strip()
        if icon_url:
            ok, reason = validate_image_url_syntax(icon_url)
            if not ok:
                QMessageBox.warning(self, "Invalid Thumbnail URL", reason)
                return
            if self._verified_icon_url != icon_url:
                QMessageBox.warning(
                    self,
                    "Verify Thumbnail URL",
                    "Please click 'Verify' to confirm the thumbnail link is a valid "
                    "image before publishing (or leave the field empty).",
                )
                return

        banner_url: str = self.banner_url_input.text().strip()
        if banner_url:
            ok, reason = validate_image_url_syntax(banner_url)
            if not ok:
                QMessageBox.warning(self, "Invalid Banner URL", reason)
                return
            if self._verified_banner_url != banner_url:
                QMessageBox.warning(
                    self,
                    "Verify Banner URL",
                    "Please click 'Verify' to confirm the banner link is a valid "
                    "image before publishing (or leave the field empty).",
                )
                return

        repo_url_input: str = self.repo_url_input.text().strip()
        verified_repo: Optional[GitHubPackageVerification] = None
        if self.client.cloud.is_configured:
            if (
                self._verified_repo is None or
                not self._verified_repo.valid or
                self._verified_repo_input != repo_url_input
            ):
                QMessageBox.warning(
                    self,
                    "Verify GitHub Repository",
                    "Please enter a public GitHub repository URL and click "
                    "'Verify Repo' before publishing online.",
                )
                return
            verified_repo = self._verified_repo

        if self._is_publishing:
            return
        self._is_publishing = True
        orig_publish_text: str = self.publish_btn.text()
        self.publish_btn.setEnabled(False)
        self.publish_btn.setText("Publishing...")
        self.mod_combo.setEnabled(False)

        client = self.client
        assert client is not None
        tags: list[str] = (
            ["pack", "community"] if info.is_pack else ["custom", info.entity_type]
        )
        final_desc: str = desc or f"{info.name} created by {author}"
        final_repo_url: Optional[str] = (
            verified_repo.repo_url
            if verified_repo is not None
            else (repo_url_input or None)
        )
        final_pkg_url: Optional[str] = (
            verified_repo.download_url if verified_repo is not None else None
        )
        final_pkg_hash: Optional[str] = (
            verified_repo.package_hash if verified_repo is not None else None
        )
        final_deps: list[str] = list(
            verified_repo.dependencies
            if verified_repo is not None and verified_repo.dependencies
            else info.dependencies
        )
        final_opt_deps: list[str] = list(
            verified_repo.optional_dependencies
            if verified_repo is not None and verified_repo.optional_dependencies
            else info.optional_dependencies
        )

        def _do_publish() -> tuple[object, int]:
            computed_size: int = (
                verified_repo.size_bytes
                if verified_repo is not None
                else sum(f.stat().st_size for f in target_dir.rglob("*") if f.is_file())
            )
            result = client.publish_or_update(
                mod_id=target_id,
                name=info.name,
                author=author,
                version=version_str,
                description=final_desc,
                entity_type=info.entity_type,
                is_pack=info.is_pack,
                tags=tags,
                changelog=changelog,
                contained_entities=list(info.contained_entities),
                size_bytes=computed_size,
                repo_url=final_repo_url,
                package_url=final_pkg_url,
                package_hash=final_pkg_hash,
                icon_url=icon_url or None,
                preview_image_path=banner_url or None,
                dependencies=final_deps,
                optional_dependencies=final_opt_deps,
            )
            return result, computed_size

        def _restore_ui() -> None:
            self._is_publishing = False
            self.publish_btn.setText(orig_publish_text)
            self.publish_btn.setEnabled(True)
            self.mod_combo.setEnabled(True)

        def _on_success(payload: tuple[Any, int]) -> None:
            _restore_ui()
            pub_res, size_bytes = payload
            if not pub_res.success:
                QMessageBox.warning(
                    self, "Publication Failed", pub_res.message
                )
                return

            ref_note: str = (
                f"\nPinned archive: {verified_repo.ref_label} ({formatted_size(size_bytes)})"
                if verified_repo is not None
                else f"\nLocal workspace size: {formatted_size(size_bytes)}"
            )
            QMessageBox.information(
                self,
                "Publication Success",
                f"{pub_res.message}{ref_note}\n\nStatus: Pending admin verification.",
            )
            self.accept()

        def _on_error(exc: Exception) -> None:
            _restore_ui()
            QMessageBox.warning(
                self,
                "Publication Failed",
                f"Failed to publish mod: {exc}",
            )

        run_async_task(
            _do_publish,
            on_success=_on_success,
            on_error=_on_error,
            guard=self,
        )
