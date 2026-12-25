"""
PyToNingans Mod Browser - Publish Modpack Dialog
================================================
Guides modders through publishing their locally created mods and modpacks,
including automatic AST security verification, manifest packaging, version bumping,
release notes (git-like releases), and authenticated cloud staging.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional, TYPE_CHECKING

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QLineEdit,
    QTextEdit, QPushButton, QMessageBox, QWidget, QFrame, QScrollArea
)

from pytoningans.core.config_schema import CURRENT_CONFIG_VERSION
from pytoningans.core.constants import EntityType, VerificationStatus
from pytoningans.core.mod_manager import (
    resolve_mod_path, scan_mod_or_pack,
    scan_pack_sub_mods, SecurityRiskLevel, ModPackRegistry
)
from ...theme import UiIcon, apply_button_icon
from ...title_bar import CustomTitleBar
from pytoningans.utils import get_main_icon, formatted_size
from ..auth import AuthManager
from ..github_hosting import GitHubPackageVerification, GitHubVerifyWorker
from ..models import parse_semver
from ..repo_prep import prepare_or_upgrade_mod_folder
from shiboken6 import isValid
from ..async_workers import track_worker
from ..thumbnails import (
    ImageUrlCheckResult,
    RemoteThumbnailWorker,
    resolve_result_pixmap,
    validate_image_url_syntax,
)
from .auth_dialog import AuthDialog

if TYPE_CHECKING:
    from pytoningans.core.mod_manager import ModPack, SecurityReport, ModManager
    from ...theme import ThemePalette
    from ..client import ModBrowserClient
    from ..models import CommunityModItem

# TODO: Refactor PublishModDialog to be more modular!
class PublishModDialog(QDialog):
    """Modal dialog allowing users to package and publish a local mod/pack to the community."""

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

        self.setWindowTitle("Publish Mod or Modpack")
        self.setWindowIcon(get_main_icon())
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(580, 660)

        # Check authentication first
        if not self.auth.is_authenticated:
            auth_dlg = AuthDialog(self)
            auth_dlg.exec()

        self._setup_ui()
        self._populate_mods_dropdown()

    def _setup_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0); main_layout.setSpacing(0)

        self.title_bar = CustomTitleBar(self, "Publish to Community Mod Browser")
        main_layout.addWidget(self.title_bar)

        scroll_area = QScrollArea(self)
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 16, 16, 12); layout.setSpacing(10)

        # Creator Account Banner
        author_name: str = self.auth.get_creator_name()
        if self.auth.is_authenticated:
            user_banner = QLabel(f"Publishing as verified creator: <b>{author_name}</b>")
        else:
            user_banner = QLabel(f"Publishing as creator: <b>{author_name}</b> (Offline / Local Mode)")
        user_banner.setObjectName("UserBanner")
        layout.addWidget(user_banner)

        # Mode Indicator Banner (New vs Update)
        self.mode_banner = QLabel("Publishing Mode: New Mod")
        self.mode_banner.setObjectName("ModeBanner")
        layout.addWidget(self.mode_banner)

        # Target Mod Selector
        layout.addWidget(QLabel("Select Local Mod or Pack to Publish:"))
        self.mod_combo = QComboBox()
        self.mod_combo.currentIndexChanged.connect(self._on_target_changed)
        layout.addWidget(self.mod_combo)

        # Creator Handle (Read-only bound to account)
        layout.addWidget(QLabel("Creator Handle:"))
        self.author_input = QLineEdit(author_name)
        self.author_input.setReadOnly(True)
        self.author_input.setObjectName("ReadOnlyInput")
        from ...theme import get_active_palette
        p: ThemePalette = get_active_palette()
        self.author_input.setStyleSheet(
            f"background-color: {p.input_bg}; color: {p.helper_text};"
        )
        layout.addWidget(self.author_input)

        # Version
        ver_layout = QHBoxLayout()
        ver_layout.addWidget(QLabel("Release Version:"))
        self.ver_hint_label = QLabel("(Must be higher than current)")
        self.ver_hint_label.setStyleSheet(
            f"color: {p.helper_text}; font-size: 10px; font-style: italic;"
        )
        ver_layout.addWidget(self.ver_hint_label)
        ver_layout.addStretch()
        layout.addLayout(ver_layout)

        self.version_input = QLineEdit("1.0.0")
        layout.addWidget(self.version_input)

        # Changelog / Release Notes
        layout.addWidget(QLabel("Release Notes / Changelog:"))
        self.changelog_input = QTextEdit()
        self.changelog_input.setPlaceholderText("What's new in this release?")
        self.changelog_input.setToolTip("e.g. Added idle dance animation, fixed collision hitbox")
        self.changelog_input.setMaximumHeight(65)
        layout.addWidget(self.changelog_input)

        # Short Description
        layout.addWidget(QLabel("Description and Highlights:"))
        self.desc_input = QTextEdit()
        self.desc_input.setPlaceholderText(
            "Describe your entity behavior, items, and animations..."
        )
        self.desc_input.setMaximumHeight(65)
        layout.addWidget(self.desc_input)

        # Optional Thumbnail Image URL with Verification
        layout.addWidget(QLabel("Thumbnail Image URL (Optional):"))
        thumb_row = QHBoxLayout()
        thumb_row.setSpacing(6)
        self.icon_url_preview = QLabel()
        self.icon_url_preview.setFixedSize(36, 36)
        self.icon_url_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_url_preview.setObjectName("ThumbPreviewBox")
        thumb_row.addWidget(self.icon_url_preview)

        self.icon_url_input = QLineEdit()
        self.icon_url_input.setPlaceholderText("https://example.com/thumbnail.png")
        self.icon_url_input.textChanged.connect(self._on_icon_url_edited)
        thumb_row.addWidget(self.icon_url_input, stretch=1)

        self.verify_url_btn = QPushButton("Verify")
        self.verify_url_btn.setObjectName("CompactSecondaryBtn")
        self.verify_url_btn.clicked.connect(self._on_verify_icon_url)
        thumb_row.addWidget(self.verify_url_btn)
        layout.addLayout(thumb_row)

        self.icon_url_status = QLabel(
            "Auto-detected from repo icon.png on Verify Repo, or paste a custom image link (max 5 MB)."
        )
        self.icon_url_status.setStyleSheet("color: #888888; font-size: 10px;")
        self.icon_url_status.setWordWrap(True)
        layout.addWidget(self.icon_url_status)
        self._verified_icon_url: Optional[str] = None
        self._icon_auto_filled: bool = False
        self._thumb_worker: Optional[RemoteThumbnailWorker] = None

        # GitHub Repository Hosting Section
        repo_header = QHBoxLayout()
        repo_header.setSpacing(6)
        repo_header.addWidget(QLabel("GitHub Repository URL:"))
        repo_header.addStretch()

        self.prepare_folder_btn = QPushButton("Prepare / Upgrade")
        self.prepare_folder_btn.setObjectName("CompactSecondaryBtn")
        self.prepare_folder_btn.setToolTip(
            "Create missing GitHub repo files (.gitignore, pyproject.toml, README.md, "
            "icon.png) and upgrade legacy manifests in this local folder"
        )
        self.prepare_folder_btn.clicked.connect(self._on_prepare_mod_folder)
        repo_header.addWidget(self.prepare_folder_btn)

        self.setup_guide_btn = QPushButton("Setup Guide")
        self.setup_guide_btn.setObjectName("CompactSecondaryBtn")
        self.setup_guide_btn.setToolTip(
            "Show step-by-step instructions for hosting your mod on GitHub"
        )
        self.setup_guide_btn.clicked.connect(self._on_show_github_guide)
        repo_header.addWidget(self.setup_guide_btn)

        self.open_folder_btn = QPushButton("Open Folder")
        apply_button_icon(self.open_folder_btn, UiIcon.FOLDER, size=12)
        self.open_folder_btn.setObjectName("CompactSecondaryBtn")
        self.open_folder_btn.setToolTip("Open the selected local mod or modpack folder")
        self.open_folder_btn.clicked.connect(self._on_open_mod_folder)
        repo_header.addWidget(self.open_folder_btn)
        layout.addLayout(repo_header)

        repo_row = QHBoxLayout()
        repo_row.setSpacing(6)
        self.repo_url_input = QLineEdit()
        self.repo_url_input.setPlaceholderText("https://github.com/username/my-mod")
        self.repo_url_input.textChanged.connect(self._on_repo_url_edited)
        repo_row.addWidget(self.repo_url_input, stretch=1)

        self.verify_repo_btn = QPushButton("Verify Repo")
        self.verify_repo_btn.setObjectName("CompactSecondaryBtn")
        self.verify_repo_btn.clicked.connect(self._on_verify_repo_clicked)
        repo_row.addWidget(self.verify_repo_btn)
        layout.addLayout(repo_row)

        self.repo_status_label = QLabel(
            "Paste a public GitHub repo URL (or /tree/<tag>) and click Verify Repo."
        )
        self.repo_status_label.setStyleSheet("color: #888888; font-size: 10px;")
        self.repo_status_label.setWordWrap(True)
        layout.addWidget(self.repo_status_label)

        # Security Pre-flight Status Frame
        self.security_frame = QFrame()
        self.security_frame.setFrameShape(QFrame.Shape.StyledPanel)
        sec_layout = QVBoxLayout(self.security_frame)
        sec_layout.setContentsMargins(10, 8, 10, 8)

        self.security_status_label = QLabel("Security Status: Ready to audit.")
        self.security_status_label.setObjectName("StatusTitle")
        self.security_status_label.setWordWrap(True)
        self.security_status_label.setStyleSheet("font-size: 11px; font-weight: bold;")
        sec_layout.addWidget(self.security_status_label)
        layout.addWidget(self.security_frame)

        # Verification Status Frame
        self.verification_frame = QFrame()
        self.verification_frame.setFrameShape(QFrame.Shape.StyledPanel)
        ver_layout = QVBoxLayout(self.verification_frame)
        ver_layout.setContentsMargins(10, 8, 10, 8)

        self.verification_status_label = QLabel("Verification Status: Pending")
        self.verification_status_label.setObjectName("StatusTitle")
        self.verification_status_label.setWordWrap(True)
        self.verification_status_label.setStyleSheet("font-size: 11px; font-weight: bold;")
        ver_layout.addWidget(self.verification_status_label)

        # Verification info
        self.verification_info_label = QLabel("")
        self.verification_info_label.setWordWrap(True)
        self.verification_info_label.setStyleSheet(
            "font-size: 10px; color: #888888; background: transparent; border: none;"
        )
        ver_layout.addWidget(self.verification_info_label)

        layout.addWidget(self.verification_frame)

        layout.addStretch()
        scroll_area.setWidget(content)
        main_layout.addWidget(scroll_area, stretch=1)

        # Action Buttons (fixed footer outside scroll area)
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

    def _populate_mods_dropdown(self) -> None:
        self.mod_combo.clear()
        mods: dict[str, tuple[str, str]] = self.mod_manager.get_available_mods_with_type()
        packs: dict[str, ModPack] = self.mod_manager.get_available_packs()

        # First add packs
        for pack_id, pack in packs.items():
            self.mod_combo.addItem(f"[PACK] {pack.name}", userData=pack_id)

        # Then standalone mods
        for mod_id, (name, ent_type) in mods.items():
            if ":" not in mod_id:
                self.mod_combo.addItem(f"[{ent_type.capitalize()}] {name}", userData=mod_id)

        if self.mod_combo.count() == 0:
            self.mod_combo.addItem("No local mods found in mods folder", userData=None)
            self.publish_btn.setEnabled(False)
        else:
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

        resolved = resolve_mod_path(self.mod_manager.mods_dir, target_id)
        target_dir: Optional[Path] = (
            (self.mod_manager.mods_dir / resolved.pack_id)
            if resolved.pack_id else resolved.mod_dir
        )

        # Check if already published in catalog
        existing_item: Optional[CommunityModItem] = None
        if self.client is not None:
            existing_item = self.client.get_mod_by_id(target_id)

        if existing_item is not None:
            self.mode_banner.setText(
                f"Release Update Mode: Publishing new release for existing catalog item '{existing_item.name}'"
            )
            self.mode_banner.setObjectName("ModeBannerActive")
            self.desc_input.setPlainText(existing_item.description)
            self.icon_url_input.setText(existing_item.icon_url or "")
            self.repo_url_input.setText(existing_item.repo_url or "")
            self._verified_repo = None
            self._verified_repo_input = ""

            # Suggest version bump (e.g. 1.0.0 -> 1.0.1)
            old_semver = parse_semver(existing_item.version)
            suggested_ver = f"{old_semver[0]}.{old_semver[1]}.{old_semver[2] + 1}"
            self.version_input.setText(suggested_ver)
            self.ver_hint_label.setText(f"(Current catalog version: v{existing_item.version})")
            self.publish_btn.setText(f"Publish Release Update (v{suggested_ver})")
            self.publish_btn.setObjectName("InfoBtn")

            # Show verification status for existing items
            self._update_verification_status(existing_item)
        else:
            self.mode_banner.setText("Publishing Mode: New Mod Listing")
            self.mode_banner.setObjectName("ModeBanner")
            self.icon_url_input.clear()
            self.repo_url_input.clear()
            self._verified_repo = None
            self._verified_repo_input = ""
            self.version_input.setText("1.0.0")
            self.ver_hint_label.setText("(Initial release)")
            self.publish_btn.setText("Publish Listing")
            self.publish_btn.setObjectName("SuccessBtn")

            # New mods start as pending verification
            self.verification_frame.setObjectName("SecurityWarning")
            self.verification_status_label.setText("Verification Status: Pending")
            self.verification_info_label.setText("New submissions require admin review before public visibility.")
            self.verification_frame.style().unpolish(self.verification_frame)
            self.verification_frame.style().polish(self.verification_frame)
            self.verification_status_label.style().unpolish(self.verification_status_label)
            self.verification_status_label.style().polish(self.verification_status_label)

        self.mode_banner.style().unpolish(self.mode_banner)
        self.mode_banner.style().polish(self.mode_banner)
        self.publish_btn.style().unpolish(self.publish_btn)
        self.publish_btn.style().polish(self.publish_btn)

        if target_dir and target_dir.exists():
            report: SecurityReport = scan_mod_or_pack(target_dir)
            if report.risk_level == SecurityRiskLevel.DANGEROUS:
                self.security_frame.setObjectName("SecurityDangerous")
                self.security_status_label.setText(
                    "Prohibited: Dangerous operations detected (network or process execution). Cannot publish."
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

            self.security_frame.style().unpolish(self.security_frame)
            self.security_frame.style().polish(self.security_frame)
            self.security_status_label.style().unpolish(self.security_status_label)
            self.security_status_label.style().polish(self.security_status_label)

    def _on_publish_clicked(self) -> None:
        target_id: Optional[str] = self.mod_combo.currentData()
        if target_id is None or self.client is None:
            return

        author: str = self.author_input.text().strip() or "Modder"
        version_str: str = self.version_input.text().strip() or "1.0.0"
        desc: str = self.desc_input.toPlainText().strip()
        changelog: str = self.changelog_input.toPlainText().strip()

        resolved = resolve_mod_path(self.mod_manager.mods_dir, target_id)
        target_dir: Optional[Path] = (
            (self.mod_manager.mods_dir / resolved.pack_id)
            if resolved.pack_id is not None else resolved.mod_dir
        )
        if target_dir is None or not target_dir.exists():
            QMessageBox.critical(
                self, "Error",
                f"Target directory '{str(target_dir)}' does not exist.\n"
                f"resolved was: '{str(resolved.mod_dir)}'\n"
                f"pack_id was: '{str(resolved.pack_id)}'"
            )
            return

        is_pack: bool = (target_dir / "pack.json").exists()
        entity_name: str = target_dir.name
        entity_type: str = "pack" if is_pack else EntityType.ENTITY
        contained_entities: list[str] = []

        if is_pack:
            print("[PublishModDialog::publish] Detected modpack...")
            pack_json_path: Path = target_dir / "pack.json"
            pack_data: dict = {}

            try:
                pack_data = json.loads(pack_json_path.read_text(encoding="utf-8"))
                entity_name = pack_data.get("name", entity_name)
            except Exception as e:
                print(f"[PublishModDialog::publish] Error reading pack.json: {e}")

            for sub_rel in scan_pack_sub_mods(target_dir):
                sub_cfg: Path = target_dir / sub_rel / "config.json"
                if sub_cfg.exists():
                    try:
                        sub_data = json.loads(sub_cfg.read_text(encoding="utf-8"))
                        contained_entities.append(sub_data.get("name", Path(sub_rel).name))
                    except Exception as e:
                        print(f"[PublishModDialog::publish] Failed to parse {sub_cfg}: {e}")
                        contained_entities.append(Path(sub_rel).name)
                else:
                    contained_entities.append(Path(sub_rel).name)

        else:
            cfg_path: Path = target_dir / "config.json"
            if cfg_path.exists():
                try:
                    c_data = json.loads(cfg_path.read_text(encoding="utf-8"))
                    entity_name = c_data.get("name", entity_name)
                    entity_type = c_data.get("entity_type", EntityType.ENTITY)
                except Exception:
                    pass

        # Stamp local target_dir manifest with the new version and
        # CURRENT_CONFIG_VERSION before packaging
        try:
            if is_pack:
                pack_json_file = target_dir / "pack.json"
                if pack_json_file.exists():
                    p_info = json.loads(pack_json_file.read_text(encoding="utf-8"))
                    p_info["version"] = version_str
                    p_info["author"] = author
                    if desc:
                        p_info["description"] = desc
                    p_info["sub_mods"] = scan_pack_sub_mods(target_dir)
                    pack_json_file.write_text(json.dumps(p_info, indent=2), encoding="utf-8")
                # Also ensure sub-entity configs carry CURRENT_CONFIG_VERSION
                for sub_cfg in target_dir.rglob("config.json"):
                    if any(part.startswith(".") or part == "__pycache__" for part in sub_cfg.parts):
                        continue
                    try:
                        c_info = json.loads(sub_cfg.read_text(encoding="utf-8"))
                        c_info["version"] = CURRENT_CONFIG_VERSION
                        sub_cfg.write_text(json.dumps(c_info, indent=2), encoding="utf-8")
                    except Exception:
                        pass
                ModPackRegistry.clear()
            else:
                cfg_file = target_dir / "config.json"
                if cfg_file.exists():
                    c_info = json.loads(cfg_file.read_text(encoding="utf-8"))
                    c_info["mod_version"] = version_str
                    c_info["version"] = CURRENT_CONFIG_VERSION
                    cfg_file.write_text(json.dumps(c_info, indent=2), encoding="utf-8")
                else:
                    for sub_cfg in target_dir.rglob("config.json"):
                        if any(part.startswith(".") or part == "__pycache__" for part in sub_cfg.parts):
                            continue
                        try:
                            c_info = json.loads(sub_cfg.read_text(encoding="utf-8"))
                            c_info["mod_version"] = version_str
                            c_info["version"] = CURRENT_CONFIG_VERSION
                            sub_cfg.write_text(json.dumps(c_info, indent=2), encoding="utf-8")
                        except Exception:
                            pass
        except Exception as e:
            print(f"[PublishModDialog] Warning: Could not stamp version into local manifest: {e}")

        icon_url = self.icon_url_input.text().strip()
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

        repo_url_input: str = self.repo_url_input.text().strip()
        is_online: bool = self.client.cloud.is_configured
        verified_repo: Optional[GitHubPackageVerification] = None
        if is_online:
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
            name=entity_name,
            author=author,
            version=version_str,
            description=desc or f"{entity_name} created by {author}",
            entity_type=entity_type,
            is_pack=is_pack,
            tags=["pack", "community"] if is_pack else ["custom", entity_type],
            changelog=changelog,
            contained_entities=contained_entities,
            size_bytes=size_bytes,
            repo_url=verified_repo.repo_url if verified_repo is not None else (repo_url_input or None),
            package_url=verified_repo.download_url if verified_repo is not None else None,
            package_hash=verified_repo.package_hash if verified_repo is not None else None,
            icon_url=icon_url or None,
        )
        if not pub_res.success:
            QMessageBox.warning(self, "Publication Failed", pub_res.message)
            return

        ref_note: str = (
            f"\nPinned archive: {verified_repo.ref_label} "
            f"({formatted_size(size_bytes)})"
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
            "2. Create a new public repository on GitHub (e.g. my-mod).\n"
            "3. Push your mod or modpack folder so config.json or pack.json sits at the repo root.\n"
            "4. Paste the repository URL (or /tree/<tag>) below and click Verify Repo.\n\n"
            "PyToNingans pins each release to its exact commit SHA and SHA-256 hash "
            "so users always download the reviewed version.",
        )

    def _on_prepare_mod_folder(self) -> None:
        target_id: Optional[str] = self.mod_combo.currentData()
        if not target_id:
            return
        resolved = resolve_mod_path(self.mod_manager.mods_dir, target_id)
        target_dir: Optional[Path] = (
            (self.mod_manager.mods_dir / resolved.pack_id)
            if resolved.pack_id is not None else resolved.mod_dir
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
        resolved = resolve_mod_path(self.mod_manager.mods_dir, target_id)
        target_dir: Optional[Path] = (
            (self.mod_manager.mods_dir / resolved.pack_id)
            if resolved.pack_id is not None else resolved.mod_dir
        )
        if target_dir is not None and target_dir.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target_dir)))

    def _on_repo_url_edited(self, _text: str) -> None:
        self._verified_repo = None
        self._verified_repo_input = ""
        self.repo_status_label.setStyleSheet("color: #888888; font-size: 10px;")
        self.repo_status_label.setText(
            "Paste a public GitHub repo URL (or /tree/<tag>) and click Verify Repo."
        )

    def _on_verify_repo_clicked(self) -> None:
        url: str = self.repo_url_input.text().strip()
        if not url:
            self.repo_status_label.setStyleSheet("color: #f87171; font-size: 10px;")
            self.repo_status_label.setText("Please enter a GitHub repository URL.")
            return

        target_id: Optional[str] = self.mod_combo.currentData()
        expected_is_pack: Optional[bool] = None
        if target_id:
            resolved = resolve_mod_path(self.mod_manager.mods_dir, target_id)
            target_dir: Optional[Path] = (
                (self.mod_manager.mods_dir / resolved.pack_id)
                if resolved.pack_id is not None else resolved.mod_dir
            )
            if target_dir is not None and target_dir.exists():
                expected_is_pack = (target_dir / "pack.json").exists()

        self.verify_repo_btn.setEnabled(False)
        self.repo_status_label.setStyleSheet("color: #38bdf8; font-size: 10px;")
        self.repo_status_label.setText("Resolving and validating GitHub repository archive...")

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
                    self._load_auto_detected_icon_preview(result.detected_icon_url)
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

    def _load_auto_detected_icon_preview(self, url: str) -> None:
        worker = RemoteThumbnailWorker(url, size=32, parent=None)
        self._thumb_worker = worker
        track_worker(worker)

        def _on_loaded(result: object) -> None:
            if (
                not isValid(self) or
                not isValid(self.icon_url_preview) or
                not isinstance(result, ImageUrlCheckResult)
            ):
                return
            pix = resolve_result_pixmap(url, 32, result) if result.valid else None
            if pix is not None and not pix.isNull():
                self.icon_url_preview.setPixmap(pix)

        def _on_done() -> None:
            if isValid(self) and self._thumb_worker is worker:
                self._thumb_worker = None

        worker.result_ready.connect(_on_loaded)
        worker.finished.connect(_on_done)
        worker.start()

    def _on_icon_url_edited(self, _text: str) -> None:
        self._verified_icon_url = None
        self._icon_auto_filled = False
        self.icon_url_preview.clear()
        self.icon_url_status.setStyleSheet("color: #888888; font-size: 10px;")
        self.icon_url_status.setText(
            "Auto-detected from repo icon.png on Verify Repo, or paste a custom image link (max 5 MB)."
        )

    def _on_verify_icon_url(self) -> None:
        url = self.icon_url_input.text().strip()
        ok, reason = validate_image_url_syntax(url)
        if not ok:
            self.icon_url_status.setStyleSheet("color: #f87171; font-size: 10px;")
            self.icon_url_status.setText(reason)
            return

        self.verify_url_btn.setEnabled(False)
        self.icon_url_status.setStyleSheet("color: #38bdf8; font-size: 10px;")
        self.icon_url_status.setText("Checking image link...")
        worker = RemoteThumbnailWorker(url, size=32, parent=None)
        self._thumb_worker = worker
        track_worker(worker)

        def _on_done(result: object) -> None:
            if (
                not isValid(self) or
                not isValid(self.verify_url_btn) or
                not isValid(self.icon_url_preview)
            ):
                return
            self.verify_url_btn.setEnabled(True)
            if not isinstance(result, ImageUrlCheckResult):
                return
            pix = resolve_result_pixmap(url, 32, result) if result.valid else None
            if result.valid and pix is not None and not pix.isNull():
                self._verified_icon_url = url
                self.icon_url_preview.setPixmap(pix)
                self.icon_url_status.setStyleSheet(
                    "color: #10b981; font-size: 10px;"
                )
                self.icon_url_status.setText(result.message)
            else:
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

    def _update_verification_status(self, item: CommunityModItem) -> None:
        """Updates the verification status display for an existing catalog item."""
        status: VerificationStatus = item.verification_status
        verified_by: Optional[str] = item.verified_by
        verified_at: Optional[str] = item.verified_at
        
        verifier_name: str = "admin"
        if verified_by:
            resolved: Optional[str] = AuthManager.get().get_user_name_by_uuid(verified_by)
            verifier_name = resolved if resolved else f"User {verified_by[:8]}"

        match status:
            case VerificationStatus.APPROVED:
                self.verification_frame.setObjectName("SecurityClean")
                self.verification_status_label.setText("Verification Status: Approved")
                self.verification_info_label.setText(
                    f"Approved by {verifier_name} on {verified_at or 'unknown date'}."
                )
            case VerificationStatus.REJECTED:
                self.verification_frame.setObjectName("SecurityDangerous")
                self.verification_status_label.setText("Verification Status: Rejected")
                self.verification_info_label.setText(
                    f"Rejected by {verifier_name} on {verified_at or 'unknown date'}."
                )
            case VerificationStatus.PENDING:
                self.verification_frame.setObjectName("SecurityWarning")
                self.verification_status_label.setText("Verification Status: Pending")
                self.verification_info_label.setText("Awaiting admin review before public visibility.")

        self.verification_frame.style().unpolish(self.verification_frame)
        self.verification_frame.style().polish(self.verification_frame)
        self.verification_status_label.style().unpolish(self.verification_status_label)
        self.verification_status_label.style().polish(self.verification_status_label)
        self.verification_info_label.style().unpolish(self.verification_info_label)
        self.verification_info_label.style().polish(self.verification_info_label)
