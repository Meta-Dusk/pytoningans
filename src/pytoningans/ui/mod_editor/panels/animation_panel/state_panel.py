from __future__ import annotations

from typing import TYPE_CHECKING, Optional
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QComboBox, QCheckBox, QPushButton,
    QFormLayout, QGroupBox, QGridLayout, QLabel
)

from pytoningans.ui.mod_editor.components import (
    CollapsibleSection, create_info_label, create_spinbox, create_info_widget
)

if TYPE_CHECKING:
    from PySide6.QtWidgets import QSpinBox


class StateConfigPanel(QWidget):
    """Panel containing animation selection, playback, cropping, and state mapping."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.state_section = CollapsibleSection("Animation Configs")

        # --- Top Selector & CRUD Actions ---
        selector_row = QHBoxLayout()
        selector_row.addWidget(
            create_info_label(
                "Animation:",
                "Named animation config on this sprite sheet. States can reference any animation below."
            )
        )
        self.state_combo = QComboBox()
        selector_row.addWidget(self.state_combo, stretch=1)
        self.state_section.content_layout.addLayout(selector_row)

        crud_layout = QHBoxLayout()
        self.add_anim_btn = QPushButton("+ New")
        self.rename_anim_btn = QPushButton("Rename")
        self.delete_anim_btn = QPushButton("Delete")
        self.copy_btn = QPushButton("Copy")
        self.paste_btn = QPushButton("Paste")
        self.paste_btn.setEnabled(False)
        crud_layout.addWidget(self.add_anim_btn)
        crud_layout.addWidget(self.rename_anim_btn)
        crud_layout.addWidget(self.delete_anim_btn)
        crud_layout.addStretch()
        crud_layout.addWidget(self.copy_btn)
        crud_layout.addWidget(self.paste_btn)
        self.state_section.content_layout.addLayout(crud_layout)

        # --- Group 1: Playback & Frame Range ---
        playback_group = QGroupBox("Playback and Frame Range")
        playback_form = QFormLayout(playback_group)
        playback_form.setContentsMargins(10, 10, 10, 10)
        playback_form.setSpacing(8)

        self.row_spin: QSpinBox = create_spinbox(0, 999)
        self.start_spin: QSpinBox = create_spinbox(0, 999)
        self.end_spin: QSpinBox = create_spinbox(0, 999)
        self.fps_spin: QSpinBox = create_spinbox(1, 60)
        self.loop_check = QCheckBox("Loop Animation")
        self.reverse_check = QCheckBox("Play in Reverse")

        range_row = QHBoxLayout()
        range_row.setSpacing(6)
        range_row.addWidget(QLabel("Start:"))
        range_row.addWidget(self.start_spin, stretch=1)
        range_row.addWidget(QLabel("End:"))
        range_row.addWidget(self.end_spin, stretch=1)

        flags_row = QHBoxLayout()
        flags_row.addWidget(self.loop_check)
        flags_row.addWidget(self.reverse_check)
        flags_row.addStretch()

        playback_form.addRow(
            create_info_label(
                "Mapped Row Index:",
                "The row index (from 0) where the animation frames are sourced from."
            ),
            self.row_spin,
        )
        playback_form.addRow(
            create_info_label(
                "Frame Range:",
                "Start and end column indices (from 0) for this animation."
            ),
            range_row,
        )
        playback_form.addRow(
            create_info_label(
                "Playback Speed (FPS):",
                "How fast the animation plays. Higher means faster."
            ),
            self.fps_spin,
        )
        playback_form.addRow("", flags_row)
        self.state_section.content_layout.addWidget(playback_group)

        # --- Group 2: Cropping & Cell Overrides ---
        crop_group = QGroupBox("Cropping and Cell Overrides")
        crop_vbox = QVBoxLayout(crop_group)
        crop_vbox.setContentsMargins(10, 10, 10, 10)
        crop_vbox.setSpacing(8)

        crop_actions = QHBoxLayout()
        self.crop_check = QCheckBox("Interactive Crop")
        self.crop_check.setObjectName("CropCheck")
        crop_check_info = create_info_widget(
            self.crop_check,
            "Shows a red crop box over a padded live preview with the cell boundary outlined."
        )
        self.reset_crop_btn = QPushButton("Reset Crop")
        self.apply_all_btn = QPushButton("Apply to All")
        self.bake_btn = QPushButton("Bake to File")
        self.bake_btn.setObjectName("BakeBtn")

        crop_actions.addWidget(crop_check_info)
        crop_actions.addStretch()
        crop_actions.addWidget(self.reset_crop_btn)
        crop_actions.addWidget(self.apply_all_btn)
        crop_actions.addWidget(self.bake_btn)
        crop_vbox.addLayout(crop_actions)

        self.cell_width_spin: QSpinBox = create_spinbox(0, 2048)
        self.cell_height_spin: QSpinBox = create_spinbox(0, 2048)
        self.width_spin: QSpinBox = create_spinbox(0, 2048)
        self.height_spin: QSpinBox = create_spinbox(0, 2048)
        self.offset_x_spin: QSpinBox = create_spinbox(-2048, 2048)
        self.offset_y_spin: QSpinBox = create_spinbox(-2048, 2048)

        crop_grid = QGridLayout()
        crop_grid.setHorizontalSpacing(10)
        crop_grid.setVerticalSpacing(6)
        crop_grid.addWidget(
            create_info_label(
                "Cell Width:",
                "Horizontal stride between frames for non-uniform rows. 0 uses global grid width."
            ),
            0, 0,
        )
        crop_grid.addWidget(self.cell_width_spin, 0, 1)
        crop_grid.addWidget(
            create_info_label(
                "Cell Height:",
                "Vertical row stride for non-uniform sheets. 0 uses global grid height."
            ),
            0, 2,
        )
        crop_grid.addWidget(self.cell_height_spin, 0, 3)

        crop_grid.addWidget(
            create_info_label(
                "Crop Width:",
                "Extracted frame width. 0 uses cell/global width."
            ),
            1, 0,
        )
        crop_grid.addWidget(self.width_spin, 1, 1)
        crop_grid.addWidget(
            create_info_label(
                "Crop Height:",
                "Extracted frame height. 0 uses cell/global height."
            ),
            1, 2,
        )
        crop_grid.addWidget(self.height_spin, 1, 3)

        crop_grid.addWidget(
            create_info_label(
                "Offset X:",
                "Horizontal pixel nudge from the cell's left edge (supports negative values)."
            ),
            2, 0,
        )
        crop_grid.addWidget(self.offset_x_spin, 2, 1)
        crop_grid.addWidget(
            create_info_label(
                "Offset Y:",
                "Vertical pixel nudge from the cell's top edge (supports negative values)."
            ),
            2, 2,
        )
        crop_grid.addWidget(self.offset_y_spin, 2, 3)
        crop_grid.setColumnStretch(1, 1)
        crop_grid.setColumnStretch(3, 1)
        crop_vbox.addLayout(crop_grid)
        self.state_section.content_layout.addWidget(crop_group)

        # --- Group 3: Swap Animation Data ---
        swap_group = QGroupBox("Swap Animation Data")
        swap_layout = QHBoxLayout(swap_group)
        swap_layout.setContentsMargins(10, 8, 10, 8)
        swap_layout.addWidget(
            create_info_label(
                "Swap With:",
                "Swaps all data between the selected animation above and the one chosen here."
            )
        )
        self.swap_combo = QComboBox()
        self.swap_btn = QPushButton("Swap")
        swap_layout.addWidget(self.swap_combo, stretch=1)
        swap_layout.addWidget(self.swap_btn)
        self.state_section.content_layout.addWidget(swap_group)

        layout.addWidget(self.state_section)

        self.mapping_section = CollapsibleSection("State -> Animation Mapping")

        mapping_top_row = QHBoxLayout()
        mapping_top_row.setSpacing(8)
        self.mapping_summary_lbl = QLabel("0 / 0 states mapped")
        self.mapping_summary_lbl.setObjectName("HelperText")
        mapping_top_row.addWidget(self.mapping_summary_lbl)
        mapping_top_row.addStretch()
        show_lbl = QLabel("Show:")
        show_lbl.setObjectName("HelperText")
        mapping_top_row.addWidget(show_lbl)
        self.mapping_filter_combo = QComboBox()
        self.mapping_filter_combo.addItem("All States", userData="all")
        self.mapping_filter_combo.addItem("Mapped Only", userData="mapped")
        self.mapping_filter_combo.addItem("Unmapped Only", userData="unmapped")
        mapping_top_row.addWidget(self.mapping_filter_combo)
        self.mapping_section.content_layout.addLayout(mapping_top_row)

        self.mapping_groups_layout = QVBoxLayout()
        self.mapping_groups_layout.setContentsMargins(0, 4, 0, 0)
        self.mapping_groups_layout.setSpacing(8)
        self.mapping_section.content_layout.addLayout(self.mapping_groups_layout)

        layout.addWidget(self.mapping_section)
        self.state_mapping_combos: dict[str, QComboBox] = {}
        self.state_mapping_preview_btns: dict[str, QPushButton] = {}
        self.state_mapping_cells: dict[str, QWidget] = {}
        self.state_mapping_groups: list[tuple[QGroupBox, list[str]]] = []

