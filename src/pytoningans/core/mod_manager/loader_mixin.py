"""Config loading, behavior compilation, and saving mixin for `ModManager`."""
from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtGui import QPixmap

from ...utils.paths import get_app_version
from ..audio import (
    ModSoundBinding,
    parse_mod_sounds,
    parse_sound_mappings,
    serialize_mod_sounds,
)
from ..config_schema import (
    CURRENT_CONFIG_VERSION,
    BehaviorConfig,
    DialogueConfig,
    ModConfig,
)
from ..constants import (
    AnimationMeta,
    AttackType,
    BehaviorType,
    DeathAnimation,
    EntityType,
)
from .behavior_loader import compile_behavior_mod
from .cache import shared_sheets
from .config_io import (
    ensure_config_file,
    ensure_fallback_animations,
    generate_animations_enum,
    parse_animations,
    parse_state_animations,
    sync_static_physics,
)
from .dependencies import normalize_dependency_list
from .discovery import resolve_mod_path
from .modpack import ModPackRegistry

if TYPE_CHECKING:
    from PySide6.QtCore import QPoint, QRect
    from ..api import BaseBehavior
    from ..constants import HitboxShapeKind
    from .modpack import ModPack


class _ModLoaderMixin:
    """Handles mod location resolution, config parsing/building/saving, and sheet loading."""

    if TYPE_CHECKING:
        IGNORED_MOD_FOLDERS: set[str]
        mods_dir: Path
        current_mod_name: str
        current_mod_folder: str
        global_columns: int
        global_rows: int
        scale: float
        smooth_scaling: bool
        is_static: bool
        _static_physics_cache: Optional[tuple[QPoint, QRect]]
        _static_hitbox_shape_cache: Optional[HitboxShapeKind]
        config_version: int
        app_version: str
        behavior_script: str
        can_drag: bool
        rotate_on_drag: bool
        drag_rotation_angle: float
        rotate_hitboxes: bool
        rotate_flying_hitboxes: bool
        bounciness: float
        can_roll: bool
        slipperiness: float
        solid_collision: bool
        allow_wall_climb: bool
        repeatable_use: bool
        can_fly: bool
        can_climb_walls: bool
        can_move_windows: bool
        window_move_mode: str
        ignore_window_physics: bool
        max_health: int
        attack_damage: int
        attack_range: int
        jump_height: int
        move_speed: float
        min_fall_distance: int
        regen_rate: float
        behavior_type: BehaviorType
        attack_type: AttackType
        max_targets: int
        animations: dict[str, AnimationMeta]
        state_animations: dict[str, str]
        _global_sheet: Optional[QPixmap]
        config: Optional[ModConfig]
        custom_behavior: Optional[BaseBehavior]
        plain_dialogue: list[str]
        death_dialogue: list[str]
        window_triggers: list[dict[str, Any]]
        sounds: dict[str, ModSoundBinding]
        sound_mappings: dict[str, str]
        death_animation: DeathAnimation
        auto_close_on_death: bool
        fade_in_on_spawn: bool
        instance_names: list[str]
        tags: list[str]
        dependencies: list[str]
        optional_dependencies: list[str]
        pack_id: Optional[str]
        pack: Optional[ModPack]
        sub_id: Optional[str]
        _resolved_mod_path: Optional[Path]

        @property
        def entity_type(self) -> str: ...
        def _resolve_dimensions(self) -> None: ...
        def invalidate_mod_list_cache(self) -> None: ...

    def _resolve_mod_location(
        self, mod_folder_name: str, *, compile_behavior: bool
    ) -> Path:
        resolved = resolve_mod_path(self.mods_dir, mod_folder_name)
        resolved_path, pack_id, sub_id = (
            resolved.mod_dir,
            resolved.pack_id,
            resolved.sub_id,
        )
        if resolved_path is not None and resolved_path.exists():
            self._resolved_mod_path = resolved_path
            self.pack_id = pack_id
            self.sub_id = sub_id
            if pack_id and compile_behavior:
                self.pack = ModPackRegistry.get_or_load(self.mods_dir / pack_id)
            else:
                self.pack = None
            return resolved_path

        mod_path: Path = self.mods_dir / mod_folder_name
        self._resolved_mod_path = mod_path
        self.pack_id = None
        self.sub_id = None
        self.pack = None
        return mod_path

    def _apply_behavior_config(self, behavior_data: dict[str, Any]) -> None:
        self.can_drag = behavior_data.get("can_drag", True)
        self.rotate_on_drag = bool(behavior_data.get("rotate_on_drag", True))
        raw_drag_angle = behavior_data.get("drag_rotation_angle", 22.0)
        try:
            self.drag_rotation_angle = max(0.0, min(90.0, float(raw_drag_angle)))
        except (TypeError, ValueError):
            self.drag_rotation_angle = 22.0
        self.rotate_hitboxes = bool(behavior_data.get("rotate_hitboxes", False))
        self.rotate_flying_hitboxes = bool(
            behavior_data.get("rotate_flying_hitboxes", False)
        )
        if "bounciness" in behavior_data:
            try:
                self.bounciness = max(
                    0.0, min(1.0, float(behavior_data["bounciness"]))
                )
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

        try:
            self.behavior_type = BehaviorType(behavior_data.get("type", "neutral"))
        except ValueError:
            self.behavior_type = BehaviorType.NEUTRAL
        try:
            self.attack_type = AttackType(behavior_data.get("attack_type", "single"))
        except ValueError:
            self.attack_type = AttackType.SINGLE
        self.max_targets = behavior_data.get("max_targets", 1)
        try:
            self.death_animation = DeathAnimation(
                behavior_data.get("death_animation", "sprite")
            )
        except ValueError:
            self.death_animation = DeathAnimation.SPRITE

        self.auto_close_on_death = behavior_data.get("auto_close_on_death", False)
        self.fade_in_on_spawn = behavior_data.get("fade_in_on_spawn", False)
        self.instance_names = list(behavior_data.get("instance_names", []))

    def _apply_animations_and_dialogue(
        self, mod_folder_name: str, mod_path: Path, data: dict[str, Any]
    ) -> None:
        anim_data: dict[str, Any] = data.get("animations", {})
        is_legacy: bool = ("state_animations" not in data) and (self.config_version < 11)
        self.animations = parse_animations(
            anim_data, self.entity_type, is_legacy=is_legacy
        )
        if is_legacy:
            ensure_fallback_animations(
                self.animations, self.entity_type, self.global_columns
            )
        self.state_animations = parse_state_animations(
            data.get("state_animations"), self.animations, is_legacy=is_legacy
        )
        if not (mod_path / "animations.py").exists():
            try:
                generate_animations_enum(mod_path, self.animations)
            except Exception as e:
                print(f"Failed to generate animations.py for {mod_folder_name}: {e}")

        if self.is_static:
            sync_static_physics(self.animations)

        dialogue_data: dict[str, list[Any]] = data.get("dialogue", {})
        self.plain_dialogue = dialogue_data.get("plain_dialogue", ["..."])
        self.death_dialogue = dialogue_data.get(
            "death_dialogue", ["Ugh...", "I'll be back...", "Farewell..."]
        )
        self.window_triggers = dialogue_data.get("window_triggers", [])

    def _load_sprite_sheet(self, mod_folder_name: str, sprite_path: Path) -> bool:
        if mod_folder_name not in shared_sheets:
            with open(sprite_path, "rb") as f:
                sheet = QPixmap()
                sheet.loadFromData(f.read())
            if not sheet.isNull():
                shared_sheets[mod_folder_name] = sheet

        self._global_sheet = shared_sheets.get(mod_folder_name)
        return self._global_sheet is not None

    def load_mod(self, mod_folder_name: str, *, compile_behavior: bool = True) -> bool:
        """Loads a mod folder by name or namespaced pack ID, parsing config and sprite sheet."""
        if mod_folder_name.lower() in self.IGNORED_MOD_FOLDERS:
            return False

        self.current_mod_folder = mod_folder_name
        mod_path: Path = self._resolve_mod_location(
            mod_folder_name, compile_behavior=compile_behavior
        )
        config_path: Path = mod_path / "config.json"
        sprite_path: Path = mod_path / "sprite_sheet.png"
        if not sprite_path.exists():
            return False

        ensure_config_file(config_path, mod_folder_name)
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

        try:
            parsed_scale: float = max(0.1, min(10.0, float(data.get("scale", 1.0))))
        except (TypeError, ValueError):
            parsed_scale = 1.0
        parsed_smooth = bool(data.get("smooth_scaling", False))
        parsed_app_version: str = str(data.get("app_version") or "").strip()
        parsed_behavior_script: str = str(data.get("behavior_script") or "").strip()

        self.sounds = parse_mod_sounds(data.get("sounds"))
        self.sound_mappings = parse_sound_mappings(
            data.get("sound_mappings"), self.sounds
        )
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

        self.current_mod_name = data.get("name", mod_folder_name)
        self.global_columns = data.get("columns", 1)
        self.global_rows = data.get("rows", 1)
        self.scale = parsed_scale
        self.smooth_scaling = parsed_smooth
        self.behavior_script = parsed_behavior_script
        self.config_version = data.get("version", 1)
        self.app_version = parsed_app_version

        self._apply_behavior_config(behavior_data)
        self._apply_animations_and_dialogue(mod_folder_name, mod_path, data)

        self.custom_behavior = None
        if compile_behavior:
            self._compile_behavior_mod(mod_folder_name, mod_path)

        if not self._load_sprite_sheet(mod_folder_name, sprite_path):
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
        """Constructs a ModConfig snapshot from current state without mutating or writing."""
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
            resolved: Optional[Path] = resolve_mod_path(
                self.mods_dir, mod_folder_name
            ).mod_dir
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
        from .config_io import save_config_file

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
