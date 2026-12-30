import json
import shutil
from dataclasses import dataclass
from pathlib import Path

from typing import Any, Optional
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QPainter, QPixmap

from ...core.audio import (
    MAX_SOUND_FILE_BYTES,
    SUPPORTED_AUDIO_EXTENSIONS,
    ModSoundBinding,
    play_mod_sound_event,
)
from ...core.mod_manager import (
    ModManager,
    ModPackRegistry,
    normalize_dependency_list,
    resolve_mod_path,
)
from ...core.constants import AnimationMeta

@dataclass(frozen=True, slots=True, kw_only=True)
class SheetInfo:
    """Lightweight DTO containing sprite sheet and base tile dimensions."""

    width: int
    height: int
    tile_width: int
    tile_height: int


@dataclass(frozen=True, slots=True, kw_only=True)
class RawPreviewFrame:
    """Lightweight DTO returned for interactive sprite-sheet crop previews."""

    canvas: Optional[QPixmap]
    crop_rect: QRect
    origin_offset: QPoint
    cell_rect: QRect


class ModEditorController:
    """Handles data bridging between the UI and the ModManager."""
    def __init__(self, mod_manager: ModManager) -> None:
        self.manager: ModManager = mod_manager
        self._pack_dependencies: list[str] = []
        self._pack_optional_dependencies: list[str] = []
        self._saved_snapshot: Optional[str] = None

    def compute_state_snapshot(self) -> str:
        """Returns a canonical JSON snapshot of editable mod and pack dependency state."""
        payload: dict[str, Any] = {
            "config": self.manager.build_config(
                self.manager.current_mod_name, app_version=""
            ).to_dict(),
            "pack_dependencies": list(self._pack_dependencies),
            "pack_optional_dependencies": list(self._pack_optional_dependencies),
        }
        return json.dumps(payload, sort_keys=True, default=str)

    def mark_clean(self) -> None:
        """Records the current state as saved/clean for unsaved-changes tracking."""
        self._saved_snapshot = self.compute_state_snapshot()

    def clear_snapshot(self) -> None:
        """Clears the saved baseline snapshot when no mod is loaded."""
        self._saved_snapshot = None

    def has_unsaved_changes(self) -> bool:
        """Returns True if current editable state differs from the last saved snapshot."""
        if self._saved_snapshot is None:
            return False
        return self.compute_state_snapshot() != self._saved_snapshot

    def get_mod_list(self) -> dict[str, tuple[str, str]]:
        """
        Returns a dict of:
        `folder_name, [entity_name, entity_type]`
        """
        return self.manager.get_available_mods_with_type()

    def load_mod(self, folder: str) -> bool:
        loaded: bool = self.manager.load_mod(folder)
        self._pack_dependencies = []
        self._pack_optional_dependencies = []
        if loaded and self.manager.pack_id:
            pack_dir: Path = (
                self.manager.pack.folder_path
                if self.manager.pack is not None
                else (self.manager.mods_dir / self.manager.pack_id)
            )
            pack_json: Path = pack_dir / "pack.json"
            if pack_json.is_file():
                try:
                    p_data: Any = json.loads(pack_json.read_text(encoding="utf-8"))
                    if isinstance(p_data, dict):
                        self._pack_dependencies = normalize_dependency_list(
                            p_data.get("dependencies")
                        )
                        self._pack_optional_dependencies = normalize_dependency_list(
                            p_data.get("optional_dependencies")
                        )
                except Exception:
                    pass
        return loaded

    def save_mod(self, folder: str) -> None:
        self.manager.save_mod_config(folder, self.manager.current_mod_name)
        if self.manager.pack_id:
            pack_dir: Path = (
                self.manager.pack.folder_path
                if self.manager.pack is not None
                else (self.manager.mods_dir / self.manager.pack_id)
            )
            pack_json: Path = pack_dir / "pack.json"
            if pack_json.is_file():
                try:
                    p_data: Any = json.loads(pack_json.read_text(encoding="utf-8"))
                    if isinstance(p_data, dict):
                        p_data["dependencies"] = normalize_dependency_list(
                            self._pack_dependencies
                        )
                        p_data["optional_dependencies"] = normalize_dependency_list(
                            self._pack_optional_dependencies
                        )
                        pack_json.write_text(
                            json.dumps(p_data, indent=4), encoding="utf-8"
                        )
                        ModPackRegistry.clear()
                except Exception as e:
                    print(f"[ModEditorController] Failed to save pack dependencies: {e}")
        self.manager.invalidate_mod_list_cache()
        self.mark_clean()

    def get_global_grid(self) -> tuple[int, int]:
        return self.manager.global_columns, self.manager.global_rows

    def update_global_grid(self, cols: int, rows: int) -> None:
        self.manager.global_columns = cols
        self.manager.global_rows = rows
        self.manager._resolve_dimensions() # Recalculate base tile sizes
        self.manager.clear_shared_cache()  # Flush old grid cuts

    def get_meta(self, state: str) -> AnimationMeta:
        return self.manager.animations.get(
            state, AnimationMeta(row=0, start_frame=0, end_frame=1)
        )

    def update_meta(self, state: str, meta: AnimationMeta) -> None:
        self.manager.animations[state] = meta
        self.manager._resolve_dimensions()
        self.manager.clear_shared_cache()

    def get_frame(self, anim_name: str, frame_index: int) -> Optional[QPixmap]:
        return self.manager.get_frame(
            anim_name, frame_index, anim_override=anim_name
        )

    def get_animation_names(self) -> list[str]:
        return list(self.manager.animations.keys())

    def add_animation(self, name: str) -> bool:
        clean: str = name.strip()
        if not clean or clean in self.manager.animations:
            return False
        self.manager.animations[clean] = AnimationMeta(
            row=0,
            start_frame=0,
            end_frame=max(0, self.manager.global_columns - 1),
            loop=True,
        )
        self.manager._resolve_dimensions()
        self.manager.clear_shared_cache()
        return True

    def rename_animation(self, old_name: str, new_name: str) -> bool:
        clean: str = new_name.strip()
        if (
            not clean or
            old_name not in self.manager.animations or
            clean in self.manager.animations
        ):
            return False
        
        new_anims: dict[str, AnimationMeta] = {}
        for key, val in self.manager.animations.items():
            new_anims[clean if key == old_name else key] = val
        self.manager.animations = new_anims
        
        for state_key, mapped in list(self.manager.state_animations.items()):
            if mapped == old_name:
                self.manager.state_animations[state_key] = clean
        return True

    def delete_animation(self, name: str) -> bool:
        if name not in self.manager.animations or len(self.manager.animations) <= 1:
            return False
        
        del self.manager.animations[name]
        for state_key, mapped in list(self.manager.state_animations.items()):
            if mapped == name:
                del self.manager.state_animations[state_key]
                
        self.manager.clear_shared_cache()
        return True

    def get_state_animations(self) -> dict[str, str]:
        return self.manager.state_animations

    def set_state_animation(self, state: str, anim_name: str) -> None:
        if anim_name:
            self.manager.state_animations[state] = anim_name
        else:
            self.manager.state_animations.pop(state, None)
        
    def has_mapped_row(self, state: str) -> tuple[bool, int]:
        meta: Optional[AnimationMeta] = self.manager.animations.get(state)
        return (True, meta.row) if meta else (False, 0)
    
    def get_scale(self) -> float:
        return self.manager.scale

    def set_scale(self, value: float) -> None:
        self.manager.scale = max(0.1, min(10.0, float(value)))

    def get_smooth_scaling(self) -> bool:
        return self.manager.smooth_scaling

    def set_smooth_scaling(self, enabled: bool) -> None:
        self.manager.smooth_scaling = bool(enabled)

    def get_sheet_info(self) -> SheetInfo:
        """Returns sprite sheet and base tile dimensions."""
        sheet: Optional[QPixmap] = self.manager._global_sheet
        if sheet is None:
            return SheetInfo(width=0, height=0, tile_width=0, tile_height=0)

        sw, sh = sheet.width(), sheet.height()
        cols: int = max(1, self.manager.global_columns)
        rows: int = max(1, self.manager.global_rows)
        return SheetInfo(
            width=sw,
            height=sh,
            tile_width=sw // cols,
            tile_height=sh // rows,
        )
    
    def get_behavior_stats(self) -> dict[str, Any]:
        return {
            "type": self.manager.behavior_type,
            "can_drag": self.manager.can_drag,
            "rotate_on_drag": self.manager.rotate_on_drag,
            "drag_rotation_angle": self.manager.drag_rotation_angle,
            "rotate_hitboxes": self.manager.rotate_hitboxes,
            "rotate_flying_hitboxes": self.manager.rotate_flying_hitboxes,
            "bounciness": self.manager.bounciness,
            "can_roll": self.manager.can_roll,
            "slipperiness": self.manager.slipperiness,
            "solid_collision": self.manager.solid_collision,
            "allow_wall_climb": self.manager.allow_wall_climb,
            "can_fly": self.manager.can_fly,
            "can_climb_walls": self.manager.can_climb_walls,
            "can_move_windows": self.manager.can_move_windows,
            "window_move_mode": self.manager.window_move_mode,
            "ignore_window_physics": self.manager.ignore_window_physics,
            "max_health": self.manager.max_health,
            "attack_damage": self.manager.attack_damage,
            "attack_range": self.manager.attack_range,
            "jump_height": self.manager.jump_height,
            "move_speed": self.manager.move_speed,
            "min_fall_distance": self.manager.min_fall_distance,
            "regen_rate": self.manager.regen_rate,
            "attack_type": self.manager.attack_type,
            "auto_close_on_death": self.manager.auto_close_on_death,
            "fade_in_on_spawn": self.manager.fade_in_on_spawn,
        }

    def update_behavior_stats(self, stats: dict[str, Any]) -> None:
        self.manager.behavior_type = stats.get("type", self.manager.behavior_type)
        self.manager.can_drag = bool(stats.get("can_drag", self.manager.can_drag))
        self.manager.rotate_on_drag = bool(
            stats.get("rotate_on_drag", self.manager.rotate_on_drag)
        )
        if "drag_rotation_angle" in stats:
            self.manager.drag_rotation_angle = max(
                0.0, min(90.0, float(stats["drag_rotation_angle"]))
            )
        self.manager.rotate_hitboxes = bool(
            stats.get("rotate_hitboxes", self.manager.rotate_hitboxes)
        )
        self.manager.rotate_flying_hitboxes = bool(
            stats.get("rotate_flying_hitboxes", self.manager.rotate_flying_hitboxes)
        )
        if "bounciness" in stats:
            self.manager.bounciness = max(0.0, min(1.0, float(stats["bounciness"])))
        elif "is_bouncy" in stats:
            self.manager.bounciness = 0.55 if stats["is_bouncy"] else 0.0
        self.manager.can_roll = bool(stats.get("can_roll", self.manager.can_roll))
        if "slipperiness" in stats:
            self.manager.slipperiness = max(0.0, min(1.0, float(stats["slipperiness"])))
        self.manager.solid_collision = bool(stats.get("solid_collision", self.manager.solid_collision))
        self.manager.allow_wall_climb = bool(stats.get("allow_wall_climb", self.manager.allow_wall_climb))
        self.manager.can_fly = stats.get("can_fly", self.manager.can_fly)
        self.manager.can_climb_walls = stats.get("can_climb_walls", self.manager.can_climb_walls)
        self.manager.can_move_windows = stats.get("can_move_windows", self.manager.can_move_windows)
        self.manager.window_move_mode = stats.get("window_move_mode", self.manager.window_move_mode)
        self.manager.ignore_window_physics = stats.get("ignore_window_physics", self.manager.ignore_window_physics)
        self.manager.max_health = stats.get("max_health", self.manager.max_health)
        self.manager.attack_damage = stats.get("attack_damage", self.manager.attack_damage)
        self.manager.attack_range = stats.get("attack_range", self.manager.attack_range)
        self.manager.jump_height = stats.get("jump_height", self.manager.jump_height)
        self.manager.move_speed = float(stats.get("move_speed", self.manager.move_speed))
        if "min_fall_distance" in stats:
            self.manager.min_fall_distance = max(
                0, min(500, int(stats["min_fall_distance"]))
            )
        self.manager.regen_rate = float(stats.get("regen_rate", self.manager.regen_rate))
        self.manager.attack_type = stats.get("attack_type", self.manager.attack_type)
        self.manager.auto_close_on_death = bool(stats.get("auto_close_on_death", self.manager.auto_close_on_death))
        self.manager.fade_in_on_spawn = bool(stats.get("fade_in_on_spawn", self.manager.fade_in_on_spawn))
    
    def get_raw_preview(
        self,
        state: str,
        frame_index: int,
        fixed_padding: Optional[QPoint] = None,
    ) -> RawPreviewFrame:
        """
        Returns a RawPreviewFrame for interactive cropping.
        `origin_offset` is the top-left of the unshifted cell inside `canvas`, so
        negative `offset_x`/`offset_y` values stay visible on-canvas without clipping.
        """
        sheet: Optional[QPixmap] = self.manager._global_sheet
        if not sheet:
            return RawPreviewFrame(
                canvas=None,
                crop_rect=QRect(),
                origin_offset=QPoint(0, 0),
                cell_rect=QRect(),
            )
        
        meta: Optional[AnimationMeta] = self.manager.animations.get(state)
        if meta is None:
            return RawPreviewFrame(
                canvas=None,
                crop_rect=QRect(),
                origin_offset=QPoint(0, 0),
                cell_rect=QRect(),
            )
        
        total_frames: int = max(1, (meta.end_frame - meta.start_frame) + 1)
        mapped: int = frame_index % total_frames if meta.loop else min(frame_index, total_frames - 1)
        if meta.reverse:
            mapped = (total_frames - 1) - mapped
            
        actual_sheet_index: int = meta.start_frame + mapped
        
        cols: int = max(1, self.manager.global_columns)
        rows: int = max(1, self.manager.global_rows)
        base_w: int = sheet.width() // cols
        base_h: int = sheet.height() // rows

        stride_x: int = meta.cell_width if meta.cell_width > 0 else base_w
        stride_y: int = meta.cell_height if meta.cell_height > 0 else base_h
        final_w: int = meta.override_width if meta.override_width > 0 else stride_x
        final_h: int = meta.override_height if meta.override_height > 0 else stride_y

        origin_x: int = actual_sheet_index * stride_x
        origin_y: int = meta.row * stride_y

        if fixed_padding is not None:
            pad_left: int = fixed_padding.x()
            pad_top: int = fixed_padding.y()
        else:
            pad_left = max(stride_x // 2, 24, max(0, -meta.offset_x) + 16)
            pad_top = max(stride_y // 2, 24, max(0, -meta.offset_y) + 16)

        pad_right: int = max(stride_x // 2, 24, max(0, meta.offset_x + final_w - stride_x) + 16)
        pad_bottom: int = max(stride_y // 2, 24, max(0, meta.offset_y + final_h - stride_y) + 16)

        canvas_w: int = max(1, pad_left + stride_x + pad_right)
        canvas_h: int = max(1, pad_top + stride_y + pad_bottom)
        canvas = QPixmap(canvas_w, canvas_h)
        canvas.fill(Qt.GlobalColor.transparent)

        desired_src = QRect(origin_x - pad_left, origin_y - pad_top, canvas_w, canvas_h)
        src_rect: QRect = desired_src.intersected(sheet.rect())
        if not src_rect.isEmpty():
            painter = QPainter(canvas)
            painter.drawPixmap(
                src_rect.x() - desired_src.x(),
                src_rect.y() - desired_src.y(),
                sheet.copy(src_rect),
            )
            painter.end()

        crop_rect = QRect(meta.offset_x, meta.offset_y, final_w, final_h)
        origin_offset = QPoint(pad_left, pad_top)
        cell_rect = QRect(0, 0, stride_x, stride_y)
        return RawPreviewFrame(
            canvas=canvas,
            crop_rect=crop_rect,
            origin_offset=origin_offset,
            cell_rect=cell_rect,
        )
    
    def bake_sprite_sheet(self) -> bool:
        return self.manager.bake_sprite_sheet()

    def resize_sprite_sheet(
        self,
        new_width: int,
        new_height: int,
        *,
        smooth: bool = False,
        scale_metadata: bool = True,
    ) -> bool:
        return self.manager.resize_sprite_sheet(
            new_width,
            new_height,
            smooth=smooth,
            scale_metadata=scale_metadata,
        )
    
    def apply_crop_to_all(self, source_state: str) -> None:
        """Copies the crop offsets, cell strides, and dimensions of the source state to all other states."""
        source_meta: Optional[AnimationMeta] = self.manager.animations.get(source_state)
        if source_meta is None: return
        
        for state, meta in self.manager.animations.items():
            if state != source_state:
                meta.cell_width = source_meta.cell_width
                meta.cell_height = source_meta.cell_height
                meta.override_width = source_meta.override_width
                meta.override_height = source_meta.override_height
                meta.offset_x = source_meta.offset_x
                meta.offset_y = source_meta.offset_y
        
        self.manager._resolve_dimensions()
        self.manager.clear_shared_cache()
    
    def get_mod_name(self) -> str:
        return self.manager.current_mod_name

    def update_mod_name(self, name: str) -> None:
        self.manager.current_mod_name = name
    
    def get_config_version(self) -> int:
        return self.manager.config_version

    def get_instance_names(self) -> list[str]:
        return list(self.manager.instance_names)

    def set_instance_names(self, names: list[str]) -> None:
        self.manager.instance_names = list(names)

    def get_tags(self) -> list[str]:
        return list(self.manager.tags)

    def set_tags(self, tags: list[str]) -> None:
        self.manager.tags = list(tags)

    def has_parent_pack(self) -> bool:
        return bool(self.manager.pack_id)

    def get_dependencies(self) -> list[str]:
        return list(self.manager.dependencies)

    def set_dependencies(self, deps: list[str]) -> None:
        self.manager.dependencies = normalize_dependency_list(deps)

    def get_optional_dependencies(self) -> list[str]:
        return list(self.manager.optional_dependencies)

    def set_optional_dependencies(self, deps: list[str]) -> None:
        self.manager.optional_dependencies = normalize_dependency_list(deps)

    def get_pack_dependencies(self) -> list[str]:
        return list(self._pack_dependencies)

    def set_pack_dependencies(self, deps: list[str]) -> None:
        self._pack_dependencies = normalize_dependency_list(deps)

    def get_pack_optional_dependencies(self) -> list[str]:
        return list(self._pack_optional_dependencies)

    def set_pack_optional_dependencies(self, deps: list[str]) -> None:
        self._pack_optional_dependencies = normalize_dependency_list(deps)

    # --- Sound Effects & Event Mappings ---
    def get_sounds(self) -> dict[str, ModSoundBinding]:
        return dict(self.manager.sounds)

    def get_sound_names(self) -> list[str]:
        return sorted(self.manager.sounds.keys())

    def get_sound_mappings(self) -> dict[str, str]:
        return dict(self.manager.sound_mappings)

    def get_available_mod_audio_files(self) -> list[str]:
        mod_dir: Path = self.manager.current_mod_path
        sounds_dir: Path = mod_dir / "sounds"
        if not sounds_dir.is_dir():
            return []
        result: list[str] = []
        for audio_file in sorted(sounds_dir.rglob("*")):
            if (
                not audio_file.is_file() or
                audio_file.suffix.lower() not in SUPPORTED_AUDIO_EXTENSIONS
            ):
                continue
            try:
                rel: str = audio_file.relative_to(mod_dir).as_posix()
                result.append(rel)
            except ValueError:
                continue
        return result

    def get_available_mod_wav_files(self) -> list[str]:
        return self.get_available_mod_audio_files()

    def import_audio_to_mod(self, source_path: str | Path) -> tuple[Optional[str], str]:
        """
        Validates a supported audio file and copies external files into `<mod>/sounds/`.
        """
        src = Path(source_path)
        if not src.is_file():
            return None, f"File not found: {src}"
        ext: str = src.suffix.lower()
        if ext not in SUPPORTED_AUDIO_EXTENSIONS:
            allowed: str = ", ".join(sorted(SUPPORTED_AUDIO_EXTENSIONS))
            return None, f"Unsupported audio format. Allowed: {allowed}."
        try:
            size_bytes: int = src.stat().st_size
            resolved_src: Path = src.resolve()
        except OSError as exc:
            return None, str(exc)
        if size_bytes <= 0:
            return None, "Selected audio file is empty."
        if size_bytes > MAX_SOUND_FILE_BYTES:
            return None, "Audio file exceeds the 10 MB size limit."

        mod_dir: Path = self.manager.current_mod_path.resolve()
        if resolved_src.is_relative_to(mod_dir):
            return resolved_src.relative_to(mod_dir).as_posix(), ""

        sounds_dir: Path = mod_dir / "sounds"
        sounds_dir.mkdir(parents=True, exist_ok=True)
        safe_stem: str = (
            "".join(
                ch if (
                    ch.isalnum() or ch in ("_", "-")
                ) else "_" for ch in src.stem
            ).strip("_")
            or "sound"
        )
        candidate: Path = sounds_dir / f"{safe_stem}{ext}"
        counter: int = 2
        while candidate.exists():
            try:
                if (
                    candidate.stat().st_size == size_bytes and
                    candidate.read_bytes() == resolved_src.read_bytes()
                ):
                    return candidate.relative_to(mod_dir).as_posix(), ""
            except OSError:
                pass
            candidate = sounds_dir / f"{safe_stem}_{counter}{ext}"
            counter += 1

        try:
            shutil.copy2(resolved_src, candidate)
        except OSError as exc:
            return None, f"Failed to copy audio file: {exc}"
        return candidate.relative_to(mod_dir).as_posix(), ""

    def import_wav_to_mod(self, source_path: str | Path) -> tuple[Optional[str], str]:
        return self.import_audio_to_mod(source_path)

    def add_sound(self, name: str, *, initial_file: Optional[str] = None) -> bool:
        clean: str = name.strip().lower()
        if not clean or clean in self.manager.sounds:
            return False
        files: tuple[str, ...] = (initial_file,) if initial_file else ()
        self.manager.sounds[clean] = ModSoundBinding(files=files, volume=1.0, cooldown_ms=45)
        return True

    def rename_sound(self, old_name: str, new_name: str) -> bool:
        old_key: str = old_name.strip().lower()
        new_key: str = new_name.strip().lower()
        if (
            not new_key or
            old_key not in self.manager.sounds or
            new_key in self.manager.sounds
        ):
            return False
        binding: ModSoundBinding = self.manager.sounds.pop(old_key)
        self.manager.sounds[new_key] = binding
        for event_key, target in list(self.manager.sound_mappings.items()):
            if target == old_key:
                self.manager.sound_mappings[event_key] = new_key
        return True

    def delete_sound(self, name: str) -> bool:
        key: str = name.strip().lower()
        if key not in self.manager.sounds:
            return False
        del self.manager.sounds[key]
        for event_key, target in list(self.manager.sound_mappings.items()):
            if target == key:
                del self.manager.sound_mappings[event_key]
        return True

    def update_sound(
        self,
        name: str,
        files: tuple[str, ...],
        volume: float,
        cooldown_ms: int,
        *,
        loop: bool = False,
        allow_overlap: bool = True,
        playback_rate: float = 1.0,
        playback_rate_variance: float = 0.0,
        weights: tuple[float, ...] = (),
    ) -> None:
        key: str = name.strip().lower()
        if key not in self.manager.sounds:
            return
        norm_weights: tuple[float, ...] = ()
        if files and weights:
            clamped: tuple[float, ...] = tuple(
                max(
                    0.01, min(
                        10_000.0,
                        round(float(weights[i] if i < len(weights) else 1.0), 2)
                    )
                )
                for i in range(len(files))
            )
            if any(abs(w - 1.0) >= 1e-6 for w in clamped):
                norm_weights = clamped
        self.manager.sounds[key] = ModSoundBinding(
            files=tuple(files),
            volume=max(0.0, min(1.0, round(float(volume), 3))),
            cooldown_ms=max(0, min(60_000, int(cooldown_ms))),
            loop=bool(loop),
            allow_overlap=bool(allow_overlap),
            playback_rate=max(0.25, min(2.5, round(float(playback_rate), 2))),
            playback_rate_variance=max(
                0.0, min(0.5, round(float(playback_rate_variance), 2))
            ),
            weights=norm_weights,
        )

    def resolve_sound_preview_path(self, name_or_path: str) -> Optional[Path]:
        """Resolves a sound config name or relative audio path to an existing file."""
        cleaned: str = name_or_path.strip()
        if not cleaned:
            return None
        mod_dir: Path = self.manager.current_mod_path.resolve()
        key: str = cleaned.lower()
        binding: Optional[ModSoundBinding] = self.manager.sounds.get(key)
        rel: Optional[str] = None
        if binding is not None and binding.files:
            rel = binding.pick_file()
        elif any(key.endswith(ext) for ext in SUPPORTED_AUDIO_EXTENSIONS):
            rel = cleaned
        if not rel:
            return None
        try:
            candidate: Path = (mod_dir / rel).resolve()
            if candidate.is_relative_to(mod_dir) and candidate.is_file():
                return candidate
        except OSError:
            return None
        return None

    def set_sound_mapping(self, event_key: str, sound_name: str) -> None:
        event: str = event_key.strip().lower()
        target: str = sound_name.strip().lower()
        if not event:
            return
        if not target:
            self.manager.sound_mappings.pop(event, None)
            return
        if target in self.manager.sounds:
            self.manager.sound_mappings[event] = target

    def remove_sound_mapping(self, event_key: str) -> None:
        self.manager.sound_mappings.pop(event_key.strip().lower(), None)

    def preview_sound(self, name_or_path: str, *, volume: float = 1.0) -> bool:
        return play_mod_sound_event(
            self.manager.current_mod_path,
            self.manager.sounds,
            name_or_path,
            sound_mappings=self.manager.sound_mappings,
            volume=volume,
            cooldown_ms=0,
        )
    
    def replace_sprite_sheet(
        self, mod_folder: str, new_image_path: str
    ) -> tuple[bool, Optional[str]]:
        """
        Attempts to replace the provided `mod_folder` sprite sheet with a different
        image provided from `new_image_path`.

        Args:
            mod_folder (str): Get this from an instance of `ModManager` and access `.mods_dir`.
            new_image_path (str): The path to the image that will replace the sprite sheet.

        Returns:
            tuple[bool, Optional[str]]: (success, error_msg or path)
        """
        resolved_path = resolve_mod_path(self.manager.mods_dir, mod_folder).mod_dir
        target_path: Path = (
            resolved_path / "sprite_sheet.png" if resolved_path is not None else
            (self.manager.mods_dir / mod_folder / "sprite_sheet.png")
        )
        print(f"[replace_sprite_sheet] Copying {new_image_path} -> {target_path}")
        try:
            result: Path | str = shutil.copy2(new_image_path, target_path)
            self.manager.clear_shared_cache()
        except Exception as e:
            return False, str(e)
        
        if isinstance(result, Path):
            result = str(result.resolve())
        return True, result
