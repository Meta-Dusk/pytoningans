"""App Updates tab for SettingsDialog."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pytoningans.core.updater import RELEASES_PAGE_URL
from pytoningans.utils import get_app_version, is_compiled
from ...theme import UiIcon, apply_button_icon
from ..helpers import create_separator
from .base_tab import BaseSettingsTab

if TYPE_CHECKING:
    from pytoningans.core.settings import AppSettings


class UpdatesTab(BaseSettingsTab):
    """Tab configuring offline-first GitHub Releases update checks."""

    check_updates_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._skipped_version: str = ""
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        info = QLabel(
            "PyToNingans is offline-first: automatic update checks are disabled "
            "unless you opt in below. Only stable GitHub Releases are checked "
            "(pre-releases and drafts are ignored)."
        )
        info.setObjectName("HelperText")
        info.setWordWrap(True)
        layout.addWidget(info)
        layout.addWidget(create_separator())

        runtime_mode: str = (
            "Packaged Build" if is_compiled() else "Source Checkout"
        )
        self.version_lbl = QLabel(
            f"Installed Version: v{get_app_version()} ({runtime_mode})"
        )
        self.version_lbl.setObjectName("SectionHeader")
        layout.addWidget(self.version_lbl)

        self.check_on_startup_cb = QCheckBox("Check for stable updates on startup")
        self.check_on_startup_cb.setToolTip(
            "Checks GitHub Releases once after launch (disabled by default)."
        )
        self.check_on_startup_cb.toggled.connect(self._notify_values_changed)
        layout.addWidget(self.check_on_startup_cb)

        skip_row = QHBoxLayout()
        skip_row.setSpacing(8)
        self.skipped_lbl = QLabel("Skipped version: None")
        self.skipped_lbl.setObjectName("HelperText")
        skip_row.addWidget(self.skipped_lbl, stretch=1)

        self.clear_skipped_btn = QPushButton("Clear Skipped")
        self.clear_skipped_btn.setToolTip(
            "Re-enable update notifications for a previously skipped release."
        )
        self.clear_skipped_btn.clicked.connect(self._on_clear_skipped)
        skip_row.addWidget(self.clear_skipped_btn)
        layout.addLayout(skip_row)

        layout.addWidget(create_separator())

        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        self.check_now_btn = QPushButton("Check for Updates Now")
        self.check_now_btn.setObjectName("PrimaryBtn")
        apply_button_icon(self.check_now_btn, UiIcon.UPDATE, size=13)
        self.check_now_btn.clicked.connect(self.check_updates_requested.emit)
        action_row.addWidget(self.check_now_btn)

        self.open_releases_btn = QPushButton("Open Releases Page")
        apply_button_icon(self.open_releases_btn, UiIcon.EXTERNAL_LINK, size=13)
        self.open_releases_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(RELEASES_PAGE_URL))
        )
        action_row.addWidget(self.open_releases_btn)
        layout.addLayout(action_row)

        layout.addStretch()

    def _refresh_skipped_label(self) -> None:
        if self._skipped_version:
            self.skipped_lbl.setText(f"Skipped version: v{self._skipped_version}")
            self.clear_skipped_btn.setEnabled(True)
        else:
            self.skipped_lbl.setText("Skipped version: None")
            self.clear_skipped_btn.setEnabled(False)

    def _on_clear_skipped(self) -> None:
        self._skipped_version = ""
        self._refresh_skipped_label()
        self._notify_values_changed()

    def load_values(self, settings: AppSettings) -> None:
        self._is_loading = True
        self.check_on_startup_cb.setChecked(settings.check_updates_on_startup)
        self._skipped_version = settings.skipped_update_version
        self._refresh_skipped_label()
        self._is_loading = False

    def collect_values(self) -> dict[str, Any]:
        return {
            "check_updates_on_startup": self.check_on_startup_cb.isChecked(),
            "skipped_update_version": self._skipped_version,
        }
