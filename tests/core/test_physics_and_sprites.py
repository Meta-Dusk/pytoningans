"""Tests for sprite loading, frame caching, and frame physics helpers."""
from __future__ import annotations

from typing import TYPE_CHECKING

from pytoningans.core.constants import HitboxShapeKind
from pytoningans.core.mod_manager import ModManager
from pytoningans.core.mod_manager.physics import (
    get_frame_hitbox_shape,
    get_frame_physics,
)

if TYPE_CHECKING:
    from typing import Any, Optional
    from PySide6.QtGui import QPixmap


def test_sprite_load_frame_cache_and_clear(make_sample_mod: Any) -> None:
    mods_root = make_sample_mod("sprite_mod", name="Sprite Mod")
    mm = ModManager(mods_root.as_posix())
    try:
        assert mm.load_mod("sprite_mod")
        f0: Optional[QPixmap] = mm.get_frame("idle", 0)
        f0_cached: Optional[QPixmap] = mm.get_frame("idle", 0)
        assert f0 is not None
        assert f0.width() == 32
        assert f0.height() == 32
        assert f0 is f0_cached

        hold, hitbox = get_frame_physics(
            mm.animations,
            "idle",
            0,
            is_static=False,
            state_animations=mm.state_animations,
        )
        assert hitbox.width() > 0
        assert hitbox.height() > 0
        assert hold is not None

        shape: HitboxShapeKind = get_frame_hitbox_shape(
            mm.animations,
            "idle",
            0,
            is_static=False,
            state_animations=mm.state_animations,
        )
        assert shape in tuple(HitboxShapeKind)

        ModManager.clear_mod_cache("sprite_mod")
        assert "sprite_mod" not in ModManager._shared_sheets
    finally:
        ModManager.clear_mod_cache("sprite_mod")
