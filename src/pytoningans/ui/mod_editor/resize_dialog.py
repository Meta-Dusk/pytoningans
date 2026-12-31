from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)


@dataclass(frozen=True, slots=True, kw_only=True)
class ResizeSheetParams:
    """Lightweight DTO carrying user-confirmed sprite sheet resize settings."""

    width: int
    height: int
    smooth: bool
    scale_metadata: bool


class ResizeSpriteDialog(QDialog):
    """Dialog for resizing a mod's sprite or sprite sheet with optional metadata scaling."""

    def __init__(
        self,
        orig_w: int,
        orig_h: int,
        cols: int,
        rows: int,
        is_static: bool,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.orig_w: int = max(1, orig_w)
        self.orig_h: int = max(1, orig_h)
        self.cols: int = max(1, cols)
        self.rows: int = max(1, rows)
        self.is_static: bool = is_static
        self._syncing: bool = False

        self.setWindowTitle("Resize Sprite" if is_static else "Resize Sprite Sheet")
        self.setMinimumWidth(440)
        self._build_ui()
        self._connect_signals()
        self._update_preview_label()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        current_text: str = f"Current size: {self.orig_w} x {self.orig_h} px"
        if not self.is_static:
            tile_w: int = self.orig_w // self.cols
            tile_h: int = self.orig_h // self.rows
            current_text += f"  (Tile: {tile_w} x {tile_h} px, {self.cols}x{self.rows} grid)"
        self.current_info_label = QLabel(current_text)
        self.current_info_label.setObjectName("HelperText")
        layout.addWidget(self.current_info_label)

        form = QFormLayout()
        form.setSpacing(8)

        scale_row = QHBoxLayout()
        self.scale_spin = QDoubleSpinBox()
        self.scale_spin.setRange(10.0, 1000.0)
        self.scale_spin.setSingleStep(10.0)
        self.scale_spin.setDecimals(1)
        self.scale_spin.setSuffix("%")
        self.scale_spin.setValue(100.0)
        scale_row.addWidget(self.scale_spin, stretch=1)

        self.preset_buttons: list[QPushButton] = []
        for pct in (50, 200, 300, 400):
            btn = QPushButton(f"{pct}%")
            btn.setObjectName("RowBtn")
            btn.clicked.connect(
                lambda _=False, p=float(pct): self.scale_spin.setValue(p)
            )
            scale_row.addWidget(btn)
            self.preset_buttons.append(btn)
        form.addRow("Scale:", scale_row)

        self.width_spin = QSpinBox()
        self.width_spin.setRange(1, 16384)
        self.width_spin.setValue(self.orig_w)
        self.width_spin.setSuffix(" px")
        form.addRow("Width:", self.width_spin)

        self.height_spin = QSpinBox()
        self.height_spin.setRange(1, 16384)
        self.height_spin.setValue(self.orig_h)
        self.height_spin.setSuffix(" px")
        form.addRow("Height:", self.height_spin)

        self.aspect_lock_check = QCheckBox("Lock Aspect Ratio")
        self.aspect_lock_check.setChecked(True)
        form.addRow("", self.aspect_lock_check)

        self.resample_combo = QComboBox()
        self.resample_combo.addItem("Nearest-Neighbor (Crisp Pixel Art)", False)
        self.resample_combo.addItem("Smooth (Anti-aliased)", True)
        form.addRow("Resampling:", self.resample_combo)

        self.scale_metadata_check = QCheckBox(
            "Scale hitboxes, anchors, and crop offsets proportionally"
        )
        self.scale_metadata_check.setChecked(True)
        form.addRow("", self.scale_metadata_check)

        layout.addLayout(form)

        self.preview_info_label = QLabel("")
        self.preview_info_label.setObjectName("HelperText")
        self.preview_info_label.setWordWrap(True)
        layout.addWidget(self.preview_info_label)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _connect_signals(self) -> None:
        self.scale_spin.valueChanged.connect(self._on_scale_changed)
        self.width_spin.valueChanged.connect(self._on_width_changed)
        self.height_spin.valueChanged.connect(self._on_height_changed)
        self.aspect_lock_check.toggled.connect(self._on_aspect_lock_toggled)

    def _on_scale_changed(self, value: float) -> None:
        if self._syncing:
            return
        self._syncing = True
        factor: float = value / 100.0
        self.width_spin.setValue(max(1, min(16384, int(round(self.orig_w * factor)))))
        self.height_spin.setValue(max(1, min(16384, int(round(self.orig_h * factor)))))
        self._syncing = False
        self._update_preview_label()

    def _on_width_changed(self, value: int) -> None:
        if self._syncing:
            return
        self._syncing = True
        if self.aspect_lock_check.isChecked():
            ratio: float = value / self.orig_w
            self.height_spin.setValue(max(1, min(16384, int(round(self.orig_h * ratio)))))
            self.scale_spin.setValue(max(10.0, min(1000.0, round(ratio * 100.0, 1))))
        self._syncing = False
        self._update_preview_label()

    def _on_height_changed(self, value: int) -> None:
        if self._syncing:
            return
        self._syncing = True
        if self.aspect_lock_check.isChecked():
            ratio: float = value / self.orig_h
            self.width_spin.setValue(max(1, min(16384, int(round(self.orig_w * ratio)))))
            self.scale_spin.setValue(max(10.0, min(1000.0, round(ratio * 100.0, 1))))
        self._syncing = False
        self._update_preview_label()

    def _on_aspect_lock_toggled(self, checked: bool) -> None:
        if checked:
            self._on_width_changed(self.width_spin.value())

    def _update_preview_label(self) -> None:
        nw: int = self.width_spin.value()
        nh: int = self.height_spin.value()
        msg: str = f"Output: {nw} × {nh} px"
        if not self.is_static:
            tile_w: int = nw // self.cols
            tile_h: int = nh // self.rows
            msg += f"  →  Tile: {tile_w} × {tile_h} px"
            if (nw % self.cols != 0) or (nh % self.rows != 0):
                msg += "  (Warning: not evenly divisible by grid)"
        self.preview_info_label.setText(msg)

    def get_values(self) -> ResizeSheetParams:
        """Returns the confirmed resize parameters."""
        return ResizeSheetParams(
            width=self.width_spin.value(),
            height=self.height_spin.value(),
            smooth=bool(self.resample_combo.currentData()),
            scale_metadata=self.scale_metadata_check.isChecked(),
        )
