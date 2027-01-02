from __future__ import annotations

import gc, itertools, random, time
from typing import TYPE_CHECKING, Any, cast, Optional, Union

from PySide6.QtCore import QTimer, QElapsedTimer, QThreadPool
from PySide6.QtGui import QPixmapCache, QGuiApplication

from .vision_worker import VisionWorker
from .window_tracker import WindowTracker, WindowTrackWorker
from .settings import SettingsManager
from .sandbox import release_shared_sandbox_gpu_backend
from .hardware_accel import HardwareAccelStatus, evaluate_accel_status
from .audio import AudioManager, ModSoundEvent
from .discord_rpc import DiscordRPCManager
from .logging import LogLevel, LogManager

from .entity import BaseStructure, BaseItem, Entity, AnimationSystem
from .entity.indicators import StatsOverlayWindow
from .custom_ui import CustomUIManager

from .world import WorldOverlay
from .mod_manager import ModManager
from .mod_manager.dependencies import parse_dependency_spec, resolve_dependency_states
from .mod_manager.modpack import ModPackRegistry
from .spawning import SpawningSystem
from .api import (
    BaseStructureBehavior, BaseEntityBehavior, BaseItemBehavior, ModId, Pos2D
)
from .constants import EntityType

if TYPE_CHECKING:
    from PySide6.QtWidgets import QGraphicsScene
    from PySide6.QtCore import QPoint, QRect, QRectF
    from PySide6.QtGui import QScreen
    from .api import BaseBehavior, IEntity, IItem, IStructure
    from .entity import BaseEntity
    from .mod_manager.dependencies import (
        DependencyResolutionSnapshot,
        InstalledModVersion,
    )
    

class EntityManager:
    """The central nervous system managing active worlds and global loops."""
    def __init__(self, mod_manager: ModManager) -> None:
        self.mod_manager: ModManager = mod_manager
        
        self.active_worlds: list[WorldOverlay] = []
        self.active_entities: list[Entity] = []
        self.active_structures: list[BaseStructure] = []
        self.active_items: list[BaseItem] = []
        
        self.active_window_titles: list[str] = []
        self.vision_accumulator: int = 0
        self._vision_in_progress: bool = False
        self._vision_worker: Optional[VisionWorker] = None
        
        self.window_tracker: WindowTracker = WindowTracker()
        self.window_track_accumulator: int = 150
        self.taskbar_track_accumulator: int = 100
        self._window_track_in_progress: bool = False
        self._window_track_worker: Optional[WindowTrackWorker] = None
        self._pending_taskbar_dt: int = 0
        self._is_shutdown: bool = False
        self._dep_snap_cache: Optional[DependencyResolutionSnapshot] = None
        self._dep_snap_ts: float = -10.0
        self._had_active_world_objects: bool = False
        
        self.spawning_system: SpawningSystem = SpawningSystem(self)
        self.ui_manager: CustomUIManager = CustomUIManager()
        self.audio: AudioManager = AudioManager.get()
        ModPackRegistry.set_entity_manager(self)

        self.time_scale: float = 1.0
        self.is_paused: bool = False
        self._sim_dt_accum: float = 0.0
        
        self._stats_overlay: Optional[StatsOverlayWindow] = None
        self._last_stats_pos: Optional[QPoint] = None
        self._sim_ticks_this_frame: int = 0
        self._last_rpc_count: int = -1
        self._last_rpc_state: str = ""
        self.last_spawn_block_reason: str = ""
        
        self.clock = QElapsedTimer()
        self.timer = QTimer()
        self.timer.timeout.connect(self._global_tick)
        
        self._init_worlds()
        
        self.timer.start(16)
        self.clock.start()

    def _init_worlds(self) -> None:
        """Sets up a `WorldOverlay` for every connected monitor and links them with portals."""
        screens: list[QScreen] = QGuiApplication.screens()
        
        # Generate an overlay for every monitor
        for screen in screens:
            world = WorldOverlay(screen, self)
            world.show()
            self.active_worlds.append(world)

    def _has_window_triggers(self) -> bool:
        """Returns True if any active entity mod defines window triggers."""
        return any(
            bool(e.mod_manager.window_triggers)
            for e in self.active_entities if e.mod_manager is not None
        )

    def _on_vision_ready(self, titles: list[str]) -> None:
        self.active_window_titles = titles
        worker: Optional[VisionWorker] = self._vision_worker
        self._vision_worker = None
        self._vision_in_progress = False
        if worker is not None:
            try:
                worker.signals.finished.disconnect(self._on_vision_ready)
            except (RuntimeError, TypeError):
                pass

    def _on_window_track_ready(
        self,
        raw_windows: list[tuple[int, str, QRect, bool, Optional[QRect]]],
        taskbar_rects: list[QRect],
        collision_mode: str,
        did_windows: bool,
        did_taskbars: bool,
    ) -> None:
        worker: Optional[WindowTrackWorker] = self._window_track_worker
        self._window_track_worker = None
        self._window_track_in_progress = False
        if worker is not None:
            try:
                worker.signals.finished.disconnect(self._on_window_track_ready)
            except (RuntimeError, TypeError):
                pass
        if self._is_shutdown:
            return
        settings = SettingsManager.get().settings
        if did_windows and settings.enable_window_physics:
            self.window_tracker.apply_raw_windows(raw_windows, collision_mode)
            for world in self.active_worlds:
                screen_geom: QRect = world.geometry()
                world.active_windows = (
                    self.window_tracker.get_local_windows_for_screen(screen_geom)
                )
                world.active_window_rects = [lr for _, lr in world.active_windows]
        if did_taskbars and settings.enable_taskbar_physics:
            taskbar_dt: int = max(16, self._pending_taskbar_dt)
            self._pending_taskbar_dt = 0
            self.window_tracker.apply_taskbar_rects(taskbar_rects)
            for world in self.active_worlds:
                local_bars: list[QRect] = (
                    self.window_tracker.get_local_taskbar_rects_for_screen(
                        world.geometry()
                    )
                )
                world.update_taskbar_rects(local_bars, taskbar_dt)

    def _get_cached_dependency_states(self) -> DependencyResolutionSnapshot:
        now: float = time.monotonic()
        if self._dep_snap_cache is None or (now - self._dep_snap_ts) >= 1.5:
            self._dep_snap_cache = resolve_dependency_states(self.mod_manager.mods_dir)
            self._dep_snap_ts = now
        return self._dep_snap_cache

    def set_time_scale(self, scale: float) -> None:
        """Sets simulation speed multiplier clamped to [0.1, 3.0]."""
        self.time_scale = max(0.1, min(3.0, float(scale)))
        if abs(self.time_scale - 1.0) < 1e-3:
            self.time_scale = 1.0
            self._sim_dt_accum = 0.0

    def set_paused(self, paused: bool) -> None:
        """Pauses or resumes world and modpack simulation ticks."""
        self.is_paused = bool(paused)

    def toggle_pause(self) -> bool:
        """Toggles simulation pause state and returns the new value."""
        self.is_paused = not self.is_paused
        return self.is_paused

    def step_once(self, step_ms: int = 16) -> None:
        """Advances a single simulation tick (useful while paused)."""
        self._step_simulation(max(1, int(step_ms)))

    def _step_simulation(self, sim_dt: int) -> None:
        self._sim_ticks_this_frame += 1
        for world in self.active_worlds:
            world.update_systems(sim_dt)
        for pack in ModPackRegistry.get_all_packs().values():
            pack.on_update(sim_dt)

    def has_sandbox_requiring_pack(self) -> bool:
        """Returns True if any loaded modpack declares `requires_sandbox`."""
        return ModPackRegistry.any_pack_requires_sandbox()

    def deactivate_idle_sandboxes(self) -> int:
        """
        Deactivates sandbox simulations that have no active particles, emitters, or tool.
        """
        count: int = 0
        for world in self.active_worlds:
            if world.is_sandbox_active and not world.has_sandbox_activity:
                if world.deactivate_sandbox():
                    count += 1
        return count

    def _has_active_world_objects(self) -> bool:
        """Returns True if any entity, item, structure, or particle is active."""
        if self.active_entities or self.active_structures or self.active_items:
            return True
        return any(
            bool(w.has_particle_activity or w.has_sandbox_activity)
            for w in self.active_worlds
        )

    def _global_tick(self) -> None:
        """The heartbeat of the entire application across all worlds."""
        dt: int = self.clock.restart()
        self._sim_ticks_this_frame = 0
        settings = SettingsManager.get().settings
        has_active: bool = self._has_active_world_objects()

        if not has_active:
            if self._had_active_world_objects:
                self._had_active_world_objects = False
                keep_sandbox: bool = self.has_sandbox_requiring_pack()
                for world in self.active_worlds:
                    if world.active_window_rects:
                        world.active_window_rects.clear()
                    if world.active_windows:
                        world.active_windows.clear()
                    if world.active_taskbar_rects or world._prev_taskbar_top is not None:
                        world.update_taskbar_rects([], dt)
                    world.deactivate_particle_system()
                    if not keep_sandbox:
                        world.deactivate_sandbox()
                self.window_track_accumulator = 150
                self.taskbar_track_accumulator = 100
            self.vision_accumulator = 0
        else:
            self._had_active_world_objects = True
            self.vision_accumulator += dt
            if self.vision_accumulator >= 3000:
                self.vision_accumulator = 0
                if not self._vision_in_progress and self._has_window_triggers():
                    self._vision_in_progress = True
                    self._vision_worker = VisionWorker()
                    self._vision_worker.signals.finished.connect(self._on_vision_ready)
                    QThreadPool.globalInstance().start(self._vision_worker)

            # Track visible desktop windows (~6.7 Hz) and taskbars (10 Hz) asynchronously
            poll_windows: bool = False
            poll_taskbars: bool = False
            if settings.enable_window_physics:
                self.window_track_accumulator += dt
                if self.window_track_accumulator >= 150:
                    poll_windows = True
            else:
                for world in self.active_worlds:
                    if world.active_window_rects:
                        world.active_window_rects.clear()
                    if world.active_windows:
                        world.active_windows.clear()

            if settings.enable_taskbar_physics:
                self.taskbar_track_accumulator += dt
                if self.taskbar_track_accumulator >= 100:
                    poll_taskbars = True
            else:
                for world in self.active_worlds:
                    if world.active_taskbar_rects or world._prev_taskbar_top is not None:
                        world.update_taskbar_rects([], dt)

            if (poll_windows or poll_taskbars) and not self._window_track_in_progress:
                if poll_windows:
                    self.window_track_accumulator = 0
                if poll_taskbars:
                    self._pending_taskbar_dt = self.taskbar_track_accumulator
                    self.taskbar_track_accumulator = 0
                self._window_track_in_progress = True
                worker = WindowTrackWorker(
                    collision_mode=settings.window_collision_mode,
                    poll_windows=poll_windows,
                    poll_taskbars=poll_taskbars,
                )
                self._window_track_worker = worker
                worker.signals.finished.connect(self._on_window_track_ready)
                QThreadPool.globalInstance().start(worker)

            if not self.is_paused:
                if abs(self.time_scale - 1.0) < 1e-3:
                    self._step_simulation(dt)
                else:
                    self._sim_dt_accum = min(
                        self._sim_dt_accum + dt * self.time_scale, 64.0
                    )
                    steps: int = 0
                    while self._sim_dt_accum >= 16.0 and steps < 4:
                        self._sim_dt_accum -= 16.0
                        self._step_simulation(16)
                        steps += 1

        self._show_stats_overlay(dt)

        total_active: int = (
            len(self.active_entities) + len(self.active_structures) + len(self.active_items)
        )
        sandbox_total: int = sum(w.sandbox_count for w in self.active_worlds)
        bucket: int = (
            (sandbox_total // 50) * 50
            if sandbox_total >= 50
            else (sandbox_total if sandbox_total > 0 else 0)
        )
        if total_active == 0 and bucket == 0:
            state_text: str = "Idle on Desktop"
        elif total_active == 0:
            state_text = (
                f"2D Sandbox ({bucket}+ particles)"
                if bucket >= 50
                else "Playing in 2D Sandbox"
            )
        elif bucket == 0:
            state_text = (
                f"{total_active} active {'entity' if total_active == 1 else 'entities'}"
            )
        else:
            state_text = (
                f"{total_active} {'entity' if total_active == 1 else 'entities'}"
                " · 2D Sandbox"
            )
        if state_text != self._last_rpc_state:
            self._last_rpc_count = total_active
            self._last_rpc_state = state_text
            DiscordRPCManager.get().set_base_presence(state=state_text)

    def _show_stats_overlay(self, dt: int) -> None:
        if SettingsManager.get().settings.show_fps:
            if self._stats_overlay is None:
                self._stats_overlay = StatsOverlayWindow(self)
                if self._last_stats_pos is not None:
                    self._stats_overlay.move(self._last_stats_pos)
                elif self.active_worlds:
                    geom: QRect = self.active_worlds[0].geometry()
                    self._stats_overlay.move(
                        geom.right() - self._stats_overlay.width() - 12,
                        geom.top() + 12,
                    )
                self._stats_overlay.show()
            self._stats_overlay.update_stats(
                dt, sim_ticks=self._sim_ticks_this_frame
            )
        elif self._stats_overlay is not None:
            self._last_stats_pos = self._stats_overlay.pos()
            self._stats_overlay.cleanup()
            self._stats_overlay.close()
            self._stats_overlay.deleteLater()
            self._stats_overlay = None

    def has_mod(self, spec: str) -> bool:
        """
        Returns True if the mod/modpack referenced by `spec` is installed,
        enabled, and matches any version constraints in `spec`.
        """
        parsed = parse_dependency_spec(spec)
        if not parsed.is_valid:
            return False
        snap = resolve_dependency_states(self.mod_manager.mods_dir)
        entry: Optional[InstalledModVersion] = snap.installed.get(parsed.mod_id)
        if entry is None or not entry.is_enabled:
            return False
        return parsed.matches_version(entry.version)

    def get_mod_version(self, mod_id: str) -> Optional[str]:
        """Returns the installed version string for `mod_id`, or None if absent."""
        clean_id: str = str(mod_id).strip()
        if not clean_id:
            return None
        snap = resolve_dependency_states(self.mod_manager.mods_dir)
        entry: Optional[InstalledModVersion] = snap.installed.get(clean_id)
        return entry.version if entry is not None else None

    def get_mod_api(self, pack_id: str) -> Optional[Any]:
        """Returns the public integration API exposed by a loaded modpack."""
        clean_id: str = str(pack_id).strip()
        if not clean_id:
            return None
        pack = ModPackRegistry.get_pack(clean_id)
        return pack.get_public_api() if pack is not None else None

    def get_loaded_pack_ids(self) -> list[str]:
        """Returns the sorted list of currently loaded modpack IDs."""
        return sorted(ModPackRegistry.get_loaded_pack_ids())

    def get_spawn_limit_status(self, entity_type: str) -> tuple[int, int]:
        """Returns `(current_count, limit)` for the given entity type (0 = unlimited)."""
        limit: int = SettingsManager.get().get_entity_limit(entity_type)
        if entity_type == EntityType.STRUCTURE:
            current = len(self.active_structures)
        elif entity_type == EntityType.ITEM:
            current = len(self.active_items)
        else:
            current = len(self.active_entities)
        return current, limit

    def is_spawn_limit_reached(self, entity_type: str) -> bool:
        """Returns True if the configured hard cap for `entity_type` is reached."""
        current, limit = self.get_spawn_limit_status(entity_type)
        return limit > 0 and current >= limit

    @staticmethod
    def _format_limit_reason(entity_type: str, current: int, limit: int) -> str:
        if entity_type == EntityType.STRUCTURE:
            label = "Structures"
        elif entity_type == EntityType.ITEM:
            label = "Items"
        else:
            label = "Living Entities"
        return (
            f"{label} limit reached ({current}/{limit}). "
            "Adjust in Settings -> Combat and Visuals."
        )

    def spawn_entity(
        self,
        mod_id: ModId,
        pos: Optional[Pos2D] = None,
        *,
        target_world: Optional[WorldOverlay] = None,
        instance_name: Optional[str] = None,
        fade_in: Optional[bool] = None,
        custom_data: Optional[dict[str, Any]] = None,
    ) -> Optional[BaseEntity]:
        """Dynamically spawns a living Entity, Structure, or Item based on mod config."""
        self.last_spawn_block_reason = ""
        mod_folder: str = str(mod_id)
        dep_snap = self._get_cached_dependency_states()
        dep_error: str = dep_snap.disabled_mods_by_dep.get(mod_folder, "")
        if not dep_error and ":" in mod_folder:
            pack_key: str = mod_folder.split(":", 1)[0]
            dep_error = dep_snap.disabled_packs_by_dep.get(pack_key, "")
        if dep_error:
            print(
                f"[EntityManager] Cannot spawn '{mod_folder}': disabled due to "
                f"unsatisfied required dependencies ({dep_error})."
            )
            return None

        mod_manager = ModManager(self.mod_manager.mods_dir)
        mod_manager.load_mod(mod_folder)
        current, limit = self.get_spawn_limit_status(mod_manager.entity_type)
        if limit > 0 and current >= limit:
            reason: str = self._format_limit_reason(
                mod_manager.entity_type, current, limit
            )
            self.last_spawn_block_reason = reason
            LogManager.get().log(LogLevel.WARN, f"[SpawnLimit] {reason}")
            return None
        if fade_in is not None:
            mod_manager.fade_in_on_spawn = fade_in
        
        # Fallback to the first world if no specific world is provided
        world: Optional[WorldOverlay] = (
            target_world or (self.active_worlds[0] if self.active_worlds else None)
        )
        if world is None: return None

        if pos is not None:
            x, y = float(pos.x), float(pos.y)
        else:
            scene_rect: QRectF = world.scene.sceneRect()
            x: float = scene_rect.width() / 2.0
            y: float = scene_rect.height() / 2.0
        
        # Determine instance name
        chosen_name: Optional[str] = instance_name
        if chosen_name is None:
            mod_display_name: str = mod_manager.current_mod_name or mod_folder
            if mod_manager.instance_names:
                used_names: set[str] = {
                    e.instance_name
                    for e in itertools.chain(
                        self.active_entities,
                        self.active_structures,
                        self.active_items,
                    )
                    if e.instance_name is not None
                }
                avail: list[str] = [
                    n for n in mod_manager.instance_names if n not in used_names
                ]
                chosen_name = random.choice(avail or mod_manager.instance_names)
            else:
                existing_count: int = sum(
                    1
                    for e in itertools.chain(
                        self.active_entities,
                        self.active_structures,
                        self.active_items,
                    )
                    if e.mod_manager and e.mod_manager.current_mod_folder == mod_folder
                )
                if existing_count > 0:
                    chosen_name = f"{mod_display_name} #{existing_count + 1}"
                else:
                    chosen_name = mod_display_name

        # Route instantiation based on the declared entity type
        entity: Union[BaseStructure, BaseItem, Entity]
        if mod_manager.entity_type == EntityType.STRUCTURE:
            entity = BaseStructure(x, y, mod_manager, world)
            if chosen_name:
                entity.set_instance_name(chosen_name)
            world.scene.addItem(entity)
            world.active_structures.append(entity)
            self.active_structures.append(entity)
        elif mod_manager.entity_type == EntityType.ITEM:
            entity = BaseItem(x, y, mod_manager, world)
            if chosen_name:
                entity.set_instance_name(chosen_name)
            world.scene.addItem(entity)
            world.active_items.append(entity)
            self.active_items.append(entity)
        else:
            entity = Entity(x, y, mod_manager, world, self)
            if chosen_name:
                entity.set_instance_name(chosen_name)
            world.scene.addItem(entity)
            world.active_entities.append(entity)
            self.active_entities.append(entity)

        if custom_data:
            entity.custom_data.update(custom_data)

        entity._play_sound_event(ModSoundEvent.SPAWN)
        self._on_spawn(entity)
        return entity

    def _on_spawn(self, entity: BaseEntity) -> None:
        if entity.mod_manager is not None and entity.mod_manager.pack is not None:
            entity.mod_manager.pack.on_entity_spawned(entity)

        behavior: Optional[BaseBehavior] = entity.behavior
        if behavior is not None:
            try:
                if (
                    isinstance(entity, Entity) and
                    isinstance(behavior, BaseEntityBehavior)
                ):
                    behavior.on_spawn(cast("IEntity", entity))
                elif (
                    isinstance(entity, BaseStructure) and
                    isinstance(behavior, BaseStructureBehavior)
                ):
                    behavior.on_spawn(cast("IStructure", entity))
                elif (
                    isinstance(entity, BaseItem) and
                    isinstance(behavior, BaseItemBehavior)
                ):
                    behavior.on_spawn(cast("IItem", entity))
            except Exception as e:
                mod_folder: str = (
                    "?" if self.mod_manager is None
                    else self.mod_manager.current_mod_folder
                )
                print(
                    "Custom Behavior on_spawn Error "
                    f"({mod_folder}): {e}"
                )

        # Attach cross-modpack behavior integrations after the entity's own on_spawn
        # so the entity can configure preferences via get_mod_api() first.
        for pack in list(ModPackRegistry.get_all_packs().values()):
            for integration in pack.get_entity_integrations(entity):
                if not entity.attach_behavior(integration):
                    continue
                try:
                    if (
                        isinstance(entity, Entity) and
                        isinstance(integration, BaseEntityBehavior)
                    ):
                        integration.on_spawn(cast("IEntity", entity))
                    elif (
                        isinstance(entity, BaseStructure) and
                        isinstance(integration, BaseStructureBehavior)
                    ):
                        integration.on_spawn(cast("IStructure", entity))
                    elif (
                        isinstance(entity, BaseItem) and
                        isinstance(integration, BaseItemBehavior)
                    ):
                        integration.on_spawn(cast("IItem", entity))
                except Exception as e:
                    print(
                        f"Modpack Integration on_spawn Error ({pack.id}): {e}"
                    )
    
    def remove_entity(self, entity: BaseEntity) -> None:
        mod_folder: Optional[str] = (
            entity.mod_manager.current_mod_folder if entity.mod_manager else None
        )

        # Remove from global tracking safely
        if isinstance(entity, Entity) and entity in self.active_entities:
            self.active_entities.remove(entity)
        if isinstance(entity, BaseStructure) and entity in self.active_structures:
            self.active_structures.remove(entity)
        if isinstance(entity, BaseItem) and entity in self.active_items:
            self.active_items.remove(entity)

        # Remove from every world tracking list it might inhabit
        for world in self.active_worlds:
            if entity in world.active_entities:
                world.active_entities.remove(cast("Entity", entity))
            if entity in world.active_structures:
                world.active_structures.remove(cast("BaseStructure", entity))
            if entity in world.active_items:
                world.active_items.remove(cast("BaseItem", entity))

        # Always detach directly from its current scene and repaint
        item_scene: Optional[QGraphicsScene] = entity.scene()
        if item_scene is not None:
            if item_scene.mouseGrabberItem() is entity:
                try:
                    entity.ungrabMouse()
                except RuntimeError:
                    pass
            item_scene.removeItem(entity)
            item_scene.update()

        # If called directly by mod code before destroy(), complete teardown cleanly
        if not entity._is_destroyed and not entity._in_destroy:
            entity.destroy()

        # If no other remaining active entity or structure uses this mod,
        # prune its sprite sheets and frame cache
        if mod_folder is not None and mod_folder:
            all_remaining: list[BaseEntity] = (
                cast(list["BaseEntity"], self.active_entities) +
                cast(list["BaseEntity"], self.active_structures) +
                cast(list["BaseEntity"], self.active_items)
            )
            has_other: bool = any(
                other.mod_manager and
                other.mod_manager.current_mod_folder == mod_folder
                for other in all_remaining
            )
            if not has_other:
                ModManager.clear_mod_cache(mod_folder)

        # Full memory cleanup if NO entities exist at all
        if not self.active_entities and not self.active_structures and not self.active_items:
            for world in self.active_worlds:
                world.deactivate_particle_system()
            AnimationSystem.clear_shared_cache()
            ModManager.clear_shared_cache()
            QPixmapCache.clear()
            gc.collect()

    def get_acceleration_status(self) -> HardwareAccelStatus:
        """Evaluates smart hardware-acceleration status across all active worlds."""
        total_load: int = (
            len(self.active_entities)
            + len(self.active_structures)
            + len(self.active_items)
            + sum(
                w.particle_count
                + w.batched_particle_count
                + w.sandbox_count
                for w in self.active_worlds
            )
        )
        return evaluate_accel_status(total_load)

    def shutdown(self) -> None:
        """Stops timers, closes overlays/windows, and waits for workers."""
        self._is_shutdown = True
        if self.timer.isActive():
            self.timer.stop()
        if self._stats_overlay is not None:
            self._stats_overlay.cleanup()
            self._stats_overlay.close()
            self._stats_overlay = None
        ModPackRegistry.clear()
        ModPackRegistry.set_entity_manager(None)
        self.ui_manager.close_all()
        for world in list(self.active_worlds):
            world.deactivate_particle_system(force=True)
            world.deactivate_sandbox()
            world.close()
        self.active_worlds.clear()
        release_shared_sandbox_gpu_backend()
        QThreadPool.globalInstance().waitForDone(2000)
        self._vision_worker = None
        self._vision_in_progress = False
        self._window_track_worker = None
        self._window_track_in_progress = False
