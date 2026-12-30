from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from ..audio import ModSoundBinding
from ..config_schema import CURRENT_CONFIG_VERSION, ModConfig
from ..constants import (
    AnimationMeta,
    AttackType,
    BehaviorType,
    DeathAnimation,
    EntityType,
)
from .cache import (
    clear_mod_cache,
    clear_shared_cache,
    shared_frame_cache,
    shared_sheets,
)
from .discovery import (
    IGNORED_MOD_FOLDERS,
    get_available_mods_with_type,
    get_available_packs,
    get_detailed_mod_list,
    invalidate_mod_list_cache,
)
from .loader_mixin import _ModLoaderMixin
from .media_mixin import _ModMediaMixin

if TYPE_CHECKING:
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtGui import QPixmap
    from ..api import BaseBehavior
    from ..constants import HitboxShapeKind
    from .cache import CacheKey
    from .discovery import ModEntryInfo
    from .modpack import ModPack


class ModManager(_ModLoaderMixin, _ModMediaMixin):
    """Core mod management system responsible for mod configuration, behaviors, and sprites."""

    _shared_frame_cache: dict[CacheKey, QPixmap] = shared_frame_cache
    """Class-level cache: (mod_name, x, y, width, height) -> sliced QPixmap."""

    _shared_sheets: dict[str, QPixmap] = shared_sheets
    """Class-level cache for full sprite sheets."""

    IGNORED_MOD_FOLDERS: set[str] = IGNORED_MOD_FOLDERS

    @classmethod
    def clear_shared_cache(cls) -> None:
        """Flushes the extracted master frames from memory."""
        clear_shared_cache()

    @classmethod
    def clear_mod_cache(cls, mod_folder: str) -> None:
        """Flushes cached sprite sheets and sliced frames for a specific mod folder."""
        clear_mod_cache(mod_folder)

    def __init__(self, mods_dir: str | Path = "assets/mods") -> None:
        self.mods_dir: Path = Path(mods_dir)
        self.current_mod_name: str = ""
        self.current_mod_folder: str = ""
        self.global_columns: int = 1
        self.global_rows: int = 1
        self.scale: float = 1.0
        self.smooth_scaling: bool = False
        self.is_static: bool = False
        self._static_physics_cache: Optional[tuple[QPoint, QRect]] = None
        self._static_hitbox_shape_cache: Optional[HitboxShapeKind] = None

        self.config_version: int = CURRENT_CONFIG_VERSION
        self.app_version: str = ""
        self.behavior_script: str = ""
        self.can_drag: bool = True
        self.rotate_on_drag: bool = True
        self.drag_rotation_angle: float = 22.0
        self.rotate_hitboxes: bool = False
        self.rotate_flying_hitboxes: bool = False
        self.bounciness: float = 0.0
        self.can_roll: bool = False
        self.slipperiness: float = 0.0
        self.solid_collision: bool = False
        self.allow_wall_climb: bool = True
        self.repeatable_use: bool = False
        self.can_fly: bool = False
        self.can_climb_walls: bool = False
        self.can_move_windows: bool = False
        self.window_move_mode: str = "attack"
        self.ignore_window_physics: bool = False
        self.max_health: int = 100
        self.attack_damage: int = 10
        self.attack_range: int = 50
        self.jump_height: int = 150
        self.move_speed: float = 2.0
        self.min_fall_distance: int = 32
        self.regen_rate: float = 0.0
        self.behavior_type: BehaviorType = BehaviorType.NEUTRAL
        self.attack_type: AttackType = AttackType.SINGLE
        self.max_targets: int = 1

        self.animations: dict[str, AnimationMeta] = {}
        self.state_animations: dict[str, str] = {}
        self._global_sheet: Optional[QPixmap] = None
        self.config: Optional[ModConfig] = None
        self.custom_behavior: Optional[BaseBehavior] = None

        self.plain_dialogue: list[str] = []
        self.death_dialogue: list[str] = []
        self.window_triggers: list[dict[str, Any]] = []
        self.sounds: dict[str, ModSoundBinding] = {}
        self.sound_mappings: dict[str, str] = {}

        self.death_animation: DeathAnimation = DeathAnimation.SPRITE
        self.auto_close_on_death: bool = False
        self.fade_in_on_spawn: bool = False
        self.instance_names: list[str] = []
        self.tags: list[str] = []
        self.dependencies: list[str] = []
        self.optional_dependencies: list[str] = []

        self.pack_id: Optional[str] = None
        self.pack: Optional[ModPack] = None
        self.sub_id: Optional[str] = None
        self._resolved_mod_path: Optional[Path] = None

        abs_mods_dir: str = str(self.mods_dir.resolve())
        if abs_mods_dir not in sys.path:
            sys.path.insert(0, abs_mods_dir)

    @property
    def is_bouncy(self) -> bool:
        """Backwards-compatible property indicating whether bounciness > 0."""
        return self.bounciness > 0.0

    @is_bouncy.setter
    def is_bouncy(self, value: bool) -> None:
        self.bounciness = 0.55 if value else 0.0

    @property
    def current_mod_path(self) -> Path:
        """Returns the full Path to the currently loaded mod's directory."""
        if self._resolved_mod_path is not None:
            return self._resolved_mod_path
        return self.mods_dir / self.current_mod_folder

    @property
    def entity_type(self) -> str:
        """Returns the entity type, defaulting to 'entity' for backward compatibility."""
        return self.config.entity_type if self.config is not None else EntityType.ENTITY

    def get_available_mods_with_type(
        self,
        *,
        force_refresh: bool = False,
        include_disabled: bool = False,
    ) -> dict[str, tuple[str, str]]:
        """Returns a dict mapping mod_id -> (display_name, entity_type)."""
        return get_available_mods_with_type(
            self.mods_dir,
            self.IGNORED_MOD_FOLDERS,
            force_refresh=force_refresh,
            include_disabled=include_disabled,
        )

    def get_available_packs(
        self, *, include_disabled: bool = False
    ) -> dict[str, ModPack]:
        """Returns a dict mapping pack_id -> ModPack for all modpacks."""
        return get_available_packs(
            self.mods_dir,
            self.IGNORED_MOD_FOLDERS,
            include_disabled=include_disabled,
        )

    def get_detailed_mod_list(
        self,
        *,
        force_refresh: bool = False,
        include_disabled: bool = False,
        on_progress: Optional[Any] = None,
    ) -> list[ModEntryInfo]:
        """Returns ModEntryInfo entries for standalone mods and pack sub-entities."""
        return get_detailed_mod_list(
            self.mods_dir,
            self.IGNORED_MOD_FOLDERS,
            force_refresh=force_refresh,
            include_disabled=include_disabled,
            on_progress=on_progress,
        )

    def invalidate_mod_list_cache(self) -> None:
        """Clears the cached mod list for this manager's mods directory."""
        invalidate_mod_list_cache(self.mods_dir)
