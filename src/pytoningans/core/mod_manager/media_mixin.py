"""Animation, sprite slicing, and frame physics delegation mixin for `ModManager`."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from .config_io import resolve_animation_meta, resolve_animation_name
from .physics import (
    get_frame_extra_hitbox_specs,
    get_frame_extra_hitboxes,
    get_frame_hitbox_shape,
    get_frame_hold_point,
    get_frame_physics,
)
from .sprites import bake_sprite_sheet, get_frame, resize_sprite_sheet, resolve_dimensions

if TYPE_CHECKING:
    from pathlib import Path
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtGui import QPixmap
    from ..constants import AnimationMeta, HitboxShapeKind


class _ModMediaMixin:
    """Provides animation resolution, sprite-sheet transforms, and physics queries."""

    if TYPE_CHECKING:
        mods_dir: Path
        current_mod_name: str
        current_mod_folder: str
        global_columns: int
        global_rows: int
        is_static: bool
        _static_physics_cache: Optional[tuple[QPoint, QRect]]
        _static_hitbox_shape_cache: Optional[HitboxShapeKind]
        animations: dict[str, AnimationMeta]
        state_animations: dict[str, str]
        _global_sheet: Optional[QPixmap]

        def save_mod_config(
            self,
            mod_folder_name: str,
            name: str,
            *,
            sync_pack: bool = True,
            invalidate_cache: bool = True,
        ) -> None: ...
        def invalidate_mod_list_cache(self) -> None: ...

    def resolve_animation_name(
        self,
        state: str,
        *,
        anim_override: Optional[str] = None,
    ) -> str:
        """Resolves the active animation name for an entity state or animation override."""
        return resolve_animation_name(
            self.animations,
            self.state_animations,
            state,
            anim_override=anim_override,
        )

    def resolve_animation_meta(
        self,
        state: str,
        *,
        anim_override: Optional[str] = None,
        fallback_first_frame: bool = True,
    ) -> Optional[AnimationMeta]:
        """Resolves AnimationMeta for an entity state or explicit visual override."""
        return resolve_animation_meta(
            self.animations,
            self.state_animations,
            state,
            anim_override=anim_override,
            fallback_first_frame=fallback_first_frame,
        )

    def get_frame(
        self,
        state: str,
        tick_index: int,
        *,
        anim_override: Optional[str] = None,
    ) -> Optional[QPixmap]:
        """Crops and returns the specific animation frame from the sprite sheet with caching."""
        return get_frame(
            self._global_sheet,
            self.current_mod_name,
            self.animations,
            state,
            tick_index,
            state_animations=self.state_animations,
            anim_override=anim_override,
        )

    def bake_sprite_sheet(self) -> bool:
        """Permanently bakes all crop/stride settings into a new uniform sprite sheet."""
        baked = bake_sprite_sheet(
            self.mods_dir,
            self.current_mod_folder,
            self._global_sheet,
            self.global_columns,
            self.global_rows,
            self.animations,
        )
        if baked.success and baked.sheet is not None:
            self._global_sheet = baked.sheet
            self.global_columns = baked.columns
            self.global_rows = baked.rows
            self._static_physics_cache = None
            self._static_hitbox_shape_cache = None
            self._resolve_dimensions()
            self.save_mod_config(self.current_mod_folder, self.current_mod_name)
            self.invalidate_mod_list_cache()
            return True
        return False

    def resize_sprite_sheet(
        self,
        new_width: int,
        new_height: int,
        *,
        smooth: bool = False,
        scale_metadata: bool = True,
    ) -> bool:
        """Resizes sprite_sheet.png and optionally scales animation metadata."""
        success, new_sheet = resize_sprite_sheet(
            self.mods_dir,
            self.current_mod_folder,
            self._global_sheet,
            new_width,
            new_height,
            self.animations,
            smooth=smooth,
            scale_metadata=scale_metadata,
        )
        if success and new_sheet is not None:
            self._global_sheet = new_sheet
            self._static_physics_cache = None
            self._static_hitbox_shape_cache = None
            self._resolve_dimensions()
            self.save_mod_config(self.current_mod_folder, self.current_mod_name)
            self.invalidate_mod_list_cache()
            return True
        return False

    def _resolve_dimensions(self) -> None:
        """Pre-computes tile and frame extraction dimensions."""
        resolve_dimensions(
            self._global_sheet,
            self.global_columns,
            self.global_rows,
            self.animations,
        )

    def get_frame_physics(
        self,
        state: str,
        tick_index: int,
        *,
        anim_override: Optional[str] = None,
    ) -> tuple[QPoint, QRect]:
        """Returns the (Anchor Point, Hitbox Rect) for the current frame."""
        if self.is_static:
            if self._static_physics_cache is not None and anim_override is None:
                return self._static_physics_cache
            result: tuple[QPoint, QRect] = get_frame_physics(
                self.animations,
                state,
                tick_index,
                self.is_static,
                state_animations=self.state_animations,
                anim_override=anim_override,
            )
            if anim_override is None:
                self._static_physics_cache = result
            return result

        return get_frame_physics(
            self.animations,
            state,
            tick_index,
            self.is_static,
            state_animations=self.state_animations,
            anim_override=anim_override,
        )

    def get_frame_hold_point(
        self,
        state: str,
        tick_index: int,
        *,
        anim_override: Optional[str] = None,
    ) -> Optional[QPoint]:
        """Returns the custom Item Hold Anchor Point for the current frame, or None."""
        return get_frame_hold_point(
            self.animations,
            state,
            tick_index,
            self.is_static,
            state_animations=self.state_animations,
            anim_override=anim_override,
        )

    def get_frame_hitbox_shape(
        self,
        state: str,
        tick_index: int,
        *,
        anim_override: Optional[str] = None,
    ) -> HitboxShapeKind:
        """Returns the primary collision hitbox shape kind for the current frame."""
        if self.is_static:
            if self._static_hitbox_shape_cache is not None and anim_override is None:
                return self._static_hitbox_shape_cache
            shape: HitboxShapeKind = get_frame_hitbox_shape(
                self.animations,
                state,
                tick_index,
                self.is_static,
                state_animations=self.state_animations,
                anim_override=anim_override,
            )
            if anim_override is None:
                self._static_hitbox_shape_cache = shape
            return shape

        return get_frame_hitbox_shape(
            self.animations,
            state,
            tick_index,
            self.is_static,
            state_animations=self.state_animations,
            anim_override=anim_override,
        )

    def get_frame_extra_hitboxes(
        self,
        state: str,
        tick_index: int,
        *,
        anim_override: Optional[str] = None,
    ) -> list[tuple[str, QRect]]:
        """Returns normalized (tag, QRect) additional hitboxes for the current frame."""
        return get_frame_extra_hitboxes(
            self.animations,
            state,
            tick_index,
            self.is_static,
            state_animations=self.state_animations,
            anim_override=anim_override,
        )

    def get_frame_extra_hitbox_specs(
        self,
        state: str,
        tick_index: int,
        *,
        anim_override: Optional[str] = None,
    ) -> list[tuple[str, QRect, HitboxShapeKind]]:
        """Returns normalized (tag, QRect, HitboxShapeKind) additional hitboxes."""
        return get_frame_extra_hitbox_specs(
            self.animations,
            state,
            tick_index,
            self.is_static,
            state_animations=self.state_animations,
            anim_override=anim_override,
        )
