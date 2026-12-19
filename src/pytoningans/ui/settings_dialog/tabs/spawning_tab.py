"""Spawning and Environment tab for SettingsDialog."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ..helpers import create_separator
from .base_tab import BaseSettingsTab

if TYPE_CHECKING:
    from pytoningans.core.settings import AppSettings


class SpawningTab(BaseSettingsTab):
    """Tab configuring entity spawn boundaries and window avoidance."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._setup_ui()

    def _setup_ui(self) -> None:
        spawn_layout = QVBoxLayout(self)
        spawn_layout.setContentsMargins(12, 12, 12, 12)
        spawn_layout.setSpacing(10)

        spawn_info = QLabel("Configure where and how entities spawn on your desktop.")
        spawn_info.setObjectName("HelperText")
        spawn_info.setWordWrap(True)
        spawn_layout.addWidget(spawn_info)
        spawn_layout.addWidget(create_separator())

        sp_header = QLabel("Desktop Placement Behavior:")
        sp_header.setObjectName("SectionHeader")
        spawn_layout.addWidget(sp_header)

        self.avoid_window_cb = QCheckBox("Avoid Spawning Over Open Windows")
        self.avoid_window_cb.setToolTip(
            "Attempts to find empty screen desktop areas away from foreground windows when spawning."
        )
        self.avoid_window_cb.toggled.connect(self._notify_values_changed)
        spawn_layout.addWidget(self.avoid_window_cb)

        area_layout = QHBoxLayout()
        area_lbl = QLabel("Spawn Boundary Area:")
        area_lbl.setFixedWidth(180)
        area_layout.addWidget(area_lbl)
        self.spawn_area_combo = QComboBox()
        self.spawn_area_combo.addItem("Full Primary Screen", "screen")
        self.spawn_area_combo.addItem("Active Desktop Bounds", "desktop")
        self.spawn_area_combo.currentIndexChanged.connect(self._notify_values_changed)
        area_layout.addWidget(self.spawn_area_combo, stretch=1)
        spawn_layout.addLayout(area_layout)

        spawn_layout.addStretch()

    def load_values(self, settings: AppSettings) -> None:
        self._is_loading = True
        self.avoid_window_cb.setChecked(settings.avoid_window_spawn)
        area_idx: int = self.spawn_area_combo.findData(settings.spawn_area_mode)
        if area_idx >= 0:
            self.spawn_area_combo.setCurrentIndex(area_idx)
        self._is_loading = False

    def collect_values(self) -> dict[str, Any]:
        return {
            "avoid_window_spawn": self.avoid_window_cb.isChecked(),
            "spawn_area_mode": self.spawn_area_combo.currentData() or "screen",
        }
