"""Interactive spotlight-guided tutorials for all major PyToNingans windows."""
from __future__ import annotations

from .callout_card import TutorialCalloutCard
from .manager import TutorialManager, create_titlebar_tour_button
from .models import (
    StepPrepareCallback,
    TargetWidgetGetter,
    TourDefinition,
    TourId,
    TourStep,
    WindowOpener,
)
from .spotlight import TutorialSpotlightOverlay
from .tours import get_tour_definition, list_all_tours
from .welcome_dialog import TutorialWelcomeDialog

__all__ = [
    "StepPrepareCallback",
    "TargetWidgetGetter",
    "TourDefinition",
    "TourId",
    "TourStep",
    "TutorialCalloutCard",
    "TutorialManager",
    "TutorialSpotlightOverlay",
    "TutorialWelcomeDialog",
    "WindowOpener",
    "create_titlebar_tour_button",
    "get_tour_definition",
    "list_all_tours",
]
