"""Collapsible Sound Effects panel (Sound Configs + Event/Trigger Mappings)."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QMenu,
    QMessageBox,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ....core.audio import ModSoundEvent
from ....core.constants import EntityType
from ...theme import UiIcon, apply_button_icon
from ...ui_sounds import mark_silent_click
from ..components import CollapsibleSection
from .base_panel import BasePanel

if TYPE_CHECKING:
    from PySide6.QtWidgets import QLayoutItem, QListWidgetItem
    from PySide6.QtGui import QAction
    from ..controller import ModEditorController
    from ....core.audio.models import ModSoundBinding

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


def _events_for_entity_type(entity_type: str) -> tuple[str, ...]:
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
        w: Optional[QWidget] = item.widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()


class SoundPanel(BasePanel):
    """Optional collapsible panel for declaring mod sounds and mapping them to events."""

    def __init__(self, controller: ModEditorController) -> None:
        super().__init__(controller)
        self._is_loading: bool = False
        self._active_entity_type: str = EntityType.ENTITY
        self._system_combos: dict[str, QComboBox] = {}
        self._system_play_btns: dict[str, QPushButton] = {}
        self._system_cells: dict[str, QWidget] = {}
        self._custom_combos: dict[str, QComboBox] = {}
        self._setup_ui()

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.section = CollapsibleSection("Sound Effects", checked=False)
        root.addWidget(self.section)

        # --- Group 1: Named Sound Configs ---
        configs_group = QGroupBox("Sound Configs")
        configs_layout = QVBoxLayout(configs_group)
        configs_layout.setContentsMargins(10, 10, 10, 10)
        configs_layout.setSpacing(8)

        selector_row = QHBoxLayout()
        selector_row.setSpacing(6)
        selector_row.addWidget(QLabel("Sound:"))
        self.sound_combo = QComboBox()
        self.sound_combo.currentIndexChanged.connect(self._on_selected_sound_changed)
        selector_row.addWidget(self.sound_combo, stretch=1)

        self.preview_sound_btn = QPushButton("Play")
        self.preview_sound_btn.setToolTip(
            "Play selected .wav file (or random variant) at this sound's volume"
        )
        mark_silent_click(self.preview_sound_btn)
        apply_button_icon(self.preview_sound_btn, UiIcon.PLAY, size=11)
        self.preview_sound_btn.clicked.connect(self._on_preview_selected_sound)
        selector_row.addWidget(self.preview_sound_btn)
        configs_layout.addLayout(selector_row)

        crud_row = QHBoxLayout()
        crud_row.setSpacing(6)
        self.add_sound_btn = QPushButton("New")
        apply_button_icon(self.add_sound_btn, UiIcon.PLUS, size=11)
        self.add_sound_btn.clicked.connect(self._on_add_sound)
        crud_row.addWidget(self.add_sound_btn)

        self.rename_sound_btn = QPushButton("Rename")
        apply_button_icon(self.rename_sound_btn, UiIcon.EDIT, size=11)
        self.rename_sound_btn.clicked.connect(self._on_rename_sound)
        crud_row.addWidget(self.rename_sound_btn)

        self.delete_sound_btn = QPushButton("Delete")
        self.delete_sound_btn.setObjectName("DangerBtn")
        apply_button_icon(self.delete_sound_btn, UiIcon.TRASH, size=11)
        self.delete_sound_btn.clicked.connect(self._on_delete_sound)
        crud_row.addWidget(self.delete_sound_btn)

        crud_row.addStretch()
        self.open_sounds_dir_btn = QPushButton("Open sounds/")
        apply_button_icon(self.open_sounds_dir_btn, UiIcon.FOLDER, size=11)
        self.open_sounds_dir_btn.clicked.connect(self._on_open_sounds_folder)
        crud_row.addWidget(self.open_sounds_dir_btn)
        configs_layout.addLayout(crud_row)

        self.files_list = QListWidget()
        self.files_list.setMaximumHeight(96)
        self.files_list.currentRowChanged.connect(self._sync_file_action_buttons)
        configs_layout.addWidget(self.files_list)

        file_btn_row = QHBoxLayout()
        file_btn_row.setSpacing(6)
        self.import_wav_btn = QPushButton("Import .wav...")
        self.import_wav_btn.setToolTip(
            "Select .wav file(s); external files are copied into <mod>/sounds/"
        )
        apply_button_icon(self.import_wav_btn, UiIcon.PLUS, size=11)
        self.import_wav_btn.clicked.connect(self._on_import_wav)
        file_btn_row.addWidget(self.import_wav_btn)

        self.pick_existing_btn = QPushButton("Pick Existing...")
        self.pick_existing_btn.setToolTip("Attach a .wav already inside <mod>/sounds/")
        self.pick_existing_btn.clicked.connect(self._on_pick_existing_wav)
        file_btn_row.addWidget(self.pick_existing_btn)

        self.remove_file_btn = QPushButton("Remove")
        apply_button_icon(self.remove_file_btn, UiIcon.TRASH, size=11)
        self.remove_file_btn.clicked.connect(self._on_remove_selected_file)
        file_btn_row.addWidget(self.remove_file_btn)
        file_btn_row.addStretch()
        configs_layout.addLayout(file_btn_row)

        tune_row = QHBoxLayout()
        tune_row.setSpacing(8)
        vol_lbl = QLabel("Volume:")
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(100)
        self.volume_val_lbl = QLabel("100%")
        self.volume_val_lbl.setMinimumWidth(42)
        self.volume_val_lbl.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.volume_slider.valueChanged.connect(self._on_tuning_changed)

        cd_lbl = QLabel("Cooldown:")
        self.cooldown_spin = QSpinBox()
        self.cooldown_spin.setRange(0, 60_000)
        self.cooldown_spin.setSuffix(" ms")
        self.cooldown_spin.setValue(45)
        self.cooldown_spin.valueChanged.connect(self._on_tuning_changed)

        tune_row.addWidget(vol_lbl)
        tune_row.addWidget(self.volume_slider, stretch=1)
        tune_row.addWidget(self.volume_val_lbl)
        tune_row.addSpacing(8)
        tune_row.addWidget(cd_lbl)
        tune_row.addWidget(self.cooldown_spin)
        configs_layout.addLayout(tune_row)

        configs_hint = QLabel(
            "Add multiple .wav files to pick a random variant. "
            "Trigger directly in Python via entity.play_sound('<name>')."
        )
        configs_hint.setObjectName("HelperText")
        configs_hint.setWordWrap(True)
        configs_layout.addWidget(configs_hint)
        self.section.content_layout.addWidget(configs_group)

        # --- Group 2: State / Event -> Sound Mapping ---
        mapping_group = QGroupBox("State and Event -> Sound Mapping")
        mapping_layout = QVBoxLayout(mapping_group)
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
            "without hardcoding .wav paths."
        )
        custom_hint.setObjectName("HelperText")
        custom_hint.setWordWrap(True)
        mapping_layout.addWidget(custom_hint)
        self.section.content_layout.addWidget(mapping_group)

        self._sync_config_controls_enabled()

    def _current_sound_name(self) -> Optional[str]:
        data: str = self.sound_combo.currentData()
        return data if data else None

    def _update_section_title(self) -> None:
        sounds: dict[str, ModSoundBinding] = self.controller.get_sounds()
        mappings: dict[str, str] = self.controller.get_sound_mappings()
        sys_events: tuple[str, ...] = _events_for_entity_type(self._active_entity_type)
        sys_mapped: int = sum(1 for ev in sys_events if mappings.get(ev))
        custom_mapped: int = sum(
            1 for ev, tgt in mappings.items() if ev not in sys_events and tgt
        )
        total_mapped: int = sys_mapped + custom_mapped
        self.section.set_title(
            f"Sound Effects ({len(sounds)} sounds, {total_mapped} mapped)"
        )
        self.mapping_summary_lbl.setText(
            f"{sys_mapped} / {len(sys_events)} system events mapped"
        )

    def _sync_config_controls_enabled(self) -> None:
        has_sound: bool = self._current_sound_name() is not None
        for widget in (
            self.rename_sound_btn,
            self.delete_sound_btn,
            self.preview_sound_btn,
            self.files_list,
            self.import_wav_btn,
            self.pick_existing_btn,
            self.volume_slider,
            self.cooldown_spin,
        ):
            widget.setEnabled(has_sound)
        self._sync_file_action_buttons()

    def _sync_file_action_buttons(self) -> None:
        has_sound: bool = self._current_sound_name() is not None
        has_any_file: bool = has_sound and self.files_list.count() > 0
        has_selected_file: bool = has_sound and self.files_list.currentRow() >= 0
        self.remove_file_btn.setEnabled(has_selected_file)
        self.preview_sound_btn.setEnabled(has_any_file)

    def _populate_sound_combo(self, *, select_name: Optional[str] = None) -> None:
        names: list[str] = self.controller.get_sound_names()
        target: Optional[str] = (
            select_name if select_name is not None else self._current_sound_name()
        )
        self.sound_combo.blockSignals(True)
        self.sound_combo.clear()
        for name in names:
            self.sound_combo.addItem(name, userData=name)
        if target and target in names:
            self.sound_combo.setCurrentIndex(names.index(target))
        elif names:
            self.sound_combo.setCurrentIndex(0)
        self.sound_combo.blockSignals(False)
        self._load_selected_sound_details()

    def _load_selected_sound_details(self) -> None:
        self._is_loading = True
        name: Optional[str] = self._current_sound_name()
        self.files_list.clear()
        if name is not None:
            binding: Optional[ModSoundBinding] = self.controller.get_sounds().get(name)
            if binding is not None:
                for rel in binding.files:
                    self.files_list.addItem(rel)
                pct: int = round(binding.volume * 100)
                self.volume_slider.setValue(pct)
                self.volume_val_lbl.setText(f"{pct}%")
                self.cooldown_spin.setValue(binding.cooldown_ms)
        else:
            self.volume_slider.setValue(100)
            self.volume_val_lbl.setText("100%")
            self.cooldown_spin.setValue(45)
        self._is_loading = False
        self._sync_config_controls_enabled()

    def _rebuild_system_events_grid(self) -> None:
        _clear_layout_widgets(self.system_grid)
        self._system_combos.clear()
        self._system_play_btns.clear()
        self._system_cells.clear()

        sys_events: tuple[str, ...] = _events_for_entity_type(self._active_entity_type)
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
                lambda _i, event_key=ev, c=combo: self._on_event_mapping_changed(event_key, c)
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

        sys_events: set[str] = set(_events_for_entity_type(self._active_entity_type))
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
            mapped = mappings.get(ev, "")
            if mapped and mapped in names:
                combo.setCurrentIndex(names.index(mapped) + 1)
            combo.currentIndexChanged.connect(
                lambda _i, event_key=ev, c=combo: self._on_event_mapping_changed(event_key, c)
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

    def _refresh_all(self, *, select_name: Optional[str] = None) -> None:
        self._populate_sound_combo(select_name=select_name)
        self._rebuild_system_events_grid()
        self._rebuild_custom_triggers_list()
        self._update_section_title()

    def load_data(self) -> None:
        """Loads sound configs and event mappings for the active mod."""
        self._active_entity_type = self.controller.manager.entity_type
        self._refresh_all()

    def _on_selected_sound_changed(self, _idx: int) -> None:
        if self._is_loading: return
        self._load_selected_sound_details()

    def _on_tuning_changed(self) -> None:
        pct: int = self.volume_slider.value()
        self.volume_val_lbl.setText(f"{pct}%")
        if self._is_loading:
            return
        name: Optional[str] = self._current_sound_name()
        if name is None:
            return
        files: tuple[str, ...] = tuple(
            self.files_list.item(i).text() for i in range(self.files_list.count())
        )
        self.controller.update_sound(name, files, pct / 100.0, self.cooldown_spin.value())

    def _on_add_sound(self) -> None:
        text, ok = QInputDialog.getText(
            self,
            "New Sound Config",
            "Enter a sound config name (lowercase letters, numbers, underscores):",
        )
        if not ok:
            return
        clean: str = text.strip().lower()
        if not clean:
            return
        if not self.controller.add_sound(clean):
            QMessageBox.warning(
                self, "New Sound Config", f"Sound '{clean}' already exists or is invalid."
            )
            return
        self._refresh_all(select_name=clean)

    def _on_rename_sound(self) -> None:
        old_name: Optional[str] = self._current_sound_name()
        if old_name is None:
            return
        text, ok = QInputDialog.getText(
            self, "Rename Sound Config", f"Rename '{old_name}' to:", text=old_name
        )
        if not ok:
            return
        new_name: str = text.strip().lower()
        if not new_name or new_name == old_name:
            return
        if not self.controller.rename_sound(old_name, new_name):
            QMessageBox.warning(
                self, "Rename Sound", f"Could not rename to '{new_name}'."
            )
            return
        self._refresh_all(select_name=new_name)

    def _on_delete_sound(self) -> None:
        name: Optional[str] = self._current_sound_name()
        if name is None:
            return
        reply: QMessageBox.StandardButton = QMessageBox.question(
            self,
            "Delete Sound Config",
            f"Delete sound config '{name}' and clear any event mappings using it?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        self.controller.delete_sound(name)
        self._refresh_all()

    def _on_import_wav(self) -> None:
        name: Optional[str] = self._current_sound_name()
        if name is None:
            return
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Import .wav Audio File(s)", "", "WAV Audio (*.wav)"
        )
        if not paths:
            return
        existing: list[str] = [
            self.files_list.item(i).text() for i in range(self.files_list.count())
        ]
        errors: list[str] = []
        for path in paths:
            rel, err = self.controller.import_wav_to_mod(path)
            if rel is None:
                errors.append(err)
                continue
            if rel not in existing:
                existing.append(rel)
                self.files_list.addItem(rel)
        self.controller.update_sound(
            name,
            tuple(existing),
            self.volume_slider.value() / 100.0,
            self.cooldown_spin.value(),
        )
        if errors:
            QMessageBox.warning(self, "Import Audio Warning", "\n".join(errors))
        self._sync_file_action_buttons()

    def _on_pick_existing_wav(self) -> None:
        name: Optional[str] = self._current_sound_name()
        if name is None:
            return
        current: set[str] = {
            self.files_list.item(i).text() for i in range(self.files_list.count())
        }
        available: list[str] = [
            rel
            for rel in self.controller.get_available_mod_wav_files()
            if rel not in current
        ]
        if not available:
            QMessageBox.information(
                self,
                "No Additional .wav Files",
                "No unattached .wav files were found inside this mod's sounds/ folder.",
            )
            return
        menu = QMenu(self)
        for rel in available:
            act: QAction = menu.addAction(rel)
            act.triggered.connect(lambda _c=False, r=rel: self._append_wav_to_current(r))
        menu.exec(self.pick_existing_btn.mapToGlobal(self.pick_existing_btn.rect().bottomLeft()))

    def _append_wav_to_current(self, rel: str) -> None:
        name: Optional[str] = self._current_sound_name()
        if name is None:
            return
        existing: list[str] = [
            self.files_list.item(i).text() for i in range(self.files_list.count())
        ]
        if rel not in existing:
            existing.append(rel)
            self.files_list.addItem(rel)
            self.controller.update_sound(
                name,
                tuple(existing),
                self.volume_slider.value() / 100.0,
                self.cooldown_spin.value(),
            )
            self._sync_file_action_buttons()

    def _on_remove_selected_file(self) -> None:
        name: Optional[str] = self._current_sound_name()
        row: int = self.files_list.currentRow()
        if name is None or row < 0:
            return
        self.files_list.takeItem(row)
        remaining: tuple[str, ...] = tuple(
            self.files_list.item(i).text() for i in range(self.files_list.count())
        )
        self.controller.update_sound(
            name,
            remaining,
            self.volume_slider.value() / 100.0,
            self.cooldown_spin.value(),
        )
        self._sync_file_action_buttons()

    def _on_preview_selected_sound(self) -> None:
        item: Optional[QListWidgetItem] = self.files_list.currentItem()
        if item is not None:
            self.controller.preview_sound(
                item.text(),
                volume=self.volume_slider.value() / 100.0,
            )
            return
        name: Optional[str] = self._current_sound_name()
        if name is not None:
            self.controller.preview_sound(name)

    def _on_open_sounds_folder(self) -> None:
        sounds_dir = self.controller.manager.current_mod_path / "sounds"
        sounds_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(sounds_dir.resolve())))

    def _on_event_mapping_changed(self, event_key: str, combo: QComboBox) -> None:
        sound_name = str(combo.currentData() or "")
        self.controller.set_sound_mapping(event_key, sound_name)
        btn: Optional[QPushButton] = self._system_play_btns.get(event_key)
        if btn is not None:
            btn.setEnabled(bool(sound_name))
        self._update_section_title()
        self._apply_event_filter()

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
        if event in _events_for_entity_type(self._active_entity_type):
            QMessageBox.information(
                self,
                "System Event Exists",
                f"'{event}' is already listed in the System Events grid above.",
            )
            return
        self.controller.set_sound_mapping(event, names[0])
        self._rebuild_custom_triggers_list()
        self._update_section_title()

    def _on_remove_custom_trigger(self, event_key: str) -> None:
        self.controller.remove_sound_mapping(event_key)
        self._rebuild_custom_triggers_list()
        self._update_section_title()
