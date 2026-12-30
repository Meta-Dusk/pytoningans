"""Combat and Visuals tab for SettingsDialog."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from pytoningans.core.settings import HealthBarMode, WindowCollisionMode
from ..helpers import create_separator
from .base_tab import BaseSettingsTab

if TYPE_CHECKING:
    from pytoningans.core.settings import AppSettings


class CombatTab(BaseSettingsTab):
    """Tab configuring health bar visibility, visual feedback, and desktop window physics."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._setup_ui()

    def _setup_ui(self) -> None:
        combat_layout = QVBoxLayout(self)
        combat_layout.setContentsMargins(12, 12, 12, 12)
        combat_layout.setSpacing(10)

        info_label = QLabel("Configure real-time combat indicators and visual feedback.")
        info_label.setObjectName("HelperText")
        info_label.setWordWrap(True)
        combat_layout.addWidget(info_label)
        combat_layout.addWidget(create_separator())

        # Health Bar Behavior
        hb_header = QLabel("Health Bar Display:")
        hb_header.setObjectName("SectionHeader")
        combat_layout.addWidget(hb_header)

        mode_layout = QHBoxLayout()
        mode_lbl = QLabel("Display Mode:")
        mode_layout.addWidget(mode_lbl)
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Show On Damage Only (Default)", HealthBarMode.ON_DAMAGE)
        self.mode_combo.addItem("Always Visible", HealthBarMode.ALWAYS)
        self.mode_combo.addItem("Hidden / Disabled", HealthBarMode.HIDDEN)
        self.mode_combo.currentIndexChanged.connect(self._on_control_changed)
        mode_layout.addWidget(self.mode_combo, stretch=1)
        combat_layout.addLayout(mode_layout)

        self.hide_delay_layout = QHBoxLayout()
        self.hide_delay_label = QLabel("Auto-Hide Delay:")
        self.hide_delay_spin = QSpinBox()
        self.hide_delay_spin.setRange(1, 15)
        self.hide_delay_spin.setPrefix(" ")
        self.hide_delay_spin.setSuffix(" sec")
        self.hide_delay_spin.setValue(3)
        self.hide_delay_spin.setToolTip("How long the health bar remains visible after taking damage")
        self.hide_delay_spin.valueChanged.connect(self._on_control_changed)
        self.hide_delay_layout.addWidget(self.hide_delay_label)
        self.hide_delay_layout.addWidget(self.hide_delay_spin, stretch=1)
        combat_layout.addLayout(self.hide_delay_layout)

        combat_layout.addWidget(create_separator())

        # Visual Feedback Features
        feedback_header = QLabel("Visual Feedback:")
        feedback_header.setObjectName("SectionHeader")
        combat_layout.addWidget(feedback_header)

        self.damage_numbers_cb = QCheckBox("Show Floating Damage Numbers")
        self.damage_numbers_cb.setToolTip("Displays animated pop-up damage text when attacks hit.")
        self.damage_numbers_cb.toggled.connect(self._on_control_changed)
        combat_layout.addWidget(self.damage_numbers_cb)

        self.health_shake_cb = QCheckBox("Enable Damage Impact Shake")
        self.health_shake_cb.setToolTip(
            "Shakes the health bar proportionally based on damage dealt relative to max health."
        )
        self.health_shake_cb.toggled.connect(self._on_control_changed)
        combat_layout.addWidget(self.health_shake_cb)

        self.health_numbers_cb = QCheckBox("Show HP Values Inside Bar")
        self.health_numbers_cb.setToolTip(
            "Displays numerical current and max health (e.g. 85 / 100) inside the bar."
        )
        self.health_numbers_cb.toggled.connect(self._on_control_changed)
        combat_layout.addWidget(self.health_numbers_cb)

        self.particles_in_front_of_ui_cb = QCheckBox("Render Particles in Front of UI Elements")
        self.particles_in_front_of_ui_cb.setToolTip(
            "When enabled, particles render above speech bubbles, health bars, and damage numbers.\n"
            "By default, particles render in front of entities but behind UI elements."
        )
        self.particles_in_front_of_ui_cb.toggled.connect(self._on_control_changed)
        combat_layout.addWidget(self.particles_in_front_of_ui_cb)

        combat_layout.addWidget(create_separator())

        # Desktop Window Physics
        env_header = QLabel("Desktop Environment Physics:")
        env_header.setObjectName("SectionHeader")
        combat_layout.addWidget(env_header)

        self.window_physics_cb = QCheckBox("Enable Desktop Window Physics")
        self.window_physics_cb.setToolTip(
            "Allows entities and items to stand, walk, and land on non-maximized desktop application windows."
        )
        self.window_physics_cb.toggled.connect(self._on_control_changed)
        combat_layout.addWidget(self.window_physics_cb)

        win_mode_layout = QHBoxLayout()
        win_mode_lbl = QLabel("Occlusion Mode:")
        win_mode_layout.addWidget(win_mode_lbl)
        self.window_collision_mode_combo = QComboBox()
        self.window_collision_mode_combo.addItem(
            "Accurate (Adjust for Partial Occlusion)",
            WindowCollisionMode.ACCURATE,
        )
        self.window_collision_mode_combo.addItem(
            "Unoccluded Windows Only",
            WindowCollisionMode.UNOCCLUDED_ONLY,
        )
        self.window_collision_mode_combo.setToolTip(
            "Accurate: Clips window hitboxes to their visible, non-occluded regions.\n"
            "Unoccluded Only: Ignores any window partially or fully covered by another window."
        )
        self.window_collision_mode_combo.currentIndexChanged.connect(self._on_control_changed)
        win_mode_layout.addWidget(self.window_collision_mode_combo, stretch=1)
        combat_layout.addLayout(win_mode_layout)

        self.taskbar_physics_cb = QCheckBox("Entities React to Raising Taskbar")
        self.taskbar_physics_cb.setToolTip(
            "When enabled, rising auto-hide or docked taskbars push up and bounce "
            "grounded entities, items, and structures resting near the screen edge."
        )
        self.taskbar_physics_cb.toggled.connect(self._on_control_changed)
        combat_layout.addWidget(self.taskbar_physics_cb)

        combat_layout.addWidget(create_separator())

        # Performance and Spawn Limits
        limits_header = QLabel("Performance and Spawn Limits:")
        limits_header.setObjectName("SectionHeader")
        combat_layout.addWidget(limits_header)

        limits_note = QLabel(
            "Limit how many objects of each type can exist at once. Set to 0 for unlimited."
        )
        limits_note.setObjectName("HelperText")
        limits_note.setWordWrap(True)
        combat_layout.addWidget(limits_note)

        def _make_limit_spin(tooltip: str) -> QSpinBox:
            spin = QSpinBox()
            spin.setRange(0, 500)
            spin.setSpecialValueText("Unlimited")
            spin.setSuffix(" max")
            spin.setToolTip(tooltip)
            spin.valueChanged.connect(self._on_control_changed)
            return spin

        ent_lim_row = QHBoxLayout()
        ent_lim_lbl = QLabel("Max Living Entities:")
        self.max_entities_spin = _make_limit_spin(
            "Maximum active living entities allowed at once (0 = unlimited)."
        )
        ent_lim_row.addWidget(ent_lim_lbl)
        ent_lim_row.addWidget(self.max_entities_spin, stretch=1)
        combat_layout.addLayout(ent_lim_row)

        struct_lim_row = QHBoxLayout()
        struct_lim_lbl = QLabel("Max Structures:")
        self.max_structures_spin = _make_limit_spin(
            "Maximum active structures allowed at once (0 = unlimited)."
        )
        struct_lim_row.addWidget(struct_lim_lbl)
        struct_lim_row.addWidget(self.max_structures_spin, stretch=1)
        combat_layout.addLayout(struct_lim_row)

        item_lim_row = QHBoxLayout()
        item_lim_lbl = QLabel("Max Items:")
        self.max_items_spin = _make_limit_spin(
            "Maximum active items allowed at once (0 = unlimited)."
        )
        item_lim_row.addWidget(item_lim_lbl)
        item_lim_row.addWidget(self.max_items_spin, stretch=1)
        combat_layout.addLayout(item_lim_row)

        form_labels: tuple[QLabel, ...] = (
            mode_lbl,
            self.hide_delay_label,
            win_mode_lbl,
            ent_lim_lbl,
            struct_lim_lbl,
            item_lim_lbl,
        )
        max_lbl_w: int = max(lbl.sizeHint().width() for lbl in form_labels) + 12
        for lbl in form_labels:
            lbl.setFixedWidth(max_lbl_w)

        self.preload_menus_cb = QCheckBox(
            "Maximize Menu Performance (Preload heavy menus on startup)"
        )
        self.preload_menus_cb.setToolTip(
            "Preloads Settings, Mod Settings, Mod Manager Hub, Mod Browser, and the "
            "Mod Selector during startup so menus open instantly. Uses slightly more "
            "startup time and memory."
        )
        self.preload_menus_cb.toggled.connect(self._on_control_changed)
        combat_layout.addWidget(self.preload_menus_cb)

        combat_layout.addStretch()

    def _on_control_changed(self, *_: Any) -> None:
        self.hide_delay_spin.setEnabled(self.mode_combo.currentData() == HealthBarMode.ON_DAMAGE)
        self.window_collision_mode_combo.setEnabled(self.window_physics_cb.isChecked())
        self._notify_values_changed()

    def load_values(self, settings: AppSettings) -> None:
        self._is_loading = True
        idx: int = self.mode_combo.findData(settings.health_bar_mode)
        if idx >= 0:
            self.mode_combo.setCurrentIndex(idx)

        self.hide_delay_spin.setValue(max(1, settings.auto_hide_delay_ms // 1000))
        self.hide_delay_spin.setEnabled(settings.health_bar_mode == HealthBarMode.ON_DAMAGE)

        self.damage_numbers_cb.setChecked(settings.show_damage_numbers)
        self.health_shake_cb.setChecked(settings.enable_health_shake)
        self.health_numbers_cb.setChecked(settings.show_health_numbers)
        self.particles_in_front_of_ui_cb.setChecked(settings.particles_in_front_of_ui)
        self.window_physics_cb.setChecked(settings.enable_window_physics)
        win_mode_idx: int = self.window_collision_mode_combo.findData(
            settings.window_collision_mode
        )
        if win_mode_idx >= 0:
            self.window_collision_mode_combo.setCurrentIndex(win_mode_idx)
        self.window_collision_mode_combo.setEnabled(settings.enable_window_physics)
        self.taskbar_physics_cb.setChecked(settings.enable_taskbar_physics)
        self.max_entities_spin.setValue(settings.max_entities)
        self.max_structures_spin.setValue(settings.max_structures)
        self.max_items_spin.setValue(settings.max_items)
        self.preload_menus_cb.setChecked(settings.preload_menus_on_startup)
        self._is_loading = False

    def collect_values(self) -> dict[str, Any]:
        return {
            "health_bar_mode": self.mode_combo.currentData(),
            "show_damage_numbers": self.damage_numbers_cb.isChecked(),
            "show_health_numbers": self.health_numbers_cb.isChecked(),
            "enable_health_shake": self.health_shake_cb.isChecked(),
            "particles_in_front_of_ui": self.particles_in_front_of_ui_cb.isChecked(),
            "auto_hide_delay_ms": self.hide_delay_spin.value() * 1000,
            "enable_window_physics": self.window_physics_cb.isChecked(),
            "window_collision_mode": (
                self.window_collision_mode_combo.currentData() or
                WindowCollisionMode.ACCURATE
            ),
            "enable_taskbar_physics": self.taskbar_physics_cb.isChecked(),
            "max_entities": self.max_entities_spin.value(),
            "max_structures": self.max_structures_spin.value(),
            "max_items": self.max_items_spin.value(),
            "preload_menus_on_startup": self.preload_menus_cb.isChecked(),
        }
