"""Revamped contextual Hints & Tips popup system."""
from __future__ import annotations

from .manager import HelpOpener, HintManager, install_global_hint_filter
from .models import HintSpec, clean_hint_title, hint_spec_from_text
from .popup import HintPopup
from .widgets import (
    HELP_TOPIC_PROPERTY,
    HINT_SPEC_PROPERTY,
    HINT_WRAPPER_PROPERTY,
    HintButton,
    attach_hint,
    create_hint_widget,
    create_section_header_with_hint,
    set_window_help_topic,
)

__all__ = [
    "HELP_TOPIC_PROPERTY",
    "HINT_SPEC_PROPERTY",
    "HINT_WRAPPER_PROPERTY",
    "HelpOpener",
    "HintButton",
    "HintManager",
    "HintPopup",
    "HintSpec",
    "attach_hint",
    "clean_hint_title",
    "create_hint_widget",
    "create_section_header_with_hint",
    "hint_spec_from_text",
    "install_global_hint_filter",
    "set_window_help_topic",
]
