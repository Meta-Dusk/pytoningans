"""Data models for guided interactive tutorials across PyToNingans windows."""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum, unique
from typing import TYPE_CHECKING, Callable, Optional

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget


@unique
class TourId(StrEnum):
    """Identifiers for every interactive window walkthrough tour."""

    CONTROL_PANEL = "control_panel"
    MOD_MANAGER_HUB = "mod_manager_hub"
    MOD_EDITOR = "mod_editor"
    SPRITE_EDITOR = "sprite_editor"
    MOD_BROWSER = "mod_browser"
    SETTINGS = "settings"
    MOD_SETTINGS = "mod_settings"


type TargetWidgetGetter = Callable[[QWidget], Optional[QWidget]]
type StepPrepareCallback = Callable[[QWidget], None]
type WindowOpener = Callable[[], Optional[QWidget]]


@dataclass(frozen=True, slots=True, kw_only=True)
class TourStep:
    """Single highlighted step inside an interactive window tour."""

    step_id: str
    title: str
    body: str
    target_getter: TargetWidgetGetter
    tips: tuple[str, ...] = ()
    prepare: Optional[StepPrepareCallback] = None
    optional: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class TourDefinition:
    """Complete sequence of steps for touring one application window."""

    tour_id: TourId
    title: str
    subtitle: str
    steps: tuple[TourStep, ...]
    help_topic: Optional[str] = None
