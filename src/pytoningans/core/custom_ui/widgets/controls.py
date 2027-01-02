"""Basic Qt-backed Custom UI control handles (label, button, slider, inputs, etc.)."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Sequence

from .base import CustomUIWidget
from .helpers import _escape_qt_text

if TYPE_CHECKING:
    from PySide6.QtWidgets import (
        QCheckBox,
        QComboBox,
        QDoubleSpinBox,
        QLabel,
        QLayout,
        QLineEdit,
        QProgressBar,
        QPushButton,
        QSlider,
        QWidget,
    )

__all__ = [
    "CustomUILabel",
    "CustomUIButton",
    "CustomUICheckbox",
    "CustomUISlider",
    "CustomUIProgressBar",
    "CustomUITextInput",
    "CustomUINumberInput",
    "CustomUIDropdown",
]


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
