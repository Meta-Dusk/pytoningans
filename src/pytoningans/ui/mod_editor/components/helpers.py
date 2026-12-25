"""Small reusable widget factory helpers for Mod Editor panels."""
from __future__ import annotations

from PySide6.QtWidgets import QDoubleSpinBox, QHBoxLayout, QLabel, QSpinBox, QWidget

from ...tool_tip import ToolTipLabel


def create_info_widget(widget: QWidget, tooltip_text: str) -> QWidget:
    combined_widget = QWidget()
    layout = QHBoxLayout(combined_widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(widget)
    layout.addWidget(ToolTipLabel(text="[?]", tooltip_text=tooltip_text))
    layout.addStretch()
    return combined_widget


def create_info_label(text: str, tooltip_text: str) -> QWidget:
    return create_info_widget(QLabel(text), tooltip_text)


def create_spinbox(min_val: int, max_val: int) -> QSpinBox:
    spin = QSpinBox()
    spin.setRange(min_val, max_val)
    return spin


def create_double_spinbox(
    min_val: float, max_val: float, step: float = 0.1, decimals: int = 1
) -> QDoubleSpinBox:
    spin = QDoubleSpinBox()
    spin.setRange(min_val, max_val)
    spin.setSingleStep(step)
    spin.setDecimals(decimals)
    return spin
