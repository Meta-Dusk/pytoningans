from __future__ import annotations

from PySide6.QtWidgets import QFrame, QLabel

from pytoningans.ui.hints import clean_hint_title, create_hint_widget, hint_spec_from_text


def create_info_row(label_text: str, tooltip_text: str):
    """Helper creating a compact label with a clickable `?` HintButton."""
    lbl = QLabel(label_text)
    lbl.setObjectName("ContextMenuSection")
    spec = hint_spec_from_text(
        clean_hint_title(label_text, fallback="Entity Tip"),
        tooltip_text,
        category="Entity Tip",
        help_topic="builtin:quickstart",
    )
    return create_hint_widget(lbl, spec, spacing=6)


def create_separator() -> QFrame:
    """Creates a standardized theme divider line."""
    sep = QFrame()
    sep.setObjectName("MenuSeparator")
    sep.setFrameShape(QFrame.Shape.HLine)
    return sep
