"""Repo, thumbnail, banner verification workers and status banners for PublishModDialog."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Optional

from shiboken6 import isValid

from pytoningans.core.constants import VerificationStatus
from pytoningans.core.mod_manager import SecurityRiskLevel, scan_mod_or_pack
from pytoningans.utils import run_async_task

from ....theme import repolish
from ...async_workers import track_worker
from ...auth import AuthManager
from ...github_hosting import GitHubPackageVerification, GitHubVerifyWorker
from ...thumbnails import (
    ImageUrlCheckResult,
    RemoteThumbnailWorker,
    resolve_result_pixmap,
    validate_image_url_syntax,
)
from .base import PublishModDialogBase
from .manifest_helper import resolve_publish_target_dir
from .sections import (
    DEFAULT_BANNER_HELPER_TEXT,
    DEFAULT_ICON_HELPER_TEXT,
    DEFAULT_REPO_HELPER_TEXT,
)

if TYPE_CHECKING:
    from PySide6.QtGui import QPixmap

    from pytoningans.core.mod_manager import SecurityReport

    from ...models import CommunityModItem


class PublishVerificationMixin(PublishModDialogBase):
    """Handles AST security scan, verification banners, and async URL/repo checks."""

    def _apply_security_scan(self, target_dir: Optional[Path]) -> None:
        if not target_dir or not target_dir.exists():
            return
        self._security_scan_gen += 1
        gen: int = self._security_scan_gen

        self.security_frame.setObjectName("SecurityWarning")
        self.security_status_label.setText(
            "Scanning mod scripts for security issues..."
        )
        self.publish_btn.setEnabled(False)
        repolish(self.security_frame)
        repolish(self.security_status_label)

        resolved_dir: Path = target_dir

        def _on_success(report: SecurityReport) -> None:
            if gen != self._security_scan_gen:
                return
            if report.risk_level == SecurityRiskLevel.DANGEROUS:
                self.security_frame.setObjectName("SecurityDangerous")
                self.security_status_label.setText(
                    "Prohibited: Dangerous operations detected "
                    "(network or process execution). Cannot publish."
                )
                self.publish_btn.setEnabled(False)
            elif report.risk_level == SecurityRiskLevel.MEDIUM:
                self.security_frame.setObjectName("SecurityWarning")
                self.security_status_label.setText(
                    "Warning: File write operations detected. Proceed with caution."
                )
                self.publish_btn.setEnabled(not self._is_publishing)
            else:
                self.security_frame.setObjectName("SecurityClean")
                self.security_status_label.setText(
                    "Security Verified: Clean AST scan. Approved for community publication."
                )
                self.publish_btn.setEnabled(not self._is_publishing)

            repolish(self.security_frame)
            repolish(self.security_status_label)

        def _on_error(exc: Exception) -> None:
            if gen != self._security_scan_gen:
                return
            self.security_frame.setObjectName("SecurityWarning")
            self.security_status_label.setText(
                f"Security scan failed: {exc}"
            )
            self.publish_btn.setEnabled(False)
            repolish(self.security_frame)
            repolish(self.security_status_label)

        run_async_task(
            lambda: scan_mod_or_pack(resolved_dir),
            on_success=_on_success,
            on_error=_on_error,
            guard=self,
        )

    def _update_verification_status(self, item: CommunityModItem) -> None:
        """Updates the verification status banner for an existing catalog item."""
        self._verifier_lookup_gen += 1
        gen: int = self._verifier_lookup_gen
        fallback_name: str = (
            f"User {item.verified_by[:8]}" if item.verified_by else "admin"
        )
        verified_at: str = item.verified_at or "unknown date"

        def _render_banner(verifier_name: str) -> None:
            match item.verification_status:
                case VerificationStatus.APPROVED:
                    self.verification_frame.setObjectName("SecurityClean")
                    self.verification_status_label.setText(
                        "Verification Status: Approved"
                    )
                    self.verification_info_label.setText(
                        f"Approved by {verifier_name} on {verified_at}."
                    )
                case VerificationStatus.REJECTED:
                    self.verification_frame.setObjectName("SecurityDangerous")
                    self.verification_status_label.setText(
                        "Verification Status: Rejected"
                    )
                    self.verification_info_label.setText(
                        f"Rejected by {verifier_name} on {verified_at}."
                    )
                case VerificationStatus.PENDING:
                    self.verification_frame.setObjectName("SecurityWarning")
                    self.verification_status_label.setText(
                        "Verification Status: Pending"
                    )
                    self.verification_info_label.setText(
                        "Awaiting admin review before public visibility."
                    )

            repolish(self.verification_frame)
            repolish(self.verification_status_label)
            repolish(self.verification_info_label)

        _render_banner(fallback_name)

        if item.verified_by and item.verification_status in (
            VerificationStatus.APPROVED,
            VerificationStatus.REJECTED,
        ):
            verifier_id: str = item.verified_by

            def _on_name_resolved(resolved: Optional[str]) -> None:
                if gen != self._verifier_lookup_gen or not resolved:
                    return
                _render_banner(resolved)

            run_async_task(
                lambda: AuthManager.get().get_user_name_by_uuid(verifier_id),
                on_success=_on_name_resolved,
                guard=self,
            )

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
                not isValid(self) or
                not isValid(self.verify_repo_btn) or
                not isValid(self.repo_status_label)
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
                not isValid(self) or
                not isValid(self.verify_url_btn) or
                not isValid(self.icon_url_preview)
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
