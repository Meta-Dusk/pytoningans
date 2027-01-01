"""Shared UI layout helpers for the Settings dialog."""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QScrollArea, QWidget


def create_separator(parent: Optional[QWidget] = None) -> QFrame:
    """Creates a horizontal menu separator line."""
    sep = QFrame(parent)
    sep.setFrameShape(QFrame.Shape.HLine)
    sep.setObjectName("MenuSeparator")
    return sep


def create_empty_tab_scroll(parent: Optional[QWidget] = None) -> QScrollArea:
    """Creates a borderless scroll area ready for deferred tab attachment."""
    scroll = QScrollArea(parent)
    scroll.setObjectName("SettingsTabScroll")
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    scroll.viewport().setObjectName("SettingsTabViewport")
    return scroll


def wrap_tab_in_scroll(
    widget: QWidget,
    parent: Optional[QWidget] = None,
) -> QScrollArea:
    """
    Wraps tab content in a borderless scroll area so contents never get clipped
    on small screens or high DPI.
    """
    scroll: QScrollArea = create_empty_tab_scroll(parent)
    widget.setObjectName("SettingsTabContent")
    scroll.setWidget(widget)
    return scroll
