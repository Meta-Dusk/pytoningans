"""Discord Rich Presence tab for SettingsDialog."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import QMetaObject, QObject
from shiboken6 import isValid
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pytoningans.core.discord_rpc import DiscordRPCManager
from pytoningans.utils import get_discord_icon
from ..helpers import create_separator
from .base_tab import BaseSettingsTab

if TYPE_CHECKING:
    from pytoningans.core.settings import AppSettings


class DiscordTab(BaseSettingsTab):
    """Tab configuring optional offline-first Discord Rich Presence."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._alive: bool = True
        self._setup_ui()
        self._rpc_status_connection: Optional[QMetaObject.Connection] = (
            DiscordRPCManager.get().status_changed.connect(
                self._on_status_changed
            )
        )

    def _setup_ui(self) -> None:
        discord_layout = QVBoxLayout(self)
        discord_layout.setContentsMargins(6, 10, 6, 6)
        discord_layout.setSpacing(10)

        discord_hdr = QHBoxLayout()
        discord_hdr.setSpacing(8)
        discord_icon_lbl = QLabel()
        discord_icon_lbl.setPixmap(get_discord_icon().pixmap(22, 22))
        discord_hdr.addWidget(discord_icon_lbl)
        discord_title = QLabel("Discord Rich Presence")
        discord_title.setObjectName("SectionHeader")
        discord_hdr.addWidget(discord_title)
        discord_hdr.addStretch()
        discord_layout.addLayout(discord_hdr)

        discord_info = QLabel(
            "Optionally display your PyToNingans activity on your Discord profile.\n"
            "Because PyToNingans is offline-first, this stays disabled unless you enable it. "
            "If Discord is not running, the app will not retry in the background until you click Retry Connection."
        )
        discord_info.setObjectName("HelperText")
        discord_info.setWordWrap(True)
        discord_layout.addWidget(discord_info)

        self.discord_rpc_cb = QCheckBox("Enable Discord Rich Presence")
        self.discord_rpc_cb.toggled.connect(self._notify_values_changed)
        self.discord_rpc_cb.toggled.connect(self._on_toggle_changed)
        discord_layout.addWidget(self.discord_rpc_cb)

        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        self.discord_status_lbl = QLabel("Status: Disabled (offline-first)")
        self.discord_status_lbl.setObjectName("HelperText")
        self.discord_status_lbl.setWordWrap(True)
        status_row.addWidget(self.discord_status_lbl, stretch=1)

        self.discord_retry_btn = QPushButton("Retry Connection")
        self.discord_retry_btn.setToolTip(
            "Manually attempt to connect to the local Discord desktop client"
        )
        self.discord_retry_btn.clicked.connect(self._on_retry_clicked)
        status_row.addWidget(self.discord_retry_btn)
        discord_layout.addLayout(status_row)

        discord_layout.addWidget(create_separator())

        cid_form = QFormLayout()
        cid_form.setSpacing(8)
        self.discord_client_id_input = QLineEdit()
        self.discord_client_id_input.setPlaceholderText("Default (built-in)")
        self.discord_client_id_input.setToolTip(
            "Optional custom Discord Application Client ID"
        )
        self.discord_client_id_input.editingFinished.connect(self._notify_values_changed)
        cid_form.addRow("Application Client ID:", self.discord_client_id_input)
        discord_layout.addLayout(cid_form)

        discord_layout.addStretch()

    def load_values(self, settings: AppSettings) -> None:
        self._is_loading = True
        self.discord_rpc_cb.setChecked(settings.enable_discord_rpc)
        self.discord_client_id_input.setText(settings.discord_client_id)
        self.discord_retry_btn.setEnabled(settings.enable_discord_rpc)
        key, msg = DiscordRPCManager.get().status
        self._on_status_changed(key, msg)
        self._is_loading = False

    def collect_values(self) -> dict[str, Any]:
        return {
            "enable_discord_rpc": self.discord_rpc_cb.isChecked(),
            "discord_client_id": self.discord_client_id_input.text().strip(),
        }

    def cleanup(self) -> None:
        self._alive = False
        conn = self._rpc_status_connection
        if conn is not None:
            self._rpc_status_connection = None
            QObject.disconnect(conn)

    def _on_toggle_changed(self, checked: bool) -> None:
        self.discord_retry_btn.setEnabled(checked)

    def _on_retry_clicked(self) -> None:
        DiscordRPCManager.get().reconnect()

    def _on_status_changed(self, key: str, message: str) -> None:
        if (
            not self._alive or
            not isValid(self) or
            not isValid(self.discord_status_lbl)
        ):
            return
        from ...theme import get_active_palette
        muted: str = get_active_palette().helper_text
        color_map: dict[str, str] = {
            "connected": "#a6e3a1",
            "connecting": "#89b4fa",
            "failed": "#f38ba8",
            "disabled": muted,
        }
        color: str = color_map.get(key, muted)
        self.discord_status_lbl.setText(f"Status: {message}")
        self.discord_status_lbl.setStyleSheet(f"color: {color}; font-size: 11px;")
