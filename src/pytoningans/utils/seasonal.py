"""Event-aware seasonal asset resolution (e.g., Festive icons Dec 1 - Jan 1)."""
from __future__ import annotations

from datetime import date
from enum import StrEnum, unique
from typing import TYPE_CHECKING, Optional

from .paths import get_asset_path

if TYPE_CHECKING:
    from pathlib import Path

__all__ = [
    "SeasonalEvent",
    "get_active_seasonal_event",
    "is_festive_season",
    "resolve_seasonal_asset_path",
]


@unique
class SeasonalEvent(StrEnum):
    """Supported calendar-driven asset override events."""

    FESTIVE = "festive"


def get_active_seasonal_event(
    today: Optional[date] = None,
) -> Optional[SeasonalEvent]:
    """Returns the active seasonal event for `today`, or `None` outside events."""
    d: date = today if today is not None else date.today()
    if d.month == 12 or (d.month == 1 and d.day == 1):
        return SeasonalEvent.FESTIVE
    return None


def is_festive_season(today: Optional[date] = None) -> bool:
    """Returns True during December 1 through January 1 (inclusive)."""
    return get_active_seasonal_event(today) == SeasonalEvent.FESTIVE


def resolve_seasonal_asset_path(
    rel_path: str,
    *,
    today: Optional[date] = None,
    event: Optional[SeasonalEvent] = None,
) -> Path:
    """
    Resolves `rel_path` against `assets/events/<event>/...` when a seasonal event
    is active and a matching override file exists; otherwise falls back to `rel_path`.
    """
    active_event: Optional[SeasonalEvent] = (
        event if event is not None else get_active_seasonal_event(today)
    )
    if active_event is not None:
        normalized: str = rel_path.replace("\\", "/").lstrip("/")
        sub_path: str = (
            normalized[len("assets/"):]
            if normalized.startswith("assets/")
            else normalized
        )
        event_path: Path = get_asset_path(
            f"assets/events/{active_event.value}/{sub_path}"
        )
        if event_path.exists():
            return event_path
    return get_asset_path(rel_path)
