from __future__ import annotations

from copy import deepcopy
from typing import Optional, TYPE_CHECKING, Any
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QGroupBox, QComboBox,
    QSpinBox, QLabel, QPushButton, QMessageBox, QCheckBox, QLineEdit, QListWidget
)
from PySide6.QtGui import QPixmap
from PySide6.QtCore import QPoint, QRect, Signal

from pytoningans.core.constants import AnimationMeta, EntityType, HitboxType
from pytoningans.core.mod_manager import normalize_frame_triggers
from pytoningans.core.mod_manager.config_io import (
    normalize_extra_hitboxes, normalize_hitbox_tag,
)
from ...components import CollapsibleSection, PreviewLabel, create_info_label
from ..base_panel import BasePanel

if TYPE_CHECKING:
    from ...controller import ModEditorController


# TODO: Refactor PhysicsPanel into more separate modules
class PhysicsPanel(BasePanel):
    animation_selected = Signal(str)
    frame_selected = Signal(int)

    def __init__(
        self,
        controller: ModEditorController,
        preview_label: Optional[PreviewLabel] = None,
    ) -> None:
        super().__init__(controller)
        self.preview_label: Optional[PreviewLabel] = preview_label
        self._is_loading: bool = False
        self._copied_physics: dict[str, Any] = {}
        self._extra_hitboxes: list[dict[str, Any]] = []
        self._setup_ui()
        self._connect_signals()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        
        self.section = CollapsibleSection("Physics and Alignment")

        # --- Top Controls (2 clean rows) ---
        top_controls_layout = QVBoxLayout()
        top_controls_layout.setSpacing(6)

        row_1 = QHBoxLayout()
        self.state_label = QLabel("State:")
        self.state_combo = QComboBox()
        self.frame_spin = QSpinBox()
        self.frame_spin.setPrefix("Frame: ")
        self.frame_spin.setMinimum(0)
        self.copy_btn = QPushButton("🗁⇤ Copy")
        self.paste_btn = QPushButton("🗁↦ Paste")
        self.paste_btn.setEnabled(False)
        self.static_indicator = QLabel("Static Collision (Shared)")
        self.static_indicator.setStyleSheet(
            "color: #60a5fa; font-weight: bold; font-size: 11px;"
        )
        self.static_indicator.hide()

        row_1.addWidget(self.state_label)
        row_1.addWidget(self.state_combo, stretch=1)
        row_1.addWidget(self.frame_spin)
        row_1.addWidget(self.static_indicator)
        row_1.addStretch()
        row_1.addWidget(self.copy_btn)
        row_1.addWidget(self.paste_btn)

        row_2 = QHBoxLayout()
        self.overlay_hitbox_check = QCheckBox("Hitbox")
        self.overlay_hitbox_check.setChecked(True)
        self.overlay_anchor_check = QCheckBox("Anchor")
        self.overlay_anchor_check.setChecked(True)
        self.overlay_attack_check = QCheckBox("Attack Box")
        self.overlay_attack_check.setChecked(True)
        self.overlay_hold_check = QCheckBox("Hold Point")
        self.overlay_hold_check.setChecked(True)
        self.overlay_extra_check = QCheckBox("Extra Boxes")
        self.overlay_extra_check.setChecked(True)

        row_2.addWidget(QLabel("Overlays:"))
        row_2.addWidget(self.overlay_hitbox_check)
        row_2.addWidget(self.overlay_anchor_check)
        row_2.addWidget(self.overlay_attack_check)
        row_2.addWidget(self.overlay_hold_check)
        row_2.addWidget(self.overlay_extra_check)
        row_2.addStretch()

        top_controls_layout.addLayout(row_1)
        top_controls_layout.addLayout(row_2)
        self.section.content_layout.addLayout(top_controls_layout)

        # --- Group 1: Anchor ---
        self.anchor_group = QGroupBox("Anchor")
        self.anchor_group.setToolTip("Animation anchor point.")
        anchor_grid = QGridLayout(self.anchor_group)
        anchor_grid.setContentsMargins(10, 10, 10, 10)
        anchor_grid.setHorizontalSpacing(10)
        anchor_grid.setVerticalSpacing(6)

        self.ax_spin = QSpinBox()
        self.ax_spin.setRange(0, 999)
        self.ay_spin = QSpinBox()
        self.ay_spin.setRange(0, 999)

        anchor_grid.addWidget(create_info_label("X:", "Anchor horizontal position in frame."), 0, 0)
        anchor_grid.addWidget(self.ax_spin, 0, 1)
        anchor_grid.addWidget(create_info_label("Y:", "Anchor vertical position in frame."), 0, 2)
        anchor_grid.addWidget(self.ay_spin, 0, 3)
        anchor_grid.setColumnStretch(1, 1)
        anchor_grid.setColumnStretch(3, 1)
        self.section.content_layout.addWidget(self.anchor_group)

        # --- Group 2: Collision Hitbox ---
        self.hitbox_group = QGroupBox("Collision Hitbox")
        self.hitbox_group.setToolTip("Used for physics and collision detection.")
        hitbox_grid = QGridLayout(self.hitbox_group)
        hitbox_grid.setContentsMargins(10, 10, 10, 10)
        hitbox_grid.setHorizontalSpacing(10)
        hitbox_grid.setVerticalSpacing(6)

        self.hx_spin = QSpinBox()
        self.hx_spin.setRange(-999, 999)
        self.hy_spin = QSpinBox()
        self.hy_spin.setRange(-999, 999)
        self.hw_spin = QSpinBox()
        self.hw_spin.setRange(1, 999)
        self.hh_spin = QSpinBox()
        self.hh_spin.setRange(1, 999)

        hitbox_grid.addWidget(create_info_label("X:", "Hitbox left offset in frame."), 0, 0)
        hitbox_grid.addWidget(self.hx_spin, 0, 1)
        hitbox_grid.addWidget(create_info_label("Y:", "Hitbox top offset in frame."), 0, 2)
        hitbox_grid.addWidget(self.hy_spin, 0, 3)
        hitbox_grid.addWidget(create_info_label("Width:", "Hitbox width in pixels."), 1, 0)
        hitbox_grid.addWidget(self.hw_spin, 1, 1)
        hitbox_grid.addWidget(create_info_label("Height:", "Hitbox height in pixels."), 1, 2)
        hitbox_grid.addWidget(self.hh_spin, 1, 3)
        hitbox_grid.setColumnStretch(1, 1)
        hitbox_grid.setColumnStretch(3, 1)
        self.section.content_layout.addWidget(self.hitbox_group)

        # --- Group 2b: Additional & Tagged Hitboxes ---
        self.extra_hitboxes_group = QGroupBox("Additional and Tagged Hitboxes")
        self.extra_hitboxes_group.setToolTip(
            "Add extra 'body' / 'attack' rectangles to form compound shapes, "
            "or custom tags (e.g. head, shield, hurtbox) for API collision queries."
        )
        extra_vbox = QVBoxLayout(self.extra_hitboxes_group)
        extra_vbox.setContentsMargins(10, 10, 10, 10)
        extra_vbox.setSpacing(6)

        self.extra_hitboxes_list = QListWidget()
        self.extra_hitboxes_list.setMaximumHeight(88)
        extra_vbox.addWidget(self.extra_hitboxes_list)

        extra_btns = QHBoxLayout()
        self.add_extra_hb_btn = QPushButton("[+] Add")
        self.dup_extra_hb_btn = QPushButton("Duplicate")
        self.del_extra_hb_btn = QPushButton("[-] Remove")
        extra_btns.addWidget(self.add_extra_hb_btn)
        extra_btns.addWidget(self.dup_extra_hb_btn)
        extra_btns.addWidget(self.del_extra_hb_btn)
        extra_btns.addStretch()
        extra_vbox.addLayout(extra_btns)

        self.extra_hb_editor_widget = QWidget()
        extra_ed_vbox = QVBoxLayout(self.extra_hb_editor_widget)
        extra_ed_vbox.setContentsMargins(0, 2, 0, 0)
        extra_ed_vbox.setSpacing(6)

        tag_row = QHBoxLayout()
        tag_row.addWidget(
            create_info_label(
                "Tag:",
                "Use 'body' or 'attack' to extend engine shapes, or any custom tag for API checks."
            )
        )
        self.extra_tag_combo = QComboBox()
        self.extra_tag_combo.setEditable(True)
        for preset in (
            HitboxType.BODY.value,
            HitboxType.ATTACK.value,
            "head",
            "hurtbox",
            "shield",
            "sensor",
        ):
            self.extra_tag_combo.addItem(preset)
        tag_row.addWidget(self.extra_tag_combo, stretch=1)
        extra_ed_vbox.addLayout(tag_row)

        extra_grid = QGridLayout()
        extra_grid.setContentsMargins(0, 0, 0, 0)
        extra_grid.setHorizontalSpacing(10)
        extra_grid.setVerticalSpacing(6)
        self.extra_hx_spin = QSpinBox()
        self.extra_hx_spin.setRange(-999, 999)
        self.extra_hy_spin = QSpinBox()
        self.extra_hy_spin.setRange(-999, 999)
        self.extra_hw_spin = QSpinBox()
        self.extra_hw_spin.setRange(1, 999)
        self.extra_hh_spin = QSpinBox()
        self.extra_hh_spin.setRange(1, 999)
        extra_grid.addWidget(QLabel("X:"), 0, 0)
        extra_grid.addWidget(self.extra_hx_spin, 0, 1)
        extra_grid.addWidget(QLabel("Y:"), 0, 2)
        extra_grid.addWidget(self.extra_hy_spin, 0, 3)
        extra_grid.addWidget(QLabel("Width:"), 1, 0)
        extra_grid.addWidget(self.extra_hw_spin, 1, 1)
        extra_grid.addWidget(QLabel("Height:"), 1, 2)
        extra_grid.addWidget(self.extra_hh_spin, 1, 3)
        extra_grid.setColumnStretch(1, 1)
        extra_grid.setColumnStretch(3, 1)
        extra_ed_vbox.addLayout(extra_grid)

        self.extra_hb_editor_widget.setEnabled(False)
        extra_vbox.addWidget(self.extra_hb_editor_widget)
        self.section.content_layout.addWidget(self.extra_hitboxes_group)

        # --- Group 3: Item Hold Anchor (living entities only) ---
        self.hold_group = QGroupBox("Item Hold Anchor")
        self.hold_group.setToolTip(
            "Custom point where this entity holds items.\n"
            "If unchecked, default top-of-head holding is used."
        )
        hold_vbox = QVBoxLayout(self.hold_group)
        hold_vbox.setContentsMargins(10, 10, 10, 10)
        hold_vbox.setSpacing(6)

        self.hold_check = QCheckBox("Enable Custom Hold Point")
        self.hold_check.setStyleSheet("color: #fbbf24; font-weight: bold;")
        hold_vbox.addWidget(self.hold_check)

        self.hold_fields_widget = QWidget()
        hold_grid = QGridLayout(self.hold_fields_widget)
        hold_grid.setContentsMargins(0, 2, 0, 0)
        hold_grid.setHorizontalSpacing(10)
        hold_grid.setVerticalSpacing(6)

        self.hold_x_spin = QSpinBox()
        self.hold_x_spin.setRange(-999, 999)
        self.hold_y_spin = QSpinBox()
        self.hold_y_spin.setRange(-999, 999)

        hold_grid.addWidget(QLabel("Hold X:"), 0, 0)
        hold_grid.addWidget(self.hold_x_spin, 0, 1)
        hold_grid.addWidget(QLabel("Hold Y:"), 0, 2)
        hold_grid.addWidget(self.hold_y_spin, 0, 3)
        hold_grid.setColumnStretch(1, 1)
        hold_grid.setColumnStretch(3, 1)
        hold_vbox.addWidget(self.hold_fields_widget)
        self.section.content_layout.addWidget(self.hold_group)

        # --- Group 4: Combat & Attack Hitbox (living entities only) ---
        self.combat_group = QGroupBox("Combat & Attack Hitbox")
        self.combat_group.setToolTip("Attack frame timing and damage hitbox.")
        combat_vbox = QVBoxLayout(self.combat_group)
        combat_vbox.setContentsMargins(10, 10, 10, 10)
        combat_vbox.setSpacing(6)

        combat_flags_row = QHBoxLayout()
        self.attack_frame_check = QCheckBox("Is Attack Frame")
        self.attack_frame_check.setStyleSheet("color: #ef4444; font-weight: bold;")
        self.attack_frame_check.setToolTip("If checked, deals damage on this frame.")
        self.show_range_check = QCheckBox("Show Aggro Range (Red Circle)")
        combat_flags_row.addWidget(self.attack_frame_check)
        combat_flags_row.addWidget(self.show_range_check)
        combat_flags_row.addStretch()
        combat_vbox.addLayout(combat_flags_row)

        self.attack_fields_widget = QWidget()
        atk_grid = QGridLayout(self.attack_fields_widget)
        atk_grid.setContentsMargins(0, 2, 0, 0)
        atk_grid.setHorizontalSpacing(10)
        atk_grid.setVerticalSpacing(6)

        self.atkx_spin = QSpinBox()
        self.atkx_spin.setRange(-999, 999)
        self.atky_spin = QSpinBox()
        self.atky_spin.setRange(-999, 999)
        self.atkw_spin = QSpinBox()
        self.atkw_spin.setRange(0, 999)
        self.atkh_spin = QSpinBox()
        self.atkh_spin.setRange(0, 999)

        atk_grid.addWidget(create_info_label("X:", "Attack hitbox left offset."), 0, 0)
        atk_grid.addWidget(self.atkx_spin, 0, 1)
        atk_grid.addWidget(create_info_label("Y:", "Attack hitbox top offset."), 0, 2)
        atk_grid.addWidget(self.atky_spin, 0, 3)
        atk_grid.addWidget(create_info_label("Width:", "Attack hitbox width in pixels."), 1, 0)
        atk_grid.addWidget(self.atkw_spin, 1, 1)
        atk_grid.addWidget(create_info_label("Height:", "Attack hitbox height in pixels."), 1, 2)
        atk_grid.addWidget(self.atkh_spin, 1, 3)
        atk_grid.setColumnStretch(1, 1)
        atk_grid.setColumnStretch(3, 1)
        combat_vbox.addWidget(self.attack_fields_widget)
        self.section.content_layout.addWidget(self.combat_group)

        # --- Group 5: Animation Triggers ---
        self.triggers_group = QGroupBox("Animation Triggers")
        triggers_row = QHBoxLayout(self.triggers_group)
        triggers_row.setContentsMargins(10, 10, 10, 10)
        triggers_row.addWidget(
            create_info_label(
                "Events:",
                "Comma-separated event names fired when this frame plays (e.g. footstep, spark).\n"
                "Handled via on_animation_trigger() or entity.bind_animation_trigger()."
            )
        )
        self.triggers_input = QLineEdit()
        self.triggers_input.setPlaceholderText("e.g. footstep, spark")
        triggers_row.addWidget(self.triggers_input, stretch=1)
        self.section.content_layout.addWidget(self.triggers_group)

        # --- Group 6: Batch Actions ---
        self.actions_group = QGroupBox("Batch Actions")
        actions_row = QHBoxLayout(self.actions_group)
        actions_row.setContentsMargins(10, 10, 10, 10)

        self.apply_base_btn = QPushButton("Apply to Entire Animation")
        self.magic_btn = QPushButton("Magic Propagate Hitbox")
        self.magic_btn.setStyleSheet(
            "color: #a855f7; font-weight: bold; font-family: 'Pixel Code', monospace;"
        )
        self.magic_btn.setToolTip(
            "Applies the current Hitbox's Width and Height to all frames, "
            "keeping them bottom-centered on each frame's Anchor."
        )
        actions_row.addWidget(self.apply_base_btn, stretch=1)
        actions_row.addWidget(self.magic_btn, stretch=1)
        self.section.content_layout.addWidget(self.actions_group)

        layout.addWidget(self.section)

    def _connect_signals(self) -> None:
        self.state_combo.currentIndexChanged.connect(self._on_state_combo_changed)
        self.frame_spin.valueChanged.connect(self._on_frame_spin_changed)
        
        self.overlay_hitbox_check.stateChanged.connect(self._on_overlay_toggles_changed)
        self.overlay_anchor_check.stateChanged.connect(self._on_overlay_toggles_changed)
        self.overlay_attack_check.stateChanged.connect(self._on_overlay_toggles_changed)
        self.overlay_hold_check.stateChanged.connect(self._on_overlay_toggles_changed)
        self.overlay_extra_check.stateChanged.connect(self._on_overlay_toggles_changed)

        self.copy_btn.clicked.connect(self._on_copy)
        self.paste_btn.clicked.connect(self._on_paste)
        
        if self.preview_label is not None:
            self.preview_label.physics_changed.connect(self._on_canvas_dragged)
            self.preview_label.extra_hitbox_changed.connect(self._on_extra_canvas_dragged)
        self.apply_base_btn.clicked.connect(self._apply_to_base)
        self.hold_check.stateChanged.connect(self._on_hold_check_toggled)
        self.hold_x_spin.valueChanged.connect(self._on_spinbox_changed)
        self.hold_y_spin.valueChanged.connect(self._on_spinbox_changed)
        self.attack_frame_check.stateChanged.connect(self._on_attack_frame_toggled)
        self.show_range_check.stateChanged.connect(self._on_show_range_toggled)
        self.triggers_input.textChanged.connect(self._on_triggers_changed)
        self.magic_btn.clicked.connect(self._on_magic_propagate)

        self.extra_hitboxes_list.currentRowChanged.connect(self._on_extra_hb_selected)
        self.add_extra_hb_btn.clicked.connect(self._on_add_extra_hb)
        self.dup_extra_hb_btn.clicked.connect(self._on_dup_extra_hb)
        self.del_extra_hb_btn.clicked.connect(self._on_del_extra_hb)
        self.extra_tag_combo.currentTextChanged.connect(self._on_extra_hb_edited)
        for spin in (
            self.extra_hx_spin, self.extra_hy_spin, self.extra_hw_spin, self.extra_hh_spin
        ):
            spin.valueChanged.connect(self._on_extra_hb_edited)
        
        for spin in [
            self.ax_spin, self.ay_spin, self.hx_spin, self.hy_spin,
            self.hw_spin, self.hh_spin, self.atkx_spin, self.atky_spin,
            self.atkw_spin, self.atkh_spin
        ]:
            spin.valueChanged.connect(self._on_spinbox_changed)

    def _update_attack_hitbox_visibility(self) -> None:
        is_living: bool = self.controller.manager.entity_type == EntityType.ENTITY
        self.combat_group.setVisible(is_living)
        self.attack_fields_widget.setVisible(is_living and self.attack_frame_check.isChecked())

    def _on_attack_frame_toggled(self, state: int) -> None:
        is_checked: bool = bool(state)
        self._update_attack_hitbox_visibility()
        if not self._is_loading:
            if is_checked and self.atkw_spin.value() == 0 and self.atkh_spin.value() == 0:
                self.atkx_spin.setValue(self.hx_spin.value())
                self.atky_spin.setValue(self.hy_spin.value())
                self.atkw_spin.setValue(max(10, self.hw_spin.value()))
                self.atkh_spin.setValue(max(10, self.hh_spin.value()))
            self._on_spinbox_changed()

    def _update_hold_anchor_visibility(self) -> None:
        is_living: bool = self.controller.manager.entity_type == EntityType.ENTITY
        self.hold_group.setVisible(is_living)
        self.hold_fields_widget.setVisible(is_living and self.hold_check.isChecked())

    def _on_hold_check_toggled(self, state: int) -> None:
        is_checked: bool = bool(state)
        self._update_hold_anchor_visibility()
        if self._is_loading: return
        if (
            is_checked and self.hold_x_spin.value() == 0 and
            self.hold_y_spin.value() == 0
        ):
            pixmap: Optional[QPixmap] = (
                self.preview_label.pixmap() if self.preview_label is not None else None
            )
            if pixmap is not None and not pixmap.isNull():
                self.hold_x_spin.setValue(pixmap.width() // 2)
                self.hold_y_spin.setValue(max(0, int(pixmap.height() * 0.2)))
        self._on_spinbox_changed()

    def _sync_states_dropdown(self) -> None:
        """Populates the combo box from the active animations dictionary keys."""
        prev_data: Optional[str] = self.state_combo.currentData()
        current_selection: Optional[str] = prev_data if prev_data is not None else None
        
        self.state_combo.blockSignals(True)
        self.state_combo.clear()
        
        target_idx: int = 0
        for i, anim_name in enumerate(self.controller.manager.animations.keys()):
            self.state_combo.addItem(anim_name, userData=anim_name)
            if current_selection and anim_name == current_selection:
                target_idx = i
                
        if self.state_combo.count() > 0:
            self.state_combo.setCurrentIndex(target_idx)
        
        self._update_hold_anchor_visibility()
        self._update_attack_hitbox_visibility()
            
        self.state_combo.blockSignals(False)

    def _on_state_combo_changed(self) -> None:
        self.frame_spin.setValue(0)
        state: Optional[str] = self.state_combo.currentData()
        if state and not self._is_loading:
            self.animation_selected.emit(state)
        self.load_data()

    def _on_frame_spin_changed(self, value: int) -> None:
        if not self._is_loading:
            self.frame_selected.emit(value)
        self.load_data()

    def _on_overlay_toggles_changed(self) -> None:
        if self.preview_label is None:
            return
        self.preview_label.show_hitbox_overlay = self.overlay_hitbox_check.isChecked()
        self.preview_label.show_anchor_overlay = self.overlay_anchor_check.isChecked()
        self.preview_label.show_attack_overlay = self.overlay_attack_check.isChecked()
        self.preview_label.show_hold_overlay = self.overlay_hold_check.isChecked()
        self.preview_label.show_extra_hitboxes_overlay = self.overlay_extra_check.isChecked()
        self.preview_label.update()

    def set_active_animation(self, anim_name: str) -> None:
        idx: int = self.state_combo.findData(anim_name)
        if idx >= 0 and idx != self.state_combo.currentIndex():
            self._is_loading = True
            self.state_combo.setCurrentIndex(idx)
            self.frame_spin.setValue(0)
            self._is_loading = False
            self.load_data()

    def set_active_frame(self, frame_idx: int) -> None:
        if frame_idx != self.frame_spin.value():
            self._is_loading = True
            self.frame_spin.setValue(frame_idx)
            self._is_loading = False
            self.load_data()

    def load_data(self) -> None:
        if not self.controller.manager.current_mod_folder: return
        self._is_loading = True
        
        # Ensure dropdown options match the currently loaded mod states
        available_keys: list[str] = list(self.controller.manager.animations.keys())
        combo_keys: list[Any] = [self.state_combo.itemData(i) for i in range(self.state_combo.count())]
        if combo_keys != available_keys:
            self._sync_states_dropdown()
            
        state: Optional[str] = self.state_combo.currentData()
        if state is None:
            self._is_loading = False
            return
            
        is_living: bool = self.controller.manager.entity_type == EntityType.ENTITY
        is_static: bool = self.controller.manager.is_static
        
        # Toggle static indicators vs per-state controls
        self.state_label.setVisible(not is_static)
        self.state_combo.setVisible(not is_static)
        self.frame_spin.setVisible(not is_static)
        self.copy_btn.setVisible(not is_static)
        self.paste_btn.setVisible(not is_static)
        self.paste_btn.setEnabled(bool(self._copied_physics))
        self.actions_group.setVisible(not is_static)
        self.triggers_group.setVisible(not is_static)
        self.static_indicator.setVisible(is_static)

        # Toggle hold & combat group visibility according to entity type
        self.hold_group.setVisible(is_living)
        self.combat_group.setVisible(is_living)

        # Toggle overlay toggles according to entity type
        self.overlay_hold_check.setVisible(is_living)
        self.overlay_attack_check.setVisible(is_living)

        frame_idx: int = self.frame_spin.value()
        is_attack: bool = False
        atk_hitbox: QRect = QRect(0, 0, 0, 0)
        has_hold: bool = False
        hold_x: int = 0; hold_y: int = 0
        frame_triggers: list[str] = []
        
        meta: Optional[AnimationMeta] = self.controller.manager.animations.get(state)
        if meta is not None:
            has_hold = meta.has_hold_point
            hold_x = meta.hold_x; hold_y = meta.hold_y
            total_frames: int = max(1, (meta.end_frame - meta.start_frame) + 1)
            self.frame_spin.setMaximum(total_frames - 1)
            self.frame_spin.setSuffix(f"/{total_frames - 1}")
            
            mapped_index: int = (
                frame_idx % total_frames if meta.loop else min(frame_idx, total_frames - 1)
            )
            if meta.reverse: mapped_index = (total_frames - 1) - mapped_index
            
            frame_key: str = str(mapped_index)
            if frame_key in meta.frame_overrides:
                overrides: dict[str, Any] = meta.frame_overrides[frame_key]
                is_attack = overrides.get("is_attack_frame", False)
                atk_hitbox = QRect(
                    overrides.get("attack_x", 0),
                    overrides.get("attack_y", 0),
                    overrides.get("attack_w", 0),
                    overrides.get("attack_h", 0)
                )
                if "has_hold_point" in overrides:
                    has_hold = bool(overrides["has_hold_point"])
                hold_x = overrides.get("hold_x", hold_x)
                hold_y = overrides.get("hold_y", hold_y)
                frame_triggers = normalize_frame_triggers(overrides.get("triggers"))
        
        pixmap: Optional[QPixmap] = self.controller.manager.get_frame(
            state, frame_idx, anim_override=state
        )
        if pixmap is None:
            self._is_loading = False
            return
            
        anchor, hitbox = self.controller.manager.get_frame_physics(
            state, frame_idx, anim_override=state
        )
        
        self.ax_spin.setValue(anchor.x())
        self.ay_spin.setValue(anchor.y())
        
        self.hx_spin.setValue(hitbox.x())
        self.hy_spin.setValue(hitbox.y())
        self.hw_spin.setValue(hitbox.width())
        self.hh_spin.setValue(hitbox.height())
        
        self.atkx_spin.setValue(atk_hitbox.x())
        self.atky_spin.setValue(atk_hitbox.y())
        self.atkw_spin.setValue(atk_hitbox.width())
        self.atkh_spin.setValue(atk_hitbox.height())

        self.hold_check.blockSignals(True)
        self.hold_check.setChecked(has_hold)
        self.hold_check.blockSignals(False)
        self.hold_x_spin.setValue(hold_x)
        self.hold_y_spin.setValue(hold_y)
        self._update_hold_anchor_visibility()
        
        self.attack_frame_check.blockSignals(True)
        self.attack_frame_check.setChecked(is_attack)
        self.attack_frame_check.blockSignals(False)
        self._update_attack_hitbox_visibility()

        self.triggers_input.blockSignals(True)
        self.triggers_input.setText(", ".join(frame_triggers))
        self.triggers_input.blockSignals(False)

        raw_extra_hbs: list[tuple[str, QRect]] = self.controller.manager.get_frame_extra_hitboxes(
            state, frame_idx, anim_override=state
        )
        self._extra_hitboxes = [
            {"tag": tag, "x": r.x(), "y": r.y(), "w": r.width(), "h": r.height()}
            for tag, r in raw_extra_hbs
        ]
        prev_extra_row: int = self.extra_hitboxes_list.currentRow()
        self._refresh_extra_hb_list(select_row=prev_extra_row)

        if self.preview_label is not None:
            self.preview_label.attack_range = (
                self.controller.manager.attack_range if is_living else 0
            )
            self.preview_label.update_physics_overlay(
                anchor, hitbox,
                atk_hitbox=atk_hitbox if is_living else QRect(),
                hold_anchor=QPoint(hold_x, hold_y) if is_living else None,
                has_hold_point=has_hold if is_living else False,
                is_attack_frame=is_attack if is_living else False,
                extra_hitboxes=self._extra_qrect_tuples(),
                selected_extra_index=self.extra_hitboxes_list.currentRow(),
            )
        self._is_loading = False

    def _extra_qrect_tuples(self) -> list[tuple[str, QRect]]:
        return [
            (e["tag"], QRect(e["x"], e["y"], e["w"], e["h"]))
            for e in self._extra_hitboxes
        ]

    def _refresh_extra_hb_list(self, select_row: int = -1) -> None:
        self.extra_hitboxes_list.blockSignals(True)
        self.extra_hitboxes_list.clear()
        for entry in self._extra_hitboxes:
            self.extra_hitboxes_list.addItem(
                f"[{entry['tag']}]  x={entry['x']}, y={entry['y']}, w={entry['w']}, h={entry['h']}"
            )
        target_row: int = -1
        if self._extra_hitboxes:
            target_row = max(0, min(select_row, len(self._extra_hitboxes) - 1)) if select_row >= 0 else 0
            self.extra_hitboxes_list.setCurrentRow(target_row)
        self.extra_hitboxes_list.blockSignals(False)
        self._populate_extra_hb_editor(target_row)

    def _populate_extra_hb_editor(self, row: int) -> None:
        has_sel: bool = 0 <= row < len(self._extra_hitboxes)
        self.extra_hb_editor_widget.setEnabled(has_sel)
        self.dup_extra_hb_btn.setEnabled(has_sel)
        self.del_extra_hb_btn.setEnabled(has_sel)
        if not has_sel:
            return
        entry = self._extra_hitboxes[row]
        self.extra_tag_combo.blockSignals(True)
        self.extra_tag_combo.setCurrentText(entry["tag"])
        self.extra_tag_combo.blockSignals(False)
        for spin, key in (
            (self.extra_hx_spin, "x"),
            (self.extra_hy_spin, "y"),
            (self.extra_hw_spin, "w"),
            (self.extra_hh_spin, "h"),
        ):
            spin.blockSignals(True)
            spin.setValue(int(entry[key]))
            spin.blockSignals(False)

    def _sync_extra_overlay(self) -> None:
        if self.preview_label is None:
            return
        self.preview_label.extra_hitboxes = self._extra_qrect_tuples()
        self.preview_label.selected_extra_hitbox_index = self.extra_hitboxes_list.currentRow()
        self.preview_label.update()

    def _on_extra_hb_selected(self, row: int) -> None:
        self._populate_extra_hb_editor(row)
        self._sync_extra_overlay()

    def _on_add_extra_hb(self) -> None:
        new_entry: dict[str, Any] = {
            "tag": HitboxType.BODY.value,
            "x": self.hx_spin.value(),
            "y": self.hy_spin.value(),
            "w": max(10, self.hw_spin.value() // 2),
            "h": max(10, self.hh_spin.value() // 2),
        }
        self._extra_hitboxes.append(new_entry)
        self._refresh_extra_hb_list(select_row=len(self._extra_hitboxes) - 1)
        self._save_to_override()
        self._sync_extra_overlay()

    def _on_dup_extra_hb(self) -> None:
        row: int = self.extra_hitboxes_list.currentRow()
        if not (0 <= row < len(self._extra_hitboxes)):
            return
        src: dict[str, Any] = self._extra_hitboxes[row]
        self._extra_hitboxes.append({
            "tag": src["tag"],
            "x": src["x"] + 4,
            "y": src["y"] + 4,
            "w": src["w"],
            "h": src["h"],
        })
        self._refresh_extra_hb_list(select_row=len(self._extra_hitboxes) - 1)
        self._save_to_override()
        self._sync_extra_overlay()

    def _on_del_extra_hb(self) -> None:
        row: int = self.extra_hitboxes_list.currentRow()
        if not (0 <= row < len(self._extra_hitboxes)):
            return
        self._extra_hitboxes.pop(row)
        self._refresh_extra_hb_list(select_row=min(row, len(self._extra_hitboxes) - 1))
        self._save_to_override()
        self._sync_extra_overlay()

    def _on_extra_hb_edited(self, *_) -> None:
        if self._is_loading:
            return
        row: int = self.extra_hitboxes_list.currentRow()
        if not (0 <= row < len(self._extra_hitboxes)):
            return
        tag: str = normalize_hitbox_tag(self.extra_tag_combo.currentText())
        entry: dict[str, Any] = {
            "tag": tag,
            "x": self.extra_hx_spin.value(),
            "y": self.extra_hy_spin.value(),
            "w": self.extra_hw_spin.value(),
            "h": self.extra_hh_spin.value(),
        }
        self._extra_hitboxes[row] = entry
        item = self.extra_hitboxes_list.item(row)
        if item is not None:
            item.setText(
                f"[{entry['tag']}]  x={entry['x']}, y={entry['y']}, w={entry['w']}, h={entry['h']}"
            )
        self._save_to_override()
        self._sync_extra_overlay()

    def _on_extra_canvas_dragged(self, idx: int, rect: QRect) -> None:
        if not (0 <= idx < len(self._extra_hitboxes)):
            return
        self._is_loading = True
        self._extra_hitboxes[idx]["x"] = rect.x()
        self._extra_hitboxes[idx]["y"] = rect.y()
        self._extra_hitboxes[idx]["w"] = rect.width()
        self._extra_hitboxes[idx]["h"] = rect.height()
        self._refresh_extra_hb_list(select_row=idx)
        self._is_loading = False
        self._save_to_override()

    def _on_canvas_dragged(
        self,
        anchor: QPoint,
        hitbox: QRect,
        atk_hitbox: QRect,
        hold_anchor: QPoint,
        has_hold_point: bool
    ) -> None:
        self._is_loading = True
        self.ax_spin.setValue(anchor.x())
        self.ay_spin.setValue(anchor.y())
        
        self.hx_spin.setValue(hitbox.x())
        self.hy_spin.setValue(hitbox.y())
        
        self.atkx_spin.setValue(atk_hitbox.x())
        self.atky_spin.setValue(atk_hitbox.y())

        self.hold_check.setChecked(has_hold_point)
        self.hold_x_spin.setValue(hold_anchor.x())
        self.hold_y_spin.setValue(hold_anchor.y())
        self._update_hold_anchor_visibility()
        self._is_loading = False
        
        self._save_to_override()

    def _on_spinbox_changed(self) -> None:
        if self._is_loading: return
        
        anchor = QPoint(self.ax_spin.value(), self.ay_spin.value())
        hitbox = QRect(
            self.hx_spin.value(), self.hy_spin.value(),
            self.hw_spin.value(), self.hh_spin.value()
        )
        is_structure: bool = self.controller.manager.entity_type == EntityType.STRUCTURE.value
        is_living: bool = self.controller.manager.entity_type == EntityType.ENTITY
        atk_hitbox = QRect(0, 0, 0, 0) if is_structure else QRect(
            self.atkx_spin.value(), self.atky_spin.value(),
            self.atkw_spin.value(), self.atkh_spin.value()
        )
        has_hold: bool = self.hold_check.isChecked() if is_living else False
        hold_anchor: QPoint = (
            QPoint(self.hold_x_spin.value(), self.hold_y_spin.value()) if is_living
            else QPoint(0, 0)
        )
        is_attack: bool = self.attack_frame_check.isChecked() and not is_structure

        if self.preview_label is not None:
            self.preview_label.update_physics_overlay(
                anchor,
                hitbox,
                atk_hitbox,
                hold_anchor,
                has_hold,
                is_attack_frame=is_attack,
            )
        self._save_to_override()
        self._update_hold_anchor_visibility()
        self._update_attack_hitbox_visibility()

    def _save_to_override(self) -> None:
        is_living: bool = self.controller.manager.entity_type == EntityType.ENTITY
        if self.controller.manager.is_static:
            ax: int = self.ax_spin.value()
            ay: int = self.ay_spin.value()
            hx: int = self.hx_spin.value()
            hy: int = self.hy_spin.value()
            hw: int = self.hw_spin.value()
            hh: int = self.hh_spin.value()
            has_hold: bool = self.hold_check.isChecked() if is_living else False
            hold_x: int = self.hold_x_spin.value()
            hold_y: int = self.hold_y_spin.value()
            for static_meta in self.controller.manager.animations.values():
                static_meta.anchor_x = ax
                static_meta.anchor_y = ay
                static_meta.hitbox_x = hx
                static_meta.hitbox_y = hy
                static_meta.hitbox_w = hw
                static_meta.hitbox_h = hh
                static_meta.has_hold_point = has_hold
                static_meta.hold_x = hold_x
                static_meta.hold_y = hold_y
                static_meta.extra_hitboxes = normalize_extra_hitboxes(self._extra_hitboxes)
                static_meta.frame_overrides.clear()
            self.controller.manager._static_physics_cache = None
            return

        state: Optional[str] = self.state_combo.currentData()
        if not state: return
        
        meta: Optional[AnimationMeta] = self.controller.manager.animations.get(state)
        if meta is None: return
        
        tick_index: int = self.frame_spin.value()
        total_play_frames: int = max(1, (meta.end_frame - meta.start_frame) + 1)
        
        mapped_index: int = (
            tick_index % total_play_frames
            if meta.loop else
            min(tick_index, total_play_frames - 1)
        )
        if meta.reverse:
            mapped_index = (total_play_frames - 1) - mapped_index
            
        frame_key: str = str(mapped_index)

        override_dict: dict[str, Any] = {
            "anchor_x": self.ax_spin.value(),
            "anchor_y": self.ay_spin.value(),
            "hitbox_x": self.hx_spin.value(),
            "hitbox_y": self.hy_spin.value(),
            "hitbox_w": self.hw_spin.value(),
            "hitbox_h": self.hh_spin.value(),
            "is_attack_frame": self.attack_frame_check.isChecked(),
            "attack_x": self.atkx_spin.value(),
            "attack_y": self.atky_spin.value(),
            "attack_w": self.atkw_spin.value(),
            "attack_h": self.atkh_spin.value(),
        }
        if is_living:
            override_dict["has_hold_point"] = self.hold_check.isChecked()
            override_dict["hold_x"] = self.hold_x_spin.value()
            override_dict["hold_y"] = self.hold_y_spin.value()
        triggers: list[str] = normalize_frame_triggers(self.triggers_input.text())
        if triggers:
            override_dict["triggers"] = triggers
        if self._extra_hitboxes or meta.extra_hitboxes:
            override_dict["extra_hitboxes"] = normalize_extra_hitboxes(self._extra_hitboxes)

        meta.frame_overrides[frame_key] = override_dict

    def _on_triggers_changed(self) -> None:
        if self._is_loading:
            return
        self._save_to_override()

    def _apply_to_base(self) -> None:
        is_living: bool = self.controller.manager.entity_type == EntityType.ENTITY
        if self.controller.manager.is_static:
            ax: int = self.ax_spin.value()
            ay: int = self.ay_spin.value()
            hx: int = self.hx_spin.value()
            hy: int = self.hy_spin.value()
            hw: int = self.hw_spin.value()
            hh: int = self.hh_spin.value()
            has_hold: bool = self.hold_check.isChecked() if is_living else False
            hold_x: int = self.hold_x_spin.value()
            hold_y: int = self.hold_y_spin.value()
            for static_meta in self.controller.manager.animations.values():
                static_meta.anchor_x = ax
                static_meta.anchor_y = ay
                static_meta.hitbox_x = hx
                static_meta.hitbox_y = hy
                static_meta.hitbox_w = hw
                static_meta.hitbox_h = hh
                static_meta.has_hold_point = has_hold
                static_meta.hold_x = hold_x
                static_meta.hold_y = hold_y
                static_meta.extra_hitboxes = normalize_extra_hitboxes(self._extra_hitboxes)
                static_meta.frame_overrides.clear()
            self.controller.manager._static_physics_cache = None
            self.load_data()
            return

        state: Optional[str] = self.state_combo.currentData()
        if state is None: return
        
        meta: Optional[AnimationMeta] = self.controller.manager.animations.get(state)
        if meta is None: return
        
        meta.anchor_x = self.ax_spin.value()
        meta.anchor_y = self.ay_spin.value()
        meta.hitbox_x = self.hx_spin.value()
        meta.hitbox_y = self.hy_spin.value()
        meta.hitbox_w = self.hw_spin.value()
        meta.hitbox_h = self.hh_spin.value()
        if is_living:
            meta.has_hold_point = self.hold_check.isChecked()
            meta.hold_x = self.hold_x_spin.value()
            meta.hold_y = self.hold_y_spin.value()
        meta.extra_hitboxes = normalize_extra_hitboxes(self._extra_hitboxes)
        preserved_triggers: dict[str, list[str]] = {
            k: normalize_frame_triggers(ov.get("triggers"))
            for k, ov in meta.frame_overrides.items()
            if normalize_frame_triggers(ov.get("triggers"))
        }
        meta.frame_overrides.clear()
        for k, trig_list in preserved_triggers.items():
            meta.frame_overrides[k] = {"triggers": trig_list}

        self.load_data()
    
    def _on_copy(self) -> None:
        self._copied_physics = {
            "ax": self.ax_spin.value(),
            "ay": self.ay_spin.value(),
            "hx": self.hx_spin.value(),
            "hy": self.hy_spin.value(),
            "hw": self.hw_spin.value(),
            "hh": self.hh_spin.value(),
            "atk_frame": self.attack_frame_check.isChecked(),
            "atk_x": self.atkx_spin.value(),
            "atk_y": self.atky_spin.value(),
            "atk_w": self.atkw_spin.value(),
            "atk_h": self.atkh_spin.value(),
            "has_hold": self.hold_check.isChecked(),
            "hold_x": self.hold_x_spin.value(),
            "hold_y": self.hold_y_spin.value(),
            "triggers": self.triggers_input.text(),
            "extra_hitboxes": deepcopy(self._extra_hitboxes),
        }
        self.paste_btn.setEnabled(True)

    def _on_paste(self) -> None:
        if not self._copied_physics: return
        self.ax_spin.setValue(self._copied_physics["ax"])
        self.ay_spin.setValue(self._copied_physics["ay"])
        self.hx_spin.setValue(self._copied_physics["hx"])
        self.hy_spin.setValue(self._copied_physics["hy"])
        self.hw_spin.setValue(self._copied_physics["hw"])
        self.hh_spin.setValue(self._copied_physics["hh"])
        self.attack_frame_check.setChecked(self._copied_physics["atk_frame"])
        self.atkx_spin.setValue(self._copied_physics["atk_x"])
        self.atky_spin.setValue(self._copied_physics["atk_y"])
        self.atkw_spin.setValue(self._copied_physics["atk_w"])
        self.atkh_spin.setValue(self._copied_physics["atk_h"])
        if "has_hold" in self._copied_physics:
            self.hold_check.setChecked(self._copied_physics["has_hold"])
            self.hold_x_spin.setValue(self._copied_physics["hold_x"])
            self.hold_y_spin.setValue(self._copied_physics["hold_y"])
        if "triggers" in self._copied_physics:
            self.triggers_input.setText(self._copied_physics["triggers"])
        if "extra_hitboxes" in self._copied_physics:
            self._extra_hitboxes = deepcopy(self._copied_physics["extra_hitboxes"])
            self._refresh_extra_hb_list(select_row=0 if self._extra_hitboxes else -1)
            self._save_to_override()
            self._sync_extra_overlay()
        self._update_hold_anchor_visibility()
        self._update_attack_hitbox_visibility()
    
    def _on_magic_propagate(self) -> None:
        state: Optional[str] = self.state_combo.currentData()
        if state is None: return
        
        meta: Optional[AnimationMeta] = self.controller.manager.animations.get(state)
        if meta is None: return
        
        target_hw: int = self.hw_spin.value()
        target_hh: int = self.hh_spin.value()
        
        def calc_pos(ax: int, ay: int) -> tuple[int, int]:
            return ax - (target_hw // 2), ay - target_hh

        meta.hitbox_w = target_hw
        meta.hitbox_h = target_hh
        meta.hitbox_x, meta.hitbox_y = calc_pos(meta.anchor_x, meta.anchor_y)
        
        for _, override in meta.frame_overrides.items():
            ax: int = override.get("anchor_x", meta.anchor_x)
            ay: int = override.get("anchor_y", meta.anchor_y)
            hx, hy = calc_pos(ax, ay)
            
            override["hitbox_w"] = target_hw
            override["hitbox_h"] = target_hh
            override["hitbox_x"] = hx
            override["hitbox_y"] = hy
            
        self.load_data()
        
        QMessageBox.information(
            self, "Magic Propagate",
            f"Hitbox ({target_hw}x{target_hh}) propagated to all frames!\n\n"
            "Each hitbox is now bottom-centered on its frame anchor."
        )
    
    def _on_show_range_toggled(self, state: int) -> None:
        if self.preview_label is not None:
            self.preview_label.show_attack_range = bool(state)
            self.preview_label.update()

    def refresh_attack_range(self, attack_range: Optional[int] = None) -> None:
        """
        Refreshes the aggro range circle on the universal sprite viewer when attack_range changes.
        """
        if self.preview_label is None:
            return
        is_combat_entity: bool = self.controller.manager.entity_type in (
            EntityType.ENTITY, EntityType.ITEM
        )
        if not is_combat_entity:
            self.preview_label.attack_range = 0
        elif attack_range is not None:
            self.preview_label.attack_range = attack_range
        else:
            self.preview_label.attack_range = self.controller.manager.attack_range
        self.preview_label.update()
