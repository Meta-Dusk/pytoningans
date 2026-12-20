"""Concrete Qt-backed handles and container builders for the Custom UI API."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, Optional, Sequence

if TYPE_CHECKING:
    from pytoningans.core.api.ui import (
        OptionalBoolCallback,
        OptionalFloatCallback,
        OptionalIntCallback,
        OptionalStrCallback,
        OptionalVoidCallback,
    )

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

if TYPE_CHECKING:
    from PySide6.QtWidgets import QLayoutItem


_BUTTON_VARIANT_MAP: dict[str, str] = {
    "primary": "PrimaryBtn",
    "success": "SuccessBtn",
    "danger": "DangerBtn",
    "info": "InfoBtn",
    "secondary": "SecondaryBtn",
}


def _safe_call(
    callback: Optional[Callable[..., Any]], *args: Any
) -> None:
    if callback is None:
        return
    try:
        callback(*args)
    except Exception as e:
        print(f"Custom UI Callback Error: {e}")


class CustomUIWidget:
    """
    Base handle wrapping a QWidget created through the Custom UI API.
    """

    def __init__(
        self, widget: QWidget,
        owner_layout: Optional[QBoxLayout] = None
    ) -> None:
        self._widget: QWidget = widget
        self._owner_layout: Optional[QBoxLayout] = owner_layout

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
        self, label: QLabel,
        owner_layout: Optional[QBoxLayout] = None
    ) -> None:
        super().__init__(label, owner_layout)
        self._label: QLabel = label

    def get_text(self) -> str:
        return self._label.text()

    def set_text(self, text: str) -> None:
        self._label.setText(str(text))


class CustomUIButton(CustomUIWidget):
    def __init__(
        self, button: QPushButton,
        owner_layout: Optional[QBoxLayout] = None
    ) -> None:
        super().__init__(button, owner_layout)
        self._button: QPushButton = button

    def get_text(self) -> str:
        return self._button.text()

    def set_text(self, text: str) -> None:
        self._button.setText(str(text))


class CustomUICheckbox(CustomUIWidget):
    def __init__(
        self, checkbox: QCheckBox,
        owner_layout: Optional[QBoxLayout] = None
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
        owner_layout: Optional[QBoxLayout] = None,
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
        self, bar: QProgressBar,
        owner_layout: Optional[QBoxLayout] = None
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
        self, line_edit: QLineEdit,
        owner_layout: Optional[QBoxLayout] = None
    ) -> None:
        super().__init__(line_edit, owner_layout)
        self._line_edit: QLineEdit = line_edit

    def get_value(self) -> str:
        return self._line_edit.text()

    def set_value(self, value: str) -> None:
        self._line_edit.setText(str(value))


class CustomUINumberInput(CustomUIWidget):
    def __init__(
        self, spinbox: QDoubleSpinBox,
        owner_layout: Optional[QBoxLayout] = None
    ) -> None:
        super().__init__(spinbox, owner_layout)
        self._spinbox: QDoubleSpinBox = spinbox

    def get_value(self) -> float:
        return float(self._spinbox.value())

    def set_value(self, value: float) -> None:
        self._spinbox.setValue(float(value))


class CustomUIDropdown(CustomUIWidget):
    def __init__(
        self, combo: QComboBox,
        owner_layout: Optional[QBoxLayout] = None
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
    """
    Composable Qt container implementing the
    `IUIContainer` builder protocol.
    """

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
        self._layout: QBoxLayout = (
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
    def layout(self) -> QBoxLayout:
        return self._layout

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
        should_wrap: bool = (
            self._default_word_wrap
            if wrap is None else bool(wrap)
        )
        lbl.setWordWrap(should_wrap)
        if should_wrap:
            lbl.setMinimumWidth(0)
            lbl.setSizePolicy(
                QSizePolicy.Policy.Preferred,
                QSizePolicy.Policy.Minimum
            )
        else:
            lbl.setSizePolicy(
                QSizePolicy.Policy.Preferred,
                QSizePolicy.Policy.Fixed
            )
        styles: list[str] = []
        if bold:
            styles.append("font-weight: bold;")
        if color:
            styles.append(f"color: {color};")
        if font_size is not None:
            styles.append(f"font-size: {int(font_size)}px;")
        if styles:
            lbl.setStyleSheet(" ".join(styles))
        self._layout.addWidget(lbl)
        return CustomUILabel(lbl, self._layout)

    def add_button(
        self,
        text: str,
        on_click: OptionalVoidCallback = None,
        *,
        variant: str = "default",
        tooltip: str = "",
    ) -> CustomUIButton:
        btn = QPushButton(str(text), self._root)
        obj_name: Optional[str] = _BUTTON_VARIANT_MAP.get(
            variant.strip().lower()
        )
        if obj_name:
            btn.setObjectName(obj_name)
        if tooltip:
            btn.setToolTip(tooltip)
        if on_click is not None:
            btn.clicked.connect(
                lambda _checked=False,
                cb=on_click: _safe_call(cb)
            )
        self._layout.addWidget(btn)
        return CustomUIButton(btn, self._layout)

    def add_checkbox(
        self,
        label: str,
        checked: bool = False,
        on_change: OptionalBoolCallback = None,
        *,
        tooltip: str = "",
    ) -> CustomUICheckbox:
        cb = QCheckBox(str(label), self._root)
        cb.setChecked(bool(checked))
        if tooltip:
            cb.setToolTip(tooltip)
        if on_change is not None:
            cb.toggled.connect(
                lambda val,
                fn=on_change: _safe_call(fn, bool(val))
            )
        self._layout.addWidget(cb)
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
        val_lbl.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        row.addWidget(val_lbl)

        def _handle_change(v: int) -> None:
            val_lbl.setText(str(v))
            _safe_call(on_change, int(v))

        slider.valueChanged.connect(_handle_change)
        self._layout.addWidget(wrapper)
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
        self._layout.addWidget(bar)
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
            edit.textChanged.connect(
                lambda txt, fn=on_change: _safe_call(fn, str(txt))
            )
        self._layout.addWidget(edit)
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
        self._layout.addWidget(spin)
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
        self._layout.addWidget(combo)
        return CustomUIDropdown(combo, self._layout)

    def add_separator(self) -> CustomUIWidget:
        sep = QFrame(self._root)
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setObjectName("MenuSeparator")
        self._layout.addWidget(sep)
        return CustomUIWidget(sep, self._layout)

    def add_row(self, *, spacing: int = 8) -> CustomUIContainer:
        sub = CustomUIContainer(
            self._root,
            orientation="horizontal",
            spacing=spacing,
            default_word_wrap=self._default_word_wrap,
        )
        self._layout.addWidget(sub.widget)
        return sub

    def add_column(self, *, spacing: int = 6) -> CustomUIContainer:
        sub = CustomUIContainer(
            self._root,
            orientation="vertical",
            spacing=spacing,
            default_word_wrap=self._default_word_wrap,
        )
        self._layout.addWidget(sub.widget)
        return sub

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
