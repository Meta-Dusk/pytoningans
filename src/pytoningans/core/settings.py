from __future__ import annotations

import json
from enum import StrEnum, unique
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Optional, Any

from PySide6.QtCore import QObject, Signal

from ..utils import get_settings_path


@unique
class HealthBarMode(StrEnum):
    ON_DAMAGE = "on_damage"
    ALWAYS = "always"
    HIDDEN = "hidden"


@unique
class WindowCollisionMode(StrEnum):
    ACCURATE = "accurate"
    UNOCCLUDED_ONLY = "unoccluded_only"


@unique
class ScreenshotSaveMode(StrEnum):
    SAVE_FILE = "save_file"
    SAVE_AND_COPY = "save_and_copy"
    COPY_ONLY = "copy_only"
    ASK_SAVE_AS = "ask_save_as"


@unique
class HardwareAccelerationMode(StrEnum):
    AUTO = "auto"
    OFF = "off"
    ALWAYS = "always"


@dataclass(slots=True, kw_only=True)
class AppSettings:
    """Global user preferences and application configuration settings."""
    health_bar_mode: str = HealthBarMode.ON_DAMAGE
    show_damage_numbers: bool = True
    show_health_numbers: bool = True
    enable_health_shake: bool = True
    particles_in_front_of_ui: bool = False
    auto_hide_delay_ms: int = 3000
    enable_window_physics: bool = True
    window_collision_mode: str = WindowCollisionMode.ACCURATE
    enable_taskbar_physics: bool = True
    avoid_window_spawn: bool = True
    spawn_area_mode: str = "screen"
    enable_debug_mode: bool = False
    enable_file_logging: bool = True
    max_log_files: int = 10
    show_fps: bool = False
    show_fps_verbose: bool = False
    enable_window_screenshots: bool = False
    screenshot_save_mode: str = ScreenshotSaveMode.SAVE_FILE
    mod_catalog_sort_by: str = "name"
    mod_catalog_sort_ascending: bool = True
    mod_catalog_view_mode: str = "folders"
    creator_name: str = "Modder"
    creator_bio: str = ""
    creator_avatar_path: str = ""
    online_mode: bool = False
    enable_discord_rpc: bool = False
    discord_client_id: str = ""
    check_updates_on_startup: bool = False
    skipped_update_version: str = ""
    max_entities: int = 0
    max_structures: int = 0
    max_items: int = 0
    preload_menus_on_startup: bool = False
    hardware_acceleration_mode: str = HardwareAccelerationMode.AUTO
    hardware_accel_threshold: int = 250
    enable_startup_animation: bool = True
    enable_shutdown_animation: bool = True
    enable_ui_animations: bool = True
    enable_audio: bool = True
    audio_muted: bool = False
    enable_ui_sounds: bool = True
    audio_master_volume: float = 0.6
    audio_sfx_volume: float = 1.0
    audio_ui_volume: float = 1.0
    audio_music_volume: float = 0.8
    audio_max_voices: int = 8
    tutorial_completed: bool = False
    keybinds: dict[str, str] = field(default_factory=dict)
    disabled_mods: list[str] = field(default_factory=list)
    disabled_packs: list[str] = field(default_factory=list)


class SettingsManager(QObject):
    settings_changed = Signal()
    _instance: Optional[SettingsManager] = None

    def __init__(self) -> None:
        super().__init__()
        self.settings: AppSettings = AppSettings()
        self.load()

    @classmethod
    def get(cls) -> SettingsManager:
        if cls._instance is None:
            cls._instance = SettingsManager()
        return cls._instance

    def load(self) -> None:
        path: Path = get_settings_path()
        if not path.exists():
            self.settings = AppSettings()
            return
        try:
            data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
            self.settings = AppSettings(
                health_bar_mode=data.get("health_bar_mode", HealthBarMode.ON_DAMAGE),
                show_damage_numbers=data.get("show_damage_numbers", True),
                show_health_numbers=data.get("show_health_numbers", True),
                enable_health_shake=data.get("enable_health_shake", True),
                particles_in_front_of_ui=data.get("particles_in_front_of_ui", False),
                auto_hide_delay_ms=data.get("auto_hide_delay_ms", 3000),
                enable_window_physics=data.get("enable_window_physics", True),
                window_collision_mode=data.get(
                    "window_collision_mode", WindowCollisionMode.ACCURATE
                ),
                enable_taskbar_physics=data.get("enable_taskbar_physics", True),
                avoid_window_spawn=data.get("avoid_window_spawn", True),
                spawn_area_mode=data.get("spawn_area_mode", "screen"),
                enable_debug_mode=data.get("enable_debug_mode", False),
                enable_file_logging=data.get("enable_file_logging", True),
                max_log_files=self._clamp_max_log_files(data.get("max_log_files", 10)),
                show_fps=data.get("show_fps", False),
                show_fps_verbose=bool(data.get("show_fps_verbose", False)),
                enable_window_screenshots=bool(
                    data.get("enable_window_screenshots", False)
                ),
                screenshot_save_mode=self._normalize_screenshot_mode(
                    data.get("screenshot_save_mode", ScreenshotSaveMode.SAVE_FILE)
                ),
                mod_catalog_sort_by=data.get("mod_catalog_sort_by", "name"),
                mod_catalog_sort_ascending=data.get("mod_catalog_sort_ascending", True),
                mod_catalog_view_mode=data.get("mod_catalog_view_mode", "folders"),
                creator_name=data.get("creator_name", "Modder"),
                creator_bio=data.get("creator_bio", ""),
                creator_avatar_path=data.get("creator_avatar_path", ""),
                online_mode=data.get("online_mode", False),
                enable_discord_rpc=data.get("enable_discord_rpc", False),
                discord_client_id=data.get("discord_client_id", ""),
                check_updates_on_startup=bool(
                    data.get("check_updates_on_startup", False)
                ),
                skipped_update_version=str(
                    data.get("skipped_update_version", "") or ""
                ).strip(),
                max_entities=self._clamp_entity_limit(data.get("max_entities", 0)),
                max_structures=self._clamp_entity_limit(data.get("max_structures", 0)),
                max_items=self._clamp_entity_limit(data.get("max_items", 0)),
                preload_menus_on_startup=bool(
                    data.get("preload_menus_on_startup", False)
                ),
                hardware_acceleration_mode=self._normalize_hw_accel_mode(
                    data.get(
                        "hardware_acceleration_mode",
                        HardwareAccelerationMode.AUTO,
                    )
                ),
                hardware_accel_threshold=self._clamp_hw_accel_threshold(
                    data.get("hardware_accel_threshold", 250)
                ),
                enable_startup_animation=bool(
                    data.get("enable_startup_animation", True)
                ),
                enable_shutdown_animation=bool(
                    data.get("enable_shutdown_animation", True)
                ),
                enable_ui_animations=bool(
                    data.get("enable_ui_animations", True)
                ),
                enable_audio=bool(data.get("enable_audio", True)),
                audio_muted=bool(data.get("audio_muted", False)),
                enable_ui_sounds=bool(data.get("enable_ui_sounds", True)),
                audio_master_volume=self._clamp_volume(
                    data.get("audio_master_volume", 0.6), default=0.6
                ),
                audio_sfx_volume=self._clamp_volume(
                    data.get("audio_sfx_volume", 1.0), default=1.0
                ),
                audio_ui_volume=self._clamp_volume(
                    data.get("audio_ui_volume", 1.0), default=1.0
                ),
                audio_music_volume=self._clamp_volume(
                    data.get("audio_music_volume", 0.8), default=0.8
                ),
                audio_max_voices=self._clamp_audio_voices(
                    data.get("audio_max_voices", 8)
                ),
                tutorial_completed=bool(data.get("tutorial_completed", False)),
                keybinds=self._normalize_keybinds(data.get("keybinds")),
                disabled_mods=self._normalize_id_list(data.get("disabled_mods")),
                disabled_packs=self._normalize_id_list(data.get("disabled_packs")),
            )
        except Exception as e:
            print(f"Warning: Failed to load settings from {path}: {e}")
            self.settings = AppSettings()

    def save(self) -> None:
        path: Path = get_settings_path()
        try:
            path.write_text(json.dumps(asdict(self.settings), indent=2), encoding="utf-8")
        except Exception as e:
            print(f"Warning: Failed to save settings to {path}: {e}")

    @staticmethod
    def _clamp_max_log_files(raw: Any) -> int:
        try:
            value = int(raw)
        except (TypeError, ValueError):
            value = 10
        return max(1, min(100, value))

    @staticmethod
    def _clamp_entity_limit(raw: Any) -> int:
        try:
            value = int(raw)
        except (TypeError, ValueError):
            value = 0
        return max(0, min(500, value))

    @staticmethod
    def _clamp_volume(raw: Any, default: float = 1.0) -> float:
        try:
            value = float(raw)
        except (TypeError, ValueError):
            value = default
        return max(0.0, min(1.0, round(value, 3)))

    @staticmethod
    def _clamp_audio_voices(raw: Any) -> int:
        try:
            value = int(raw)
        except (TypeError, ValueError):
            value = 8
        return max(1, min(32, value))

    def get_entity_limit(self, entity_type: str) -> int:
        """Returns the configured hard cap for an entity type (0 = unlimited)."""
        if entity_type == "structure":
            return self.settings.max_structures
        if entity_type == "item":
            return self.settings.max_items
        return self.settings.max_entities

    @staticmethod
    def _normalize_hw_accel_mode(raw: Any) -> str:
        valid: set[str] = {m.value for m in HardwareAccelerationMode}
        val: str = str(raw or "").strip().lower()
        return val if val in valid else HardwareAccelerationMode.AUTO

    @staticmethod
    def _clamp_hw_accel_threshold(raw: Any) -> int:
        try:
            value = int(raw)
        except (TypeError, ValueError):
            value = 250
        return max(50, min(5000, value))

    @staticmethod
    def _normalize_screenshot_mode(raw: Any) -> str:
        valid: set[str] = {m.value for m in ScreenshotSaveMode}
        val: str = str(raw or "").strip()
        return val if val in valid else ScreenshotSaveMode.SAVE_FILE

    @staticmethod
    def _normalize_id_list(raw: Any) -> list[str]:
        if not isinstance(raw, list):
            return []
        return sorted({
            str(item).strip()
            for item in raw
            if isinstance(item, str) and item.strip()
        })

    @staticmethod
    def _normalize_keybinds(raw: object) -> dict[str, str]:
        if not isinstance(raw, dict):
            return {}
        out: dict[str, str] = {}
        for k, v in raw.items():
            if not isinstance(k, str) or not isinstance(v, str):
                continue
            key: str = k.strip()
            if not key:
                continue
            out[key] = v.strip()
        return out

    def is_pack_disabled(self, pack_id: str) -> bool:
        """Returns True if `pack_id` is marked disabled in settings."""
        return pack_id in self.settings.disabled_packs

    def is_mod_disabled(
        self, mod_id: str, pack_id: Optional[str] = None
    ) -> bool:
        """Returns True if `mod_id` or its owning `pack_id` is disabled."""
        if mod_id in self.settings.disabled_mods:
            return True
        if pack_id and pack_id in self.settings.disabled_packs:
            return True
        return False

    def set_pack_disabled(self, pack_id: str, disabled: bool) -> bool:
        """Enables or disables a modpack by ID, persisting immediately."""
        cleaned: str = pack_id.strip()
        if not cleaned:
            return False
        current: set[str] = set(self.settings.disabled_packs)
        if disabled:
            if cleaned in current:
                return False
            current.add(cleaned)
        else:
            if cleaned not in current:
                return False
            current.remove(cleaned)
        self.update_settings(disabled_packs=sorted(current))
        return True

    def set_mod_disabled(self, mod_id: str, disabled: bool) -> bool:
        """Enables or disables a standalone or sub-mod by ID."""
        cleaned: str = mod_id.strip()
        if not cleaned:
            return False
        current: set[str] = set(self.settings.disabled_mods)
        if disabled:
            if cleaned in current:
                return False
            current.add(cleaned)
        else:
            if cleaned not in current:
                return False
            current.remove(cleaned)
        self.update_settings(disabled_mods=sorted(current))
        return True

    def update_settings(
        self,
        health_bar_mode: Optional[str] = None,
        show_damage_numbers: Optional[bool] = None,
        show_health_numbers: Optional[bool] = None,
        enable_health_shake: Optional[bool] = None,
        particles_in_front_of_ui: Optional[bool] = None,
        auto_hide_delay_ms: Optional[int] = None,
        enable_window_physics: Optional[bool] = None,
        window_collision_mode: Optional[str] = None,
        enable_taskbar_physics: Optional[bool] = None,
        avoid_window_spawn: Optional[bool] = None,
        spawn_area_mode: Optional[str] = None,
        enable_debug_mode: Optional[bool] = None,
        enable_file_logging: Optional[bool] = None,
        max_log_files: Optional[int] = None,
        show_fps: Optional[bool] = None,
        show_fps_verbose: Optional[bool] = None,
        enable_window_screenshots: Optional[bool] = None,
        screenshot_save_mode: Optional[str] = None,
        mod_catalog_sort_by: Optional[str] = None,
        mod_catalog_sort_ascending: Optional[bool] = None,
        mod_catalog_view_mode: Optional[str] = None,
        creator_name: Optional[str] = None,
        creator_bio: Optional[str] = None,
        creator_avatar_path: Optional[str] = None,
        online_mode: Optional[bool] = None,
        enable_discord_rpc: Optional[bool] = None,
        discord_client_id: Optional[str] = None,
        check_updates_on_startup: Optional[bool] = None,
        skipped_update_version: Optional[str] = None,
        max_entities: Optional[int] = None,
        max_structures: Optional[int] = None,
        max_items: Optional[int] = None,
        preload_menus_on_startup: Optional[bool] = None,
        hardware_acceleration_mode: Optional[str] = None,
        hardware_accel_threshold: Optional[int] = None,
        enable_startup_animation: Optional[bool] = None,
        enable_shutdown_animation: Optional[bool] = None,
        enable_ui_animations: Optional[bool] = None,
        enable_audio: Optional[bool] = None,
        audio_muted: Optional[bool] = None,
        enable_ui_sounds: Optional[bool] = None,
        audio_master_volume: Optional[float] = None,
        audio_sfx_volume: Optional[float] = None,
        audio_ui_volume: Optional[float] = None,
        audio_music_volume: Optional[float] = None,
        audio_max_voices: Optional[int] = None,
        tutorial_completed: Optional[bool] = None,
        keybinds: Optional[dict[str, str]] = None,
        disabled_mods: Optional[list[str]] = None,
        disabled_packs: Optional[list[str]] = None,
    ) -> None:
        changed: bool = False
        if (
            health_bar_mode is not None and
            self.settings.health_bar_mode != health_bar_mode
        ):
            self.settings.health_bar_mode = health_bar_mode
            changed = True
        if (
            show_damage_numbers is not None and
            self.settings.show_damage_numbers != show_damage_numbers
        ):
            self.settings.show_damage_numbers = show_damage_numbers
            changed = True
        if (
            show_health_numbers is not None and
            self.settings.show_health_numbers != show_health_numbers
        ):
            self.settings.show_health_numbers = show_health_numbers
            changed = True
        if (
            enable_health_shake is not None and
            self.settings.enable_health_shake != enable_health_shake
        ):
            self.settings.enable_health_shake = enable_health_shake
            changed = True
        if (
            particles_in_front_of_ui is not None and
            self.settings.particles_in_front_of_ui != particles_in_front_of_ui
        ):
            self.settings.particles_in_front_of_ui = particles_in_front_of_ui
            changed = True
        if (
            auto_hide_delay_ms is not None and
            self.settings.auto_hide_delay_ms != auto_hide_delay_ms
        ):
            self.settings.auto_hide_delay_ms = auto_hide_delay_ms
            changed = True
        if (
            enable_window_physics is not None and
            self.settings.enable_window_physics != enable_window_physics
        ):
            self.settings.enable_window_physics = enable_window_physics
            changed = True
        if (
            window_collision_mode is not None and
            self.settings.window_collision_mode != window_collision_mode
        ):
            self.settings.window_collision_mode = window_collision_mode
            changed = True
        if (
            enable_taskbar_physics is not None and
            self.settings.enable_taskbar_physics != enable_taskbar_physics
        ):
            self.settings.enable_taskbar_physics = enable_taskbar_physics
            changed = True
        if (
            avoid_window_spawn is not None and
            self.settings.avoid_window_spawn != avoid_window_spawn
        ):
            self.settings.avoid_window_spawn = avoid_window_spawn
            changed = True
        if (
            spawn_area_mode is not None and
            self.settings.spawn_area_mode != spawn_area_mode
        ):
            self.settings.spawn_area_mode = spawn_area_mode
            changed = True
        if (
            enable_debug_mode is not None and
            self.settings.enable_debug_mode != enable_debug_mode
        ):
            self.settings.enable_debug_mode = enable_debug_mode
            changed = True
        if (
            enable_file_logging is not None and
            self.settings.enable_file_logging != enable_file_logging
        ):
            self.settings.enable_file_logging = enable_file_logging
            changed = True
        if max_log_files is not None:
            clamped_logs: int = self._clamp_max_log_files(max_log_files)
            if self.settings.max_log_files != clamped_logs:
                self.settings.max_log_files = clamped_logs
                changed = True
        if show_fps is not None and self.settings.show_fps != show_fps:
            self.settings.show_fps = show_fps
            changed = True
        if (
            show_fps_verbose is not None
            and self.settings.show_fps_verbose != show_fps_verbose
        ):
            self.settings.show_fps_verbose = show_fps_verbose
            changed = True
        if (
            enable_window_screenshots is not None
            and self.settings.enable_window_screenshots != enable_window_screenshots
        ):
            self.settings.enable_window_screenshots = enable_window_screenshots
            changed = True
        if screenshot_save_mode is not None:
            norm_mode: str = self._normalize_screenshot_mode(screenshot_save_mode)
            if self.settings.screenshot_save_mode != norm_mode:
                self.settings.screenshot_save_mode = norm_mode
                changed = True
        if (
            mod_catalog_sort_by is not None and
            self.settings.mod_catalog_sort_by != mod_catalog_sort_by
        ):
            self.settings.mod_catalog_sort_by = mod_catalog_sort_by
            changed = True
        if (
            mod_catalog_sort_ascending is not None and
            self.settings.mod_catalog_sort_ascending != mod_catalog_sort_ascending
        ):
            self.settings.mod_catalog_sort_ascending = mod_catalog_sort_ascending
            changed = True
        if (
            mod_catalog_view_mode is not None and
            self.settings.mod_catalog_view_mode != mod_catalog_view_mode
        ):
            self.settings.mod_catalog_view_mode = mod_catalog_view_mode
            changed = True
        if (
            creator_name is not None and
            self.settings.creator_name != creator_name.strip()
        ):
            self.settings.creator_name = creator_name.strip()
            changed = True
        if creator_bio is not None and self.settings.creator_bio != creator_bio.strip():
            self.settings.creator_bio = creator_bio.strip()
            changed = True
        if (
            creator_avatar_path is not None and
            self.settings.creator_avatar_path != creator_avatar_path.strip()
        ):
            self.settings.creator_avatar_path = creator_avatar_path.strip()
            changed = True
        if online_mode is not None and self.settings.online_mode != online_mode:
            self.settings.online_mode = online_mode
            changed = True
        if (
            enable_discord_rpc is not None and
            self.settings.enable_discord_rpc != enable_discord_rpc
        ):
            self.settings.enable_discord_rpc = enable_discord_rpc
            changed = True
        if (
            discord_client_id is not None and
            self.settings.discord_client_id != discord_client_id.strip()
        ):
            self.settings.discord_client_id = discord_client_id.strip()
            changed = True
        if (
            check_updates_on_startup is not None and
            self.settings.check_updates_on_startup != check_updates_on_startup
        ):
            self.settings.check_updates_on_startup = check_updates_on_startup
            changed = True
        if skipped_update_version is not None:
            cleaned_skip: str = skipped_update_version.strip()
            if self.settings.skipped_update_version != cleaned_skip:
                self.settings.skipped_update_version = cleaned_skip
                changed = True
        if max_entities is not None:
            clamped_ent: int = self._clamp_entity_limit(max_entities)
            if self.settings.max_entities != clamped_ent:
                self.settings.max_entities = clamped_ent
                changed = True
        if max_structures is not None:
            clamped_struct: int = self._clamp_entity_limit(max_structures)
            if self.settings.max_structures != clamped_struct:
                self.settings.max_structures = clamped_struct
                changed = True
        if max_items is not None:
            clamped_items: int = self._clamp_entity_limit(max_items)
            if self.settings.max_items != clamped_items:
                self.settings.max_items = clamped_items
                changed = True
        if (
            preload_menus_on_startup is not None and
            self.settings.preload_menus_on_startup != preload_menus_on_startup
        ):
            self.settings.preload_menus_on_startup = preload_menus_on_startup
            changed = True
        if hardware_acceleration_mode is not None:
            norm_hw: str = self._normalize_hw_accel_mode(hardware_acceleration_mode)
            if self.settings.hardware_acceleration_mode != norm_hw:
                self.settings.hardware_acceleration_mode = norm_hw
                changed = True
        if hardware_accel_threshold is not None:
            clamped_hw: int = self._clamp_hw_accel_threshold(hardware_accel_threshold)
            if self.settings.hardware_accel_threshold != clamped_hw:
                self.settings.hardware_accel_threshold = clamped_hw
                changed = True
        if (
            enable_startup_animation is not None and
            self.settings.enable_startup_animation != enable_startup_animation
        ):
            self.settings.enable_startup_animation = enable_startup_animation
            changed = True
        if (
            enable_shutdown_animation is not None and
            self.settings.enable_shutdown_animation != enable_shutdown_animation
        ):
            self.settings.enable_shutdown_animation = enable_shutdown_animation
            changed = True
        if (
            enable_ui_animations is not None and
            self.settings.enable_ui_animations != enable_ui_animations
        ):
            self.settings.enable_ui_animations = enable_ui_animations
            changed = True
        if enable_audio is not None and self.settings.enable_audio != enable_audio:
            self.settings.enable_audio = enable_audio
            changed = True
        if audio_muted is not None and self.settings.audio_muted != audio_muted:
            self.settings.audio_muted = audio_muted
            changed = True
        if (
            enable_ui_sounds is not None and
            self.settings.enable_ui_sounds != enable_ui_sounds
        ):
            self.settings.enable_ui_sounds = enable_ui_sounds
            changed = True
        if audio_master_volume is not None:
            clamped_master: float = self._clamp_volume(audio_master_volume, default=0.6)
            if self.settings.audio_master_volume != clamped_master:
                self.settings.audio_master_volume = clamped_master
                changed = True
        if audio_sfx_volume is not None:
            clamped_sfx: float = self._clamp_volume(audio_sfx_volume, default=1.0)
            if self.settings.audio_sfx_volume != clamped_sfx:
                self.settings.audio_sfx_volume = clamped_sfx
                changed = True
        if audio_ui_volume is not None:
            clamped_ui: float = self._clamp_volume(audio_ui_volume, default=1.0)
            if self.settings.audio_ui_volume != clamped_ui:
                self.settings.audio_ui_volume = clamped_ui
                changed = True
        if audio_music_volume is not None:
            clamped_music: float = self._clamp_volume(audio_music_volume, default=0.8)
            if self.settings.audio_music_volume != clamped_music:
                self.settings.audio_music_volume = clamped_music
                changed = True
        if audio_max_voices is not None:
            clamped_voices: int = self._clamp_audio_voices(audio_max_voices)
            if self.settings.audio_max_voices != clamped_voices:
                self.settings.audio_max_voices = clamped_voices
                changed = True
        if (
            tutorial_completed is not None and
            self.settings.tutorial_completed != tutorial_completed
        ):
            self.settings.tutorial_completed = tutorial_completed
            changed = True
        if keybinds is not None:
            norm_binds: dict[str, str] = self._normalize_keybinds(keybinds)
            if self.settings.keybinds != norm_binds:
                self.settings.keybinds = norm_binds
                changed = True
        if disabled_mods is not None:
            norm_mods = self._normalize_id_list(disabled_mods)
            if self.settings.disabled_mods != norm_mods:
                self.settings.disabled_mods = norm_mods
                changed = True
        if disabled_packs is not None:
            norm_packs = self._normalize_id_list(disabled_packs)
            if self.settings.disabled_packs != norm_packs:
                self.settings.disabled_packs = norm_packs
                changed = True

        if changed:
            self.save()
            self.settings_changed.emit()

    def reset_to_defaults(self) -> None:
        self.settings = AppSettings()
        self.save()
        self.settings_changed.emit()
