"""State/Event -> Sound Mapping group box extracted from SoundPanel."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ....core.audio import AudioManager, ModSoundEvent, SystemSound
from ....core.constants import EntityType
from ...theme import UiIcon, apply_button_icon
from ...ui_sounds import mark_silent_click

if TYPE_CHECKING:
    from PySide6.QtWidgets import QLayoutItem
    from ..controller import ModEditorController

_ENTITY_EVENTS: tuple[str, ...] = (
    ModSoundEvent.SPAWN.value,
    ModSoundEvent.CLICK.value,
    ModSoundEvent.DRAG.value,
    ModSoundEvent.INTERACT.value,
    ModSoundEvent.ATTACK.value,
    ModSoundEvent.HURT.value,
    ModSoundEvent.DEATH.value,
    ModSoundEvent.REVIVE.value,
    ModSoundEvent.BOUNCE.value,
)
_ITEM_EVENTS: tuple[str, ...] = (
    ModSoundEvent.SPAWN.value,
    ModSoundEvent.CLICK.value,
    ModSoundEvent.DRAG.value,
    ModSoundEvent.PICKUP.value,
    ModSoundEvent.DROP.value,
    ModSoundEvent.USE.value,
    ModSoundEvent.BOUNCE.value,
)
_STRUCTURE_EVENTS: tuple[str, ...] = (
    ModSoundEvent.SPAWN.value,
    ModSoundEvent.CLICK.value,
    ModSoundEvent.DRAG.value,
    ModSoundEvent.BOUNCE.value,
)


def events_for_entity_type(entity_type: str) -> tuple[str, ...]:
    """Returns the built-in sound lifecycle events for the given entity archetype."""
    if entity_type == EntityType.ITEM:
        return _ITEM_EVENTS
    if entity_type == EntityType.STRUCTURE:
        return _STRUCTURE_EVENTS
    return _ENTITY_EVENTS


def _clear_layout_widgets(layout: QVBoxLayout | QGridLayout) -> None:
    while layout.count():
        item: Optional[QLayoutItem] = layout.takeAt(0)
        if item is None:
            continue
        widget: Optional[QWidget] = item.widget()
        if widget is not None:
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()


class SoundMappingGroup(QGroupBox):
    """
    UI group mapping built-in system events and custom triggers to named sound configs.
    """

    mappings_changed = Signal()

    def __init__(
        self,
        controller: ModEditorController,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__("State and Event -> Sound Mapping", parent)
        self.controller: ModEditorController = controller
        self._active_entity_type: str = EntityType.ENTITY
        self._system_combos: dict[str, QComboBox] = {}
        self._system_play_btns: dict[str, QPushButton] = {}
        self._system_cells: dict[str, QWidget] = {}
        self._custom_combos: dict[str, QComboBox] = {}
        self._setup_ui()

    def _setup_ui(self) -> None:
        mapping_layout = QVBoxLayout(self)
        mapping_layout.setContentsMargins(10, 10, 10, 10)
        mapping_layout.setSpacing(8)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)
        self.mapping_summary_lbl = QLabel("0 / 0 system events mapped")
        self.mapping_summary_lbl.setObjectName("HelperText")
        filter_row.addWidget(self.mapping_summary_lbl)
        filter_row.addStretch()

        show_lbl = QLabel("Show:")
        show_lbl.setObjectName("HelperText")
        filter_row.addWidget(show_lbl)

        self.filter_combo = QComboBox()
        self.filter_combo.addItem("All Events", userData="all")
        self.filter_combo.addItem("Mapped Only", userData="mapped")
        self.filter_combo.addItem("Unmapped Only", userData="unmapped")
        self.filter_combo.currentIndexChanged.connect(self._apply_event_filter)
        filter_row.addWidget(self.filter_combo)
        mapping_layout.addLayout(filter_row)

        self.system_grid = QGridLayout()
        self.system_grid.setHorizontalSpacing(12)
        self.system_grid.setVerticalSpacing(6)
        mapping_layout.addLayout(self.system_grid)

        custom_header_row = QHBoxLayout()
        custom_header_row.setSpacing(8)
        custom_lbl = QLabel("Custom Triggers:")
        custom_lbl.setObjectName("SectionHeader")
        custom_header_row.addWidget(custom_lbl)
        custom_header_row.addStretch()

        self.add_trigger_btn = QPushButton("Add Trigger")
        apply_button_icon(self.add_trigger_btn, UiIcon.PLUS, size=11)
        self.add_trigger_btn.clicked.connect(self._on_add_custom_trigger)
        custom_header_row.addWidget(self.add_trigger_btn)
        mapping_layout.addLayout(custom_header_row)

        self.custom_triggers_layout = QVBoxLayout()
        self.custom_triggers_layout.setContentsMargins(0, 0, 0, 0)
        self.custom_triggers_layout.setSpacing(6)
        mapping_layout.addLayout(self.custom_triggers_layout)

        custom_hint = QLabel(
            "Custom triggers let behavior.py call entity.play_sound('<trigger>') "
            "without hardcoding audio paths."
        )
        custom_hint.setObjectName("HelperText")
        custom_hint.setWordWrap(True)
        mapping_layout.addWidget(custom_hint)

    def mapping_summary_counts(self, entity_type: str) -> tuple[int, int]:
        """Returns `(total_mapped, sys_mapped)` for section header summaries."""
        mappings: dict[str, str] = self.controller.get_sound_mappings()
        sys_events: tuple[str, ...] = events_for_entity_type(entity_type)
        sys_mapped: int = sum(1 for ev in sys_events if mappings.get(ev))
        custom_mapped: int = sum(
            1 for ev, tgt in mappings.items() if ev not in sys_events and tgt
        )
        self.mapping_summary_lbl.setText(
            f"{sys_mapped} / {len(sys_events)} system events mapped"
        )
        return sys_mapped + custom_mapped, sys_mapped

    def refresh(self, entity_type: str) -> None:
        """Rebuilds system event and custom trigger mapping rows."""
        self._active_entity_type = entity_type
        self._rebuild_system_events_grid()
        self._rebuild_custom_triggers_list()
        self.mapping_summary_counts(entity_type)

    def _rebuild_system_events_grid(self) -> None:
        _clear_layout_widgets(self.system_grid)
        self._system_combos.clear()
        self._system_play_btns.clear()
        self._system_cells.clear()

        sys_events: tuple[str, ...] = events_for_entity_type(self._active_entity_type)
        mappings: dict[str, str] = self.controller.get_sound_mappings()
        names: list[str] = self.controller.get_sound_names()

        for idx, ev in enumerate(sys_events):
            cell = QWidget()
            cell_layout = QHBoxLayout(cell)
            cell_layout.setContentsMargins(0, 0, 0, 0)
            cell_layout.setSpacing(6)

            lbl = QLabel(f"{ev.replace('_', ' ').title()}:")
            lbl.setMinimumWidth(78)
            combo = QComboBox()
            combo.addItem("(None)", userData="")
            for name in names:
                combo.addItem(name, userData=name)
            mapped: str = mappings.get(ev, "")
            if mapped and mapped in names:
                combo.setCurrentIndex(names.index(mapped) + 1)
            combo.currentIndexChanged.connect(
                lambda _i, event_key=ev, c=combo: self._on_event_mapping_changed(
                    event_key, c
                )
            )

            play_btn = QPushButton("")
            play_btn.setFixedSize(26, 26)
            play_btn.setToolTip(f"Preview sound mapped to '{ev}'")
            mark_silent_click(play_btn)
            apply_button_icon(play_btn, UiIcon.PLAY, size=10)
            play_btn.setEnabled(bool(mapped))
            play_btn.clicked.connect(
                lambda _c=False, event_key=ev: self.controller.preview_sound(event_key)
            )

            cell_layout.addWidget(lbl)
            cell_layout.addWidget(combo, stretch=1)
            cell_layout.addWidget(play_btn)

            self.system_grid.addWidget(cell, idx // 2, idx % 2)
            self._system_combos[ev] = combo
            self._system_play_btns[ev] = play_btn
            self._system_cells[ev] = cell

        self.system_grid.setColumnStretch(0, 1)
        self.system_grid.setColumnStretch(1, 1)
        self._apply_event_filter()

    def _rebuild_custom_triggers_list(self) -> None:
        _clear_layout_widgets(self.custom_triggers_layout)
        self._custom_combos.clear()

        sys_events: set[str] = set(events_for_entity_type(self._active_entity_type))
        mappings: dict[str, str] = self.controller.get_sound_mappings()
        names: list[str] = self.controller.get_sound_names()
        custom_keys: list[str] = sorted(k for k in mappings.keys() if k not in sys_events)

        for ev in custom_keys:
            row_w = QWidget()
            row = QHBoxLayout(row_w)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(6)

            lbl = QLabel(f"{ev}:")
            lbl.setMinimumWidth(96)
            combo = QComboBox()
            combo.addItem("(None)", userData="")
            for name in names:
                combo.addItem(name, userData=name)
            mapped: str = mappings.get(ev, "")
            if mapped and mapped in names:
                combo.setCurrentIndex(names.index(mapped) + 1)
            combo.currentIndexChanged.connect(
                lambda _i, event_key=ev, c=combo: self._on_event_mapping_changed(
                    event_key, c
                )
            )

            play_btn = QPushButton("")
            play_btn.setFixedSize(26, 26)
            mark_silent_click(play_btn)
            apply_button_icon(play_btn, UiIcon.PLAY, size=10)
            play_btn.setEnabled(bool(mapped))
            play_btn.clicked.connect(
                lambda _c=False, event_key=ev: self.controller.preview_sound(event_key)
            )

            del_btn = QPushButton("")
            del_btn.setFixedSize(26, 26)
            del_btn.setToolTip(f"Remove custom trigger '{ev}'")
            apply_button_icon(del_btn, UiIcon.TRASH, size=10)
            del_btn.clicked.connect(
                lambda _c=False, event_key=ev: self._on_remove_custom_trigger(event_key)
            )

            row.addWidget(lbl)
            row.addWidget(combo, stretch=1)
            row.addWidget(play_btn)
            row.addWidget(del_btn)
            self.custom_triggers_layout.addWidget(row_w)
            self._custom_combos[ev] = combo

    def _apply_event_filter(self) -> None:
        mode = str(self.filter_combo.currentData() or "all")
        mappings: dict[str, str] = self.controller.get_sound_mappings()
        for ev, cell in self._system_cells.items():
            is_mapped = bool(mappings.get(ev))
            if mode == "mapped":
                cell.setVisible(is_mapped)
            elif mode == "unmapped":
                cell.setVisible(not is_mapped)
            else:
                cell.setVisible(True)

    def _on_event_mapping_changed(self, event_key: str, combo: QComboBox) -> None:
        sound_name = str(combo.currentData() or "")
        self.controller.set_sound_mapping(event_key, sound_name)
        btn: Optional[QPushButton] = self._system_play_btns.get(event_key)
        if btn is not None:
            btn.setEnabled(bool(sound_name))
        self.mapping_summary_counts(self._active_entity_type)
        self._apply_event_filter()
        self.mappings_changed.emit()

    def _on_add_custom_trigger(self) -> None:
        names: list[str] = self.controller.get_sound_names()
        if not names:
            QMessageBox.information(
                self,
                "Add Sound First",
                "Create at least one Sound Config above before adding a custom trigger.",
            )
            return
        text, ok = QInputDialog.getText(
            self,
            "Add Custom Trigger",
            "Enter a trigger key (e.g. level_up, purr, alert):",
        )
        if not ok:
            return
        event: str = text.strip().lower().replace(" ", "_")
        if not event:
            return
        if event in events_for_entity_type(self._active_entity_type):
            QMessageBox.information(
                self,
                "System Event Exists",
                f"'{event}' is already listed in the System Events grid above.",
            )
            return
        self.controller.set_sound_mapping(event, names[0])
        self._rebuild_custom_triggers_list()
        self.mapping_summary_counts(self._active_entity_type)
        self.mappings_changed.emit()
        AudioManager.get().play_ui_action(SystemSound.ACTION_CREATE)

    def _on_remove_custom_trigger(self, event_key: str) -> None:
        self.controller.remove_sound_mapping(event_key)
        self._rebuild_custom_triggers_list()
        self.mapping_summary_counts(self._active_entity_type)
        self.mappings_changed.emit()
        AudioManager.get().play_ui_action(SystemSound.ACTION_DELETE)
