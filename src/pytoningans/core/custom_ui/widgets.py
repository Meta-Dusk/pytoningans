"""Concrete Qt-backed handles and container builders for the Custom UI API."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, Optional, Sequence

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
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

from ..api.ui import SwatchStyle

if TYPE_CHECKING:
    from PySide6.QtWidgets import QLayoutItem
    from pytoningans.core.api.ui import (
        OptionalBoolCallback,
        OptionalFloatCallback,
        OptionalIntCallback,
        OptionalStrCallback,
        OptionalVoidCallback,
    )


_BUTTON_VARIANT_MAP: dict[str, str] = {
    "primary": "PrimaryBtn",
    "success": "SuccessBtn",
    "danger": "DangerBtn",
    "info": "InfoBtn",
    "secondary": "SecondaryBtn",
}


def _escape_qt_text(text: str) -> str:
    """Escapes single `&` as `&&` so Qt buttons never swallow ampersands."""
    return str(text).replace("&", "&&")


def _safe_call(
    callback: Optional[Callable[..., Any]], *args: Any
) -> None:
    if callback is None:
        return
    try:
        callback(*args)
    except Exception as e:
        print(f"Custom UI Callback Error: {e}")


def _resolve_swatch_style(style: SwatchStyle | str) -> SwatchStyle:
    if isinstance(style, SwatchStyle):
        return style
    try:
        return SwatchStyle(str(style).strip().lower())
    except ValueError:
        return SwatchStyle.LIQUID


def _build_swatch_icon(
    color: str,
    highlight_color: Optional[str],
    core_color: Optional[str],
    style: SwatchStyle,
    size: int = 22,
) -> QIcon:
    """Procedurally paints a crisp `size×size` phase icon for swatch buttons."""
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    base = QColor(color)
    hi = QColor(highlight_color) if highlight_color else base.lighter(145)
    core = QColor(core_color) if core_color else base.darker(145)

    if style == SwatchStyle.LIQUID:
        drop = QPainterPath()
        drop.moveTo(size * 0.5, 2.5)
        drop.cubicTo(size - 2.5, size * 0.52, size - 3.5, size - 2.5, size * 0.5, size - 2.5)
        drop.cubicTo(3.5, size - 2.5, 2.5, size * 0.52, size * 0.5, 2.5)
        p.setPen(QPen(core, 1.2))
        p.setBrush(base)
        p.drawPath(drop)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(hi)
        p.drawEllipse(int(size * 0.34), int(size * 0.44), 4, 4)
    elif style == SwatchStyle.POWDER:
        p.setPen(Qt.PenStyle.NoPen)
        grains: tuple[tuple[int, int, QColor], ...] = (
            (9, 6, hi), (11, 9, base), (7, 10, base), (13, 12, core),
            (5, 13, core), (9, 13, base), (15, 15, base), (3, 16, base),
            (7, 16, hi), (11, 16, core), (14, 17, core), (5, 18, base),
            (9, 18, base), (13, 18, hi), (17, 18, core),
        )
        for gx, gy, gc in grains:
            p.setBrush(gc)
            p.drawRect(gx, gy, 3, 3)
    elif style == SwatchStyle.SOLID:
        p.fillRect(2, 3, size - 4, size - 6, base)
        p.fillRect(2, 3, size - 4, 2, hi)
        p.fillRect(2, 3, 2, size - 6, hi)
        p.fillRect(2, size - 5, size - 4, 2, core)
        p.fillRect(size - 4, 3, 2, size - 6, core)
        p.setPen(QPen(core, 1.0))
        p.drawLine(2, size // 2, size - 3, size // 2)
        p.drawLine(size // 2, 3, size // 2, size // 2)
        p.drawLine(size // 3, size // 2, size // 3, size - 3)
    elif style == SwatchStyle.GAS:
        p.setPen(Qt.PenStyle.NoPen)
        c_outer = QColor(core)
        c_outer.setAlpha(190)
        p.setBrush(c_outer)
        p.drawEllipse(3, 7, 12, 12)
        p.drawEllipse(8, 5, 11, 12)
        c_mid = QColor(base)
        c_mid.setAlpha(225)
        p.setBrush(c_mid)
        p.drawEllipse(5, 6, 11, 11)
        c_hi = QColor(hi)
        c_hi.setAlpha(235)
        p.setBrush(c_hi)
        p.drawEllipse(7, 8, 6, 6)
    else:
        p.setPen(QPen(core, 1.2))
        p.setBrush(base)
        p.drawEllipse(3, 3, size - 6, size - 6)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(hi)
        p.drawEllipse(6, 6, 5, 5)
    p.end()
    return QIcon(pix)


class CustomUIWidget:
    """Base handle wrapping a QWidget created through the Custom UI API."""

    def __init__(
        self, widget: QWidget, owner_layout: Optional[QLayout] = None
    ) -> None:
        self._widget: QWidget = widget
        self._owner_layout: Optional[QLayout] = owner_layout

    @property
    def widget(self) -> QWidget:
        return self._widget

    def set_visible(self, visible: bool) -> None:
        self._widget.setVisible(bool(visible))

    def is_visible(self) -> bool:
        return not self._widget.isHidden()

    def set_enabled(self, enabled: bool) -> None:
        self._widget.setEnabled(bool(enabled))

    def set_tooltip(self, tooltip: str) -> None:
        self._widget.setToolTip(str(tooltip))

    def remove(self) -> None:
        if self._owner_layout is not None:
            self._owner_layout.removeWidget(self._widget)
            self._owner_layout = None
        self._widget.hide()
        self._widget.setParent(None)
        self._widget.deleteLater()


class CustomUILabel(CustomUIWidget):
    def __init__(
        self, label: QLabel, owner_layout: Optional[QLayout] = None
    ) -> None:
        super().__init__(label, owner_layout)
        self._label: QLabel = label

    def get_text(self) -> str:
        return self._label.text()

    def set_text(self, text: str) -> None:
        self._label.setText(str(text))


class CustomUIButton(CustomUIWidget):
    def __init__(
        self,
        button: QPushButton,
        owner_layout: Optional[QLayout] = None,
        *,
        base_obj_name: str = "",
        selected: bool = False,
    ) -> None:
        super().__init__(button, owner_layout)
        self._button: QPushButton = button
        self._base_obj_name: str = base_obj_name
        self._selected: bool = False
        if selected:
            self.set_selected(True)

    def get_text(self) -> str:
        return self._button.text().replace("&&", "&")

    def set_text(self, text: str) -> None:
        self._button.setText(_escape_qt_text(text))

    def is_selected(self) -> bool:
        return self._selected

    def set_selected(self, selected: bool) -> None:
        self._selected = bool(selected)
        if self._selected:
            self._button.setObjectName("PrimaryBtn")
        else:
            self._button.setObjectName(self._base_obj_name)
        style = self._button.style()
        if style is not None:
            style.unpolish(self._button)
            style.polish(self._button)
        self._button.update()


class CustomUISwatchButton(CustomUIWidget):
    """Compact visual tile button with painted phase icon and accent selection border."""

    def __init__(
        self,
        button: QPushButton,
        *,
        color: str,
        highlight_color: Optional[str] = None,
        core_color: Optional[str] = None,
        style: SwatchStyle = SwatchStyle.LIQUID,
        raw_text: str = "",
        subtitle: str = "",
        selected: bool = False,
        owner_layout: Optional[QLayout] = None,
    ) -> None:
        super().__init__(button, owner_layout)
        self._button: QPushButton = button
        self._color: str = color
        self._highlight_color: Optional[str] = highlight_color
        self._core_color: Optional[str] = core_color
        self._swatch_style: SwatchStyle = style
        self._raw_text: str = raw_text
        self._subtitle: str = subtitle
        self._selected: bool = bool(selected)
        self._apply_visuals()

    def _apply_visuals(self) -> None:
        accent = QColor(self._color)
        hi = QColor(self._highlight_color) if self._highlight_color else accent.lighter(135)
        self._button.setIcon(
            _build_swatch_icon(
                self._color, self._highlight_color, self._core_color, self._swatch_style
            )
        )
        self._button.setIconSize(QSize(20, 20))
        label: str = (
            f"{self._raw_text}\n{self._subtitle}" if self._subtitle else self._raw_text
        )
        self._button.setText(_escape_qt_text(label))
        if self._selected:
            bg: str = f"rgba({accent.red()}, {accent.green()}, {accent.blue()}, 56)"
            border: str = hi.name()
            self._button.setStyleSheet(
                f"QPushButton {{"
                f" background-color: {bg};"
                f" border: 2px solid {border};"
                f" border-radius: 6px;"
                f" padding: 5px 6px;"
                f" text-align: left;"
                f" font-weight: bold;"
                f" font-size: 11px;"
                f"}}"
                f"QPushButton:hover {{"
                f" background-color: rgba({accent.red()}, {accent.green()}, {accent.blue()}, 78);"
                f" border: 2px solid {border};"
                f"}}"
            )
        else:
            self._button.setStyleSheet(
                f"QPushButton {{"
                f" background-color: rgba(255, 255, 255, 10);"
                f" border: 1px solid rgba({accent.red()}, {accent.green()}, {accent.blue()}, 110);"
                f" border-radius: 6px;"
                f" padding: 6px 7px;"
                f" text-align: left;"
                f" font-weight: 600;"
                f" font-size: 11px;"
                f"}}"
                f"QPushButton:hover {{"
                f" background-color: rgba({accent.red()}, {accent.green()}, {accent.blue()}, 38);"
                f" border: 1px solid {hi.name()};"
                f"}}"
                f"QPushButton:pressed {{"
                f" background-color: rgba({accent.red()}, {accent.green()}, {accent.blue()}, 64);"
                f"}}"
            )

    def get_text(self) -> str:
        return self._raw_text

    def set_text(self, text: str) -> None:
        self._raw_text = str(text)
        self._apply_visuals()

    def is_selected(self) -> bool:
        return self._selected

    def set_selected(self, selected: bool) -> None:
        if bool(selected) != self._selected:
            self._selected = bool(selected)
            self._apply_visuals()

    def set_colors(
        self,
        color: str,
        *,
        highlight_color: Optional[str] = None,
        core_color: Optional[str] = None,
    ) -> None:
        self._color = color
        self._highlight_color = highlight_color
        self._core_color = core_color
        self._apply_visuals()


class CustomUICheckbox(CustomUIWidget):
    def __init__(
        self, checkbox: QCheckBox, owner_layout: Optional[QLayout] = None
    ) -> None:
        super().__init__(checkbox, owner_layout)
        self._checkbox: QCheckBox = checkbox

    def is_checked(self) -> bool:
        return self._checkbox.isChecked()

    def set_checked(self, checked: bool) -> None:
        self._checkbox.setChecked(bool(checked))


class CustomUISlider(CustomUIWidget):
    def __init__(
        self,
        wrapper: QWidget,
        slider: QSlider,
        value_label: Optional[QLabel] = None,
        owner_layout: Optional[QLayout] = None,
    ) -> None:
        super().__init__(wrapper, owner_layout)
        self._slider: QSlider = slider
        self._value_label: Optional[QLabel] = value_label

    def get_value(self) -> int:
        return self._slider.value()

    def set_value(self, value: int) -> None:
        self._slider.setValue(int(value))
        if self._value_label is not None:
            self._value_label.setText(str(self._slider.value()))


class CustomUIProgressBar(CustomUIWidget):
    def __init__(
        self, bar: QProgressBar, owner_layout: Optional[QLayout] = None
    ) -> None:
        super().__init__(bar, owner_layout)
        self._bar: QProgressBar = bar

    def get_value(self) -> int:
        return self._bar.value()

    def set_value(self, value: int) -> None:
        self._bar.setValue(int(value))

    def set_max(self, max_val: int) -> None:
        self._bar.setMaximum(max(1, int(max_val)))


class CustomUITextInput(CustomUIWidget):
    def __init__(
        self, line_edit: QLineEdit, owner_layout: Optional[QLayout] = None
    ) -> None:
        super().__init__(line_edit, owner_layout)
        self._line_edit: QLineEdit = line_edit

    def get_value(self) -> str:
        return self._line_edit.text()

    def set_value(self, value: str) -> None:
        self._line_edit.setText(str(value))


class CustomUINumberInput(CustomUIWidget):
    def __init__(
        self, spinbox: QDoubleSpinBox, owner_layout: Optional[QLayout] = None
    ) -> None:
        super().__init__(spinbox, owner_layout)
        self._spinbox: QDoubleSpinBox = spinbox

    def get_value(self) -> float:
        return float(self._spinbox.value())

    def set_value(self, value: float) -> None:
        self._spinbox.setValue(float(value))


class CustomUIDropdown(CustomUIWidget):
    def __init__(
        self, combo: QComboBox, owner_layout: Optional[QLayout] = None
    ) -> None:
        super().__init__(combo, owner_layout)
        self._combo: QComboBox = combo

    def get_value(self) -> str:
        return self._combo.currentText()

    def set_value(self, value: str) -> None:
        idx: int = self._combo.findText(str(value))
        if idx >= 0:
            self._combo.setCurrentIndex(idx)

    def set_options(
        self, options: Sequence[str], selected: Optional[str] = None
    ) -> None:
        self._combo.blockSignals(True)
        self._combo.clear()
        for opt in options:
            self._combo.addItem(str(opt))
        if selected is not None:
            idx: int = self._combo.findText(str(selected))
            if idx >= 0:
                self._combo.setCurrentIndex(idx)
        self._combo.blockSignals(False)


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
        obj_name: str = _BUTTON_VARIANT_MAP.get(variant.strip().lower(), "")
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
            spin.valueChanged.connect(lambda val, fn=on_change: _safe_call(fn, float(val)))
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
            combo.currentTextChanged.connect(lambda txt, fn=on_change: _safe_call(fn, str(txt)))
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


class CustomUICollapsibleSection(CustomUIWidget):
    """Expandable header + body container delegating `IUIContainer` calls to its body."""

    def __init__(
        self,
        parent: Optional[QWidget],
        *,
        title: str,
        collapsed: bool = False,
        spacing: int = 6,
        default_word_wrap: bool = True,
        owner_layout: Optional[QLayout] = None,
    ) -> None:
        wrapper = QWidget(parent)
        outer = QVBoxLayout(wrapper)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(4)

        self._title: str = str(title)
        self._collapsed: bool = bool(collapsed)

        header = QPushButton(wrapper)
        header.setStyleSheet(
            "QPushButton {"
            " background-color: rgba(255, 255, 255, 14);"
            " border: 1px solid rgba(255, 255, 255, 28);"
            " border-radius: 5px;"
            " padding: 5px 8px;"
            " text-align: left;"
            " font-weight: bold;"
            " font-size: 11px;"
            "}"
            "QPushButton:hover {"
            " background-color: rgba(255, 255, 255, 24);"
            " border: 1px solid rgba(148, 163, 184, 90);"
            "}"
        )
        header.clicked.connect(lambda _checked=False: self.set_collapsed(not self._collapsed))
        self._header: QPushButton = header
        outer.addWidget(header)

        self._body = CustomUIContainer(
            wrapper,
            orientation="vertical",
            spacing=spacing,
            margins=(6, 2, 2, 4),
            default_word_wrap=default_word_wrap,
        )
        outer.addWidget(self._body.widget)
        super().__init__(wrapper, owner_layout)
        self._sync_header()

    def _sync_header(self) -> None:
        prefix: str = "▸ " if self._collapsed else "▾ "
        self._header.setText(_escape_qt_text(f"{prefix}{self._title}"))
        self._body.widget.setVisible(not self._collapsed)

    def is_collapsed(self) -> bool:
        return self._collapsed

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = bool(collapsed)
        self._sync_header()

    def set_title(self, title: str) -> None:
        self._title = str(title)
        self._sync_header()

    def add_label(
        self,
        text: str,
        *,
        bold: bool = False,
        color: Optional[str] = None,
        font_size: Optional[int] = None,
        wrap: Optional[bool] = None,
    ) -> CustomUILabel:
        return self._body.add_label(
            text, bold=bold, color=color, font_size=font_size, wrap=wrap
        )

    def add_button(
        self,
        text: str,
        on_click: OptionalVoidCallback = None,
        *,
        variant: str = "default",
        tooltip: str = "",
        selected: bool = False,
    ) -> CustomUIButton:
        return self._body.add_button(
            text, on_click, variant=variant, tooltip=tooltip, selected=selected
        )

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
        return self._body.add_swatch_button(
            text, color, on_click,
            highlight_color=highlight_color,
            core_color=core_color,
            style=style,
            subtitle=subtitle,
            selected=selected,
            tooltip=tooltip,
        )

    def add_checkbox(
        self,
        label: str,
        checked: bool = False,
        on_change: OptionalBoolCallback = None,
        *,
        tooltip: str = "",
    ) -> CustomUICheckbox:
        return self._body.add_checkbox(label, checked, on_change, tooltip=tooltip)

    def add_slider(
        self,
        min_val: int = 0,
        max_val: int = 100,
        value: int = 0,
        on_change: OptionalIntCallback = None,
        *,
        label: str = "",
    ) -> CustomUISlider:
        return self._body.add_slider(min_val, max_val, value, on_change, label=label)

    def add_progress_bar(
        self,
        value: int = 0,
        max_val: int = 100,
        *,
        text_format: str = "%p%",
    ) -> CustomUIProgressBar:
        return self._body.add_progress_bar(value, max_val, text_format=text_format)

    def add_text_input(
        self,
        placeholder: str = "",
        value: str = "",
        on_change: OptionalStrCallback = None,
    ) -> CustomUITextInput:
        return self._body.add_text_input(placeholder, value, on_change)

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
        return self._body.add_number_input(
            min_val, max_val, value, step=step, decimals=decimals, on_change=on_change
        )

    def add_dropdown(
        self,
        options: Sequence[str],
        selected: Optional[str] = None,
        on_change: OptionalStrCallback = None,
    ) -> CustomUIDropdown:
        return self._body.add_dropdown(options, selected, on_change)

    def add_separator(self) -> CustomUIWidget:
        return self._body.add_separator()

    def add_row(self, *, spacing: int = 8) -> CustomUIContainer:
        return self._body.add_row(spacing=spacing)

    def add_column(self, *, spacing: int = 6) -> CustomUIContainer:
        return self._body.add_column(spacing=spacing)

    def add_grid(self, *, columns: int = 3, spacing: int = 6) -> CustomUIGrid:
        return self._body.add_grid(columns=columns, spacing=spacing)

    def add_collapsible_section(
        self,
        title: str,
        *,
        collapsed: bool = False,
        spacing: int = 6,
    ) -> CustomUICollapsibleSection:
        return self._body.add_collapsible_section(
            title, collapsed=collapsed, spacing=spacing
        )

    def clear(self) -> None:
        self._body.clear()
