"""Per-pixel drawing tools, color palette, brush, and single-cell isolation panel."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ...core.keybinds import KeybindAction, KeybindManager
from ...core.mod_manager.pixel_ops import (
    MAX_BRUSH_SIZE,
    BrushShape,
    DrawTool,
    PixelBrushSpec,
)
from ..hints import HintSpec, create_section_header_with_hint
from ..settings_dialog.helpers import create_separator
from ..theme import UiIcon, apply_button_icon

_STARTER_PALETTE: tuple[str, ...] = (
    "#000000", "#ffffff", "#6b7280", "#d1d5db",
    "#ef4444", "#f97316", "#facc15", "#22c55e",
    "#14b8a6", "#3b82f6", "#8b5cf6", "#ec4899",
    "#7c2d12", "#f59e0b", "#06b6d4", "#1e293b",
)
_MAX_RECENT_COLORS: int = 8


def _color_hex_label(color: QColor) -> str:
    if color.alpha() == 0:
        return "Transparent"
    if color.alpha() == 255:
        return color.name(QColor.NameFormat.HexRgb).upper()
    return color.name(QColor.NameFormat.HexArgb).upper()


def _contrast_fg(color: QColor) -> str:
    if color.alpha() < 128:
        return "#f3f4f6"
    luma: float = (0.299 * color.red()) + (0.587 * color.green()) + (0.114 * color.blue())
    return "#111827" if luma > 150 else "#f9fafb"


class DrawToolsPanel(QWidget):
    """
    UI controls for pixel drawing tools, colors, brush, clipping, and cell isolation.
    """

    tool_changed = Signal(object)  # DrawTool
    color_changed = Signal(object)  # QColor
    brush_changed = Signal(object)  # PixelBrushSpec
    rect_filled_changed = Signal(bool)
    clip_cell_toggled = Signal(bool)
    pixel_grid_toggled = Signal(bool)
    isolation_changed = Signal(object)  # Optional[tuple[int, int]]

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._primary_color: QColor = QColor(255, 255, 255, 255)
        self._secondary_color: QColor = QColor(0, 0, 0, 255)
        self._recent_colors: list[QColor] = []
        self._recent_buttons: list[QPushButton] = []
        self._tool_buttons: dict[DrawTool, QPushButton] = {}
        self._cols: int = 1
        self._rows: int = 1
        self._syncing_iso: bool = False
        self._setup_ui()
        self._refresh_color_swatches()
        self._refresh_isolation_label()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        # Tools
        layout.addWidget(
            create_section_header_with_hint(
                "Tools:",
                HintSpec(
                    title="Pixel Drawing Tools",
                    summary=(
                        "Draw directly on the sprite sheet canvas with per-pixel precision, "
                        "brush sizes, flood fill, eyedropper, and single-cell isolation."
                    ),
                    tips=(
                        "Use {kbd:Scroll} to zoom and {kbd:Middle-Drag} to pan.",
                        "Enable {ui:Single-Cell Isolation} to edit one animation frame safely.",
                    ),
                    shortcuts=(
                        "{key:sprite.tool_pencil}",
                        "{key:sprite.tool_eraser}",
                        "{key:sprite.tool_bucket}",
                        "{key:sprite.tool_eyedropper}",
                        "{key:sprite.tool_line}",
                        "{key:sprite.tool_rect}",
                        "{key:sprite.swap_colors}",
                        "{key:sprite.undo}",
                        "{key:sprite.redo}",
                    ),
                    category="Sprite Editor",
                    help_topic="builtin:mod_editor",
                ),
            )
        )

        self._tool_group = QButtonGroup(self)
        self._tool_group.setExclusive(True)
        tool_grid = QGridLayout()
        tool_grid.setSpacing(6)
        specs: tuple[tuple[DrawTool, str, str, int, int], ...] = (
            (DrawTool.PENCIL, "Pencil (B)", "Paint pixels (B)", 0, 0),
            (DrawTool.ERASER, "Eraser (E)", "Erase to transparent (E)", 0, 1),
            (DrawTool.BUCKET, "Fill (G)", "Flood fill contiguous region (G)", 0, 2),
            (DrawTool.EYEDROPPER, "Picker (I)", "Sample pixel color (I / Right-click)", 1, 0),
            (DrawTool.LINE, "Line (L)", "Draw straight pixel line (L)", 1, 1),
            (DrawTool.RECT, "Rect (R)", "Draw pixel rectangle (R)", 1, 2),
            (DrawTool.COLOR_REPLACE, "Replace", "Replace all matching pixels", 2, 0),
        )
        for tool, text, tip, row, col in specs:
            btn = QPushButton(text)
            btn.setObjectName("RowBtn")
            btn.setCheckable(True)
            btn.setToolTip(tip)
            btn.clicked.connect(lambda _c=False, t=tool: self._on_tool_btn(t))
            self._tool_group.addButton(btn)
            self._tool_buttons[tool] = btn
            tool_grid.addWidget(btn, row, col)
        self._tool_buttons[DrawTool.PENCIL].setChecked(True)
        layout.addLayout(tool_grid)

        self.rect_fill_cb = QCheckBox("Fill Rectangle Interior")
        self.rect_fill_cb.setEnabled(False)
        self.rect_fill_cb.toggled.connect(self.rect_filled_changed.emit)
        layout.addWidget(self.rect_fill_cb)

        layout.addWidget(create_separator())

        # Colors
        color_header = QLabel("Colors:")
        color_header.setObjectName("SectionHeader")
        layout.addWidget(color_header)

        swatch_row = QHBoxLayout()
        swatch_row.setSpacing(6)
        self.primary_btn = QPushButton()
        self.primary_btn.setObjectName("RowBtn")
        self.primary_btn.setMinimumHeight(28)
        self.primary_btn.setToolTip("Active drawing color (click to pick)")
        self.primary_btn.clicked.connect(self._on_pick_primary)
        swatch_row.addWidget(self.primary_btn, stretch=1)

        self.swap_btn = QPushButton("Swap (X)")
        self.swap_btn.setObjectName("RowBtn")
        self.swap_btn.setToolTip("Swap primary and secondary colors (X)")
        self.swap_btn.clicked.connect(self.swap_colors)
        swatch_row.addWidget(self.swap_btn)
        self.refresh_keybind_labels()

        self.secondary_btn = QPushButton()
        self.secondary_btn.setObjectName("RowBtn")
        self.secondary_btn.setMinimumHeight(28)
        self.secondary_btn.setToolTip("Secondary color (click to pick)")
        self.secondary_btn.clicked.connect(self._on_pick_secondary)
        swatch_row.addWidget(self.secondary_btn, stretch=1)
        layout.addLayout(swatch_row)

        color_action_row = QHBoxLayout()
        color_action_row.setSpacing(6)
        self.pick_color_btn = QPushButton("Pick Color...")
        self.pick_color_btn.setObjectName("RowBtn")
        self.pick_color_btn.clicked.connect(self._on_pick_primary)
        color_action_row.addWidget(self.pick_color_btn, stretch=1)

        self.transparent_btn = QPushButton("Transparent")
        self.transparent_btn.setObjectName("RowBtn")
        self.transparent_btn.clicked.connect(
            lambda: self.set_primary_color(QColor(0, 0, 0, 0))
        )
        color_action_row.addWidget(self.transparent_btn, stretch=1)
        layout.addLayout(color_action_row)

        pal_grid = QGridLayout()
        pal_grid.setSpacing(4)
        for idx, hex_col in enumerate(_STARTER_PALETTE):
            col_btn = QPushButton("")
            col_btn.setFixedHeight(20)
            col_btn.setToolTip(hex_col.upper())
            col_btn.setStyleSheet(
                f"background-color: {hex_col}; border: 1px solid #4b5563; border-radius: 3px;"
            )
            col_btn.clicked.connect(
                lambda _c=False, h=hex_col: self.set_primary_color(QColor(h))
            )
            pal_grid.addWidget(col_btn, idx // 8, idx % 8)
        layout.addLayout(pal_grid)

        self.recent_row = QHBoxLayout()
        self.recent_row.setSpacing(4)
        recent_lbl = QLabel("Recent:")
        recent_lbl.setObjectName("HelperText")
        self.recent_row.addWidget(recent_lbl)
        self.recent_row.addStretch()
        layout.addLayout(self.recent_row)

        layout.addWidget(create_separator())

        # Brush & Guides
        brush_header = QLabel("Brush and Guides:")
        brush_header.setObjectName("SectionHeader")
        layout.addWidget(brush_header)

        size_row = QHBoxLayout()
        size_row.setSpacing(6)
        size_lbl = QLabel("Size:")
        self.brush_slider = QSlider(Qt.Orientation.Horizontal)
        self.brush_slider.setRange(1, MAX_BRUSH_SIZE)
        self.brush_slider.setValue(1)
        self.brush_spin = QSpinBox()
        self.brush_spin.setRange(1, MAX_BRUSH_SIZE)
        self.brush_spin.setSuffix(" px")
        self.brush_spin.setValue(1)
        self.brush_slider.valueChanged.connect(self.brush_spin.setValue)
        self.brush_spin.valueChanged.connect(self.brush_slider.setValue)
        self.brush_spin.valueChanged.connect(self._emit_brush)
        size_row.addWidget(size_lbl)
        size_row.addWidget(self.brush_slider, stretch=1)
        size_row.addWidget(self.brush_spin)
        layout.addLayout(size_row)

        shape_row = QHBoxLayout()
        shape_lbl = QLabel("Shape:")
        self.shape_combo = QComboBox()
        self.shape_combo.addItem("Square", BrushShape.SQUARE)
        self.shape_combo.addItem("Circle", BrushShape.CIRCLE)
        self.shape_combo.currentIndexChanged.connect(self._emit_brush)
        shape_row.addWidget(shape_lbl)
        shape_row.addWidget(self.shape_combo, stretch=1)
        layout.addLayout(shape_row)

        max_lbl_w: int = max(
            size_lbl.sizeHint().width(), shape_lbl.sizeHint().width()
        ) + 12
        size_lbl.setFixedWidth(max_lbl_w)
        shape_lbl.setFixedWidth(max_lbl_w)

        self.clip_cell_cb = QCheckBox("Clip Strokes to Active Cell")
        self.clip_cell_cb.setChecked(True)
        self.clip_cell_cb.setToolTip(
            "Prevents strokes and flood fills from bleeding into adjacent animation frames."
        )
        self.clip_cell_cb.toggled.connect(self.clip_cell_toggled.emit)
        layout.addWidget(self.clip_cell_cb)

        self.pixel_grid_cb = QCheckBox("Show Pixel Grid (Zoom >= 4x)")
        self.pixel_grid_cb.setChecked(True)
        self.pixel_grid_cb.toggled.connect(self.pixel_grid_toggled.emit)
        layout.addWidget(self.pixel_grid_cb)

        layout.addWidget(create_separator())

        # Single-Cell Isolation
        iso_header = QLabel("Single-Cell Isolation:")
        iso_header.setObjectName("SectionHeader")
        layout.addWidget(iso_header)

        self.isolate_btn = QPushButton("Isolate Single Cell")
        self.isolate_btn.setCheckable(True)
        self.isolate_btn.setToolTip(
            "Focus and edit one animation frame cell at a time."
        )
        self.isolate_btn.toggled.connect(self._on_isolation_toggled)
        layout.addWidget(self.isolate_btn)

        self.iso_status_lbl = QLabel("")
        self.iso_status_lbl.setObjectName("HelperText")
        layout.addWidget(self.iso_status_lbl)

        iso_nav_row = QHBoxLayout()
        iso_nav_row.setSpacing(6)
        self.iso_row_spin = QSpinBox()
        self.iso_row_spin.setRange(0, 0)
        self.iso_row_spin.setPrefix("Row: ")
        self.iso_row_spin.valueChanged.connect(self._on_iso_cell_changed)
        iso_nav_row.addWidget(self.iso_row_spin, stretch=1)

        self.iso_col_spin = QSpinBox()
        self.iso_col_spin.setRange(0, 0)
        self.iso_col_spin.setPrefix("Col: ")
        self.iso_col_spin.valueChanged.connect(self._on_iso_cell_changed)
        iso_nav_row.addWidget(self.iso_col_spin, stretch=1)
        layout.addLayout(iso_nav_row)

        iso_step_row = QHBoxLayout()
        iso_step_row.setSpacing(6)
        self.prev_cell_btn = QPushButton("Prev Cell")
        apply_button_icon(self.prev_cell_btn, UiIcon.ARROW_LEFT, size=12)
        self.prev_cell_btn.clicked.connect(lambda: self._step_isolated_cell(-1))
        iso_step_row.addWidget(self.prev_cell_btn, stretch=1)

        self.next_cell_btn = QPushButton("Next Cell")
        apply_button_icon(self.next_cell_btn, UiIcon.ARROW_RIGHT, size=12)
        self.next_cell_btn.clicked.connect(lambda: self._step_isolated_cell(1))
        iso_step_row.addWidget(self.next_cell_btn, stretch=1)
        layout.addLayout(iso_step_row)

        self._sync_isolation_controls()
        layout.addStretch()

    # --- Public helpers ---
    def refresh_keybind_labels(self) -> None:
        """Updates tool and swap button labels/tooltips from active keybinds."""
        km: KeybindManager = KeybindManager.get()
        tool_meta: tuple[tuple[DrawTool, str, str, KeybindAction], ...] = (
            (DrawTool.PENCIL, "Pencil", "Paint pixels", KeybindAction.SPRITE_TOOL_PENCIL),
            (DrawTool.ERASER, "Eraser", "Erase to transparent", KeybindAction.SPRITE_TOOL_ERASER),
            (DrawTool.BUCKET, "Fill", "Flood fill contiguous region", KeybindAction.SPRITE_TOOL_BUCKET),
            (DrawTool.EYEDROPPER, "Picker", "Sample pixel color", KeybindAction.SPRITE_TOOL_EYEDROPPER),
            (DrawTool.LINE, "Line", "Draw straight pixel line", KeybindAction.SPRITE_TOOL_LINE),
            (DrawTool.RECT, "Rect", "Draw pixel rectangle", KeybindAction.SPRITE_TOOL_RECT),
        )
        for tool, name, desc, action in tool_meta:
            btn: Optional[QPushButton] = self._tool_buttons.get(tool)
            if btn is None:
                continue
            key_txt: str = km.get_display_text(action)
            if key_txt == "Unbound":
                btn.setText(name)
                btn.setToolTip(
                    f"{desc} (Right-click)" if tool == DrawTool.EYEDROPPER else desc
                )
            else:
                btn.setText(f"{name} ({key_txt})")
                extra: str = f"{key_txt} / Right-click" if tool == DrawTool.EYEDROPPER else key_txt
                btn.setToolTip(f"{desc} ({extra})")

        swap_key: str = km.get_display_text(KeybindAction.SPRITE_SWAP_COLORS)
        if swap_key == "Unbound":
            self.swap_btn.setText("Swap")
            self.swap_btn.setToolTip("Swap primary and secondary colors")
        else:
            self.swap_btn.setText(f"Swap ({swap_key})")
            self.swap_btn.setToolTip(f"Swap primary and secondary colors ({swap_key})")

    def select_tool(self, tool: DrawTool) -> None:
        btn: Optional[QPushButton] = self._tool_buttons.get(tool)
        if btn is not None:
            btn.setChecked(True)
        self.rect_fill_cb.setEnabled(tool == DrawTool.RECT)
        self.tool_changed.emit(tool)

    def set_primary_color(self, color: QColor) -> None:
        if not color.isValid():
            return
        self._primary_color = QColor(color)
        self._push_recent_color(self._primary_color)
        self._refresh_color_swatches()
        self.color_changed.emit(QColor(self._primary_color))

    def swap_colors(self) -> None:
        self._primary_color, self._secondary_color = (
            self._secondary_color,
            self._primary_color,
        )
        self._refresh_color_swatches()
        self.color_changed.emit(QColor(self._primary_color))

    def sync_grid(self, cols: int, rows: int) -> None:
        self._syncing_iso = True
        self._cols = max(1, int(cols))
        self._rows = max(1, int(rows))
        self.iso_row_spin.setRange(0, self._rows - 1)
        self.iso_col_spin.setRange(0, self._cols - 1)
        self._syncing_iso = False
        self._refresh_isolation_label()
        if self.isolate_btn.isChecked():
            self.isolation_changed.emit(
                (self.iso_row_spin.value(), self.iso_col_spin.value())
            )

    # --- Internal slots ---
    def _on_tool_btn(self, tool: DrawTool) -> None:
        self.rect_fill_cb.setEnabled(tool == DrawTool.RECT)
        self.tool_changed.emit(tool)

    def _emit_brush(self) -> None:
        shape: BrushShape = self.shape_combo.currentData() or BrushShape.SQUARE
        self.brush_changed.emit(
            PixelBrushSpec(size=self.brush_spin.value(), shape=shape)
        )

    def _on_pick_primary(self) -> None:
        chosen: QColor = QColorDialog.getColor(
            self._primary_color,
            self,
            "Select Drawing Color",
            QColorDialog.ColorDialogOption.ShowAlphaChannel,
        )
        if chosen.isValid():
            self.set_primary_color(chosen)

    def _on_pick_secondary(self) -> None:
        chosen: QColor = QColorDialog.getColor(
            self._secondary_color,
            self,
            "Select Secondary Color",
            QColorDialog.ColorDialogOption.ShowAlphaChannel,
        )
        if chosen.isValid():
            self._secondary_color = QColor(chosen)
            self._refresh_color_swatches()

    def _push_recent_color(self, color: QColor) -> None:
        rgba: int = color.rgba()
        self._recent_colors = [c for c in self._recent_colors if c.rgba() != rgba]
        self._recent_colors.insert(0, QColor(color))
        self._recent_colors = self._recent_colors[:_MAX_RECENT_COLORS]
        self._rebuild_recent_row()

    def _rebuild_recent_row(self) -> None:
        for btn in self._recent_buttons:
            btn.hide()
            btn.setParent(None)
            btn.deleteLater()
        self._recent_buttons.clear()
        for idx, color in enumerate(self._recent_colors):
            btn = QPushButton("")
            btn.setFixedSize(20, 20)
            hex_css: str = color.name(QColor.NameFormat.HexRgb)
            btn.setToolTip(_color_hex_label(color))
            btn.setStyleSheet(
                f"background-color: {hex_css}; border: 1px solid #4b5563; border-radius: 3px;"
            )
            btn.clicked.connect(
                lambda _c=False, col=QColor(color): self.set_primary_color(col)
            )
            self.recent_row.insertWidget(1 + idx, btn)
            self._recent_buttons.append(btn)

    def _refresh_color_swatches(self) -> None:
        for btn, color in (
            (self.primary_btn, self._primary_color),
            (self.secondary_btn, self._secondary_color),
        ):
            btn.setText(_color_hex_label(color))
            bg_css: str = (
                "transparent" if color.alpha() == 0 else color.name(QColor.NameFormat.HexRgb)
            )
            fg_css: str = _contrast_fg(color)
            btn.setStyleSheet(
                f"background-color: {bg_css}; color: {fg_css}; "
                "border: 1px solid #6b7280; border-radius: 4px;"
            )

    def _sync_isolation_controls(self) -> None:
        isolated: bool = self.isolate_btn.isChecked()
        self.iso_row_spin.setEnabled(isolated)
        self.iso_col_spin.setEnabled(isolated)
        self.prev_cell_btn.setEnabled(isolated)
        self.next_cell_btn.setEnabled(isolated)
        self.isolate_btn.setText(
            "Exit Cell Isolation" if isolated else "Isolate Single Cell"
        )

    def _refresh_isolation_label(self) -> None:
        if self.isolate_btn.isChecked():
            self.iso_status_lbl.setText(
                f"Active: Editing single cell R{self.iso_row_spin.value()}:C{self.iso_col_spin.value()}"
            )
        else:
            self.iso_status_lbl.setText("Active: Editing full sprite sheet")

    def _on_isolation_toggled(self, checked: bool) -> None:
        self._sync_isolation_controls()
        self._refresh_isolation_label()
        if checked:
            self.isolation_changed.emit(
                (self.iso_row_spin.value(), self.iso_col_spin.value())
            )
        else:
            self.isolation_changed.emit(None)

    def _on_iso_cell_changed(self) -> None:
        if self._syncing_iso or not self.isolate_btn.isChecked():
            return
        self._refresh_isolation_label()
        self.isolation_changed.emit(
            (self.iso_row_spin.value(), self.iso_col_spin.value())
        )

    def _step_isolated_cell(self, delta: int) -> None:
        total: int = max(1, self._rows * self._cols)
        cur_idx: int = (
            self.iso_row_spin.value() * self._cols
        ) + self.iso_col_spin.value()
        nxt_idx: int = (cur_idx + delta) % total
        self._syncing_iso = True
        self.iso_row_spin.setValue(nxt_idx // self._cols)
        self.iso_col_spin.setValue(nxt_idx % self._cols)
        self._syncing_iso = False
        self._refresh_isolation_label()
        if self.isolate_btn.isChecked():
            self.isolation_changed.emit(
                (self.iso_row_spin.value(), self.iso_col_spin.value())
            )
