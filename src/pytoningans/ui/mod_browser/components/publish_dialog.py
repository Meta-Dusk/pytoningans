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

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QLineEdit,
    QTextEdit, QPushButton, QMessageBox, QWidget, QFrame
)

from pytoningans.core.config_schema import CURRENT_CONFIG_VERSION
from pytoningans.core.constants import EntityType, VerificationStatus
from pytoningans.core.mod_manager import (
    resolve_mod_path, export_mod_or_pack_to_zip, scan_mod_or_pack,
    scan_pack_sub_mods, SecurityRiskLevel, ModPackRegistry
)
from ...title_bar import CustomTitleBar
from pytoningans.utils import get_main_icon, formatted_size
from ..auth import AuthManager
from ..models import parse_semver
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
        self.published_package_path: Optional[Path] = None
        self.selected_mod_id: Optional[str] = selected_mod_id

        self.setWindowTitle("Publish Mod or Modpack")
        self.setWindowIcon(get_main_icon())
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(540, 560)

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

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 16, 16, 16); layout.setSpacing(10)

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
            "Direct HTTP/HTTPS image link (PNG/JPG/WebP, max 2 MB)."
        )
        self.icon_url_status.setStyleSheet("color: #888888; font-size: 10px;")
        self.icon_url_status.setWordWrap(True)
        layout.addWidget(self.icon_url_status)
        self._verified_icon_url: Optional[str] = None
        self._thumb_worker: Optional[RemoteThumbnailWorker] = None

        # Security Pre-flight Status Frame
        self.security_frame = QFrame()
        self.security_frame.setFrameShape(QFrame.Shape.StyledPanel)
        sec_layout = QVBoxLayout(self.security_frame)
        sec_layout.setContentsMargins(10, 8, 10, 8)

        self.security_status_label = QLabel("Security Status: Ready to audit.")
        self.security_status_label.setStyleSheet("font-size: 11px; font-weight: bold;")
        sec_layout.addWidget(self.security_status_label)

        # Verification Status Frame
        self.verification_frame = QFrame()
        self.verification_frame.setFrameShape(QFrame.Shape.StyledPanel)
        ver_layout = QVBoxLayout(self.verification_frame)
        ver_layout.setContentsMargins(10, 8, 10, 8)

        self.verification_status_label = QLabel("Verification Status: Pending")
        self.verification_status_label.setStyleSheet("font-size: 11px; font-weight: bold;")
        ver_layout.addWidget(self.verification_status_label)

        # Verification info
        self.verification_info_label = QLabel("")
        self.verification_info_label.setStyleSheet("font-size: 10px; color: #888888;")
        ver_layout.addWidget(self.verification_info_label)

        layout.addWidget(self.verification_frame)

        layout.addStretch()

        # Action Buttons
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)

        self.publish_btn = QPushButton("Package and Publish")
        self.publish_btn.setObjectName("SuccessBtn")
        self.publish_btn.clicked.connect(self._on_publish_clicked)
        btn_layout.addWidget(self.publish_btn)

        layout.addLayout(btn_layout)
        main_layout.addWidget(content)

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
            self.version_input.setText("1.0.0")
            self.ver_hint_label.setText("(Initial release)")
            self.publish_btn.setText("Package and Publish")
            self.publish_btn.setObjectName("SuccessBtn")

            # New mods start as pending verification
            self.verification_status_label.setText("Verification Status: Pending")
            self.verification_status_label.setObjectName("BadgeWarning")
            self.verification_info_label.setText("New submissions require admin review before public visibility.")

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
                self.security_status_label.setObjectName("BadgeDanger")
                self.publish_btn.setEnabled(False)
            elif report.risk_level == SecurityRiskLevel.MEDIUM:
                self.security_frame.setObjectName("SecurityWarning")
                self.security_status_label.setText(
                    "Warning: File write operations detected. Proceed with caution."
                )
                self.security_status_label.setObjectName("BadgeWarning")
                self.publish_btn.setEnabled(True)
            else:
                self.security_frame.setObjectName("SecurityClean")
                self.security_status_label.setText(
                    "Security Verified: Clean AST scan. Approved for community publication."
                )
                self.security_status_label.setObjectName("BadgeSuccess")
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

        import tempfile
        staging_dir: Path = Path(tempfile.gettempdir()) / "pytoningans_publish"
        staging_dir.mkdir(parents=True, exist_ok=True)
        zip_path: Path = staging_dir / f"{target_dir.name}_v{version_str}.zip"

        try:
            export_res = export_mod_or_pack_to_zip(target_dir, zip_path)
            if not export_res.success or export_res.path is None:
                QMessageBox.critical(
                    self, "Export Failed", f"Failed to prepare package: {export_res.message}"
                )
                return

            self.published_package_path = export_res.path
            size_bytes: int = export_res.path.stat().st_size

            if self.client is not None:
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
                    zip_path=export_res.path,
                    icon_url=icon_url or None,
                )
                if not pub_res.success:
                    QMessageBox.warning(self, "Publication Conflict", pub_res.message)
                    return

                QMessageBox.information(
                    self, "Publication Success",
                    f"{pub_res.message}\n\nPackage archive prepared ({formatted_size(size_bytes)}).\n\n"
                    f"Status: Pending admin verification."
                )
            else:
                QMessageBox.information(
                    self, "Package Prepared",
                    "Successfully prepared package archive for "
                    f"'{entity_name}' ({formatted_size(size_bytes)})."
                )

            self.accept()

        finally:
            if zip_path.exists():
                zip_path.unlink(missing_ok=True)

    def _on_icon_url_edited(self, _text: str) -> None:
        self._verified_icon_url = None
        self.icon_url_preview.clear()
        self.icon_url_status.setStyleSheet("color: #888888; font-size: 10px;")
        self.icon_url_status.setText(
            "Direct HTTP/HTTPS image link (PNG/JPG/WebP, max 2 MB)."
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
                self.verification_status_label.setText("Verification Status: Approved")
                self.verification_status_label.setObjectName("BadgeSuccess")
                self.verification_info_label.setText(
                    f"Approved by {verifier_name} on {verified_at or 'unknown date'}."
                )
            case VerificationStatus.REJECTED:
                self.verification_status_label.setText("Verification Status: Rejected")
                self.verification_status_label.setObjectName("BadgeDanger")
                self.verification_info_label.setText(
                    f"Rejected by {verifier_name} on {verified_at or 'unknown date'}."
                )
            case VerificationStatus.PENDING:
                self.verification_status_label.setText("Verification Status: Pending")
                self.verification_status_label.setObjectName("BadgeWarning")
                self.verification_info_label.setText("Awaiting admin review before public visibility.")

        self.verification_status_label.style().unpolish(self.verification_status_label)
        self.verification_status_label.style().polish(self.verification_status_label)
        self.verification_info_label.style().unpolish(self.verification_info_label)
        self.verification_info_label.style().polish(self.verification_info_label)
