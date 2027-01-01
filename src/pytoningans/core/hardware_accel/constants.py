"""Shared bitmask flag and shape-kind constants for batched particle acceleration."""
from __future__ import annotations

_FLAG_BOUNCE: int = 1
_FLAG_COLLIDE_WINDOWS: int = 2
_FLAG_FADE_OUT: int = 4
_FLAG_DESTROY_ON_WINDOW: int = 8

_SHAPE_DOT: int = 0
_SHAPE_SQUARE: int = 1
_SHAPE_GLOW: int = 2
_SHAPE_RING: int = 3
