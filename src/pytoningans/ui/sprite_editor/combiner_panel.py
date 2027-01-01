"""Multi-sheet combiner panel for SpriteEditorWindow."""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ...core.audio import AudioManager, SystemSound
from ...core.mod_manager.sprite_ops import (
    MAX_CELL_PADDING_PX,
    CellAlignment,
    CombineLayoutMode,
    CombineSheetResult,
    CombineSheetSpec,
    CombineSourceSheet,
    combine_sprite_sheets,
)
from ...utils import run_async_task
from ..settings_dialog.helpers import create_separator
from ..theme import PillGroupWidget, PillTone, UiIcon, apply_button_icon

type CurrentSheetProvider = Callable[[], Optional[tuple[QImage, int, int, str]]]


@dataclass(slots=True, kw_only=True)
class _SourceEntry:
    label: str
    image: QImage
    columns: int = 1
    rows: int = 1
    source_path: Optional[Path] = None


class SheetCombinerPanel(QWidget):
    """UI panel for queuing and combining multiple sprite sheets into one grid."""

    combine_applied = Signal(object)  # CombineSheetResult

    def __init__(
        self,
        current_sheet_provider: CurrentSheetProvider,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._current_sheet_provider = current_sheet_provider
        self._entries: list[_SourceEntry] = []
        self._syncing: bool = False
        self._combining: bool = False
        self._setup_ui()
        self._update_summary()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        intro = QLabel(
            "Queue multiple sprite sheets, adjust each source's grid, and combine "
            "them into a single uniform sprite sheet."
        )
        intro.setObjectName("HelperText")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        add_row = QHBoxLayout()
        add_row.setSpacing(6)
        self.add_current_btn = QPushButton("Add Current Sheet")
        apply_button_icon(self.add_current_btn, UiIcon.PLUS, size=13)
        self.add_current_btn.clicked.connect(self._on_add_current)
        add_row.addWidget(self.add_current_btn, stretch=1)

        self.add_files_btn = QPushButton("Add Image(s)...")
        apply_button_icon(self.add_files_btn, UiIcon.FILE_IMAGE, size=13)
        self.add_files_btn.clicked.connect(self._on_add_files)
        add_row.addWidget(self.add_files_btn, stretch=1)
        layout.addLayout(add_row)

        self.source_list = QListWidget()
        self.source_list.setIconSize(QSize(36, 36))
        self.source_list.setMinimumHeight(140)
        self.source_list.currentRowChanged.connect(self._on_selection_changed)
        layout.addWidget(self.source_list, stretch=1)

        order_row = QHBoxLayout()
        order_row.setSpacing(6)
        self.move_up_btn = QPushButton("Up")
        apply_button_icon(self.move_up_btn, UiIcon.ARROW_UP, size=12)
        self.move_up_btn.clicked.connect(lambda: self._move_selected(-1))
        order_row.addWidget(self.move_up_btn)

        self.move_down_btn = QPushButton("Down")
        apply_button_icon(self.move_down_btn, UiIcon.ARROW_DOWN, size=12)
        self.move_down_btn.clicked.connect(lambda: self._move_selected(1))
        order_row.addWidget(self.move_down_btn)

        self.remove_btn = QPushButton("Remove")
        apply_button_icon(self.remove_btn, UiIcon.TRASH, size=12)
        self.remove_btn.clicked.connect(self._on_remove_selected)
        order_row.addWidget(self.remove_btn)

        self.clear_btn = QPushButton("Clear")
        self.clear_btn.clicked.connect(self._on_clear_all)
        order_row.addWidget(self.clear_btn)
        layout.addLayout(order_row)

        src_grid_row = QHBoxLayout()
        src_grid_row.setSpacing(8)
        src_grid_lbl = QLabel("Selected Grid:")
        src_grid_row.addWidget(src_grid_lbl)
        self.src_cols_spin = QSpinBox()
        self.src_cols_spin.setRange(1, 256)
        self.src_cols_spin.setPrefix("Cols: ")
        self.src_cols_spin.valueChanged.connect(self._on_source_grid_changed)
        src_grid_row.addWidget(self.src_cols_spin, stretch=1)
        self.src_rows_spin = QSpinBox()
        self.src_rows_spin.setRange(1, 256)
        self.src_rows_spin.setPrefix("Rows: ")
        self.src_rows_spin.valueChanged.connect(self._on_source_grid_changed)
        src_grid_row.addWidget(self.src_rows_spin, stretch=1)
        layout.addLayout(src_grid_row)

        layout.addWidget(create_separator())

        out_header = QLabel("Output Settings:")
        out_header.setObjectName("SectionHeader")
        layout.addWidget(out_header)

        layout_row = QHBoxLayout()
        layout_lbl = QLabel("Layout:")
        self.layout_combo = QComboBox()
        self.layout_combo.addItem("Stack Rows (Vertical)", CombineLayoutMode.STACK_ROWS)
        self.layout_combo.addItem(
            "Append Strip (Horizontal)", CombineLayoutMode.APPEND_HORIZONTAL
        )
        self.layout_combo.addItem("Pack into Grid", CombineLayoutMode.PACK_GRID)
        self.layout_combo.currentIndexChanged.connect(self._on_output_setting_changed)
        layout_row.addWidget(layout_lbl)
        layout_row.addWidget(self.layout_combo, stretch=1)
        layout.addLayout(layout_row)

        pack_row = QHBoxLayout()
        pack_lbl = QLabel("Pack Columns:")
        self.pack_cols_spin = QSpinBox()
        self.pack_cols_spin.setRange(1, 256)
        self.pack_cols_spin.setValue(4)
        self.pack_cols_spin.valueChanged.connect(self._on_output_setting_changed)
        pack_row.addWidget(pack_lbl)
        pack_row.addWidget(self.pack_cols_spin, stretch=1)
        layout.addLayout(pack_row)

        align_row = QHBoxLayout()
        align_lbl = QLabel("Alignment:")
        self.align_combo = QComboBox()
        self.align_combo.addItem("Bottom Center", CellAlignment.BOTTOM_CENTER)
        self.align_combo.addItem("Center", CellAlignment.CENTER)
        self.align_combo.addItem("Top Left", CellAlignment.TOP_LEFT)
        self.align_combo.currentIndexChanged.connect(self._on_output_setting_changed)
        align_row.addWidget(align_lbl)
        align_row.addWidget(self.align_combo, stretch=1)
        layout.addLayout(align_row)

        pad_row = QHBoxLayout()
        pad_lbl = QLabel("Cell Padding:")
        self.padding_spin = QSpinBox()
        self.padding_spin.setRange(0, MAX_CELL_PADDING_PX)
        self.padding_spin.setSuffix(" px")
        self.padding_spin.valueChanged.connect(self._on_output_setting_changed)
        pad_row.addWidget(pad_lbl)
        pad_row.addWidget(self.padding_spin, stretch=1)
        layout.addLayout(pad_row)

        override_row = QHBoxLayout()
        override_lbl = QLabel("Cell Size:")
        self.cell_w_spin = QSpinBox()
        self.cell_w_spin.setRange(0, 4096)
        self.cell_w_spin.setSpecialValueText("Auto Width")
        self.cell_w_spin.setSuffix(" px")
        self.cell_w_spin.valueChanged.connect(self._on_output_setting_changed)
        self.cell_h_spin = QSpinBox()
        self.cell_h_spin.setRange(0, 4096)
        self.cell_h_spin.setSpecialValueText("Auto Height")
        self.cell_h_spin.setSuffix(" px")
        self.cell_h_spin.valueChanged.connect(self._on_output_setting_changed)
        override_row.addWidget(override_lbl)
        override_row.addWidget(self.cell_w_spin, stretch=1)
        override_row.addWidget(self.cell_h_spin, stretch=1)
        layout.addLayout(override_row)

        form_labels: tuple[QLabel, ...] = (
            src_grid_lbl,
            layout_lbl,
            pack_lbl,
            align_lbl,
            pad_lbl,
            override_lbl,
        )
        max_w: int = max(lbl.sizeHint().width() for lbl in form_labels) + 12
        for lbl in form_labels:
            lbl.setFixedWidth(max_w)

        self.summary_label = QLabel("")
        self.summary_label.setObjectName("HelperText")
        self.summary_label.setWordWrap(True)
        layout.addWidget(self.summary_label)

        self.summary_pills = PillGroupWidget(self, h_spacing=5, v_spacing=3)
        layout.addWidget(self.summary_pills)

        self.combine_btn = QPushButton("Combine into Workspace")
        self.combine_btn.setObjectName("SuccessBtn")
        self.combine_btn.setMinimumHeight(34)
        self.combine_btn.clicked.connect(self._on_combine_clicked)
        layout.addWidget(self.combine_btn)

        self._sync_controls_enabled()

    def _format_entry_text(self, entry: _SourceEntry) -> str:
        cw: int = max(1, entry.image.width() // max(1, entry.columns))
        ch: int = max(1, entry.image.height() // max(1, entry.rows))
        return (
            f"{entry.label}\n"
            f"{entry.image.width()}x{entry.image.height()} px  |  "
            f"{entry.columns}x{entry.rows} grid ({cw}x{ch} tile)"
        )

    def _make_item_icon(self, image: QImage) -> QIcon:
        thumb: QImage = image.scaled(
            36, 36,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.FastTransformation,
        )
        return QIcon(QPixmap.fromImage(thumb))

    def _append_entry(self, entry: _SourceEntry) -> None:
        self._entries.append(entry)
        item = QListWidgetItem(
            self._make_item_icon(entry.image), self._format_entry_text(entry)
        )
        self.source_list.addItem(item)
        self.source_list.setCurrentRow(len(self._entries) - 1)
        self._sync_controls_enabled()
        self._update_summary()

    def _on_add_current(self) -> None:
        current = self._current_sheet_provider()
        if current is None:
            QMessageBox.information(
                self, "No Active Sheet", "Load or import a sprite sheet first."
            )
            return
        img, cols, rows, label = current
        self._append_entry(
            _SourceEntry(label=label, image=img.copy(), columns=cols, rows=rows)
        )
        AudioManager.get().play_ui_action(SystemSound.ACTION_CREATE)

    def _on_add_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Select Sprite Sheets to Combine",
            "",
            "Images (*.png *.webp *.jpg *.jpeg *.bmp)",
        )
        if not files:
            return
        added_any: bool = False
        for raw_path in files:
            path = Path(raw_path)
            img = QImage(str(path))
            if img.isNull():
                continue
            self._append_entry(
                _SourceEntry(
                    label=path.stem,
                    image=img,
                    columns=1,
                    rows=1,
                    source_path=path,
                )
            )
            added_any = True
        if added_any:
            AudioManager.get().play_ui_action(SystemSound.ACTION_CREATE)

    def _on_selection_changed(self, row: int) -> None:
        self._syncing = True
        if 0 <= row < len(self._entries):
            entry = self._entries[row]
            self.src_cols_spin.setValue(entry.columns)
            self.src_rows_spin.setValue(entry.rows)
        self._syncing = False
        self._sync_controls_enabled()

    def _on_source_grid_changed(self) -> None:
        if self._syncing:
            return
        row: int = self.source_list.currentRow()
        if not (0 <= row < len(self._entries)):
            return
        entry = self._entries[row]
        entry.columns = self.src_cols_spin.value()
        entry.rows = self.src_rows_spin.value()
        item = self.source_list.item(row)
        if item is not None:
            item.setText(self._format_entry_text(entry))
        self._update_summary()

    def _move_selected(self, delta: int) -> None:
        row: int = self.source_list.currentRow()
        target: int = row + delta
        if not (0 <= row < len(self._entries)) or not (0 <= target < len(self._entries)):
            return
        self._entries[row], self._entries[target] = (
            self._entries[target], self._entries[row]
        )
        item: QListWidgetItem = self.source_list.takeItem(row)
        if item is not None:
            self.source_list.insertItem(target, item)
        self.source_list.setCurrentRow(target)
        self._update_summary()

    def _on_remove_selected(self) -> None:
        row: int = self.source_list.currentRow()
        if not (0 <= row < len(self._entries)):
            return
        self._entries.pop(row)
        self.source_list.takeItem(row)
        self._sync_controls_enabled()
        self._update_summary()
        AudioManager.get().play_ui_action(SystemSound.ACTION_DELETE)

    def _on_clear_all(self) -> None:
        if not self._entries:
            return
        self._entries.clear()
        self.source_list.clear()
        self._sync_controls_enabled()
        self._update_summary()
        AudioManager.get().play_ui_action(SystemSound.ACTION_DELETE)

    def _on_output_setting_changed(self) -> None:
        self._sync_controls_enabled()
        self._update_summary()

    def _sync_controls_enabled(self) -> None:
        row: int = self.source_list.currentRow()
        has_sel: bool = 0 <= row < len(self._entries)
        has_any: bool = bool(self._entries)
        self.move_up_btn.setEnabled(has_sel and row > 0)
        self.move_down_btn.setEnabled(has_sel and row < len(self._entries) - 1)
        self.remove_btn.setEnabled(has_sel)
        self.clear_btn.setEnabled(has_any)
        self.src_cols_spin.setEnabled(has_sel)
        self.src_rows_spin.setEnabled(has_sel)
        self.pack_cols_spin.setEnabled(
            self.layout_combo.currentData() == CombineLayoutMode.PACK_GRID
        )
        self.combine_btn.setEnabled(has_any)

    def _update_summary(self) -> None:
        if not self._entries:
            self.summary_pills.clear()
            self.summary_label.setText(
                "Add one or more sheets to preview output dimensions."
            )
            self.summary_label.show()
            return
        pad: int = self.padding_spin.value()
        max_cw: int = max(max(1, e.image.width() // e.columns) for e in self._entries)
        max_ch: int = max(max(1, e.image.height() // e.rows) for e in self._entries)
        cell_w: int = self.cell_w_spin.value() or (max_cw + 2 * pad)
        cell_h: int = self.cell_h_spin.value() or (max_ch + 2 * pad)

        mode: str | CombineLayoutMode = self.layout_combo.currentData()
        if mode == CombineLayoutMode.STACK_ROWS:
            out_cols: int = max(e.columns for e in self._entries)
            out_rows: int = sum(e.rows for e in self._entries)
        elif mode == CombineLayoutMode.APPEND_HORIZONTAL:
            out_cols = sum(e.columns for e in self._entries)
            out_rows = max(e.rows for e in self._entries)
        else:
            total: int = sum(e.columns * e.rows for e in self._entries)
            out_cols = max(1, min(self.pack_cols_spin.value(), total))
            out_rows = math.ceil(total / out_cols)

        self.summary_label.hide()
        self.summary_pills.set_pills([
            (f"Output: {out_cols * cell_w} x {out_rows * cell_h} px", PillTone.INFO),
            (f"Grid: {out_cols} x {out_rows}", PillTone.NEUTRAL),
            (f"Tile: {cell_w} x {cell_h} px", PillTone.MUTED),
        ])

    def _on_combine_clicked(self) -> None:
        if not self._entries or self._combining:
            return
        sources: tuple[CombineSourceSheet, ...] = tuple(
            CombineSourceSheet(
                label=e.label,
                image=e.image.copy(),
                columns=e.columns,
                rows=e.rows,
                source_path=e.source_path,
            )
            for e in self._entries
        )
        spec = CombineSheetSpec(
            sources=sources,
            layout_mode=self.layout_combo.currentData() or CombineLayoutMode.STACK_ROWS,
            alignment=self.align_combo.currentData() or CellAlignment.BOTTOM_CENTER,
            target_columns=self.pack_cols_spin.value(),
            padding_px=self.padding_spin.value(),
            cell_width=self.cell_w_spin.value(),
            cell_height=self.cell_h_spin.value(),
        )
        self._combining = True
        orig_text: str = self.combine_btn.text()
        self.combine_btn.setEnabled(False)
        self.combine_btn.setText("Combining...")

        def _on_success(result: CombineSheetResult) -> None:
            if not result.success:
                QMessageBox.warning(self, "Combine Failed", result.error)
                return
            self.combine_applied.emit(result)

        def _on_error(exc: Exception) -> None:
            QMessageBox.warning(
                self, "Combine Failed", f"Failed to combine sprite sheets: {exc}"
            )

        def _on_finished() -> None:
            self._combining = False
            self.combine_btn.setText(orig_text)
            self._sync_controls_enabled()

        run_async_task(
            lambda: combine_sprite_sheets(spec),
            on_success=_on_success,
            on_error=_on_error,
            on_finished=_on_finished,
            guard=self,
        )
