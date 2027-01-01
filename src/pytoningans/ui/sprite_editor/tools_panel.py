"""Sheet-level transformation tools panel for SpriteEditorWindow."""
from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ...core.mod_manager.sprite_ops import (
    MAX_CELL_PADDING_PX,
    MAX_SPRITE_SHEET_DIM,
    CellAlignment,
    SheetTransformResult,
    pad_or_crop_cells,
    scale_sheet_image,
    transform_sheet_cells,
    trim_and_normalize_cells,
)
from ...utils import run_async_task
from ..hints import HintSpec, create_section_header_with_hint
from ..settings_dialog.helpers import create_separator

type SheetStateProvider = Callable[[], Optional[tuple[object, int, int]]]


class SheetToolsPanel(QWidget):
    """Controls for grid overlay, resizing, auto-trim, cell canvas, and flipping."""

    grid_changed = Signal(int, int)
    grid_overlay_toggled = Signal(bool, bool)
    image_transformed = Signal(object, str)  # QImage, undo label
    bake_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._sheet_w: int = 0
        self._sheet_h: int = 0
        self._cols: int = 1
        self._rows: int = 1
        self._syncing: bool = False
        self._transform_gen: int = 0
        self._transform_busy: bool = False
        self._image_getter: Optional[Callable[[], object]] = None
        self._setup_ui()

    def set_image_getter(self, getter: Callable[[], object]) -> None:
        self._image_getter = getter

    def sync_state(self, width: int, height: int, cols: int, rows: int) -> None:
        """Syncs spinboxes with the active canvas image and grid without firing signals."""
        self._transform_gen += 1
        self._syncing = True
        self._sheet_w = max(0, int(width))
        self._sheet_h = max(0, int(height))
        self._cols = max(1, int(cols))
        self._rows = max(1, int(rows))

        self.cols_spin.setValue(self._cols)
        self.rows_spin.setValue(self._rows)
        if self._sheet_w > 0 and self._sheet_h > 0:
            self.resize_w_spin.setValue(self._sheet_w)
            self.resize_h_spin.setValue(self._sheet_h)
            self.scale_spin.setValue(100.0)
            self.cell_w_spin.setValue(max(1, self._sheet_w // self._cols))
            self.cell_h_spin.setValue(max(1, self._sheet_h // self._rows))
        self._syncing = False
        self._update_resize_info()

    def set_bake_visible(self, visible: bool) -> None:
        self.bake_btn.setVisible(visible)

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        # Grid & Overlay
        layout.addWidget(
            create_section_header_with_hint(
                "Grid and Overlay:",
                HintSpec(
                    title="Sprite Sheet Grid and Transforms",
                    summary=(
                        "Adjust slice columns/rows, resize sheets with crisp "
                        "Nearest-Neighbor scaling, auto-trim empty borders, "
                        "or bake crop/stride settings directly into the PNG."
                    ),
                    tips=(
                        "Use Nearest-Neighbor for pixel art to avoid blurry edges.",
                        "All sheet transforms support full Undo/Redo before saving.",
                    ),
                    shortcuts=("{key:sprite.undo}", "{key:sprite.redo}"),
                    category="Sprite Editor",
                    help_topic="builtin:mod_editor",
                ),
            )
        )

        grid_row = QHBoxLayout()
        grid_row.setSpacing(8)
        self.cols_spin = QSpinBox()
        self.cols_spin.setRange(1, 256)
        self.cols_spin.setPrefix("Cols: ")
        self.cols_spin.valueChanged.connect(self._on_grid_spin_changed)
        grid_row.addWidget(self.cols_spin, stretch=1)

        self.rows_spin = QSpinBox()
        self.rows_spin.setRange(1, 256)
        self.rows_spin.setPrefix("Rows: ")
        self.rows_spin.valueChanged.connect(self._on_grid_spin_changed)
        grid_row.addWidget(self.rows_spin, stretch=1)
        layout.addLayout(grid_row)

        overlay_row = QHBoxLayout()
        self.show_grid_cb = QCheckBox("Show Grid Lines")
        self.show_grid_cb.setChecked(True)
        self.show_grid_cb.toggled.connect(self._on_overlay_toggled)
        overlay_row.addWidget(self.show_grid_cb)

        self.show_labels_cb = QCheckBox("Show Cell Labels (R:C)")
        self.show_labels_cb.setChecked(False)
        self.show_labels_cb.toggled.connect(self._on_overlay_toggled)
        overlay_row.addWidget(self.show_labels_cb)
        layout.addLayout(overlay_row)

        layout.addWidget(create_separator())

        # Resize Sheet
        resize_header = QLabel("Resize Sheet:")
        resize_header.setObjectName("SectionHeader")
        layout.addWidget(resize_header)

        self.scale_spin = QDoubleSpinBox()
        self.scale_spin.setRange(10.0, 1000.0)
        self.scale_spin.setSingleStep(10.0)
        self.scale_spin.setDecimals(1)
        self.scale_spin.setSuffix("%")
        self.scale_spin.setValue(100.0)
        self.scale_spin.setMinimumWidth(84)
        self.scale_spin.valueChanged.connect(self._on_scale_changed)
        layout.addWidget(self.scale_spin)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)
        for pct in (50, 200, 300, 400):
            btn = QPushButton(f"{pct}%")
            btn.setObjectName("RowBtn")
            btn.clicked.connect(
                lambda _c=False, p=float(pct): self.scale_spin.setValue(p)
            )
            preset_row.addWidget(btn, stretch=1)
        layout.addLayout(preset_row)

        dim_row = QHBoxLayout()
        dim_row.setSpacing(6)
        self.resize_w_spin = QSpinBox()
        self.resize_w_spin.setRange(1, MAX_SPRITE_SHEET_DIM)
        self.resize_w_spin.setPrefix("Width: ")
        self.resize_w_spin.setSuffix(" px")
        self.resize_w_spin.valueChanged.connect(self._on_resize_w_changed)
        dim_row.addWidget(self.resize_w_spin, stretch=1)

        self.resize_h_spin = QSpinBox()
        self.resize_h_spin.setRange(1, MAX_SPRITE_SHEET_DIM)
        self.resize_h_spin.setPrefix("Height: ")
        self.resize_h_spin.setSuffix(" px")
        self.resize_h_spin.valueChanged.connect(self._on_resize_h_changed)
        dim_row.addWidget(self.resize_h_spin, stretch=1)
        layout.addLayout(dim_row)

        self.aspect_lock_cb = QCheckBox("Lock Aspect Ratio")
        self.aspect_lock_cb.setChecked(True)
        layout.addWidget(self.aspect_lock_cb)

        self.resample_combo = QComboBox()
        self.resample_combo.addItem("Nearest-Neighbor (Crisp Pixel Art)", False)
        self.resample_combo.addItem("Smooth (Anti-aliased)", True)
        layout.addWidget(self.resample_combo)

        self.resize_info_lbl = QLabel("")
        self.resize_info_lbl.setObjectName("HelperText")
        self.resize_info_lbl.setWordWrap(True)
        layout.addWidget(self.resize_info_lbl)

        self.apply_resize_btn = QPushButton("Apply Resize")
        self.apply_resize_btn.clicked.connect(self._on_apply_resize)
        layout.addWidget(self.apply_resize_btn)

        layout.addWidget(create_separator())

        # Auto-Trim & Cell Canvas
        canvas_header = QLabel("Auto-Trim and Cell Canvas:")
        canvas_header.setObjectName("SectionHeader")
        layout.addWidget(canvas_header)

        align_row = QHBoxLayout()
        align_lbl = QLabel("Alignment:")
        self.align_combo = QComboBox()
        self.align_combo.addItem("Bottom Center", CellAlignment.BOTTOM_CENTER)
        self.align_combo.addItem("Center", CellAlignment.CENTER)
        self.align_combo.addItem("Top Left", CellAlignment.TOP_LEFT)
        align_row.addWidget(align_lbl)
        align_row.addWidget(self.align_combo, stretch=1)
        layout.addLayout(align_row)

        pad_row = QHBoxLayout()
        pad_lbl = QLabel("Trim Padding:")
        self.trim_pad_spin = QSpinBox()
        self.trim_pad_spin.setRange(0, MAX_CELL_PADDING_PX)
        self.trim_pad_spin.setSuffix(" px")
        pad_row.addWidget(pad_lbl)
        pad_row.addWidget(self.trim_pad_spin, stretch=1)
        layout.addLayout(pad_row)

        self.auto_trim_btn = QPushButton("Auto-Trim Empty Borders")
        self.auto_trim_btn.clicked.connect(self._on_auto_trim)
        layout.addWidget(self.auto_trim_btn)

        cell_row = QHBoxLayout()
        cell_lbl = QLabel("New Cell:")
        self.cell_w_spin = QSpinBox()
        self.cell_w_spin.setRange(1, 4096)
        self.cell_w_spin.setPrefix("Width: ")
        self.cell_w_spin.setSuffix(" px")
        self.cell_h_spin = QSpinBox()
        self.cell_h_spin.setRange(1, 4096)
        self.cell_h_spin.setPrefix("Height: ")
        self.cell_h_spin.setSuffix(" px")
        cell_row.addWidget(cell_lbl)
        cell_row.addWidget(self.cell_w_spin, stretch=1)
        cell_row.addWidget(self.cell_h_spin, stretch=1)
        layout.addLayout(cell_row)

        form_labels: tuple[QLabel, ...] = (align_lbl, pad_lbl, cell_lbl)
        max_w: int = max(lbl.sizeHint().width() for lbl in form_labels) + 12
        for lbl in form_labels:
            lbl.setFixedWidth(max_w)

        self.pad_crop_btn = QPushButton("Pad / Crop Cell Canvas")
        self.pad_crop_btn.clicked.connect(self._on_pad_crop)
        layout.addWidget(self.pad_crop_btn)

        layout.addWidget(create_separator())

        # Quick Transforms
        tx_header = QLabel("Quick Transforms:")
        tx_header.setObjectName("SectionHeader")
        layout.addWidget(tx_header)

        flip_row = QHBoxLayout()
        flip_row.setSpacing(6)
        self.flip_h_btn = QPushButton("Flip Frames Horizontally")
        self.flip_h_btn.clicked.connect(lambda: self._on_flip(horizontal=True))
        flip_row.addWidget(self.flip_h_btn, stretch=1)

        self.flip_v_btn = QPushButton("Flip Frames Vertically")
        self.flip_v_btn.clicked.connect(lambda: self._on_flip(vertical=True))
        flip_row.addWidget(self.flip_v_btn, stretch=1)
        layout.addLayout(flip_row)

        self.bake_btn = QPushButton("Bake Mod Crop and Stride")
        self.bake_btn.setToolTip(
            "Permanently bakes this mod's Mod Editor crop/offset/stride settings into sprite_sheet.png."
        )
        self.bake_btn.clicked.connect(self.bake_requested.emit)
        self.bake_btn.hide()
        layout.addWidget(self.bake_btn)

        layout.addStretch()

    def _on_grid_spin_changed(self) -> None:
        if self._syncing:
            return
        self._cols = self.cols_spin.value()
        self._rows = self.rows_spin.value()
        self._update_resize_info()
        self.grid_changed.emit(self._cols, self._rows)

    def _on_overlay_toggled(self) -> None:
        self.grid_overlay_toggled.emit(
            self.show_grid_cb.isChecked(),
            self.show_labels_cb.isChecked(),
        )

    def _on_scale_changed(self, value: float) -> None:
        if self._syncing or self._sheet_w <= 0 or self._sheet_h <= 0:
            return
        self._syncing = True
        factor: float = value / 100.0
        self.resize_w_spin.setValue(
            max(1, min(MAX_SPRITE_SHEET_DIM, int(round(self._sheet_w * factor))))
        )
        self.resize_h_spin.setValue(
            max(1, min(MAX_SPRITE_SHEET_DIM, int(round(self._sheet_h * factor))))
        )
        self._syncing = False
        self._update_resize_info()

    def _on_resize_w_changed(self, value: int) -> None:
        if self._syncing or self._sheet_w <= 0 or self._sheet_h <= 0:
            return
        self._syncing = True
        if self.aspect_lock_cb.isChecked():
            ratio: float = value / self._sheet_w
            self.resize_h_spin.setValue(
                max(1, min(MAX_SPRITE_SHEET_DIM, int(round(self._sheet_h * ratio))))
            )
            self.scale_spin.setValue(max(10.0, min(1000.0, round(ratio * 100.0, 1))))
        self._syncing = False
        self._update_resize_info()

    def _on_resize_h_changed(self, value: int) -> None:
        if self._syncing or self._sheet_w <= 0 or self._sheet_h <= 0:
            return
        self._syncing = True
        if self.aspect_lock_cb.isChecked():
            ratio: float = value / self._sheet_h
            self.resize_w_spin.setValue(
                max(1, min(MAX_SPRITE_SHEET_DIM, int(round(self._sheet_w * ratio))))
            )
            self.scale_spin.setValue(max(10.0, min(1000.0, round(ratio * 100.0, 1))))
        self._syncing = False
        self._update_resize_info()

    def _update_resize_info(self) -> None:
        nw: int = self.resize_w_spin.value()
        nh: int = self.resize_h_spin.value()
        tw: int = nw // max(1, self._cols)
        th: int = nh // max(1, self._rows)
        msg: str = f"Output: {nw} x {nh} px  ->  Tile: {tw} x {th} px"
        if (nw % max(1, self._cols) != 0) or (nh % max(1, self._rows) != 0):
            msg += " (not evenly divisible by grid)"
        self.resize_info_lbl.setText(msg)

    def _require_image(self) -> Optional[QImage]:
        img: Optional[object] = (
            self._image_getter() if self._image_getter is not None else None
        )
        if not isinstance(img, QImage) or img.isNull():
            QMessageBox.information(
                self, "No Sprite Sheet", "Load or import a sprite sheet first."
            )
            return None
        return img

    def _set_transform_buttons_enabled(self, enabled: bool) -> None:
        for btn in (
            self.apply_resize_btn,
            self.auto_trim_btn,
            self.pad_crop_btn,
            self.flip_h_btn,
            self.flip_v_btn,
        ):
            btn.setEnabled(enabled)

    def _run_transform_async(
        self,
        task: Callable[[], SheetTransformResult],
        label: str,
        fail_title: str,
    ) -> None:
        if self._transform_busy:
            return
        self._transform_busy = True
        self._set_transform_buttons_enabled(False)
        gen: int = self._transform_gen

        def _on_success(res: SheetTransformResult) -> None:
            if gen != self._transform_gen:
                return
            if not res.success or res.image is None:
                QMessageBox.warning(self, fail_title, res.error)
                return
            self.image_transformed.emit(res.image, label)

        def _on_error(exc: Exception) -> None:
            if gen != self._transform_gen:
                return
            QMessageBox.warning(
                self, fail_title, f"Sprite transformation failed: {exc}"
            )

        def _on_finished() -> None:
            self._transform_busy = False
            self._set_transform_buttons_enabled(True)

        run_async_task(
            task,
            on_success=_on_success,
            on_error=_on_error,
            on_finished=_on_finished,
            guard=self,
        )

    def _on_apply_resize(self) -> None:
        img: Optional[QImage] = self._require_image()
        if img is None:
            return
        img_copy: QImage = img.copy()
        target_w: int = self.resize_w_spin.value()
        target_h: int = self.resize_h_spin.value()
        smooth: bool = bool(self.resample_combo.currentData())
        self._run_transform_async(
            lambda: scale_sheet_image(img_copy, target_w, target_h, smooth=smooth),
            "Resize sheet",
            "Resize Failed",
        )

    def _on_auto_trim(self) -> None:
        img: Optional[QImage] = self._require_image()
        if img is None:
            return
        img_copy: QImage = img.copy()
        cols: int = self._cols
        rows: int = self._rows
        padding_px: int = self.trim_pad_spin.value()
        alignment: CellAlignment = (
            self.align_combo.currentData() or CellAlignment.BOTTOM_CENTER
        )
        self._run_transform_async(
            lambda: trim_and_normalize_cells(
                img_copy,
                cols,
                rows,
                padding_px=padding_px,
                alignment=alignment,
            ),
            "Auto-trim cells",
            "Auto-Trim Failed",
        )

    def _on_pad_crop(self) -> None:
        img: Optional[QImage] = self._require_image()
        if img is None:
            return
        img_copy: QImage = img.copy()
        cols: int = self._cols
        rows: int = self._rows
        new_cell_w: int = self.cell_w_spin.value()
        new_cell_h: int = self.cell_h_spin.value()
        alignment: CellAlignment = (
            self.align_combo.currentData() or CellAlignment.BOTTOM_CENTER
        )
        self._run_transform_async(
            lambda: pad_or_crop_cells(
                img_copy,
                cols,
                rows,
                new_cell_w=new_cell_w,
                new_cell_h=new_cell_h,
                alignment=alignment,
            ),
            "Pad/crop cell canvas",
            "Canvas Resize Failed",
        )

    def _on_flip(self, *, horizontal: bool = False, vertical: bool = False) -> None:
        img: Optional[QImage] = self._require_image()
        if img is None:
            return
        img_copy: QImage = img.copy()
        cols: int = self._cols
        rows: int = self._rows
        label: str = (
            "Flip frames horizontally" if horizontal else "Flip frames vertically"
        )
        self._run_transform_async(
            lambda: transform_sheet_cells(
                img_copy,
                cols,
                rows,
                flip_horizontal=horizontal,
                flip_vertical=vertical,
            ),
            label,
            "Flip Failed",
        )
