from __future__ import annotations

import json, sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtGui import QPixmap

from ..audio import (
    ModSoundBinding,
    parse_mod_sounds,
    parse_sound_mappings,
    serialize_mod_sounds,
)
from ..config_schema import (
    CURRENT_CONFIG_VERSION, BehaviorConfig, DialogueConfig, ModConfig,
)
from ...utils.paths import get_app_version
from ..constants import (
    AnimationMeta, AttackType, BehaviorType, DeathAnimation, EntityType,
)
from .behavior_loader import compile_behavior_mod
from .cache import (
    clear_mod_cache, clear_shared_cache, shared_frame_cache, shared_sheets
)
from .config_io import (
    ensure_config_file, ensure_fallback_animations, generate_animations_enum,
    parse_animations, parse_state_animations, resolve_animation_meta,
    resolve_animation_name, save_config_file, sync_static_physics,
)
from .discovery import (
    IGNORED_MOD_FOLDERS, get_available_mods_with_type, get_detailed_mod_list,
    get_available_packs, invalidate_mod_list_cache, resolve_mod_path,
)
from .dependencies import normalize_dependency_list
from .modpack import ModPackRegistry
from .physics import (
    get_frame_extra_hitbox_specs,
    get_frame_extra_hitboxes,
    get_frame_hitbox_shape,
    get_frame_hold_point,
    get_frame_physics,
)
from .sprites import bake_sprite_sheet, get_frame, resize_sprite_sheet, resolve_dimensions

if TYPE_CHECKING:
    from PySide6.QtCore import QPoint, QRect
    from ..constants import HitboxShapeKind
    from .modpack import ModPack
    from .discovery import ModEntryInfo
    from .cache import CacheKey
    from ..api import BaseBehavior

# TODO: Refactor ModManager to be more modular or have mixins
class ModManager:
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

        # Inject the mods folder into Python's runtime path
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

    def load_mod(self, mod_folder_name: str, *, compile_behavior: bool = True) -> bool:
        """Loads a mod folder by name or namespaced pack ID, parsing configuration and loading sprite sheet."""
        if mod_folder_name.lower() in self.IGNORED_MOD_FOLDERS:
            return False

        self.current_mod_folder = mod_folder_name

        # Resolve path using discovery helper (handles both standalone and modpack IDs)
        resolved = resolve_mod_path(self.mods_dir, mod_folder_name)
        resolved_path, pack_id, sub_id = resolved.mod_dir, resolved.pack_id, resolved.sub_id
        mod_path: Path
        if resolved_path is not None and resolved_path.exists():
            mod_path = resolved_path
            self._resolved_mod_path = resolved_path
            self.pack_id = pack_id
            self.sub_id = sub_id
            if pack_id and compile_behavior:
                pack_dir = self.mods_dir / pack_id
                self.pack = ModPackRegistry.get_or_load(pack_dir)
            else:
                self.pack = None
        else:
            mod_path = self.mods_dir / mod_folder_name
            self._resolved_mod_path = mod_path
            self.pack_id = None
            self.sub_id = None
            self.pack = None

        config_path: Path = mod_path / "config.json"
        sprite_path: Path = mod_path / "sprite_sheet.png"

        if not sprite_path.exists():
            return False

        # AUTO-SCAFFOLD USING SCHEMA
        ensure_config_file(config_path, mod_folder_name)

        # Unconditionally load into memory
        with open(config_path, "r", encoding="utf-8") as f:
            data: dict[str, Any] = json.load(f)

        entity_type: str = data.get("entity_type", EntityType.ENTITY)
        behavior_data: dict[str, Any] = data.get("behavior", {})
        tags: list[str] = data.get("tags", behavior_data.get("tags", []))
        self.tags = [t.lower().strip() for t in tags if t.strip()]
        self.dependencies = normalize_dependency_list(data.get("dependencies"))
        self.optional_dependencies = normalize_dependency_list(
            data.get("optional_dependencies")
        )

        self._static_physics_cache = None
        self._static_hitbox_shape_cache = None
        self.is_static = data.get("is_static", False)
        if not self.is_static and entity_type in (EntityType.ITEM, EntityType.STRUCTURE):
            if data.get("columns", 1) == 1 and data.get("rows", 1) == 1:
                self.is_static = True

        raw_scale = data.get("scale", 1.0)
        try:
            parsed_scale = max(0.1, min(10.0, float(raw_scale)))
        except (TypeError, ValueError):
            parsed_scale = 1.0
        parsed_smooth = bool(data.get("smooth_scaling", False))

        parsed_app_version: str = str(data.get("app_version") or "").strip()
        parsed_behavior_script: str = str(data.get("behavior_script") or "").strip()
        # Parse optional mod sound hooks before constructing ModConfig
        self.sounds = parse_mod_sounds(data.get("sounds"))
        self.sound_mappings = parse_sound_mappings(
            data.get("sound_mappings"), self.sounds
        )

        # Instantiate the config to store the entity type
        self.config = ModConfig(
            name=data.get("name", mod_folder_name),
            entity_type=entity_type,
            is_static=self.is_static,
            tags=self.tags,
            dependencies=self.dependencies,
            optional_dependencies=self.optional_dependencies,
            version=data.get("version", CURRENT_CONFIG_VERSION),
            app_version=parsed_app_version,
            columns=data.get("columns", 1),
            rows=data.get("rows", 1),
            scale=parsed_scale,
            smooth_scaling=parsed_smooth,
            behavior_script=parsed_behavior_script,
            sounds=serialize_mod_sounds(self.sounds),
            sound_mappings=dict(self.sound_mappings),
        )

        # Extract into flat variables
        self.current_mod_name = data.get("name", mod_folder_name)
        self.global_columns = data.get("columns", 1)
        self.global_rows = data.get("rows", 1)
        self.scale = parsed_scale
        self.smooth_scaling = parsed_smooth
        self.behavior_script = parsed_behavior_script
        self.config_version = data.get("version", 1)
        self.app_version = parsed_app_version

        self.can_drag = behavior_data.get("can_drag", True)
        self.rotate_on_drag = bool(behavior_data.get("rotate_on_drag", True))
        raw_drag_angle = behavior_data.get("drag_rotation_angle", 22.0)
        try:
            self.drag_rotation_angle = max(0.0, min(90.0, float(raw_drag_angle)))
        except (TypeError, ValueError):
            self.drag_rotation_angle = 22.0
        self.rotate_hitboxes = bool(behavior_data.get("rotate_hitboxes", False))
        self.rotate_flying_hitboxes = bool(behavior_data.get("rotate_flying_hitboxes", False))
        if "bounciness" in behavior_data:
            try:
                self.bounciness = max(0.0, min(1.0, float(behavior_data["bounciness"])))
            except (TypeError, ValueError):
                self.bounciness = 0.0
        elif behavior_data.get("is_bouncy", False):
            self.bounciness = 0.55
        else:
            self.bounciness = 0.0
        self.can_roll = bool(behavior_data.get("can_roll", False))
        try:
            self.slipperiness = max(
                0.0, min(1.0, float(behavior_data.get("slipperiness", 0.0)))
            )
        except (TypeError, ValueError):
            self.slipperiness = 0.0
        self.solid_collision = bool(behavior_data.get("solid_collision", False))
        self.allow_wall_climb = bool(behavior_data.get("allow_wall_climb", True))
        self.repeatable_use = bool(behavior_data.get("repeatable_use", False))
        self.can_fly = behavior_data.get("can_fly", False)
        self.can_climb_walls = behavior_data.get("can_climb_walls", False)
        self.can_move_windows = behavior_data.get("can_move_windows", False)
        self.window_move_mode = behavior_data.get("window_move_mode", "attack")
        self.ignore_window_physics = behavior_data.get("ignore_window_physics", False)

        self.max_health = behavior_data.get("max_health", 100)
        self.attack_damage = behavior_data.get("attack_damage", 10)
        self.attack_range = behavior_data.get("attack_range", 50)
        self.jump_height = behavior_data.get("jump_height", 15)
        self.move_speed = float(behavior_data.get("move_speed", 2.0))
        try:
            self.min_fall_distance = max(
                0, min(500, int(behavior_data.get("min_fall_distance", 32)))
            )
        except (TypeError, ValueError):
            self.min_fall_distance = 32
        self.regen_rate = float(behavior_data.get("regen_rate", 0.0))

        raw_behavior_type: str = behavior_data.get("type", "neutral")
        try:
            self.behavior_type = BehaviorType(raw_behavior_type)
        except ValueError:
            self.behavior_type = BehaviorType.NEUTRAL

        raw_attack_type: str = behavior_data.get("attack_type", "single")
        try:
            self.attack_type = AttackType(raw_attack_type)
        except ValueError:
            self.attack_type = AttackType.SINGLE

        self.max_targets = behavior_data.get("max_targets", 1)

        raw_death_anim: str = behavior_data.get("death_animation", "sprite")
        try:
            self.death_animation = DeathAnimation(raw_death_anim)
        except ValueError:
            self.death_animation = DeathAnimation.SPRITE

        self.auto_close_on_death = behavior_data.get("auto_close_on_death", False)
        self.fade_in_on_spawn = behavior_data.get("fade_in_on_spawn", False)
        self.instance_names = list(behavior_data.get("instance_names", []))

        anim_data: dict[str, Any] = data.get("animations", {})
        is_legacy: bool = ("state_animations" not in data) and (self.config_version < 11)
        self.animations = parse_animations(anim_data, self.entity_type, is_legacy=is_legacy)
        if is_legacy:
            ensure_fallback_animations(self.animations, self.entity_type, self.global_columns)
        self.state_animations = parse_state_animations(
            data.get("state_animations"), self.animations, is_legacy=is_legacy
        )
        if not (mod_path / "animations.py").exists():
            try:
                generate_animations_enum(mod_path, self.animations)
            except Exception as e:
                print(f"Failed to generate animations.py for {mod_folder_name}: {e}")

        # For static entities, ensure baseline physics and overrides match idle across all states
        if self.is_static:
            sync_static_physics(self.animations)

        dialogue_data: dict[str, list[Any]] = data.get("dialogue", {})
        self.plain_dialogue = dialogue_data.get("plain_dialogue", ["..."])
        self.death_dialogue = dialogue_data.get(
            "death_dialogue", ["Ugh...", "I'll be back...", "Farewell..."]
        )
        self.window_triggers = dialogue_data.get("window_triggers", [])

        self.custom_behavior = None
        if compile_behavior:
            self._compile_behavior_mod(mod_folder_name, mod_path)

        if mod_folder_name not in shared_sheets:
            with open(sprite_path, "rb") as f:
                sheet = QPixmap()
                sheet.loadFromData(f.read())

            if not sheet.isNull():
                shared_sheets[mod_folder_name] = sheet

        self._global_sheet = shared_sheets.get(mod_folder_name)
        if self._global_sheet is None:
            return False

        self._resolve_dimensions()
        return True

    def _compile_behavior_mod(self, mod_folder_name: str, mod_path: Path) -> None:
        self.custom_behavior = compile_behavior_mod(
            mod_folder_name,
            mod_path,
            self.entity_type,
            pack=self.pack,
            behavior_script=self.behavior_script,
        )

    def build_config(
        self,
        name: Optional[str] = None,
        *,
        app_version: Optional[str] = None,
    ) -> ModConfig:
        """
        Constructs a ModConfig snapshot from current state without mutating or writing.
        """
        target_name: str = name if name is not None else self.current_mod_name
        target_app_ver: str = (
            app_version if app_version is not None else self.app_version
        )
        return ModConfig(
            name=target_name,
            entity_type=self.entity_type,
            is_static=self.is_static,
            tags=list(self.tags),
            dependencies=list(self.dependencies),
            optional_dependencies=list(self.optional_dependencies),
            version=CURRENT_CONFIG_VERSION,
            app_version=target_app_ver,
            columns=self.global_columns,
            rows=self.global_rows,
            scale=self.scale,
            smooth_scaling=self.smooth_scaling,
            behavior_script=self.behavior_script,
            behavior=BehaviorConfig(
                type=self.behavior_type,
                can_drag=self.can_drag,
                rotate_on_drag=self.rotate_on_drag,
                drag_rotation_angle=self.drag_rotation_angle,
                rotate_hitboxes=self.rotate_hitboxes,
                rotate_flying_hitboxes=self.rotate_flying_hitboxes,
                bounciness=self.bounciness,
                can_roll=self.can_roll,
                slipperiness=self.slipperiness,
                solid_collision=self.solid_collision,
                allow_wall_climb=self.allow_wall_climb,
                repeatable_use=self.repeatable_use,
                can_fly=self.can_fly,
                can_climb_walls=self.can_climb_walls,
                can_move_windows=self.can_move_windows,
                window_move_mode=self.window_move_mode,
                ignore_window_physics=self.ignore_window_physics,
                max_health=self.max_health,
                attack_damage=self.attack_damage,
                attack_range=self.attack_range,
                jump_height=self.jump_height,
                move_speed=self.move_speed,
                min_fall_distance=self.min_fall_distance,
                regen_rate=self.regen_rate,
                attack_type=self.attack_type,
                max_targets=self.max_targets,
                death_animation=self.death_animation,
                auto_close_on_death=self.auto_close_on_death,
                fade_in_on_spawn=self.fade_in_on_spawn,
                instance_names=list(self.instance_names),
            ),
            animations={str(anim): meta for anim, meta in self.animations.items()},
            state_animations={
                str(k): str(v) for k, v in self.state_animations.items() if v
            },
            dialogue=DialogueConfig(
                plain_dialogue=list(self.plain_dialogue),
                death_dialogue=list(self.death_dialogue),
                window_triggers=list(self.window_triggers),
            ),
            sounds=serialize_mod_sounds(self.sounds),
            sound_mappings=dict(self.sound_mappings),
        )

    def save_mod_config(
        self,
        mod_folder_name: str,
        name: str,
        *,
        sync_pack: bool = True,
        invalidate_cache: bool = True,
    ) -> None:
        """Saves current settings into config.json in the mod's directory."""
        mod_path: Path
        if self._resolved_mod_path is not None:
            mod_path = self._resolved_mod_path
        else:
            resolved: Optional[Path] = resolve_mod_path(self.mods_dir, mod_folder_name).mod_dir
            mod_path = (
                resolved if resolved is not None else (self.mods_dir / mod_folder_name)
            )
        config_path: Path = mod_path / "config.json"

        if self.is_static:
            sync_static_physics(self.animations)
        self._static_physics_cache = None
        self._static_hitbox_shape_cache = None

        current_app_ver: str = get_app_version()
        self.app_version = current_app_ver
        config = self.build_config(name, app_version=current_app_ver)

        self.config = config
        save_config_file(config_path, config)
        if self.pack_id and sync_pack:
            from .modpack import sync_pack_manifest

            pack_dir: Path = (
                self.pack.folder_path
                if self.pack is not None
                else (self.mods_dir / self.pack_id)
            )
            if (pack_dir / "pack.json").is_file():
                sync_pack_manifest(pack_dir)
        if invalidate_cache:
            self.invalidate_mod_list_cache()
        try:
            generate_animations_enum(mod_path, self.animations)
        except Exception as e:
            print(f"Failed to generate animations.py for {mod_folder_name}: {e}")

    def resolve_animation_name(
        self,
        state: str,
        *,
        anim_override: Optional[str] = None,
    ) -> str:
        """
        Resolves the active animation name for an entity state or explicit
        animation override.
        """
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
        """Resolves AnimationMeta for an entity state or explicit visual animation override."""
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
        """
        Crops and returns the specific animation frame from the
        sprite sheet with caching.
        """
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
        """
        Permanently bakes all crop/stride settings into a new
        uniform sprite sheet file.
        """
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
        """
        Resizes sprite_sheet.png and optionally scales animation
        metadata proportionally.
        """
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
            if (
                self._static_physics_cache is not None and
                anim_override is None
            ):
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
        """
        Returns the custom Item Hold Anchor Point for
        the current frame if configured, or None.
        """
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
        """
        Returns the primary collision hitbox shape
        kind for the current frame.
        """
        if self.is_static:
            if (
                self._static_hitbox_shape_cache is not None and
                anim_override is None
            ):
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
        """
        Returns normalized (tag, QRect) additional/tagged hitboxes for
        the current frame.
        """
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
        """
        Returns normalized (tag, QRect, HitboxShapeKind)
        additional/tagged hitboxes.
        """
        return get_frame_extra_hitbox_specs(
            self.animations,
            state,
            tick_index,
            self.is_static,
            state_animations=self.state_animations,
            anim_override=anim_override,
        )
