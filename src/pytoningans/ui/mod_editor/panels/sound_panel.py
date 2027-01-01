"""Collapsible Sound Effects panel (Sound Configs + Event/Trigger Mappings)."""
from __future__ import annotations

import random
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
)

from ....core.audio import AudioManager, SystemSound
from ....core.constants import EntityType
from ...hints import HintButton, HintSpec
from ...theme import UiIcon, apply_button_icon
from ..components import CollapsibleSection
from .audio_preview_bar import AudioPreviewBar, AudioPreviewRequest
from .base_panel import BasePanel
from .sound_mapping_group import SoundMappingGroup

if TYPE_CHECKING:
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QWidget
    from ..controller import ModEditorController
    from ....core.audio.models import ModSoundBinding

_ROLE_REL_PATH: int = int(Qt.ItemDataRole.UserRole)
_ROLE_WEIGHT: int = int(Qt.ItemDataRole.UserRole) + 1


class SoundPanel(BasePanel):
    """Optional collapsible panel for declaring mod sounds and mapping them to events."""

    def __init__(
        self, controller: ModEditorController, parent: Optional[QWidget] = None
    ) -> None:
        super().__init__(controller, parent=parent)
        self._is_loading: bool = False
        self._active_entity_type: str = EntityType.ENTITY
        self._setup_ui()

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.section = CollapsibleSection("Sound Effects", checked=False, parent=self)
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

        self.stop_all_btn = QPushButton("Stop All")
        self.stop_all_btn.setToolTip(
            "Stop preview playback and all currently playing mod/app sounds"
        )
        apply_button_icon(self.stop_all_btn, UiIcon.STOP, size=10)
        self.stop_all_btn.clicked.connect(self._on_stop_all_clicked)
        selector_row.addWidget(self.stop_all_btn)

        self.sound_hint_btn = HintButton(
            HintSpec(
                title="Sound Effects and Mapping",
                summary=(
                    "Declare reusable sound configs first, then map them to built-in "
                    "hooks (spawn, click, drag, attack, hurt) or custom triggers."
                ),
                tips=(
                    "Use .wav for lowest-latency SFX; .ogg, .mp3, and .flac are great for looping music.",
                    "Assign higher weights to make specific files play more often in a pool.",
                    "Toggle Overlap to allow repeated triggers to layer instead of restarting.",
                ),
                category="Audio",
                help_topic="builtin:mod_editor",
            )
        )
        selector_row.addWidget(self.sound_hint_btn)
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
        self.files_list.currentRowChanged.connect(self._on_selected_file_changed)
        configs_layout.addWidget(self.files_list)

        self.preview_bar = AudioPreviewBar(
            self, on_play_requested=self._resolve_preview_request
        )
        configs_layout.addWidget(self.preview_bar)

        file_btn_row = QHBoxLayout()
        file_btn_row.setSpacing(6)
        self.import_wav_btn = QPushButton("Import Audio...")
        self.import_wav_btn.setToolTip(
            "Select audio file(s) (.wav, .ogg, .mp3, .flac); external files are copied into <mod>/sounds/"
        )
        apply_button_icon(self.import_wav_btn, UiIcon.PLUS, size=11)
        self.import_wav_btn.clicked.connect(self._on_import_wav)
        file_btn_row.addWidget(self.import_wav_btn)

        self.pick_existing_btn = QPushButton("Pick Existing...")
        self.pick_existing_btn.setToolTip(
            "Attach an audio file already inside <mod>/sounds/"
        )
        self.pick_existing_btn.clicked.connect(self._on_pick_existing_wav)
        file_btn_row.addWidget(self.pick_existing_btn)

        self.remove_file_btn = QPushButton("Remove")
        apply_button_icon(self.remove_file_btn, UiIcon.TRASH, size=11)
        self.remove_file_btn.clicked.connect(self._on_remove_selected_file)
        file_btn_row.addWidget(self.remove_file_btn)
        file_btn_row.addStretch()
        configs_layout.addLayout(file_btn_row)

        weight_row = QHBoxLayout()
        weight_row.setSpacing(8)
        weight_lbl = QLabel("Weight:")
        self.weight_spin = QDoubleSpinBox()
        self.weight_spin.setRange(0.01, 10_000.0)
        self.weight_spin.setSingleStep(1.0)
        self.weight_spin.setDecimals(2)
        self.weight_spin.setValue(1.0)
        self.weight_spin.setToolTip(
            "Relative random selection weight when multiple audio files are attached "
            "(e.g. 1 vs 100 = ~1% vs ~99% chance)."
        )
        self.weight_spin.valueChanged.connect(self._on_selected_weight_changed)
        weight_row.addWidget(weight_lbl)
        weight_row.addWidget(self.weight_spin)

        self.weight_chance_lbl = QLabel("Add 2+ files to use random weights")
        self.weight_chance_lbl.setObjectName("HelperText")
        weight_row.addWidget(self.weight_chance_lbl, stretch=1)
        configs_layout.addLayout(weight_row)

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

        speed_row = QHBoxLayout()
        speed_row.setSpacing(8)
        speed_lbl = QLabel("Speed:")
        self.speed_spin = QDoubleSpinBox()
        self.speed_spin.setRange(0.25, 2.50)
        self.speed_spin.setSingleStep(0.05)
        self.speed_spin.setDecimals(2)
        self.speed_spin.setSuffix("x")
        self.speed_spin.setValue(1.00)
        self.speed_spin.setToolTip(
            "Base playback speed / pitch multiplier (0.25x to 2.50x)"
        )
        self.speed_spin.valueChanged.connect(self._on_tuning_changed)

        var_lbl = QLabel("Random ±:")
        self.speed_var_spin = QDoubleSpinBox()
        self.speed_var_spin.setRange(0.00, 0.50)
        self.speed_var_spin.setSingleStep(0.05)
        self.speed_var_spin.setDecimals(2)
        self.speed_var_spin.setSuffix("x")
        self.speed_var_spin.setValue(0.00)
        self.speed_var_spin.setToolTip(
            "Adds random ± speed/pitch variety each time this sound plays"
        )
        self.speed_var_spin.valueChanged.connect(self._on_tuning_changed)

        speed_row.addWidget(speed_lbl)
        speed_row.addWidget(self.speed_spin)
        speed_row.addSpacing(8)
        speed_row.addWidget(var_lbl)
        speed_row.addWidget(self.speed_var_spin)
        speed_row.addStretch()
        configs_layout.addLayout(speed_row)

        flags_row = QHBoxLayout()
        flags_row.setSpacing(12)
        self.loop_cb = QCheckBox("Loop Audio (Music / Ambient)")
        self.loop_cb.setToolTip("Continuously loops playback until stopped.")
        self.loop_cb.toggled.connect(self._on_tuning_changed)
        flags_row.addWidget(self.loop_cb)

        self.overlap_cb = QCheckBox("Allow Overlapping Playback")
        self.overlap_cb.setChecked(True)
        self.overlap_cb.setToolTip(
            "When unchecked, triggering this sound again restarts it instead of overlapping."
        )
        self.overlap_cb.toggled.connect(self._on_tuning_changed)
        flags_row.addWidget(self.overlap_cb)
        flags_row.addStretch()
        configs_layout.addLayout(flags_row)

        configs_hint = QLabel(
            "Tip: .wav gives the lowest latency for short SFX; .ogg or .mp3 is best "
            "for longer looping music to keep mod sizes small. Add multiple files with "
            "custom weights for rare variants. Trigger in Python via entity.play_sound('<name>')."
        )
        configs_hint.setObjectName("HelperText")
        configs_hint.setWordWrap(True)
        configs_layout.addWidget(configs_hint)
        self.section.content_layout.addWidget(configs_group)

        # --- Group 2: State / Event -> Sound Mapping ---
        self.mapping_group = SoundMappingGroup(self.controller, self)
        self.mapping_group.mappings_changed.connect(self._update_section_title)
        self.section.content_layout.addWidget(self.mapping_group)

        self._sync_config_controls_enabled()

    def _current_sound_name(self) -> Optional[str]:
        data: str = self.sound_combo.currentData()
        return data if data else None

    def _iter_file_entries(self) -> list[tuple[str, float]]:
        entries: list[tuple[str, float]] = []
        for idx in range(self.files_list.count()):
            item: Optional[QListWidgetItem] = self.files_list.item(idx)
            if item is None:
                continue
            rel: str = str(item.data(_ROLE_REL_PATH) or item.text())
            raw_w = item.data(_ROLE_WEIGHT)
            weight: float = float(raw_w) if raw_w is not None else 1.0
            entries.append((rel, weight))
        return entries

    def _append_file_item(self, rel_path: str, weight: float = 1.0) -> QListWidgetItem:
        item = QListWidgetItem(rel_path)
        item.setData(_ROLE_REL_PATH, rel_path)
        item.setData(_ROLE_WEIGHT, max(0.01, min(10_000.0, float(weight))))
        self.files_list.addItem(item)
        return item

    def _refresh_file_item_labels(self) -> None:
        entries = self._iter_file_entries()
        count: int = len(entries)
        total_w: float = sum(w for _, w in entries) or 1.0
        for idx, (rel, weight) in enumerate(entries):
            item: Optional[QListWidgetItem] = self.files_list.item(idx)
            if item is None:
                continue
            if count > 1:
                pct: float = (weight / total_w) * 100.0
                w_disp: str = f"{weight:g}"
                item.setText(f"{rel}   (w: {w_disp} • {pct:.1f}%)")
            else:
                item.setText(rel)

        cur_row: int = self.files_list.currentRow()
        if count <= 1:
            self.weight_chance_lbl.setText("Add 2+ files to use random weights")
        elif 0 <= cur_row < count:
            cur_w: float = entries[cur_row][1]
            self.weight_chance_lbl.setText(
                f"Selection chance: {(cur_w / total_w) * 100.0:.1f}%"
            )
        else:
            self.weight_chance_lbl.setText("Select a file to edit its weight")

    def _update_section_title(self) -> None:
        sounds: dict[str, ModSoundBinding] = self.controller.get_sounds()
        total_mapped, _ = self.mapping_group.mapping_summary_counts(
            self._active_entity_type
        )
        self.section.set_title(
            f"Sound Effects ({len(sounds)} sounds, {total_mapped} mapped)"
        )

    def _sync_config_controls_enabled(self) -> None:
        has_sound: bool = self._current_sound_name() is not None
        for widget in (
            self.rename_sound_btn,
            self.delete_sound_btn,
            self.files_list,
            self.import_wav_btn,
            self.pick_existing_btn,
            self.volume_slider,
            self.cooldown_spin,
            self.speed_spin,
            self.speed_var_spin,
            self.loop_cb,
            self.overlap_cb,
        ):
            widget.setEnabled(has_sound)
        self._sync_file_action_buttons()

    def _sync_file_action_buttons(self) -> None:
        has_sound: bool = self._current_sound_name() is not None
        has_any_file: bool = has_sound and self.files_list.count() > 0
        has_selected_file: bool = has_sound and self.files_list.currentRow() >= 0
        self.remove_file_btn.setEnabled(has_selected_file)
        self.weight_spin.setEnabled(has_selected_file and self.files_list.count() > 1)
        if not has_any_file:
            self.preview_bar.load_track(None)
        else:
            self.preview_bar.set_track_enabled(True)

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
                eff_weights: tuple[float, ...] = binding.effective_weights()
                for idx, rel in enumerate(binding.files):
                    self._append_file_item(rel, eff_weights[idx])
                pct: int = round(binding.volume * 100)
                self.volume_slider.setValue(pct)
                self.volume_val_lbl.setText(f"{pct}%")
                self.cooldown_spin.setValue(binding.cooldown_ms)
                self.speed_spin.setValue(binding.playback_rate)
                self.speed_var_spin.setValue(binding.playback_rate_variance)
                self.loop_cb.setChecked(binding.loop)
                self.overlap_cb.setChecked(binding.allow_overlap)
        else:
            self.volume_slider.setValue(100)
            self.volume_val_lbl.setText("100%")
            self.cooldown_spin.setValue(45)
            self.speed_spin.setValue(1.00)
            self.speed_var_spin.setValue(0.00)
            self.loop_cb.setChecked(False)
            self.overlap_cb.setChecked(True)
        if self.files_list.count() > 0:
            self.files_list.setCurrentRow(0)
            cur_item: Optional[QListWidgetItem] = self.files_list.item(0)
            cur_w = cur_item.data(_ROLE_WEIGHT) if cur_item is not None else 1.0
            self.weight_spin.setValue(float(cur_w) if cur_w is not None else 1.0)
        else:
            self.weight_spin.setValue(1.0)
        self._refresh_file_item_labels()
        self._is_loading = False
        self._sync_config_controls_enabled()
        self._load_current_into_preview_bar(autoplay=False)

    def _refresh_all(self, *, select_name: Optional[str] = None) -> None:
        self._populate_sound_combo(select_name=select_name)
        self.mapping_group.refresh(self._active_entity_type)
        self._update_section_title()

    def load_data(self) -> None:
        """Loads sound configs and event mappings for the active mod."""
        self.preview_bar.stop()
        self._active_entity_type = self.controller.manager.entity_type
        self._refresh_all()

    def _on_stop_all_clicked(self) -> None:
        self.preview_bar.stop()
        AudioManager.get().stop_all()

    def _on_selected_file_changed(self, row: int) -> None:
        self._sync_file_action_buttons()
        if row >= 0:
            item: Optional[QListWidgetItem] = self.files_list.item(row)
            if item is not None:
                prev_loading: bool = self._is_loading
                self._is_loading = True
                raw_w = item.data(_ROLE_WEIGHT)
                self.weight_spin.setValue(float(raw_w) if raw_w is not None else 1.0)
                self._is_loading = prev_loading
        self._refresh_file_item_labels()
        if not self._is_loading:
            self._load_current_into_preview_bar(autoplay=False)

    def _on_selected_weight_changed(self, value: float) -> None:
        if self._is_loading:
            return
        row: int = self.files_list.currentRow()
        item: Optional[QListWidgetItem] = self.files_list.item(row) if row >= 0 else None
        if item is None:
            return
        item.setData(_ROLE_WEIGHT, max(0.01, min(10_000.0, round(float(value), 2))))
        self._refresh_file_item_labels()
        name: Optional[str] = self._current_sound_name()
        if name is not None:
            self._persist_current_sound(name)

    def _resolve_preview_request(self) -> Optional[AudioPreviewRequest]:
        item: Optional[QListWidgetItem] = self.files_list.currentItem()
        target: Optional[str] = (
            str(item.data(_ROLE_REL_PATH) or item.text())
            if item is not None
            else self._current_sound_name()
        )
        if not target:
            return None
        path: Optional[Path] = self.controller.resolve_sound_preview_path(target)
        if path is None:
            return None
        base_rate: float = self.speed_spin.value()
        var: float = self.speed_var_spin.value()
        rate: float = (
            max(0.25, min(2.5, base_rate + random.uniform(-var, var)))
            if var > 0.0
            else base_rate
        )
        return AudioPreviewRequest(
            path=path,
            volume=self.volume_slider.value() / 100.0,
            loop=self.loop_cb.isChecked(),
            playback_rate=rate,
        )

    def _load_current_into_preview_bar(self, *, autoplay: bool = False) -> None:
        req: Optional[AudioPreviewRequest] = self._resolve_preview_request()
        if req is None:
            self.preview_bar.load_track(None)
            return
        self.preview_bar.load_track(
            req.path,
            volume=req.volume,
            loop=req.loop,
            playback_rate=req.playback_rate,
            autoplay=autoplay,
        )

    def _persist_current_sound(self, name: str) -> None:
        entries: list[tuple[str, float]] = self._iter_file_entries()
        files: tuple[str, ...] = tuple(rel for rel, _ in entries)
        weights: tuple[float, ...] = tuple(w for _, w in entries)
        self.controller.update_sound(
            name,
            files,
            self.volume_slider.value() / 100.0,
            self.cooldown_spin.value(),
            loop=self.loop_cb.isChecked(),
            allow_overlap=self.overlap_cb.isChecked(),
            playback_rate=self.speed_spin.value(),
            playback_rate_variance=self.speed_var_spin.value(),
            weights=weights,
        )

    def _on_selected_sound_changed(self, _idx: int) -> None:
        if self._is_loading:
            return
        self._load_selected_sound_details()

    def _on_tuning_changed(self) -> None:
        pct: int = self.volume_slider.value()
        self.volume_val_lbl.setText(f"{pct}%")
        if self._is_loading:
            return
        self.preview_bar.set_live_params(
            volume=pct / 100.0,
            loop=self.loop_cb.isChecked(),
            playback_rate=self.speed_spin.value(),
        )
        name: Optional[str] = self._current_sound_name()
        if name is not None:
            self._persist_current_sound(name)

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
                self,
                "New Sound Config",
                f"Sound '{clean}' already exists or is invalid.",
            )
            return
        AudioManager.get().play_ui_action(SystemSound.ACTION_CREATE)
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
        AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)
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
        AudioManager.get().play_ui_action(SystemSound.ACTION_DELETE)
        self._refresh_all()

    def _on_import_wav(self) -> None:
        name: Optional[str] = self._current_sound_name()
        if name is None:
            return
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Import Audio File(s)",
            "",
            "Audio Files (*.wav *.ogg *.mp3 *.flac);;All Files (*)",
        )
        if not paths:
            return
        existing: set[str] = {rel for rel, _ in self._iter_file_entries()}
        errors: list[str] = []
        for path in paths:
            rel, err = self.controller.import_audio_to_mod(path)
            if rel is None:
                errors.append(err)
                continue
            if rel not in existing:
                existing.add(rel)
                self._append_file_item(rel, 1.0)
        self._persist_current_sound(name)
        if errors:
            QMessageBox.warning(self, "Import Audio Warning", "\n".join(errors))
        self._refresh_file_item_labels()
        self._sync_file_action_buttons()
        self._load_current_into_preview_bar(autoplay=False)

    def _on_pick_existing_wav(self) -> None:
        name: Optional[str] = self._current_sound_name()
        if name is None:
            return
        current: set[str] = {rel for rel, _ in self._iter_file_entries()}
        available: list[str] = [
            rel
            for rel in self.controller.get_available_mod_audio_files()
            if rel not in current
        ]
        if not available:
            QMessageBox.information(
                self,
                "No Additional Audio Files",
                "No unattached audio files (.wav, .ogg, .mp3, .flac) were found inside this mod's sounds/ folder.",
            )
            return
        menu = QMenu(self)
        for rel in available:
            act: QAction = menu.addAction(rel)
            act.triggered.connect(lambda _c=False, r=rel: self._append_wav_to_current(r))
        menu.exec(
            self.pick_existing_btn.mapToGlobal(self.pick_existing_btn.rect().bottomLeft())
        )

    def _append_wav_to_current(self, rel: str) -> None:
        name: Optional[str] = self._current_sound_name()
        if name is None:
            return
        existing: set[str] = {r for r, _ in self._iter_file_entries()}
        if rel not in existing:
            self._append_file_item(rel, 1.0)
            self._persist_current_sound(name)
            self._refresh_file_item_labels()
            self._sync_file_action_buttons()
            self._load_current_into_preview_bar(autoplay=False)

    def _on_remove_selected_file(self) -> None:
        name: Optional[str] = self._current_sound_name()
        row: int = self.files_list.currentRow()
        if name is None or row < 0:
            return
        self.files_list.takeItem(row)
        self._persist_current_sound(name)
        self._refresh_file_item_labels()
        self._sync_file_action_buttons()
        self._load_current_into_preview_bar(autoplay=False)

    def _on_open_sounds_folder(self) -> None:
        sounds_dir = self.controller.manager.current_mod_path / "sounds"
        sounds_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(sounds_dir.resolve())))
