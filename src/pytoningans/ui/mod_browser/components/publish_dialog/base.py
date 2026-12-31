"""Shared base state, typed widget refs, and resize handling for PublishModDialog."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional, cast

from PySide6.QtWidgets import QDialog

if TYPE_CHECKING:
    from PySide6.QtGui import QResizeEvent
    from PySide6.QtWidgets import (
        QComboBox,
        QFrame,
        QLabel,
        QLineEdit,
        QPushButton,
        QTextEdit,
    )

    from pytoningans.core.mod_manager import ModManager

    from ....mod_editor.components import CustomSizeGrip
    from ....title_bar import CustomTitleBar
    from ...auth import AuthManager
    from ...client import ModBrowserClient
    from ...github_hosting import GitHubPackageVerification, GitHubVerifyWorker
    from ...thumbnails import RemoteThumbnailWorker
    from .dialog import PublishModDialog


class PublishModDialogBase(QDialog):
    """Base QDialog declaring shared attributes and geometry helpers."""

    mod_manager: ModManager
    client: Optional[ModBrowserClient]
    auth: AuthManager
    selected_mod_id: Optional[str]

    _verified_repo: Optional[GitHubPackageVerification]
    _verified_repo_input: str
    _repo_worker: Optional[GitHubVerifyWorker]
    _verified_icon_url: Optional[str]
    _icon_auto_filled: bool
    _thumb_worker: Optional[RemoteThumbnailWorker]
    _verified_banner_url: Optional[str]
    _banner_auto_filled: bool
    _banner_worker: Optional[RemoteThumbnailWorker]
    _security_scan_gen: int
    _verifier_lookup_gen: int
    _is_publishing: bool

    title_bar: CustomTitleBar
    mode_banner: QLabel
    mod_combo: QComboBox
    author_input: QLineEdit
    ver_hint_label: QLabel
    version_input: QLineEdit
    changelog_input: QTextEdit
    desc_input: QTextEdit

    icon_url_preview: QLabel
    icon_url_input: QLineEdit
    verify_url_btn: QPushButton
    icon_url_status: QLabel

    banner_url_preview: QLabel
    banner_url_input: QLineEdit
    verify_banner_btn: QPushButton
    banner_url_status: QLabel

    repo_url_input: QLineEdit
    verify_repo_btn: QPushButton
    prepare_folder_btn: QPushButton
    open_folder_btn: QPushButton
    setup_guide_btn: QPushButton
    repo_status_label: QLabel

    security_frame: QFrame
    security_status_label: QLabel
    verification_frame: QFrame
    verification_status_label: QLabel
    verification_info_label: QLabel

    publish_btn: QPushButton
    grip: CustomSizeGrip

    def _dlg(self) -> PublishModDialog:
        """Returns `self` typed as the composed `PublishModDialog`."""
        return cast("PublishModDialog", self)

    def _position_grip(self) -> None:
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._position_grip()
