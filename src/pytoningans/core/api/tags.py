"""Tag metadata definitions shared between the engine and modpacks."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True, kw_only=True)
class TagContext:
    """Describes a semantic or behavioral tag for entities, items, or structures."""

    tag: str
    description: str
    applies_to: tuple[str, ...] = ()
    source: str = ""
