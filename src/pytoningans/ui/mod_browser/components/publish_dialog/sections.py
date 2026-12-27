"""Composable single-column UI section builders for PublishModDialog."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from ....theme import UiIcon, apply_button_icon

if TYPE_CHECKING:
    from PySide6.QtWidgets import QBoxLayout


DEFAULT_ICON_HELPER_TEXT: str = (
    "Auto-detected from repo icon.png on Verify Repo, "
    "or paste a custom image link (max 5 MB)."
)
DEFAULT_BANNER_HELPER_TEXT: str = (
    "Auto-detected from repo banner.png on Verify Repo, "
    "or paste a custom banner image link (max 5 MB)."
)
DEFAULT_REPO_HELPER_TEXT: str = (
    "Paste a public GitHub repo URL (or /tree/<tag>) and click Verify Repo."
)


@dataclass(frozen=True, slots=True, kw_only=True)
class ThumbnailSectionWidgets:
    preview: QLabel
    url_input: QLineEdit
    verify_btn: QPushButton
    status_label: QLabel


@dataclass(frozen=True, slots=True, kw_only=True)
class GitHubRepoSectionWidgets:
    url_input: QLineEdit
    verify_btn: QPushButton
    prepare_btn: QPushButton
    open_folder_btn: QPushButton
    setup_guide_btn: QPushButton
    status_label: QLabel


@dataclass(frozen=True, slots=True, kw_only=True)
class StatusBannerWidgets:
    security_frame: QFrame
    security_label: QLabel
    verification_frame: QFrame
    verification_label: QLabel
    verification_info: QLabel


def build_thumbnail_section(parent_layout: QBoxLayout) -> ThumbnailSectionWidgets:
    """Builds the optional thumbnail URL row with live preview box."""
    parent_layout.addWidget(QLabel("Thumbnail Image URL (Optional):"))

    thumb_row = QHBoxLayout()
    thumb_row.setSpacing(6)

    preview = QLabel()
    preview.setFixedSize(36, 36)
    preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
    preview.setObjectName("ThumbPreviewBox")
    thumb_row.addWidget(preview)

    url_input = QLineEdit()
    url_input.setPlaceholderText("https://example.com/thumbnail.png")
    thumb_row.addWidget(url_input, stretch=1)

    verify_btn = QPushButton("Verify")
    verify_btn.setObjectName("CompactSecondaryBtn")
    thumb_row.addWidget(verify_btn)
    parent_layout.addLayout(thumb_row)

    status_label = QLabel(DEFAULT_ICON_HELPER_TEXT)
    status_label.setStyleSheet("color: #888888; font-size: 10px;")
    status_label.setWordWrap(True)
    parent_layout.addWidget(status_label)

    return ThumbnailSectionWidgets(
        preview=preview,
        url_input=url_input,
        verify_btn=verify_btn,
        status_label=status_label,
    )


def build_banner_section(parent_layout: QBoxLayout) -> ThumbnailSectionWidgets:
    """Builds the optional banner preview URL row with live preview box."""
    parent_layout.addWidget(QLabel("Banner Preview URL (Optional):"))

    banner_row = QHBoxLayout()
    banner_row.setSpacing(6)

    preview = QLabel()
    preview.setFixedSize(64, 36)
    preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
    preview.setObjectName("ThumbPreviewBox")
    banner_row.addWidget(preview)

    url_input = QLineEdit()
    url_input.setPlaceholderText("https://example.com/banner.png")
    banner_row.addWidget(url_input, stretch=1)

    verify_btn = QPushButton("Verify")
    verify_btn.setObjectName("CompactSecondaryBtn")
    banner_row.addWidget(verify_btn)
    parent_layout.addLayout(banner_row)

    status_label = QLabel(DEFAULT_BANNER_HELPER_TEXT)
    status_label.setStyleSheet("color: #888888; font-size: 10px;")
    status_label.setWordWrap(True)
    parent_layout.addWidget(status_label)

    return ThumbnailSectionWidgets(
        preview=preview,
        url_input=url_input,
        verify_btn=verify_btn,
        status_label=status_label,
    )


def build_github_repo_section(parent_layout: QBoxLayout) -> GitHubRepoSectionWidgets:
    """Builds the GitHub repo URL row with helper buttons on a dedicated row."""
    parent_layout.addWidget(QLabel("GitHub Repository URL:"))

    repo_row = QHBoxLayout()
    repo_row.setSpacing(6)

    url_input = QLineEdit()
    url_input.setPlaceholderText("https://github.com/username/my-mod")
    repo_row.addWidget(url_input, stretch=1)

    verify_btn = QPushButton("Verify Repo")
    verify_btn.setObjectName("CompactSecondaryBtn")
    repo_row.addWidget(verify_btn)
    parent_layout.addLayout(repo_row)

    tools_row = QHBoxLayout()
    tools_row.setSpacing(6)

    prepare_btn = QPushButton("Prepare / Upgrade")
    prepare_btn.setObjectName("CompactSecondaryBtn")
    prepare_btn.setToolTip(
        "Create missing GitHub repo files (.gitignore, pyproject.toml, README.md, "
        "icon.png) and upgrade legacy manifests in this local folder"
    )
    tools_row.addWidget(prepare_btn)

    open_folder_btn = QPushButton("Open Folder")
    apply_button_icon(open_folder_btn, UiIcon.FOLDER, size=12)
    open_folder_btn.setObjectName("CompactSecondaryBtn")
    open_folder_btn.setToolTip("Open the selected local mod or modpack folder")
    tools_row.addWidget(open_folder_btn)

    setup_guide_btn = QPushButton("Setup Guide")
    setup_guide_btn.setObjectName("CompactSecondaryBtn")
    setup_guide_btn.setToolTip(
        "Show step-by-step instructions for hosting your mod on GitHub"
    )
    tools_row.addWidget(setup_guide_btn)

    tools_row.addStretch()
    parent_layout.addLayout(tools_row)

    status_label = QLabel(DEFAULT_REPO_HELPER_TEXT)
    status_label.setStyleSheet("color: #888888; font-size: 10px;")
    status_label.setWordWrap(True)
    parent_layout.addWidget(status_label)

    return GitHubRepoSectionWidgets(
        url_input=url_input,
        verify_btn=verify_btn,
        prepare_btn=prepare_btn,
        open_folder_btn=open_folder_btn,
        setup_guide_btn=setup_guide_btn,
        status_label=status_label,
    )


def build_status_banners(parent_layout: QBoxLayout) -> StatusBannerWidgets:
    """Builds the single-border AST security and admin verification banners."""
    security_frame = QFrame()
    security_frame.setFrameShape(QFrame.Shape.StyledPanel)
    sec_layout = QVBoxLayout(security_frame)
    sec_layout.setContentsMargins(10, 8, 10, 8)

    security_label = QLabel("Security Status: Ready to audit.")
    security_label.setObjectName("StatusTitle")
    security_label.setWordWrap(True)
    security_label.setStyleSheet("font-size: 11px; font-weight: bold;")
    sec_layout.addWidget(security_label)
    parent_layout.addWidget(security_frame)

    verification_frame = QFrame()
    verification_frame.setFrameShape(QFrame.Shape.StyledPanel)
    ver_layout = QVBoxLayout(verification_frame)
    ver_layout.setContentsMargins(10, 8, 10, 8)

    verification_label = QLabel("Verification Status: Pending")
    verification_label.setObjectName("StatusTitle")
    verification_label.setWordWrap(True)
    verification_label.setStyleSheet("font-size: 11px; font-weight: bold;")
    ver_layout.addWidget(verification_label)

    verification_info = QLabel("")
    verification_info.setWordWrap(True)
    verification_info.setStyleSheet(
        "font-size: 10px; color: #888888; background: transparent; border: none;"
    )
    ver_layout.addWidget(verification_info)
    parent_layout.addWidget(verification_frame)

    return StatusBannerWidgets(
        security_frame=security_frame,
        security_label=security_label,
        verification_frame=verification_frame,
        verification_label=verification_label,
        verification_info=verification_info,
    )
