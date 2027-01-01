from __future__ import annotations

import random, weakref
from typing import TYPE_CHECKING, Optional
from dataclasses import replace

from PySide6.QtCore import QObject

from .particle_emitter import ParticleEmitter
from .procedural_graphics import ProceduralGraphics
from .animated_particle import AnimatedParticle
from .particle import Particle
from ..api import DotShape
from ..constants import RenderLayer
from ..hardware_accel import BatchedParticleField, evaluate_accel_status
from ..settings import SettingsManager

if TYPE_CHECKING:
    from PySide6.QtCore import QMetaObject
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QGraphicsScene, QGraphicsItem
    from ..entity.base_entity import BaseEntity
    from ..window_tracker import WindowTracker
    from ..api import Pos2D
    from .types import ParticleConfig, ParticleEmitterConfig, PixmapTypes


MAX_POOLED_PARTICLES: int = 128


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
    ) -> None:
        self.scene = scene
        self.batched_field: Optional[BatchedParticleField] = batched_field
        self.active_particles: list[Particle] = []
        self.active_emitters: list[ParticleEmitter] = []
        self._particle_pool: list[Particle] = []
        self._emitters_clear_gen: int = 0
        self._particles_clear_gen: int = 0
        ParticleManager._INSTANCES.add(self)
        ParticleManager._ensure_shared_settings_conn()

    def cleanup(self) -> None:
        """Clears active particles, emitters, and pool; disconnects shared signal if last."""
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
            self.batched_field is None or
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
            cfg.scale_over_time_range != (1.0, 1.0) or
            not isinstance(cfg.pixmap, DotShape)
        ):
            return False
        total_particles: int = len(self.active_particles) + self.batched_field.count
        return evaluate_accel_status(total_particles).engaged

    def spawn_batched_from_emitter(
        self,
        cfg: ParticleEmitterConfig,
        pos: Pos2D,
        velocity: Pos2D,
        lifetime: float,
    ) -> bool:
        """Appends a simple procedural emitter particle into `self.batched_field`."""
        if self.batched_field is None:
            return False
        shape = cfg.pixmap
        if not isinstance(shape, DotShape):
            return False
        radius: float = float(max(1, shape.radius))
        qcolor = ProceduralGraphics.to_qcolor(shape.color)
        gravity: float = random.uniform(*cfg.gravity_range)
        return self.batched_field.add_particle(
            pos.x,
            pos.y,
            velocity.x,
            velocity.y,
            radius=radius,
            lifetime=lifetime,
            color=qcolor,
            gravity=gravity,
            bounce_bounds=cfg.bounce_bounds,
            collide_windows=cfg.collide_windows,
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

    def spawn(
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

    def spawn_projectile(
        self,
        pixmap: PixmapTypes,
        pos: Pos2D,
        velocity: Pos2D,
        config: Optional[ParticleConfig] = None,
        parent: Optional[QGraphicsItem] = None,
    ) -> Particle:
        """Spawns an interactive projectile pre-configured with collision and 'projectile' tag."""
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

        return self.spawn(pixmap, pos, velocity, config=proj_config, parent=parent)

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
