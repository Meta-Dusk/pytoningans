from __future__ import annotations

from typing import TYPE_CHECKING, Optional
from dataclasses import replace

from PySide6.QtCore import QObject

from .particle_emitter import ParticleEmitter
from .procedural_graphics import ProceduralGraphics
from .animated_particle import AnimatedParticle
from .particle import Particle
from ..api import DotShape, GlowCircleShape, SquareShape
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


class ParticleManager:
    """Manages active particles and emitters, handling updates and scene cleanup."""

    def __init__(
        self,
        scene: QGraphicsScene,
        batched_field: Optional[BatchedParticleField] = None,
    ):
        self.scene = scene
        self.batched_field: Optional[BatchedParticleField] = batched_field
        self.active_particles: list[Particle] = []
        self.active_emitters: list[ParticleEmitter] = []
        self._settings_conn: Optional[QMetaObject.Connection] = (
            SettingsManager.get().settings_changed.connect(self.sync_particle_z_values)
        )

    def cleanup(self) -> None:
        """Clears active particles/emitters and disconnects settings signals."""
        self.clear_all()
        conn: Optional[QMetaObject.Connection] = self._settings_conn
        if conn is not None:
            self._settings_conn = None
            QObject.disconnect(conn)

    def can_use_batched_emitter(self, cfg: ParticleEmitterConfig) -> bool:
        """
        True when Smart Auto acceleration is engaged and `cfg` fits the batched path.
        """
        if (
            self.batched_field is None or
            cfg.local_space or
            cfg.on_particle_spawn_emitter is not None or
            cfg.collide_entities or
            cfg.on_hit_window is not None or
            cfg.on_hit_entity is not None or
            cfg.on_expire is not None or
            not isinstance(cfg.pixmap, (DotShape, SquareShape, GlowCircleShape))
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
        if isinstance(shape, DotShape):
            radius: float = float(max(1, shape.radius))
            raw_color = shape.color
        elif isinstance(shape, SquareShape):
            radius = max(1.0, float(shape.size) * 0.5)
            raw_color = shape.color
        elif isinstance(shape, GlowCircleShape):
            radius = float(max(1, shape.radius))
            raw_color = shape.core_color
        else:
            return False
        qcolor = ProceduralGraphics.to_qcolor(raw_color)
        return self.batched_field.add_particle(
            pos.x,
            pos.y,
            velocity.x,
            velocity.y,
            radius=radius,
            lifetime=lifetime,
            color=qcolor,
        )

    @staticmethod
    def get_particle_z_value() -> float:
        return (
            RenderLayer.PARTICLE_FRONT_UI if
            SettingsManager.get().settings.particles_in_front_of_ui else
            RenderLayer.PARTICLE_BEHIND_UI
        )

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
        self, dt_sec: float,
        bounds_w: float, bounds_h: float,
        window_tracker: Optional[WindowTracker] = None,
        active_entities: Optional[list[BaseEntity]] = None,
    ) -> None:
        surviving_emitters: list[ParticleEmitter] = []
        for emitter in self.active_emitters:
            emitter.update(dt_sec)
            if not emitter.is_finished:
                surviving_emitters.append(emitter)
        self.active_emitters = surviving_emitters

        surviving_particles: list[Particle] = []
        for particle in self.active_particles:
            particle.update_systems(
                dt_sec, bounds_w, bounds_h,
                window_tracker=window_tracker,
                active_entities=active_entities,
            )
            if particle.is_dead:
                if particle.scene():
                    self.scene.removeItem(particle)
            else:
                surviving_particles.append(particle)

        self.active_particles = surviving_particles

    def clear_all(self) -> None:
        self.clear_particles()
        self.clear_emitters()
    
    def clear_particles(self) -> None:
        for particle in self.active_particles:
            particle.destroy()
            if particle.scene() is not None:
                self.scene.removeItem(particle)
        self.active_particles.clear()
    
    def clear_emitters(self) -> None:
        for emitter in self.active_emitters:
            emitter.destroy()
        self.active_emitters.clear()
