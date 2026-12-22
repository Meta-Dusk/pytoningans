"""Self-documenting procedural shape descriptors for particles and emitters."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Union

if TYPE_CHECKING:
    from ...types import ColorType


@dataclass(frozen=True, slots=True)
class DotShape:
    """Solid anti-aliased circular dot particle texture."""

    radius: int = 6
    """Circle radius in pixels (minimum 1)."""
    color: ColorType = "white"
    """Fill color (`str`, `Colors`, `IColor`, or RGB/RGBA tuple)."""


@dataclass(frozen=True, slots=True)
class SquareShape:
    """Solid square particle texture."""

    size: int = 10
    """Square side length in pixels (minimum 1)."""
    color: ColorType = "white"
    """Fill color (`str`, `Colors`, `IColor`, or RGB/RGBA tuple)."""


@dataclass(frozen=True, slots=True, kw_only=True)
class RingShape:
    """Hollow anti-aliased circular ring particle texture."""

    radius: int = 10
    """Outer ring radius in pixels (minimum 1)."""
    thickness: int = 2
    """Stroke thickness in pixels (minimum 1)."""
    color: ColorType = "white"
    """Stroke color (`str`, `Colors`, `IColor`, or RGB/RGBA tuple)."""


@dataclass(frozen=True, slots=True, kw_only=True)
class GlowCircleShape:
    """Radial-gradient glowing circle particle texture."""

    radius: int = 15
    """Gradient radius in pixels (minimum 1)."""
    core_color: ColorType = "white"
    """Center color of the radial gradient."""
    outer_color: ColorType = "transparent"
    """Outer edge color of the radial gradient."""


type ProceduralShape = Union[DotShape, SquareShape, RingShape, GlowCircleShape]
