"""
PyToNingans Mod Browser - Publish Modpack Dialog
================================================
Guides modders through publishing GitHub-hosted mods and modpacks with AST
security verification, manifest version stamping, optional repo preparation,
and thumbnail/repository validation.
"""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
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
from shiboken6 import isValid

from pytoningans.core.constants import VerificationStatus
from pytoningans.core.mod_manager import SecurityRiskLevel, scan_mod_or_pack
from pytoningans.utils import formatted_size, get_main_icon

from ....mod_editor.components import CustomSizeGrip
from ....theme import get_active_palette, repolish
from ....title_bar import CustomTitleBar
from ...async_workers import track_worker
from ...auth import AuthManager
from ...github_hosting import GitHubPackageVerification, GitHubVerifyWorker
from ...models import parse_semver
from ...repo_prep import prepare_or_upgrade_mod_folder
from ...thumbnails import (
    ImageUrlCheckResult,
    RemoteThumbnailWorker,
    resolve_result_pixmap,
    validate_image_url_syntax,
)
from ..auth_dialog import AuthDialog
from .manifest_helper import (
    inspect_local_mod_for_publish,
    resolve_publish_target_dir,
    stamp_publish_version,
)
from .sections import (
    DEFAULT_BANNER_HELPER_TEXT,
    DEFAULT_ICON_HELPER_TEXT,
    DEFAULT_REPO_HELPER_TEXT,
    build_banner_section,
    build_github_repo_section,
    build_status_banners,
    build_thumbnail_section,
)

if TYPE_CHECKING:
    from PySide6.QtGui import QResizeEvent, QPixmap

    from pytoningans.core.mod_manager import ModManager, ModPack, SecurityReport

    from ....theme import ThemePalette
    from ...client import ModBrowserClient
    from ...models import CommunityModItem

# TODO: Refactor PublishModDialog to be more modular!
class PublishModDialog(QDialog):
    """Modal dialog for publishing a GitHub-hosted local mod or modpack."""

    def __init__(
        self,
        mod_manager: ModManager,
        client: Optional[ModBrowserClient] = None,
        parent: Optional[QWidget] = None,
        selected_mod_id: Optional[str] = None,
    ) -> None:
        super().__init__(parent)
        self.mod_manager: ModManager = mod_manager
        self.client: Optional[ModBrowserClient] = client
        self.auth: AuthManager = AuthManager.get()
        self.selected_mod_id: Optional[str] = selected_mod_id

        self._verified_repo: Optional[GitHubPackageVerification] = None
        self._verified_repo_input: str = ""
        self._repo_worker: Optional[GitHubVerifyWorker] = None
        self._verified_icon_url: Optional[str] = None
        self._icon_auto_filled: bool = False
        self._thumb_worker: Optional[RemoteThumbnailWorker] = None
        self._verified_banner_url: Optional[str] = None
        self._banner_auto_filled: bool = False
        self._banner_worker: Optional[RemoteThumbnailWorker] = None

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
        banner_text: str = (
            f"Publishing as verified creator: <b>{author_name}</b>"
            if self.auth.is_authenticated
            else f"Publishing as creator: <b>{author_name}</b> (Offline / Local Mode)"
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
        self.author_input.setStyleSheet(
            f"background-color: {p.input_bg}; color: {p.helper_text};"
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
        layout.addWidget(self.version_input)

        layout.addWidget(QLabel("Release Notes / Changelog:"))
        self.changelog_input = QTextEdit()
        self.changelog_input.setPlaceholderText("What's new in this release?")
        self.changelog_input.setToolTip(
            "e.g. Added idle dance animation, fixed collision hitbox"
        )
        self.changelog_input.setMaximumHeight(68)
        layout.addWidget(self.changelog_input)

        layout.addWidget(QLabel("Description and Highlights:"))
        self.desc_input = QTextEdit()
        self.desc_input.setPlaceholderText(
            "Describe your entity behavior, items, and animations..."
        )
        self.desc_input.setMaximumHeight(68)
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

    def _position_grip(self) -> None:
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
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

    def _apply_security_scan(self, target_dir: Optional[Path]) -> None:
        if not target_dir or not target_dir.exists():
            return
        report: SecurityReport = scan_mod_or_pack(target_dir)
        if report.risk_level == SecurityRiskLevel.DANGEROUS:
            self.security_frame.setObjectName("SecurityDangerous")
            self.security_status_label.setText(
                "Prohibited: Dangerous operations detected (network or process execution). "
                "Cannot publish."
            )
            self.publish_btn.setEnabled(False)
        elif report.risk_level == SecurityRiskLevel.MEDIUM:
            self.security_frame.setObjectName("SecurityWarning")
            self.security_status_label.setText(
                "Warning: File write operations detected. Proceed with caution."
            )
            self.publish_btn.setEnabled(True)
        else:
            self.security_frame.setObjectName("SecurityClean")
            self.security_status_label.setText(
                "Security Verified: Clean AST scan. Approved for community publication."
            )
            self.publish_btn.setEnabled(True)

        repolish(self.security_frame)
        repolish(self.security_status_label)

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

    def _on_publish_clicked(self) -> None:
        target_id: Optional[str] = self.mod_combo.currentData()
        if target_id is None or self.client is None:
            return

        author: str = self.author_input.text().strip() or "Modder"
        version_str: str = self.version_input.text().strip() or "1.0.0"
        desc: str = self.desc_input.toPlainText().strip()
        changelog: str = self.changelog_input.toPlainText().strip()

        target_dir: Optional[Path] = resolve_publish_target_dir(
            self.mod_manager.mods_dir, target_id
        )
        if target_dir is None or not target_dir.exists():
            QMessageBox.critical(
                self, "Error", f"Target directory '{target_dir}' does not exist."
            )
            return

        info = inspect_local_mod_for_publish(target_dir)
        stamp_publish_version(
            target_dir,
            is_pack=info.is_pack,
            version_str=version_str,
            author=author,
            description=desc,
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

        size_bytes: int = (
            verified_repo.size_bytes
            if verified_repo is not None
            else sum(f.stat().st_size for f in target_dir.rglob("*") if f.is_file())
        )
        pub_res = self.client.publish_or_update(
            mod_id=target_id,
            name=info.name,
            author=author,
            version=version_str,
            description=desc or f"{info.name} created by {author}",
            entity_type=info.entity_type,
            is_pack=info.is_pack,
            tags=["pack", "community"] if info.is_pack else ["custom", info.entity_type],
            changelog=changelog,
            contained_entities=list(info.contained_entities),
            size_bytes=size_bytes,
            repo_url=(
                verified_repo.repo_url
                if verified_repo is not None
                else (repo_url_input or None)
            ),
            package_url=verified_repo.download_url if verified_repo is not None else None,
            package_hash=verified_repo.package_hash if verified_repo is not None else None,
            icon_url=icon_url or None,
            preview_image_path=banner_url or None,
            dependencies=list(
                verified_repo.dependencies
                if verified_repo is not None and verified_repo.dependencies
                else info.dependencies
            ),
            optional_dependencies=list(
                verified_repo.optional_dependencies
                if verified_repo is not None and verified_repo.optional_dependencies
                else info.optional_dependencies
            ),
        )
        if not pub_res.success:
            QMessageBox.warning(self, "Publication Failed", pub_res.message)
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

    def _on_show_github_guide(self) -> None:
        QMessageBox.information(
            self,
            "Host Your Mod on GitHub",
            "1. Click 'Prepare / Upgrade' to add .gitignore, pyproject.toml, README.md, "
            "and a default icon.png (and upgrade legacy manifests).\n"
            "2. Optionally place a banner.png at the repo root for a wide preview "
            "inside the Mod Browser contents drawer.\n"
            "3. Create a new public repository on GitHub (e.g. my-mod).\n"
            "4. Push your mod or modpack folder so config.json or pack.json sits at "
            "the repo root.\n"
            "5. Paste the repository URL (or /tree/<tag>) below and click Verify Repo.\n\n"
            "PyToNingans pins each release to its exact commit SHA and SHA-256 hash "
            "so users always download the reviewed version.",
        )

    def _on_prepare_mod_folder(self) -> None:
        target_id: Optional[str] = self.mod_combo.currentData()
        if not target_id:
            return
        target_dir: Optional[Path] = resolve_publish_target_dir(
            self.mod_manager.mods_dir, target_id
        )
        if target_dir is None or not target_dir.exists():
            return

        reply: QMessageBox.StandardButton = QMessageBox.question(
            self,
            "Prepare / Upgrade Folder for GitHub",
            f"Prepare '{target_dir.name}' for GitHub hosting?\n\n"
            "This adds missing repo files (.gitignore, pyproject.toml, README.md, "
            "icon.png) and upgrades legacy manifest version fields.\n"
            "Existing custom files will NOT be overwritten.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        author: str = self.author_input.text().strip()
        res = prepare_or_upgrade_mod_folder(
            target_dir, mod_id=target_id, author=author
        )
        if not res.success:
            QMessageBox.warning(self, "Prepare Failed", res.message)
            return

        self._on_target_changed()
        QMessageBox.information(self, "Folder Ready for GitHub", res.message)

    def _on_open_mod_folder(self) -> None:
        target_id: Optional[str] = self.mod_combo.currentData()
        if not target_id:
            return
        target_dir: Optional[Path] = resolve_publish_target_dir(
            self.mod_manager.mods_dir, target_id
        )
        if target_dir is not None and target_dir.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target_dir)))

    def _on_repo_url_edited(self, _text: str) -> None:
        self._verified_repo = None
        self._verified_repo_input = ""
        self.repo_status_label.setStyleSheet("color: #888888; font-size: 10px;")
        self.repo_status_label.setText(DEFAULT_REPO_HELPER_TEXT)

    def _on_verify_repo_clicked(self) -> None:
        url: str = self.repo_url_input.text().strip()
        if not url:
            self.repo_status_label.setStyleSheet("color: #f87171; font-size: 10px;")
            self.repo_status_label.setText("Please enter a GitHub repository URL.")
            return

        target_id: Optional[str] = self.mod_combo.currentData()
        expected_is_pack: Optional[bool] = None
        if target_id:
            target_dir: Optional[Path] = resolve_publish_target_dir(
                self.mod_manager.mods_dir, target_id
            )
            if target_dir is not None and target_dir.exists():
                expected_is_pack = (target_dir / "pack.json").exists()

        self.verify_repo_btn.setEnabled(False)
        self.repo_status_label.setStyleSheet("color: #38bdf8; font-size: 10px;")
        self.repo_status_label.setText(
            "Resolving and validating GitHub repository archive..."
        )

        worker = GitHubVerifyWorker(
            url, expected_is_pack=expected_is_pack, parent=None
        )
        self._repo_worker = worker
        track_worker(worker)

        def _on_verified(result: object) -> None:
            if (
                not isValid(self)
                or not isValid(self.verify_repo_btn)
                or not isValid(self.repo_status_label)
            ):
                return
            self.verify_repo_btn.setEnabled(True)
            if not isinstance(result, GitHubPackageVerification):
                return
            if result.valid:
                self._verified_repo = result
                self._verified_repo_input = url
                self.repo_status_label.setStyleSheet(
                    "color: #10b981; font-size: 10px;"
                )
                self.repo_status_label.setText(result.message)
                if result.detected_icon_url and (
                    not self.icon_url_input.text().strip() or self._icon_auto_filled
                ):
                    self.icon_url_input.blockSignals(True)
                    self.icon_url_input.setText(result.detected_icon_url)
                    self.icon_url_input.blockSignals(False)
                    self._verified_icon_url = result.detected_icon_url
                    self._icon_auto_filled = True
                    self.icon_url_status.setStyleSheet(
                        "color: #10b981; font-size: 10px;"
                    )
                    self.icon_url_status.setText(
                        "Using repo icon file (auto-detected)."
                    )
                    self._start_thumbnail_worker(
                        result.detected_icon_url, auto_detected=True
                    )
                if result.detected_banner_url and (
                    not self.banner_url_input.text().strip() or self._banner_auto_filled
                ):
                    self.banner_url_input.blockSignals(True)
                    self.banner_url_input.setText(result.detected_banner_url)
                    self.banner_url_input.blockSignals(False)
                    self._verified_banner_url = result.detected_banner_url
                    self._banner_auto_filled = True
                    self.banner_url_status.setStyleSheet(
                        "color: #10b981; font-size: 10px;"
                    )
                    self.banner_url_status.setText(
                        "Using repo banner file (auto-detected)."
                    )
                    self._start_banner_worker(
                        result.detected_banner_url, auto_detected=True
                    )
            else:
                self._verified_repo = None
                self._verified_repo_input = ""
                self.repo_status_label.setStyleSheet(
                    "color: #f87171; font-size: 10px;"
                )
                self.repo_status_label.setText(result.message)

        def _on_finished() -> None:
            if isValid(self) and self._repo_worker is worker:
                self._repo_worker = None

        worker.verification_completed.connect(_on_verified)
        worker.finished.connect(_on_finished)
        worker.start()

    def _start_thumbnail_worker(
        self, url: str, *, auto_detected: bool = False
    ) -> None:
        worker = RemoteThumbnailWorker(url, size=32, parent=None)
        self._thumb_worker = worker
        track_worker(worker)

        def _on_done(result: object) -> None:
            if (
                not isValid(self)
                or not isValid(self.verify_url_btn)
                or not isValid(self.icon_url_preview)
            ):
                return
            if not auto_detected:
                self.verify_url_btn.setEnabled(True)
            if not isinstance(result, ImageUrlCheckResult):
                return
            pix: Optional[QPixmap] = (
                resolve_result_pixmap(url, 32, result) if result.valid else None
            )
            if result.valid and pix is not None and not pix.isNull():
                self._verified_icon_url = url
                self.icon_url_preview.setPixmap(pix)
                if not auto_detected:
                    self.icon_url_status.setStyleSheet(
                        "color: #10b981; font-size: 10px;"
                    )
                    self.icon_url_status.setText(result.message)
            elif not auto_detected:
                self._verified_icon_url = None
                self.icon_url_preview.clear()
                self.icon_url_status.setStyleSheet(
                    "color: #f87171; font-size: 10px;"
                )
                self.icon_url_status.setText(result.message)

        def _on_finished() -> None:
            if isValid(self) and self._thumb_worker is worker:
                self._thumb_worker = None

        worker.result_ready.connect(_on_done)
        worker.finished.connect(_on_finished)
        worker.start()

    def _on_icon_url_edited(self, _text: str) -> None:
        self._verified_icon_url = None
        self._icon_auto_filled = False
        self.icon_url_preview.clear()
        self.icon_url_status.setStyleSheet("color: #888888; font-size: 10px;")
        self.icon_url_status.setText(DEFAULT_ICON_HELPER_TEXT)

    def _on_verify_icon_url(self) -> None:
        url: str = self.icon_url_input.text().strip()
        ok, reason = validate_image_url_syntax(url)
        if not ok:
            self.icon_url_status.setStyleSheet("color: #f87171; font-size: 10px;")
            self.icon_url_status.setText(reason)
            return

        self.verify_url_btn.setEnabled(False)
        self.icon_url_status.setStyleSheet("color: #38bdf8; font-size: 10px;")
        self.icon_url_status.setText("Checking image link...")
        self._start_thumbnail_worker(url, auto_detected=False)

    def _start_banner_worker(
        self, url: str, *, auto_detected: bool = False
    ) -> None:
        worker = RemoteThumbnailWorker(url, size=60, max_height=32, parent=None)
        self._banner_worker = worker
        track_worker(worker)

        def _on_done(result: object) -> None:
            if (
                not isValid(self) or
                not isValid(self.verify_banner_btn) or
                not isValid(self.banner_url_preview)
            ):
                return
            if not auto_detected:
                self.verify_banner_btn.setEnabled(True)
            if not isinstance(result, ImageUrlCheckResult):
                return
            pix: Optional[QPixmap] = (
                resolve_result_pixmap(url, 60, result, max_height=32)
                if result.valid
                else None
            )
            if result.valid and pix is not None and not pix.isNull():
                self._verified_banner_url = url
                self.banner_url_preview.setPixmap(pix)
                if not auto_detected:
                    self.banner_url_status.setStyleSheet(
                        "color: #10b981; font-size: 10px;"
                    )
                    self.banner_url_status.setText(result.message)
            elif not auto_detected:
                self._verified_banner_url = None
                self.banner_url_preview.clear()
                self.banner_url_status.setStyleSheet(
                    "color: #f87171; font-size: 10px;"
                )
                self.banner_url_status.setText(result.message)

        def _on_finished() -> None:
            if isValid(self) and self._banner_worker is worker:
                self._banner_worker = None

        worker.result_ready.connect(_on_done)
        worker.finished.connect(_on_finished)
        worker.start()

    def _on_banner_url_edited(self, _text: str) -> None:
        self._verified_banner_url = None
        self._banner_auto_filled = False
        self.banner_url_preview.clear()
        self.banner_url_status.setStyleSheet("color: #888888; font-size: 10px;")
        self.banner_url_status.setText(DEFAULT_BANNER_HELPER_TEXT)

    def _on_verify_banner_url(self) -> None:
        url: str = self.banner_url_input.text().strip()
        ok, reason = validate_image_url_syntax(url)
        if not ok:
            self.banner_url_status.setStyleSheet("color: #f87171; font-size: 10px;")
            self.banner_url_status.setText(reason)
            return

        self.verify_banner_btn.setEnabled(False)
        self.banner_url_status.setStyleSheet("color: #38bdf8; font-size: 10px;")
        self.banner_url_status.setText("Checking banner image link...")
        self._start_banner_worker(url, auto_detected=False)

    def _update_verification_status(self, item: CommunityModItem) -> None:
        """Updates the verification status banner for an existing catalog item."""
        verifier_name: str = "admin"
        if item.verified_by:
            resolved: Optional[str] = AuthManager.get().get_user_name_by_uuid(
                item.verified_by
            )
            verifier_name = resolved if resolved else f"User {item.verified_by[:8]}"

        match item.verification_status:
            case VerificationStatus.APPROVED:
                self.verification_frame.setObjectName("SecurityClean")
                self.verification_status_label.setText("Verification Status: Approved")
                self.verification_info_label.setText(
                    f"Approved by {verifier_name} on "
                    f"{item.verified_at or 'unknown date'}."
                )
            case VerificationStatus.REJECTED:
                self.verification_frame.setObjectName("SecurityDangerous")
                self.verification_status_label.setText("Verification Status: Rejected")
                self.verification_info_label.setText(
                    f"Rejected by {verifier_name} on "
                    f"{item.verified_at or 'unknown date'}."
                )
            case VerificationStatus.PENDING:
                self.verification_frame.setObjectName("SecurityWarning")
                self.verification_status_label.setText("Verification Status: Pending")
                self.verification_info_label.setText(
                    "Awaiting admin review before public visibility."
                )

        repolish(self.verification_frame)
        repolish(self.verification_status_label)
        repolish(self.verification_info_label)
