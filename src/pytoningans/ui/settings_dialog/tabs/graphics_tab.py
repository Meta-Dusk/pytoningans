"""Graphics, UI Animations, and Performance tab for SettingsDialog."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ....core.hardware_accel import probe_hardware_capabilities
from ....core.settings import HardwareAccelerationMode, SettingsManager
from ...hints import HintSpec, create_section_header_with_hint
from ...theme import PillGroupWidget, PillTone
from ..benchmark_dialog import SystemBenchmarkDialog
from ..helpers import create_separator
from .base_tab import BaseSettingsTab

if TYPE_CHECKING:
    from ....core.settings import AppSettings


class GraphicsTab(BaseSettingsTab):
    """
    Tab configuring visual effects, animations, spawn caps, preloading, and benchmarks.
    """

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        info_label = QLabel(
            "Customize visual layering, startup and UI animations, spawn limits, "
            "and menu preloading for your system."
        )
        info_label.setObjectName("HelperText")
        info_label.setWordWrap(True)
        layout.addWidget(info_label)
        layout.addWidget(create_separator())

        # Visual & UI Effects
        fx_header = QLabel("Visual and UI Effects:")
        fx_header.setObjectName("SectionHeader")
        layout.addWidget(fx_header)

        self.particles_in_front_of_ui_cb = QCheckBox(
            "Render Particles in Front of UI Elements"
        )
        self.particles_in_front_of_ui_cb.setToolTip(
            "When enabled, particles render above speech bubbles, health bars, "
            "and damage numbers.\nBy default, particles render behind UI elements."
        )
        self.particles_in_front_of_ui_cb.toggled.connect(self._on_control_changed)
        layout.addWidget(self.particles_in_front_of_ui_cb)

        self.startup_anim_cb = QCheckBox("Enable Startup Logo Animation")
        self.startup_anim_cb.setToolTip(
            "Displays a brief animated logo intro before the loading screen on launch. "
            "Click anywhere during the intro to skip."
        )
        self.startup_anim_cb.toggled.connect(self._on_control_changed)
        layout.addWidget(self.startup_anim_cb)

        self.shutdown_anim_cb = QCheckBox("Enable Shutdown Logo Animation")
        self.shutdown_anim_cb.setToolTip(
            "Displays a brief farewell logo splash while the shutdown chime finishes "
            "playing before exiting. Click anywhere during the outro to skip."
        )
        self.shutdown_anim_cb.toggled.connect(self._on_control_changed)
        layout.addWidget(self.shutdown_anim_cb)

        self.ui_animations_cb = QCheckBox(
            "Enable UI Micro-Animations (button squish and dialog fades)"
        )
        self.ui_animations_cb.setToolTip(
            "Adds subtle press/release squish feedback on buttons and smooth fade-in "
            "transitions on dialogs. Disable on older devices to reduce UI overhead."
        )
        self.ui_animations_cb.toggled.connect(self._on_control_changed)
        layout.addWidget(self.ui_animations_cb)

        layout.addWidget(create_separator())

        # Performance and Spawn Limits
        layout.addWidget(
            create_section_header_with_hint(
                "Performance and Spawn Limits:",
                HintSpec(
                    title="Performance and Spawn Limits",
                    summary=(
                        "Set per-type hard caps to keep your desktop responsive. "
                        "A value of 0 means unlimited."
                    ),
                    tips=(
                        "Run the System Benchmark below for tailored spawn cap recommendations.",
                        "Spawning stops with a warning banner once a cap is reached.",
                    ),
                    category="Performance",
                    help_topic="builtin:physics_limits",
                ),
            )
        )

        limits_note = QLabel(
            "Limit how many objects of each type can exist at once. Set to 0 for unlimited."
        )
        limits_note.setObjectName("HelperText")
        limits_note.setWordWrap(True)
        layout.addWidget(limits_note)

        def _make_limit_spin(tooltip: str) -> QSpinBox:
            spin = QSpinBox()
            spin.setRange(0, 999)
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
        layout.addLayout(ent_lim_row)

        struct_lim_row = QHBoxLayout()
        struct_lim_lbl = QLabel("Max Structures:")
        self.max_structures_spin = _make_limit_spin(
            "Maximum active structures allowed at once (0 = unlimited)."
        )
        struct_lim_row.addWidget(struct_lim_lbl)
        struct_lim_row.addWidget(self.max_structures_spin, stretch=1)
        layout.addLayout(struct_lim_row)

        item_lim_row = QHBoxLayout()
        item_lim_lbl = QLabel("Max Items:")
        self.max_items_spin = _make_limit_spin(
            "Maximum active items allowed at once (0 = unlimited)."
        )
        item_lim_row.addWidget(item_lim_lbl)
        item_lim_row.addWidget(self.max_items_spin, stretch=1)
        layout.addLayout(item_lim_row)

        form_labels: tuple[QLabel, ...] = (ent_lim_lbl, struct_lim_lbl, item_lim_lbl)
        max_lbl_w: int = max(lbl.sizeHint().width() for lbl in form_labels) + 12
        for lbl in form_labels:
            lbl.setFixedWidth(max_lbl_w)

        self.preload_menus_cb = QCheckBox(
            "Maximize Menu Performance (Preload heavy menus during startup)"
        )
        self.preload_menus_cb.setToolTip(
            "Preloads Settings, Mod Settings, Mod Manager Hub, Mod Editor, "
            "Mod Browser, and the Mod Selector on the startup loading screen "
            "so menus open instantly later (adds a brief startup delay)."
        )
        self.preload_menus_cb.toggled.connect(self._on_control_changed)
        layout.addWidget(self.preload_menus_cb)

        layout.addWidget(create_separator())

        # Hardware Acceleration (High-Density Simulation Groundwork)
        layout.addWidget(
            create_section_header_with_hint(
                "Hardware Acceleration (High-Density Simulation):",
                HintSpec(
                    title="Smart Hardware Acceleration",
                    summary=(
                        "Keeps light everyday loads on the CPU and automatically "
                        "engages the batched high-density pipeline once active "
                        "objects reach the threshold."
                    ),
                    tips=(
                        "Ideal for particle-heavy or fluid simulation modpacks.",
                        "Switch to 'Disabled' if troubleshooting visual artifacts.",
                    ),
                    category="Performance",
                    help_topic="builtin:physics_limits",
                ),
            )
        )

        hw_note = QLabel(
            "Everyday desktop entities run lightest on CPU. Smart Auto keeps normal "
            "loads on CPU and switches to the batched high-density pipeline and "
            "OpenGL 4.3 GPU compute (for fluid simulations) only when active "
            "entities/particles reach the threshold."
        )
        hw_note.setObjectName("HelperText")
        hw_note.setWordWrap(True)
        layout.addWidget(hw_note)

        hw_mode_row = QHBoxLayout()
        hw_mode_lbl = QLabel("Acceleration Mode:")
        self.hw_accel_combo = QComboBox()
        self.hw_accel_combo.addItem(
            "Smart Auto (Kick in at High Load)",
            HardwareAccelerationMode.AUTO.value,
        )
        self.hw_accel_combo.addItem(
            "Disabled (Standard CPU Only)",
            HardwareAccelerationMode.OFF.value,
        )
        self.hw_accel_combo.addItem(
            "Always Active (Experimental)",
            HardwareAccelerationMode.ALWAYS.value,
        )
        self.hw_accel_combo.currentIndexChanged.connect(self._on_hw_mode_changed)
        hw_mode_row.addWidget(hw_mode_lbl)
        hw_mode_row.addWidget(self.hw_accel_combo, stretch=1)
        layout.addLayout(hw_mode_row)

        hw_thresh_row = QHBoxLayout()
        hw_thresh_lbl = QLabel("Auto Threshold:")
        self.hw_threshold_spin = QSpinBox()
        self.hw_threshold_spin.setRange(50, 5000)
        self.hw_threshold_spin.setSingleStep(50)
        self.hw_threshold_spin.setSuffix(" objects")
        self.hw_threshold_spin.setToolTip(
            "Total active entities, structures, items, and particles required before "
            "Smart Auto engages the accelerated batched pipeline."
        )
        self.hw_threshold_spin.valueChanged.connect(self._on_control_changed)
        hw_thresh_row.addWidget(hw_thresh_lbl)
        hw_thresh_row.addWidget(self.hw_threshold_spin, stretch=1)
        layout.addLayout(hw_thresh_row)

        hw_labels: tuple[QLabel, ...] = (hw_mode_lbl, hw_thresh_lbl)
        max_hw_lbl_w: int = max(lbl.sizeHint().width() for lbl in hw_labels) + 12
        for lbl in hw_labels:
            lbl.setFixedWidth(max_hw_lbl_w)

        caps = probe_hardware_capabilities()
        hw_caps_row = QHBoxLayout()
        hw_caps_row.setSpacing(6)
        hw_caps_title = QLabel("Detected Pipeline:")
        hw_caps_title.setObjectName("HelperText")
        hw_caps_row.addWidget(hw_caps_title)
        self.hw_caps_pills = PillGroupWidget(self, h_spacing=5, v_spacing=3)
        self.hw_caps_pills.set_pills([
            (part.strip(), PillTone.INFO)
            for part in caps.summary.split("|")
            if part.strip()
        ])
        hw_caps_row.addWidget(self.hw_caps_pills, stretch=1)
        layout.addLayout(hw_caps_row)

        layout.addWidget(create_separator())

        # System Benchmark
        bench_header = QLabel("System Benchmark:")
        bench_header.setObjectName("SectionHeader")
        layout.addWidget(bench_header)

        bench_note = QLabel(
            "Run a quick, isolated simulation test to measure how smoothly your device "
            "handles entities and get recommended spawn caps."
        )
        bench_note.setObjectName("HelperText")
        bench_note.setWordWrap(True)
        layout.addWidget(bench_note)

        bench_row = QHBoxLayout()
        self.run_benchmark_btn = QPushButton("Run System Benchmark...")
        self.run_benchmark_btn.setToolTip(
            "Opens the System Performance Benchmark dialog without affecting active entities."
        )
        self.run_benchmark_btn.clicked.connect(self._open_benchmark_dialog)
        bench_row.addWidget(self.run_benchmark_btn)
        bench_row.addStretch()
        layout.addLayout(bench_row)

        layout.addStretch()

    def _on_hw_mode_changed(self, *_: Any) -> None:
        is_auto: bool = (
            str(self.hw_accel_combo.currentData() or "")
            == HardwareAccelerationMode.AUTO.value
        )
        self.hw_threshold_spin.setEnabled(is_auto)
        self._notify_values_changed()

    def _on_control_changed(self, *_: Any) -> None:
        self._notify_values_changed()

    def _open_benchmark_dialog(self) -> None:
        dlg = SystemBenchmarkDialog(self)
        dlg.recommendations_applied.connect(
            lambda: self.load_values(SettingsManager.get().settings)
        )
        dlg.exec()

    def load_values(self, settings: AppSettings) -> None:
        self._is_loading = True
        self.particles_in_front_of_ui_cb.setChecked(settings.particles_in_front_of_ui)
        self.startup_anim_cb.setChecked(settings.enable_startup_animation)
        self.shutdown_anim_cb.setChecked(settings.enable_shutdown_animation)
        self.ui_animations_cb.setChecked(settings.enable_ui_animations)
        self.max_entities_spin.setValue(settings.max_entities)
        self.max_structures_spin.setValue(settings.max_structures)
        self.max_items_spin.setValue(settings.max_items)
        self.preload_menus_cb.setChecked(settings.preload_menus_on_startup)
        hw_idx: int = self.hw_accel_combo.findData(settings.hardware_acceleration_mode)
        self.hw_accel_combo.setCurrentIndex(hw_idx if hw_idx >= 0 else 0)
        self.hw_threshold_spin.setValue(settings.hardware_accel_threshold)
        self.hw_threshold_spin.setEnabled(
            settings.hardware_acceleration_mode == HardwareAccelerationMode.AUTO.value
        )
        self._is_loading = False

    def collect_values(self) -> dict[str, Any]:
        return {
            "particles_in_front_of_ui": self.particles_in_front_of_ui_cb.isChecked(),
            "enable_startup_animation": self.startup_anim_cb.isChecked(),
            "enable_shutdown_animation": self.shutdown_anim_cb.isChecked(),
            "enable_ui_animations": self.ui_animations_cb.isChecked(),
            "max_entities": self.max_entities_spin.value(),
            "max_structures": self.max_structures_spin.value(),
            "max_items": self.max_items_spin.value(),
            "preload_menus_on_startup": self.preload_menus_cb.isChecked(),
            "hardware_acceleration_mode": str(
                self.hw_accel_combo.currentData() or
                HardwareAccelerationMode.AUTO.value
            ),
            "hardware_accel_threshold": self.hw_threshold_spin.value(),
        }
