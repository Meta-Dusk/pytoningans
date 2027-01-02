from __future__ import annotations

import random, weakref
from typing import TYPE_CHECKING, Callable, Optional
from dataclasses import replace

from PySide6.QtCore import QObject

from .particle_emitter import ParticleEmitter
from .procedural_graphics import ProceduralGraphics
from .animated_particle import AnimatedParticle
from .particle import Particle
from .types import ParticleConfig
from ..api import DotShape, GlowCircleShape, Pos2D, RingShape, SquareShape
from ..constants import RenderLayer
from ..hardware_accel import (
    _SHAPE_DOT,
    _SHAPE_GLOW,
    _SHAPE_RING,
    _SHAPE_SQUARE,
    BatchedParticleField,
    evaluate_accel_status,
)
from ..settings import SettingsManager

if TYPE_CHECKING:
    from PySide6.QtCore import QMetaObject
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QGraphicsScene, QGraphicsItem
    from ..entity.base_entity import BaseEntity
    from ..window_tracker import WindowTracker
    from .types import ParticleEmitterConfig, PixmapTypes


MAX_POOLED_PARTICLES: int = 128


def _extract_batched_shape(
    pixmap: PixmapTypes,
) -> Optional[tuple[int, float, int, int]]:
    """
    Extracts `(shape_kind, base_radius, color_argb, outer_argb)` for supported shapes.
    """
    if isinstance(pixmap, DotShape):
        return (
            _SHAPE_DOT,
            float(max(1, pixmap.radius)),
            int(ProceduralGraphics.to_qcolor(pixmap.color).rgba()),
            0,
        )
    if isinstance(pixmap, SquareShape):
        return (
            _SHAPE_SQUARE,
            max(1.0, float(pixmap.size) * 0.5),
            int(ProceduralGraphics.to_qcolor(pixmap.color).rgba()),
            0,
        )
    if isinstance(pixmap, GlowCircleShape):
        return (
            _SHAPE_GLOW,
            float(max(1, pixmap.radius)),
            int(ProceduralGraphics.to_qcolor(pixmap.core_color).rgba()),
            int(ProceduralGraphics.to_qcolor(pixmap.outer_color).rgba()),
        )
    if isinstance(pixmap, RingShape):
        return (
            _SHAPE_RING,
            float(max(1, pixmap.radius)),
            int(ProceduralGraphics.to_qcolor(pixmap.color).rgba()),
            int(max(1, pixmap.thickness)),
        )
    return None


class BatchedParticleHandle:
    """
    Lightweight `IParticle`-compatible handle backed by a `BatchedParticleField` slot.
    """

    __slots__ = (
        "_field",
        "_slot_id",
        "_gravity",
        "_lifetime",
        "_bounce_bounds",
        "_collide_windows",
        "_fallback_x",
        "_fallback_y",
        "tags",
    )

    def __init__(
        self,
        field: BatchedParticleField,
        slot_id: int,
        *,
        x: float,
        y: float,
        gravity: float,
        lifetime: float,
        bounce_bounds: bool,
        collide_windows: bool,
        tags: Optional[set[str]] = None,
    ) -> None:
        self._field: BatchedParticleField = field
        self._slot_id: int = slot_id
        self._gravity: float = gravity
        self._lifetime: float = lifetime
        self._bounce_bounds: bool = bounce_bounds
        self._collide_windows: bool = collide_windows
        self._fallback_x: float = x
        self._fallback_y: float = y
        self.tags: set[str] = set(tags) if tags else set()

    @property
    def is_dead(self) -> bool:
        return self._field.resolve_slot(self._slot_id) < 0

    @property
    def time_alive(self) -> float:
        idx: int = self._field.resolve_slot(self._slot_id)
        if idx < 0:
            return self._lifetime
        return max(0.0, self._field.max_lifetimes[idx] - self._field.lifetimes[idx])

    @property
    def gravity(self) -> float:
        return self._gravity

    @property
    def lifetime(self) -> float:
        return self._lifetime

    @property
    def local_space(self) -> bool:
        return False

    @property
    def bounce_bounds(self) -> bool:
        return self._bounce_bounds

    @property
    def passthrough_mouse(self) -> bool:
        return True

    @property
    def collide_windows(self) -> bool:
        return self._collide_windows

    @property
    def collide_entities(self) -> bool:
        return False

    @property
    def orient_to_velocity(self) -> bool:
        return False

    @property
    def homing_target(self) -> Optional[QGraphicsItem]:
        return None

    @property
    def homing_speed(self) -> float:
        return 0.0

    @property
    def velocity(self) -> Pos2D:
        idx: int = self._field.resolve_slot(self._slot_id)
        if idx < 0:
            return Pos2D(0.0, 0.0)
        return Pos2D(self._field.vxs[idx], self._field.vys[idx])

    @velocity.setter
    def velocity(self, value: Pos2D) -> None:
        idx: int = self._field.resolve_slot(self._slot_id)
        if idx >= 0:
            self._field.vxs[idx] = float(value.x)
            self._field.vys[idx] = float(value.y)

    def position(self) -> Pos2D:
        return Pos2D(self.x(), self.y())

    def pos(self) -> Pos2D:
        return Pos2D(self.x(), self.y())

    def x(self) -> float:
        idx: int = self._field.resolve_slot(self._slot_id)
        if idx < 0:
            return self._fallback_x
        self._fallback_x = self._field.xs[idx]
        return self._fallback_x

    def y(self) -> float:
        idx: int = self._field.resolve_slot(self._slot_id)
        if idx < 0:
            return self._fallback_y
        self._fallback_y = self._field.ys[idx]
        return self._fallback_y

    def setPos(self, x: float, y: float) -> None:
        self._fallback_x = float(x)
        self._fallback_y = float(y)
        idx: int = self._field.resolve_slot(self._slot_id)
        if idx >= 0:
            self._field.xs[idx] = float(x)
            self._field.ys[idx] = float(y)

    def has_tag(self, tag: str) -> bool:
        return tag in self.tags

    def add_tag(self, tag: str) -> None:
        self.tags.add(tag)

    def remove_tag(self, tag: str) -> None:
        self.tags.discard(tag)

    def destroy(self) -> None:
        if self._slot_id > 0:
            self._field.remove_by_id(self._slot_id)

    def scene(self) -> None:
        return None

    def zValue(self) -> float:
        return ParticleManager.get_particle_z_value()

    def setZValue(self, _z: float) -> None:
        pass

    def opacity(self) -> float:
        idx: int = self._field.resolve_slot(self._slot_id)
        if idx < 0:
            return 0.0
        max_life: float = max(0.01, self._field.max_lifetimes[idx])
        return max(0.0, self._field.lifetimes[idx] / max_life)

    def setOpacity(self, _value: float) -> None:
        pass

    def scale(self) -> float:
        return 1.0

    def setScale(self, _value: float) -> None:
        pass

    def rotation(self) -> float:
        return 0.0

    def setRotation(self, _value: float) -> None:
        pass

    def isVisible(self) -> bool:
        return not self.is_dead

    def setVisible(self, _visible: bool) -> None:
        pass


type SpawnedParticle = Particle | BatchedParticleHandle


class ParticleManager:
    """Manages active particles and emitters, handling pooling, updates, and cleanup."""

    _INSTANCES: weakref.WeakSet[ParticleManager] = weakref.WeakSet()
    _SHARED_Z_VALUE: Optional[float] = None
    _SHARED_SETTINGS_CONN: Optional[QMetaObject.Connection] = None
    _SHARED_SETTINGS_OWNER: Optional[SettingsManager] = None

    @classmethod
    def get_primary(cls) -> Optional[ParticleManager]:
        """Returns the first active `ParticleManager` instance, if any."""
        for mgr in cls._INSTANCES:
            return mgr
        return None

    @classmethod
    def _compute_z_value(cls, settings_mgr: SettingsManager) -> float:
        return (
            RenderLayer.PARTICLE_FRONT_UI
            if settings_mgr.settings.particles_in_front_of_ui
            else RenderLayer.PARTICLE_BEHIND_UI
        )

    @classmethod
    def _ensure_shared_settings_conn(cls) -> None:
        settings_mgr: SettingsManager = SettingsManager.get()
        if cls._SHARED_SETTINGS_OWNER is not settings_mgr:
            cls._disconnect_shared_settings_conn()
            cls._SHARED_SETTINGS_OWNER = settings_mgr
            cls._SHARED_Z_VALUE = cls._compute_z_value(settings_mgr)
            cls._SHARED_SETTINGS_CONN = settings_mgr.settings_changed.connect(
                cls._on_shared_settings_changed
            )
        elif cls._SHARED_Z_VALUE is None:
            cls._SHARED_Z_VALUE = cls._compute_z_value(settings_mgr)

    @classmethod
    def _disconnect_shared_settings_conn(cls) -> None:
        conn: Optional[QMetaObject.Connection] = cls._SHARED_SETTINGS_CONN
        cls._SHARED_SETTINGS_CONN = None
        cls._SHARED_SETTINGS_OWNER = None
        cls._SHARED_Z_VALUE = None
        if conn is not None:
            QObject.disconnect(conn)

    @classmethod
    def _on_shared_settings_changed(cls) -> None:
        settings_mgr: SettingsManager = SettingsManager.get()
        cls._SHARED_Z_VALUE = cls._compute_z_value(settings_mgr)
        for mgr in list(cls._INSTANCES):
            mgr.sync_particle_z_values()

    def __init__(
        self,
        scene: QGraphicsScene,
        batched_field: Optional[BatchedParticleField] = None,
        *,
        batched_field_provider: Optional[Callable[[], BatchedParticleField]] = None,
    ) -> None:
        self.scene = scene
        self.batched_field: Optional[BatchedParticleField] = batched_field
        self._batched_field_provider: Optional[Callable[[], BatchedParticleField]] = (
            batched_field_provider
        )
        self.active_particles: list[Particle] = []
        self.active_emitters: list[ParticleEmitter] = []
        self._particle_pool: list[Particle] = []
        self._emitters_clear_gen: int = 0
        self._particles_clear_gen: int = 0
        self._world_accel_engaged: bool = False
        ParticleManager._INSTANCES.add(self)
        ParticleManager._ensure_shared_settings_conn()

    def _get_or_create_batched_field(self) -> Optional[BatchedParticleField]:
        if self.batched_field is not None:
            return self.batched_field
        if self._batched_field_provider is not None:
            self.batched_field = self._batched_field_provider()
        return self.batched_field

    def trim_pool(self) -> None:
        """Releases pooled inactive `Particle` items without clearing active ones."""
        self._particle_pool.clear()

    def set_world_accel_engaged(self, engaged: bool) -> None:
        """Syncs combined world entity+particle acceleration state into this manager."""
        self._world_accel_engaged = bool(engaged)

    def _is_batching_engaged(self) -> bool:
        if self.batched_field is None and self._batched_field_provider is None:
            return False
        if self._world_accel_engaged:
            return True
        batched_count: int = (
            self.batched_field.count if self.batched_field is not None else 0
        )
        total_particles: int = len(self.active_particles) + batched_count
        return evaluate_accel_status(total_particles).engaged

    def cleanup(self) -> None:
        """
        Clears active particles, emitters, and pool;
        disconnects shared signal if last.
        """
        self.clear_all()
        self._particle_pool.clear()
        ParticleManager._INSTANCES.discard(self)
        if not ParticleManager._INSTANCES:
            ParticleManager._disconnect_shared_settings_conn()

    def can_use_batched_emitter(self, cfg: ParticleEmitterConfig) -> bool:
        """
        True when Smart Auto acceleration is engaged and `cfg` fits the batched path.
        """
        if (
            (self.batched_field is None and self._batched_field_provider is None) or
            cfg.local_space or
            cfg.on_particle_spawn_emitter is not None or
            cfg.on_particle_expire_emitter is not None or
            cfg.collide_entities or
            cfg.on_hit_window is not None or
            cfg.on_hit_entity is not None or
            cfg.on_expire is not None or
            cfg.homing_target is not None or
            cfg.orient_to_velocity or
            cfg.rotation_speed_range != (0.0, 0.0) or
            cfg.initial_rotation_range != (0.0, 0.0) or
            not cfg.passthrough_mouse or
            _extract_batched_shape(cfg.pixmap) is None
        ):
            return False
        return self._is_batching_engaged()

    def can_use_batched_spawn(
        self,
        pixmap: PixmapTypes,
        config: Optional[ParticleConfig],
        parent: Optional[QGraphicsItem],
    ) -> bool:
        """True when a direct `spawn()` call can be routed to `batched_field`."""
        if (
            (self.batched_field is None and self._batched_field_provider is None)
            or parent is not None
            or _extract_batched_shape(pixmap) is None
        ):
            return False
        if config is not None and (
            config.local_space or
            config.collide_entities or
            config.on_hit_window is not None or
            config.on_hit_entity is not None or
            config.on_expire is not None or
            config.on_particle_expire_emitter is not None or
            config.homing_target is not None or
            config.orient_to_velocity or
            config.rotation_speed != 0.0 or
            config.initial_rotation_range != (0.0, 0.0) or
            not config.passthrough_mouse
        ):
            return False
        return self._is_batching_engaged()

    def spawn_batched_from_emitter(
        self,
        cfg: ParticleEmitterConfig,
        pos: Pos2D,
        velocity: Pos2D,
        lifetime: float,
    ) -> bool:
        """Appends a procedural emitter particle into `self.batched_field`."""
        field: Optional[BatchedParticleField] = self._get_or_create_batched_field()
        if field is None:
            return False
        shape_info = _extract_batched_shape(cfg.pixmap)
        if shape_info is None:
            return False
        shape_kind, base_radius, color_argb, outer_argb = shape_info
        cx: float = pos.x if cfg.center_on_spawn else (pos.x + base_radius)
        cy: float = pos.y if cfg.center_on_spawn else (pos.y + base_radius)
        gravity: float = random.uniform(*cfg.gravity_range)
        scale_target: float = random.uniform(*cfg.scale_over_time_range)
        return field.add_particle(
            cx,
            cy,
            velocity.x,
            velocity.y,
            radius=base_radius,
            lifetime=lifetime,
            color=color_argb,
            outer_color=outer_argb,
            shape=shape_kind,
            scale_over_time=scale_target,
            gravity=gravity,
            damping=1.0,
            bounce_bounds=cfg.bounce_bounds,
            collide_windows=cfg.collide_windows,
            destroy_on_window=True,
            fade_out=cfg.fade_out,
        )

    @staticmethod
    def get_particle_z_value() -> float:
        settings_mgr: SettingsManager = SettingsManager.get()
        if (
            ParticleManager._SHARED_SETTINGS_OWNER is settings_mgr
            and ParticleManager._SHARED_Z_VALUE is not None
        ):
            return ParticleManager._SHARED_Z_VALUE
        return ParticleManager._compute_z_value(settings_mgr)

    def sync_particle_z_values(self) -> None:
        target_z: float = self.get_particle_z_value()
        for particle in self.active_particles:
            if not particle.is_dead:
                particle.setZValue(target_z)

    def _spawn_item(
        self,
        pixmap: PixmapTypes,
        pos: Pos2D,
        velocity: Pos2D,
        config: Optional[ParticleConfig] = None,
        parent: Optional[QGraphicsItem] = None,
    ) -> Particle:
        resolved_pixmap: QPixmap = ProceduralGraphics.resolve_texture(pixmap)

        if parent is None and self._particle_pool:
            particle: Particle = self._particle_pool.pop()
            particle.reset_for_pool(
                pixmap=resolved_pixmap,
                pos=pos,
                velocity=velocity,
                config=config,
                particle_manager=self,
            )
        else:
            particle = Particle(
                pixmap=resolved_pixmap,
                pos=pos,
                velocity=velocity,
                config=config,
                particle_manager=self,
                parent=parent,
            )

        if parent is None or particle.scene() is None:
            self.scene.addItem(particle)

        particle.setZValue(self.get_particle_z_value())
        self.active_particles.append(particle)
        return particle

    def spawn(
        self,
        pixmap: PixmapTypes,
        pos: Pos2D,
        velocity: Pos2D,
        config: Optional[ParticleConfig] = None,
        parent: Optional[QGraphicsItem] = None,
        *,
        allow_batch: bool = True,
    ) -> SpawnedParticle:
        if (
            allow_batch and
            self.can_use_batched_spawn(pixmap, config, parent)
        ):
            field: Optional[BatchedParticleField] = self._get_or_create_batched_field()
            shape_info = _extract_batched_shape(pixmap)
            if field is not None and shape_info is not None:
                cfg: ParticleConfig = config or ParticleConfig()
                shape_kind, base_radius, color_argb, outer_argb = shape_info
                cx: float = pos.x if cfg.center_on_spawn else (pos.x + base_radius)
                cy: float = pos.y if cfg.center_on_spawn else (pos.y + base_radius)
                slot_id: int = field.add_particle_tracked(
                    cx,
                    cy,
                    velocity.x,
                    velocity.y,
                    radius=base_radius,
                    lifetime=cfg.lifetime,
                    color=color_argb,
                    outer_color=outer_argb,
                    shape=shape_kind,
                    scale_over_time=cfg.scale_over_time,
                    gravity=cfg.gravity,
                    damping=1.0,
                    bounce_bounds=cfg.bounce_bounds,
                    collide_windows=cfg.collide_windows,
                    destroy_on_window=True,
                    fade_out=cfg.fade_out,
                )
                return BatchedParticleHandle(
                    field,
                    slot_id,
                    x=cx,
                    y=cy,
                    gravity=cfg.gravity,
                    lifetime=cfg.lifetime,
                    bounce_bounds=cfg.bounce_bounds,
                    collide_windows=cfg.collide_windows,
                    tags=cfg.tags,
                )

        return self._spawn_item(pixmap, pos, velocity, config=config, parent=parent)

    def spawn_projectile(
        self,
        pixmap: PixmapTypes,
        pos: Pos2D,
        velocity: Pos2D,
        config: Optional[ParticleConfig] = None,
        parent: Optional[QGraphicsItem] = None,
    ) -> Particle:
        """
        Spawns an interactive projectile pre-configured with collision
        and 'projectile' tag.
        """
        base_cfg = config or ParticleConfig()
        
        # Inject projectile defaults cleanly via replace()
        proj_tags = set(base_cfg.tags)
        proj_tags.add("projectile")
        
        proj_config = replace(
            base_cfg,
            lifetime=base_cfg.lifetime if config else 5.0,
            orient_to_velocity=True,
            collide_windows=True,
            collide_entities=True,
            tags=proj_tags,
        )

        return self._spawn_item(pixmap, pos, velocity, config=proj_config, parent=parent)

    def spawn_animated_particle(
        self,
        sprite_sheet: PixmapTypes,
        pos: Pos2D,
        velocity: Pos2D,
        frame_width: int,
        frame_height: int,
        frame_count: int,
        fps: float,
        loop: bool = True,
        config: Optional[ParticleConfig] = None,
        parent: Optional[QGraphicsItem] = None,
    ) -> AnimatedParticle:
        resolved_sheet: QPixmap = ProceduralGraphics.resolve_texture(sprite_sheet)

        particle = AnimatedParticle(
            sprite_sheet=resolved_sheet,
            pos=pos,
            velocity=velocity,
            frame_width=frame_width,
            frame_height=frame_height,
            frame_count=frame_count,
            fps=fps,
            loop=loop,
            config=config,
            particle_manager=self,
            parent=parent,
        )

        if parent is None or particle.scene() is None:
            self.scene.addItem(particle)

        particle.setZValue(self.get_particle_z_value())
        self.active_particles.append(particle)
        return particle

    def create_emitter(self, config: ParticleEmitterConfig) -> ParticleEmitter:
        emitter = ParticleEmitter(self, config)

        if emitter.config.rate > 0.0 or emitter.config.duration is not None:
            self.active_emitters.append(emitter)
        else:
            emitter.is_finished = True

        return emitter

    def update(
        self,
        dt_sec: float,
        bounds_w: float,
        bounds_h: float,
        window_tracker: Optional[WindowTracker] = None,
        active_entities: Optional[list[BaseEntity]] = None,
        entity_aabbs: Optional[
            dict[BaseEntity, tuple[float, float, float, float]]
        ] = None,
    ) -> None:
        # Compact active emitters in place (preserve sub-emitters appended during update)
        emitters: list[ParticleEmitter] = self.active_emitters
        emitters_gen: int = self._emitters_clear_gen
        initial_e_count: int = len(emitters)
        e_write: int = 0
        for e_read in range(initial_e_count):
            if self._emitters_clear_gen != emitters_gen:
                break
            emitter: ParticleEmitter = emitters[e_read]
            emitter.update(dt_sec)
            if self._emitters_clear_gen != emitters_gen:
                break
            if not emitter.is_finished:
                emitters[e_write] = emitter
                e_write += 1
        if self._emitters_clear_gen == emitters_gen and e_write < initial_e_count:
            del emitters[e_write:initial_e_count]

        # Compact active particles in place (preserve particles spawned by callbacks)
        particles: list[Particle] = self.active_particles
        pool: list[Particle] = self._particle_pool
        particles_gen: int = self._particles_clear_gen
        initial_p_count: int = len(particles)
        p_write: int = 0
        for p_read in range(initial_p_count):
            if self._particles_clear_gen != particles_gen:
                break
            particle: Particle = particles[p_read]
            particle.update_systems(
                dt_sec,
                bounds_w,
                bounds_h,
                window_tracker=window_tracker,
                active_entities=active_entities,
                entity_aabbs=entity_aabbs,
            )
            if self._particles_clear_gen != particles_gen:
                break
            if particle.is_dead:
                if particle.scene() is not None:
                    self.scene.removeItem(particle)
                if (
                    type(particle) is Particle
                    and particle.parentItem() is None
                    and len(pool) < MAX_POOLED_PARTICLES
                ):
                    pool.append(particle)
            else:
                particles[p_write] = particle
                p_write += 1
        if self._particles_clear_gen == particles_gen and p_write < initial_p_count:
            del particles[p_write:initial_p_count]

    def clear_all(self) -> None:
        self.clear_particles()
        self.clear_emitters()

    def clear_particles(self) -> None:
        self._particles_clear_gen += 1
        for particle in self.active_particles:
            particle.destroy()
            if particle.scene() is not None:
                self.scene.removeItem(particle)
        self.active_particles.clear()
        self._particle_pool.clear()
        if self.batched_field is not None:
            self.batched_field.clear()

    def clear_emitters(self) -> None:
        self._emitters_clear_gen += 1
        for emitter in self.active_emitters:
            emitter.destroy()
        self.active_emitters.clear()
