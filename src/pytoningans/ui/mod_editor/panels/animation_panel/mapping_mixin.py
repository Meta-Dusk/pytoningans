"""State-to-animation mapping and CRUD mixin for `AnimationSubsystem`."""
from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QWidget,
)

from pytoningans.core.audio import AudioManager, SystemSound
from pytoningans.core.constants import (
    AnimationMeta,
    EntityState,
    EntityType,
    ItemState,
    StructureState,
)
from ....theme import UiIcon, apply_button_icon

if TYPE_CHECKING:
    from enum import StrEnum
    from PySide6.QtWidgets import QLayoutItem
    from ...controller import ModEditorController
    from .state_panel import StateConfigPanel

_ENTITY_STATE_GROUPS: tuple[tuple[str, tuple[EntityState, ...]], ...] = (
    (
        "Core and Interaction",
        (EntityState.IDLE, EntityState.INTERACT, EntityState.DRAG, EntityState.CLICKED),
    ),
    (
        "Movement and Physics",
        (
            EntityState.MOVING,
            EntityState.JUMPING,
            EntityState.FALLING,
            EntityState.CLIMBING,
            EntityState.ROLLING,
        ),
    ),
    (
        "Combat and Lifecycle",
        (EntityState.ATTACK, EntityState.DYING, EntityState.REVIVING),
    ),
)


class _AnimationMappingMixin:
    """Manages animation CRUD, copy/paste/swap, and grouped state-mapping controls."""

    if TYPE_CHECKING:
        controller: ModEditorController
        state_panel: StateConfigPanel
        state_combo: QComboBox
        swap_combo: QComboBox
        paste_btn: QPushButton
        _copied_meta: Optional[AnimationMeta]

        def _on_state_changed(self, *_) -> None: ...
        def _restart_preview(self) -> None: ...

    def _refresh_state_dropdown(self, selected_state: Optional[str] = None) -> None:
        prev_data: Optional[str] = self.state_combo.currentData()
        current_selection: Optional[str] = (
            selected_state or (prev_data if prev_data is not None else None)
        )

        self.state_combo.blockSignals(True)
        self.state_combo.clear()
        self.swap_combo.blockSignals(True)
        self.swap_combo.clear()

        anim_names: list[str] = self.controller.get_animation_names()
        target_idx: int = 0
        for i, anim_name in enumerate(anim_names):
            exists, row = self.controller.has_mapped_row(anim_name)
            display_name: str = (
                f"{anim_name} [{'Row ' + str(row) if exists else 'Unmapped'}]"
            )
            self.state_combo.addItem(display_name, userData=anim_name)
            self.swap_combo.addItem(anim_name, userData=anim_name)
            if current_selection and anim_name == current_selection:
                target_idx = i

        if self.state_combo.count() > 0:
            self.state_combo.setCurrentIndex(target_idx)
        if self.swap_combo.count() > 0:
            swap_idx: int = 1 if self.swap_combo.count() > 1 else 0
            self.swap_combo.setCurrentIndex(swap_idx)

        self.state_panel.delete_anim_btn.setEnabled(len(anim_names) > 1)
        self.state_combo.blockSignals(False)
        self.swap_combo.blockSignals(False)

        self.refresh_state_mappings()
        self._on_state_changed()

    def refresh_state_mappings(self, *_) -> None:
        """Rebuilds grouped 2-column State -> Animation mapping controls."""
        groups_layout = self.state_panel.mapping_groups_layout
        while groups_layout.count() > 0:
            item: Optional[QLayoutItem] = groups_layout.takeAt(0)
            if item is None:
                continue
            widget: Optional[QWidget] = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        self.state_panel.state_mapping_combos.clear()
        self.state_panel.state_mapping_preview_btns.clear()
        self.state_panel.state_mapping_cells.clear()
        self.state_panel.state_mapping_groups.clear()

        entity_type: str = self.controller.manager.entity_type
        groups: list[tuple[str, tuple[StrEnum, ...]]]
        state_enum: type[StrEnum]
        if entity_type == EntityType.STRUCTURE:
            state_enum = StructureState
            groups = [("Structure States", tuple(StructureState))]
        elif entity_type == EntityType.ITEM:
            state_enum = ItemState
            groups = [("Item States", tuple(ItemState))]
        else:
            state_enum = EntityState
            groups = list(_ENTITY_STATE_GROUPS)

        grouped_values: set[str] = {s.value for _, items in groups for s in items}
        remaining: tuple[StrEnum, ...] = tuple(
            s for s in state_enum if s.value not in grouped_values
        )
        if remaining:
            groups.append(("Other States", remaining))

        anim_names: list[str] = self.controller.get_animation_names()
        mappings: dict[str, str] = self.controller.get_state_animations()
        can_drag: bool = self.controller.manager.can_drag

        for group_title, states in groups:
            box = QGroupBox(group_title)
            grid = QGridLayout(box)
            grid.setContentsMargins(10, 10, 10, 10)
            grid.setHorizontalSpacing(12)
            grid.setVerticalSpacing(6)
            grid.setColumnStretch(0, 1)
            grid.setColumnStretch(1, 1)

            state_keys: list[str] = []
            for idx_in_group, state in enumerate(states):
                state_val: str = state.value
                state_keys.append(state_val)

                cell = QWidget(box)
                cell_layout = QHBoxLayout(cell)
                cell_layout.setContentsMargins(0, 0, 0, 0)
                cell_layout.setSpacing(6)

                lbl = QLabel(f"{state_val.capitalize()}:", cell)
                lbl.setFixedWidth(74)
                cell_layout.addWidget(lbl)

                combo = QComboBox(cell)
                combo.addItem("(None - Frame 0,0)", userData="")
                for anim_name in anim_names:
                    combo.addItem(anim_name, userData=anim_name)

                mapped_anim: str = mappings.get(state_val, "")
                idx: int = combo.findData(mapped_anim)
                combo.setCurrentIndex(idx if idx >= 0 else 0)

                if entity_type == EntityType.ENTITY:
                    if state_val == EntityState.DRAG and not can_drag:
                        combo.setEnabled(False)
                        combo.setToolTip(
                            "Disabled because 'Allow Dragging' is unchecked in Behavior Stats."
                        )
                    elif state_val == EntityState.CLICKED and can_drag:
                        combo.setEnabled(False)
                        combo.setToolTip(
                            "Disabled while 'Allow Dragging' is enabled (dragging is prioritized on click)."
                        )

                preview_btn = QPushButton("", cell)
                preview_btn.setFixedSize(24, 24)
                preview_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                apply_button_icon(preview_btn, UiIcon.PLAY, size=11)
                preview_btn.setToolTip("Preview mapped animation in Sprite Viewer")
                preview_btn.setEnabled(bool(combo.currentData()))
                preview_btn.clicked.connect(
                    lambda _checked=False, c=combo: self._preview_mapped_animation(c)
                )

                combo.currentIndexChanged.connect(
                    lambda _i, s=state_val, c=combo: self._on_state_mapping_changed(s, c)
                )

                cell_layout.addWidget(combo, stretch=1)
                cell_layout.addWidget(preview_btn)

                grid.addWidget(cell, idx_in_group // 2, idx_in_group % 2)
                self.state_panel.state_mapping_combos[state_val] = combo
                self.state_panel.state_mapping_preview_btns[state_val] = preview_btn
                self.state_panel.state_mapping_cells[state_val] = cell

            groups_layout.addWidget(box)
            self.state_panel.state_mapping_groups.append((box, state_keys))

        self._update_mapping_summary()
        self._apply_state_mapping_filter()

    def _preview_mapped_animation(self, combo: QComboBox) -> None:
        anim_name: str = str(combo.currentData() or "")
        if anim_name:
            self.select_animation(anim_name)

    def _on_state_mapping_changed(self, state_val: str, combo: QComboBox) -> None:
        mapped_anim: str = str(combo.currentData() or "")
        self.controller.set_state_animation(state_val, mapped_anim)
        btn: Optional[QPushButton] = self.state_panel.state_mapping_preview_btns.get(
            state_val
        )
        if btn is not None:
            btn.setEnabled(bool(mapped_anim))
        self._update_mapping_summary()
        self._apply_state_mapping_filter()

    def _update_mapping_summary(self) -> None:
        total: int = len(self.state_panel.state_mapping_combos)
        mapped: int = sum(
            1
            for combo in self.state_panel.state_mapping_combos.values()
            if bool(combo.currentData())
        )
        self.state_panel.mapping_summary_lbl.setText(
            f"{mapped} / {total} states mapped"
        )

    def _apply_state_mapping_filter(self, *_) -> None:
        mode: str = str(self.state_panel.mapping_filter_combo.currentData() or "all")
        for group_box, state_keys in self.state_panel.state_mapping_groups:
            visible_in_group: int = 0
            for key in state_keys:
                cell: Optional[QWidget] = self.state_panel.state_mapping_cells.get(key)
                combo: Optional[QComboBox] = self.state_panel.state_mapping_combos.get(
                    key
                )
                if cell is None or combo is None:
                    continue
                is_mapped: bool = bool(combo.currentData())
                show: bool = (
                    mode == "all" or
                    (mode == "mapped" and is_mapped) or
                    (mode == "unmapped" and not is_mapped)
                )
                cell.setVisible(show)
                if show:
                    visible_in_group += 1
            group_box.setVisible(visible_in_group > 0)

    def _on_add_animation(self) -> None:
        name, ok = QInputDialog.getText(
            self.state_panel,
            "New Animation Config",
            "Animation name (e.g. singing, walk):",
        )
        if not ok or not name.strip():
            return
        if not self.controller.add_animation(name):
            QMessageBox.warning(
                self.state_panel,
                "Invalid Name",
                f"Animation '{name.strip()}' already exists or is invalid.",
            )
            return
        AudioManager.get().play_ui_action(SystemSound.ACTION_CREATE)
        self._refresh_state_dropdown(selected_state=name.strip())

    def _on_rename_animation(self) -> None:
        old_name: Optional[str] = self.state_combo.currentData()
        if not old_name:
            return
        new_name, ok = QInputDialog.getText(
            self.state_panel,
            "Rename Animation",
            f"New name for '{old_name}':",
            text=old_name,
        )
        if not ok or not new_name.strip() or new_name.strip() == old_name:
            return
        if not self.controller.rename_animation(old_name, new_name):
            QMessageBox.warning(
                self.state_panel,
                "Invalid Name",
                f"Animation '{new_name.strip()}' already exists or is invalid.",
            )
            return
        AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)
        self._refresh_state_dropdown(selected_state=new_name.strip())

    def _on_delete_animation(self) -> None:
        name: Optional[str] = self.state_combo.currentData()
        if not name:
            return
        if len(self.controller.get_animation_names()) <= 1:
            QMessageBox.warning(
                self.state_panel,
                "Cannot Delete",
                "At least one animation config must remain.",
            )
            return
        reply: QMessageBox.StandardButton = QMessageBox.question(
            self.state_panel,
            "Delete Animation",
            f"Delete animation '{name}'? Any states mapped to it will "
            "fall back to Frame 0,0.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            if self.controller.delete_animation(name):
                AudioManager.get().play_ui_action(SystemSound.ACTION_DELETE)
                self._refresh_state_dropdown()

    def _on_copy(self) -> None:
        state: Optional[str] = self.state_combo.currentData()
        if state is None:
            return
        self._copied_meta = deepcopy(self.controller.get_meta(state))
        self.paste_btn.setEnabled(True)

    def _on_paste(self) -> None:
        state: Optional[str] = self.state_combo.currentData()
        if state is None or self._copied_meta is None:
            return
        self.controller.update_meta(state, deepcopy(self._copied_meta))
        self._refresh_state_dropdown(selected_state=state)
        self._on_state_changed()
        self._restart_preview()

    def _on_swap(self) -> None:
        state_a, state_b = self.state_combo.currentData(), self.swap_combo.currentData()
        if state_a is None or state_b is None or state_a == state_b:
            return
        meta_a: AnimationMeta = deepcopy(self.controller.get_meta(state_a))
        meta_b: AnimationMeta = deepcopy(self.controller.get_meta(state_b))
        self.controller.update_meta(state_a, meta_b)
        self.controller.update_meta(state_b, meta_a)
        self._refresh_state_dropdown(selected_state=state_a)
        self._on_state_changed()
        self._restart_preview()

    def select_animation(self, anim_name: str) -> None:
        idx: int = self.state_combo.findData(anim_name)
        if idx >= 0 and idx != self.state_combo.currentIndex():
            self.state_combo.setCurrentIndex(idx)
