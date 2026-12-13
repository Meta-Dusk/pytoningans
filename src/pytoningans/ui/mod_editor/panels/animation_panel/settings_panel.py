from __future__ import annotations

from typing import TYPE_CHECKING, Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QFormLayout, QCheckBox, QDoubleSpinBox, QLabel
)

from ...components import (
    CollapsibleSection, create_info_label, create_spinbox
)

if TYPE_CHECKING:
    from PySide6.QtWidgets import QSpinBox


class GridSettingsPanel(QWidget):
    """Panel containing the grid extraction column and row settings."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self); layout.setContentsMargins(0, 0, 0, 0)
        self.grid_section = CollapsibleSection("Grid and Extraction Settings")
        form = QFormLayout()
        
        self.cols_spin: QSpinBox = create_spinbox(1, 999)
        self.rows_spin: QSpinBox = create_spinbox(1, 999)
        
        form.addRow(create_info_label("Columns:", "Total columns."), self.cols_spin)
        form.addRow(create_info_label("Rows:", "Total rows."), self.rows_spin)
        self.grid_section.content_layout.addLayout(form)
        layout.addWidget(self.grid_section)

        self.scale_section = CollapsibleSection("Render Size and Scaling")
        scale_form = QFormLayout()

        self.scale_spin = QDoubleSpinBox()
        self.scale_spin.setRange(0.25, 10.0)
        self.scale_spin.setSingleStep(0.25)
        self.scale_spin.setDecimals(2)
        self.scale_spin.setSuffix("x")
        self.scale_spin.setValue(1.0)
        self.scale_spin.setToolTip(
            "Multiplies the rendered size on desktop without resizing the source sprite sheet in memory."
        )

        self.smooth_scaling_check = QCheckBox("Smooth Scaling (Anti-aliased)")
        self.smooth_scaling_check.setToolTip(
            "Leave unchecked for crisp pixel art (nearest-neighbor). Check for smooth anti-aliased scaling."
        )

        self.rendered_size_label = QLabel("")
        self.rendered_size_label.setObjectName("HelperText")

        scale_form.addRow(
            create_info_label("Render Scale:", "Final display size multiplier (0.25x - 10.0x)."),
            self.scale_spin,
        )
        scale_form.addRow(self.smooth_scaling_check)
        scale_form.addRow(self.rendered_size_label)
        self.scale_section.content_layout.addLayout(scale_form)
        layout.addWidget(self.scale_section)


class DebugSettingsPanel(QWidget):
    """Panel containing debug visual toggles (borders, attack range)."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.debug_section = CollapsibleSection("Debug Settings")
        sec_layout = QVBoxLayout()
        
        self.borders_check = QCheckBox("Show Sprite Borders (Blue)")
        self.range_check = QCheckBox("Show Attack Range (Red Circle)")
        self.physics_overlay_check = QCheckBox("Show Physics Overlay (Hitbox and Anchor)")
        
        sec_layout.addWidget(self.borders_check)
        sec_layout.addWidget(self.range_check)
        sec_layout.addWidget(self.physics_overlay_check)
        self.debug_section.content_layout.addLayout(sec_layout)
        layout.addWidget(self.debug_section)
