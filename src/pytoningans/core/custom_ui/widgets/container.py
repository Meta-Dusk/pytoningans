"""Composable box and auto-wrapping grid containers for the Custom UI API."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ...api.ui import SwatchStyle
from .base import CustomUIWidget
from .controls import (
    CustomUIButton,
    CustomUICheckbox,
    CustomUIDropdown,
    CustomUILabel,
    CustomUINumberInput,
    CustomUIProgressBar,
    CustomUISlider,
    CustomUITextInput,
)
from .helpers import (
    BUTTON_VARIANT_MAP,
    _escape_qt_text,
    _resolve_swatch_style,
    _safe_call,
)
from .swatch_button import CustomUISwatchButton

if TYPE_CHECKING:
    from PySide6.QtWidgets import QLayoutItem
    from pytoningans.core.api.ui import (
        OptionalBoolCallback,
        OptionalFloatCallback,
        OptionalIntCallback,
        OptionalStrCallback,
        OptionalVoidCallback,
    )
    from .collapsible import CustomUICollapsibleSection

__all__ = ["CustomUIContainer", "CustomUIGrid"]


class CustomUIContainer:
    """Composable Qt container implementing the `IUIContainer` builder protocol."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        orientation: str = "vertical",
        spacing: int = 6,
        margins: tuple[int, int, int, int] = (0, 0, 0, 0),
        default_word_wrap: bool = True,
    ) -> None:
        self._root = QWidget(parent)
        self._default_word_wrap: bool = bool(default_word_wrap)
        self._layout: QLayout = (
            QHBoxLayout(self._root)
            if orientation == "horizontal"
            else QVBoxLayout(self._root)
        )
        self._layout.setContentsMargins(*margins)
        self._layout.setSpacing(spacing)

    @property
    def widget(self) -> QWidget:
        return self._root

    @property
    def layout(self) -> QLayout:
        return self._layout

    def _insert_widget(self, w: QWidget) -> None:
        self._layout.addWidget(w)

    def add_label(
        self,
        text: str,
        *,
        bold: bool = False,
        color: Optional[str] = None,
        font_size: Optional[int] = None,
        wrap: Optional[bool] = None,
    ) -> CustomUILabel:
        lbl = QLabel(str(text), self._root)
        should_wrap: bool = self._default_word_wrap if wrap is None else bool(wrap)
        lbl.setWordWrap(should_wrap)
        if should_wrap:
            lbl.setMinimumWidth(0)
            lbl.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        else:
            lbl.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        styles: list[str] = []
        if bold:
            styles.append("font-weight: bold;")
        if color:
            styles.append(f"color: {color};")
        if font_size is not None:
            styles.append(f"font-size: {int(font_size)}px;")
        if styles:
            lbl.setStyleSheet(" ".join(styles))
        self._insert_widget(lbl)
        return CustomUILabel(lbl, self._layout)

    def add_button(
        self,
        text: str,
        on_click: OptionalVoidCallback = None,
        *,
        variant: str = "default",
        tooltip: str = "",
        selected: bool = False,
    ) -> CustomUIButton:
        btn = QPushButton(_escape_qt_text(text), self._root)
        obj_name: str = BUTTON_VARIANT_MAP.get(variant.strip().lower(), "")
        if obj_name:
            btn.setObjectName(obj_name)
        if tooltip:
            btn.setToolTip(tooltip)
        if on_click is not None:
            btn.clicked.connect(lambda _checked=False, cb=on_click: _safe_call(cb))
        self._insert_widget(btn)
        return CustomUIButton(btn, self._layout, base_obj_name=obj_name, selected=selected)

    def add_swatch_button(
        self,
        text: str,
        color: str,
        on_click: OptionalVoidCallback = None,
        *,
        highlight_color: Optional[str] = None,
        core_color: Optional[str] = None,
        style: SwatchStyle | str = SwatchStyle.LIQUID,
        subtitle: str = "",
        selected: bool = False,
        tooltip: str = "",
    ) -> CustomUISwatchButton:
        btn = QPushButton(_escape_qt_text(text), self._root)
        btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        btn.setMinimumHeight(34 if not subtitle else 42)
        if tooltip:
            btn.setToolTip(tooltip)
        if on_click is not None:
            btn.clicked.connect(lambda _checked=False, cb=on_click: _safe_call(cb))
        self._insert_widget(btn)
        return CustomUISwatchButton(
            btn,
            color=color,
            highlight_color=highlight_color,
            core_color=core_color,
            style=_resolve_swatch_style(style),
            raw_text=str(text),
            subtitle=str(subtitle),
            selected=selected,
            owner_layout=self._layout,
        )

    def add_checkbox(
        self,
        label: str,
        checked: bool = False,
        on_change: OptionalBoolCallback = None,
        *,
        tooltip: str = "",
    ) -> CustomUICheckbox:
        cb = QCheckBox(_escape_qt_text(label), self._root)
        cb.setChecked(bool(checked))
        if tooltip:
            cb.setToolTip(tooltip)
        if on_change is not None:
            cb.toggled.connect(lambda val, fn=on_change: _safe_call(fn, bool(val)))
        self._insert_widget(cb)
        return CustomUICheckbox(cb, self._layout)

    def add_slider(
        self,
        min_val: int = 0,
        max_val: int = 100,
        value: int = 0,
        on_change: OptionalIntCallback = None,
        *,
        label: str = "",
    ) -> CustomUISlider:
        wrapper = QWidget(self._root)
        row = QHBoxLayout(wrapper)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        if label:
            row.addWidget(QLabel(str(label), wrapper))
        slider = QSlider(Qt.Orientation.Horizontal, wrapper)
        slider.setRange(int(min_val), int(max_val))
        slider.setValue(int(value))
        row.addWidget(slider, stretch=1)
        val_lbl = QLabel(str(slider.value()), wrapper)
        val_lbl.setMinimumWidth(28)
        val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(val_lbl)

        def _handle_change(v: int) -> None:
            val_lbl.setText(str(v))
            _safe_call(on_change, int(v))

        slider.valueChanged.connect(_handle_change)
        self._insert_widget(wrapper)
        return CustomUISlider(wrapper, slider, val_lbl, self._layout)

    def add_progress_bar(
        self,
        value: int = 0,
        max_val: int = 100,
        *,
        text_format: str = "%p%",
    ) -> CustomUIProgressBar:
        bar = QProgressBar(self._root)
        bar.setRange(0, max(1, int(max_val)))
        bar.setValue(int(value))
        bar.setFormat(text_format)
        self._insert_widget(bar)
        return CustomUIProgressBar(bar, self._layout)

    def add_text_input(
        self,
        placeholder: str = "",
        value: str = "",
        on_change: OptionalStrCallback = None,
    ) -> CustomUITextInput:
        edit = QLineEdit(self._root)
        edit.setPlaceholderText(str(placeholder))
        edit.setText(str(value))
        if on_change is not None:
            edit.textChanged.connect(lambda txt, fn=on_change: _safe_call(fn, str(txt)))
        self._insert_widget(edit)
        return CustomUITextInput(edit, self._layout)

    def add_number_input(
        self,
        min_val: float = 0.0,
        max_val: float = 100.0,
        value: float = 0.0,
        *,
        step: float = 1.0,
        decimals: int = 0,
        on_change: OptionalFloatCallback = None,
    ) -> CustomUINumberInput:
        spin = QDoubleSpinBox(self._root)
        spin.setRange(float(min_val), float(max_val))
        spin.setSingleStep(float(step))
        spin.setDecimals(max(0, int(decimals)))
        spin.setValue(float(value))
        if on_change is not None:
            spin.valueChanged.connect(
                lambda val, fn=on_change: _safe_call(fn, float(val))
            )
        self._insert_widget(spin)
        return CustomUINumberInput(spin, self._layout)

    def add_dropdown(
        self,
        options: Sequence[str],
        selected: Optional[str] = None,
        on_change: OptionalStrCallback = None,
    ) -> CustomUIDropdown:
        combo = QComboBox(self._root)
        for opt in options:
            combo.addItem(str(opt))
        if selected is not None:
            idx: int = combo.findText(str(selected))
            if idx >= 0:
                combo.setCurrentIndex(idx)
        if on_change is not None:
            combo.currentTextChanged.connect(
                lambda txt, fn=on_change: _safe_call(fn, str(txt))
            )
        self._insert_widget(combo)
        return CustomUIDropdown(combo, self._layout)

    def add_separator(self) -> CustomUIWidget:
        sep = QFrame(self._root)
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setObjectName("MenuSeparator")
        self._insert_widget(sep)
        return CustomUIWidget(sep, self._layout)

    def add_row(self, *, spacing: int = 8) -> CustomUIContainer:
        sub = CustomUIContainer(
            self._root,
            orientation="horizontal",
            spacing=spacing,
            default_word_wrap=self._default_word_wrap,
        )
        self._insert_widget(sub.widget)
        return sub

    def add_column(self, *, spacing: int = 6) -> CustomUIContainer:
        sub = CustomUIContainer(
            self._root,
            orientation="vertical",
            spacing=spacing,
            default_word_wrap=self._default_word_wrap,
        )
        self._insert_widget(sub.widget)
        return sub

    def add_grid(self, *, columns: int = 3, spacing: int = 6) -> CustomUIGrid:
        sub = CustomUIGrid(
            self._root,
            columns=columns,
            spacing=spacing,
            default_word_wrap=self._default_word_wrap,
        )
        self._insert_widget(sub.widget)
        return sub

    def add_collapsible_section(
        self,
        title: str,
        *,
        collapsed: bool = False,
        spacing: int = 6,
    ) -> CustomUICollapsibleSection:
        from .collapsible import CustomUICollapsibleSection

        section = CustomUICollapsibleSection(
            self._root,
            title=title,
            collapsed=collapsed,
            spacing=spacing,
            default_word_wrap=self._default_word_wrap,
            owner_layout=self._layout,
        )
        self._insert_widget(section.widget)
        return section

    def clear(self) -> None:
        while self._layout.count() > 0:
            item: Optional[QLayoutItem] = self._layout.takeAt(0)
            if item is None:
                continue
            child_widget: Optional[QWidget] = item.widget()
            if child_widget is not None:
                child_widget.hide()
                child_widget.setParent(None)
                child_widget.deleteLater()


class CustomUIGrid(CustomUIContainer):
    """Auto-wrapping N-column `QGridLayout` container implementing `IUIContainer`."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        columns: int = 3,
        spacing: int = 6,
        margins: tuple[int, int, int, int] = (0, 0, 0, 0),
        default_word_wrap: bool = True,
    ) -> None:
        self._root = QWidget(parent)
        self._default_word_wrap = bool(default_word_wrap)
        self._columns: int = max(1, int(columns))
        self._cell_index: int = 0
        grid = QGridLayout(self._root)
        grid.setContentsMargins(*margins)
        grid.setSpacing(spacing)
        for col in range(self._columns):
            grid.setColumnStretch(col, 1)
        self._grid: QGridLayout = grid
        self._layout = grid

    def _insert_widget(self, w: QWidget) -> None:
        row: int = self._cell_index // self._columns
        col: int = self._cell_index % self._columns
        self._grid.addWidget(w, row, col)
        self._cell_index += 1

    def clear(self) -> None:
        self._cell_index = 0
        super().clear()
