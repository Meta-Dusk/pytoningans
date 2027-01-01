"""Small reusable widget factory helpers for Mod Editor panels."""
from __future__ import annotations

from typing import Optional

from PySide6.QtWidgets import QDoubleSpinBox, QLabel, QSpinBox, QWidget

from ...hints import (
    HintSpec,
    clean_hint_title,
    create_hint_widget,
    hint_spec_from_text,
)


def create_info_widget(
    widget: QWidget,
    tooltip_text: str,
    *,
    title: Optional[str] = None,
    tips: tuple[str, ...] = (),
    shortcuts: tuple[str, ...] = (),
    help_topic: Optional[str] = "builtin:mod_editor",
    category: str = "Editor Tip",
) -> QWidget:
    """Pairs `widget` with a clickable `HintButton` and `F1` contextual hint."""
    derived_title: str = title or ""
    if not derived_title and isinstance(widget, QLabel):
        derived_title = clean_hint_title(widget.text(), fallback="Editor Tip")
    if not derived_title:
        derived_title = "Editor Tip"

    base_spec: HintSpec = hint_spec_from_text(
        derived_title,
        tooltip_text,
        category=category,
        shortcuts=shortcuts,
        help_topic=help_topic,
    )
    if tips:
        merged_tips: tuple[str, ...] = base_spec.tips + tips
        base_spec = HintSpec(
            title=base_spec.title,
            summary=base_spec.summary,
            tips=merged_tips,
            shortcuts=base_spec.shortcuts,
            category=base_spec.category,
            help_topic=base_spec.help_topic,
        )
    return create_hint_widget(widget, base_spec, spacing=5)


def create_info_label(
    text: str,
    tooltip_text: str,
    *,
    tips: tuple[str, ...] = (),
    shortcuts: tuple[str, ...] = (),
    help_topic: Optional[str] = "builtin:mod_editor",
    category: str = "Editor Tip",
) -> QWidget:
    return create_info_widget(
        QLabel(text),
        tooltip_text,
        title=clean_hint_title(text, fallback="Editor Tip"),
        tips=tips,
        shortcuts=shortcuts,
        help_topic=help_topic,
        category=category,
    )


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
