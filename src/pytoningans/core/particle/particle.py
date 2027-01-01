from __future__ import annotations

import math, random
from typing import TYPE_CHECKING, Optional, cast

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGraphicsPixmapItem
from .types import ParticleConfig
from ..api import Pos2D
from ..entity.physics.hitbox_geometry import hitbox_shape_intersects_rect
from ..constants import RenderLayer
from ..settings import SettingsManager

if TYPE_CHECKING:
    from PySide6.QtCore import QRectF, QPointF
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QGraphicsItem
    from ..entity.base_entity import BaseEntity
    from ..window_tracker import WindowTracker
    from .particle_emitter import ParticleEmitter
    from .particle_manager import ParticleManager


class Particle(QGraphicsPixmapItem):
    """Universal item handling visual FX, physics particles, and gameplay projectiles."""

    def __init__(
        self,
        pixmap: QPixmap,
        pos: Pos2D,
        velocity: Pos2D,
        config: Optional[ParticleConfig] = None,
        particle_manager: Optional[ParticleManager] = None,
        parent: Optional[QGraphicsItem] = None,
    ) -> None:
        super().__init__(pixmap, parent)
        self.config: ParticleConfig = config or ParticleConfig()
        self._pix_w: int = pixmap.width()
        self._pix_h: int = pixmap.height()

        if self.config.center_on_spawn:
            self.setPos(
                pos.x - self._pix_w / 2.0,
                pos.y - self._pix_h / 2.0,
            )
        else:
            self.setPos(pos.x, pos.y)
        self.setTransformOriginPoint(self._pix_w / 2.0, self._pix_h / 2.0)

        self.velocity: Pos2D = velocity
        self.time_alive: float = 0.0
        self.is_dead: bool = False
        self._last_opacity: float = 1.0

        # Mutable instance copies for runtime state
        self.tags: set[str] = set(self.config.tags)
        self.particle_manager: Optional[ParticleManager] = particle_manager
        self.attached_emitters: list[ParticleEmitter] = []

        if self.config.initial_rotation_range != (0.0, 0.0):
            self.setRotation(random.uniform(*self.config.initial_rotation_range))

        if self.config.passthrough_mouse:
            self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            self.setAcceptHoverEvents(False)

        # ParticleManager sets Z-value on spawn; only look up settings when standalone
        if particle_manager is None:
            self.setZValue(
                RenderLayer.PARTICLE_FRONT_UI if
                SettingsManager.get().settings.particles_in_front_of_ui else
                RenderLayer.PARTICLE_BEHIND_UI
            )

    def reset_for_pool(
        self,
        pixmap: QPixmap,
        pos: Pos2D,
        velocity: Pos2D,
        config: Optional[ParticleConfig] = None,
        particle_manager: Optional[ParticleManager] = None,
    ) -> None:
        """Reinitializes a pooled `Particle` instance for reuse without reallocation."""
        cfg: ParticleConfig = config or ParticleConfig()
        self.config = cfg
        self.setPixmap(pixmap)
        self._pix_w = pixmap.width()
        self._pix_h = pixmap.height()
        self.setTransformOriginPoint(self._pix_w / 2.0, self._pix_h / 2.0)
        if cfg.center_on_spawn:
            self.setPos(pos.x - self._pix_w / 2.0, pos.y - self._pix_h / 2.0)
        else:
            self.setPos(pos.x, pos.y)

        self.velocity = velocity
        self.time_alive = 0.0
        self.is_dead = False
        self._last_opacity = 1.0
        self.setOpacity(1.0)
        self.setScale(1.0)
        self.setRotation(
            random.uniform(*cfg.initial_rotation_range)
            if cfg.initial_rotation_range != (0.0, 0.0)
            else 0.0
        )

        self.tags.clear()
        if cfg.tags:
            self.tags.update(cfg.tags)
        self.particle_manager = particle_manager
        self.attached_emitters.clear()

        if cfg.passthrough_mouse:
            self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            self.setAcceptHoverEvents(False)
        else:
            self.setAcceptedMouseButtons(Qt.MouseButton.AllButtons)
        self.setVisible(True)

    def position(self) -> Pos2D:
        """Returns the particle's current world position as a Pos2D."""
        return Pos2D(self.x(), self.y())

    @property
    def gravity(self) -> float:
        return self.config.gravity

    @property
    def lifetime(self) -> float:
        return self.config.lifetime

    @property
    def local_space(self) -> bool:
        return self.config.local_space

    @property
    def bounce_bounds(self) -> bool:
        return self.config.bounce_bounds

    @property
    def passthrough_mouse(self) -> bool:
        """Returns True if mouse events pass through this particle."""
        return self.config.passthrough_mouse

    @property
    def collide_windows(self) -> bool:
        return self.config.collide_windows

    @property
    def collide_entities(self) -> bool:
        return self.config.collide_entities

    @property
    def orient_to_velocity(self) -> bool:
        return self.config.orient_to_velocity

    @property
    def homing_target(self) -> Optional[BaseEntity]:
        return cast(Optional[BaseEntity], self.config.homing_target)

    @property
    def homing_speed(self) -> float:
        return self.config.homing_speed

    # --- Tagging System Helper Methods ---

    def has_tag(self, tag: str) -> bool:
        """Returns True if the particle possesses the specified tag."""
        return tag in self.tags

    def add_tag(self, tag: str) -> None:
        """Assigns a tag to the particle."""
        self.tags.add(tag)

    def remove_tag(self, tag: str) -> None:
        """Removes a tag from the particle."""
        self.tags.discard(tag)

    # --- Systems & Tick Updates ---

    def update_systems(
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
        if self.is_dead:
            return

        cfg: ParticleConfig = self.config

        # Lifetime & Expiration
        self.time_alive += dt_sec
        progress: float = self.time_alive / cfg.lifetime
        if progress >= 1.0:
            impact_point: Pos2D = (
                Pos2D(*self.sceneBoundingRect().center().toTuple())
                if self.scene() is not None
                else Pos2D(
                    self.x() + self.pixmap().width() / 2,
                    self.y() + self.pixmap().height() / 2
                )
            )
            if cfg.on_particle_expire_emitter is not None and self.particle_manager is not None:
                cfg.on_particle_expire_emitter(self.particle_manager, impact_point)
            if cfg.on_expire:
                cfg.on_expire(self)
            self.destroy()
            return

        # Visual Effects (quantized opacity skips redundant Qt scene updates)
        if cfg.fade_out:
            new_opacity: float = max(0.0, 1.0 - progress)
            if (
                abs(new_opacity - self._last_opacity) >= 0.02
                or (new_opacity <= 0.0 and self._last_opacity != 0.0)
            ):
                self._last_opacity = new_opacity
                self.setOpacity(new_opacity)

        if cfg.scale_over_time != 1.0:
            current_scale = 1.0 + (cfg.scale_over_time - 1.0) * progress
            self.setScale(max(0.0, current_scale))

        self._handle_homing_steering(dt_sec)

        # Physics (float math avoids per-frame Pos2D allocation)
        if cfg.gravity != 0.0:
            self.velocity.y += cfg.gravity * dt_sec

        nx: float = self.x() + self.velocity.x * dt_sec
        ny: float = self.y() + self.velocity.y * dt_sec

        # Rotation
        if cfg.orient_to_velocity:
            speed: float = math.hypot(self.velocity.x, self.velocity.y)
            if speed > 1e-4:
                self.setRotation(
                    math.degrees(math.atan2(self.velocity.y, self.velocity.x))
                )
        elif cfg.rotation_speed != 0.0:
            self.setRotation(self.rotation() + cfg.rotation_speed * dt_sec)

        # World Bounds
        bounce: bool = cfg.bounce_bounds if not cfg.local_space else False
        if bounce:
            if nx <= 0 or nx + self._pix_w >= bounds_w:
                self.velocity.x *= -1
                nx = max(0.0, min(nx, bounds_w - self._pix_w))
            if ny <= 0 or ny + self._pix_h >= bounds_h:
                self.velocity.y *= -1
                ny = max(0.0, min(ny, bounds_h - self._pix_h))

        self.setPos(nx, ny)

        if not cfg.collide_windows and not cfg.collide_entities:
            return

        # Collisions
        if self._handle_collisions(
            cfg, window_tracker, nx, ny, active_entities, entity_aabbs
        ):
            return

    def _handle_collisions(
        self,
        cfg: ParticleConfig,
        window_tracker: Optional[WindowTracker],
        new_x: float,
        new_y: float,
        active_entities: Optional[list[BaseEntity]],
        entity_aabbs: Optional[
            dict[BaseEntity, tuple[float, float, float, float]]
        ] = None,
    ) -> bool:
        """Returns True if self will be destroyed."""
        if cfg.collide_windows and window_tracker is not None:
            local_space_point: QPointF = self.mapToScene(new_x, new_y)
            scene_point: Pos2D = (
                Pos2D(local_space_point.x(), local_space_point.y())
                if cfg.local_space
                else Pos2D(new_x, new_y)
            )
            if window_tracker.check_point_collision(scene_point):
                if (
                    cfg.on_particle_expire_emitter is not None and
                    self.particle_manager is not None
                ):
                    cfg.on_particle_expire_emitter(self.particle_manager, scene_point)
                if cfg.on_hit_window is not None:
                    cfg.on_hit_window(self, scene_point)
                self.destroy()
                return True

        if cfg.collide_entities and active_entities:
            hitbox: QRectF = self.sceneBoundingRect()
            hx1: float = hitbox.left()
            hy1: float = hitbox.top()
            hx2: float = hitbox.right()
            hy2: float = hitbox.bottom()
            for entity in active_entities:
                if entity is self.parentItem():
                    continue
                if entity_aabbs is not None:
                    aabb = entity_aabbs.get(entity)
                    if aabb is not None:
                        ex1, ey1, ex2, ey2 = aabb
                        if ex1 > hx2 or ex2 < hx1 or ey1 > hy2 or ey2 < hy1:
                            continue
                elif not entity.sceneBoundingRect().intersects(hitbox):
                    continue
                if not any(
                    hitbox_shape_intersects_rect(shape, hitbox)
                    for shape in entity.get_body_hitbox_shapes(world=True)
                ):
                    continue
                impact_point = Pos2D(*hitbox.center().toTuple())
                if (
                    cfg.on_particle_expire_emitter is not None and
                    self.particle_manager is not None
                ):
                    cfg.on_particle_expire_emitter(self.particle_manager, impact_point)
                if cfg.on_hit_entity:
                    cfg.on_hit_entity(self, entity)
                self.destroy()
                return True
        
        return False

    def _handle_homing_steering(self, dt_sec: float) -> None:
        """Handles homing steering behavior."""
        cfg: ParticleConfig = self.config
        if cfg.homing_target is None or cfg.homing_speed <= 0.0:
            return
        if (
            cfg.homing_target.scene() is None or
            getattr(cfg.homing_target, "is_dead", False)
        ):
            return

        target_center: Pos2D = Pos2D(
            *cfg.homing_target.sceneBoundingRect().center().toTuple()
        )
        my_center: Pos2D = (
            Pos2D(*self.sceneBoundingRect().center().toTuple())
            if self.scene() is not None
            else Pos2D(
                self.x() + self.pixmap().width() / 2,
                self.y() + self.pixmap().height() / 2
            )
        )
        dx: float = target_center.x - my_center.x
        dy: float = target_center.y - my_center.y
        dist: float = math.hypot(dx, dy)
        if dist <= 1e-3:
            return

        current_speed: float = math.hypot(self.velocity.x, self.velocity.y)
        if current_speed <= 1e-4:
            return

        cur_angle: float = math.atan2(self.velocity.y, self.velocity.x)
        target_angle: float = math.atan2(dy, dx)
        angle_diff: float = (
            target_angle - cur_angle + math.pi
        ) % (2.0 * math.pi) - math.pi

        turn_rate: float = (
            math.radians(cfg.homing_speed)
            if cfg.homing_speed > 2.0 * math.pi
            else cfg.homing_speed
        )
        max_turn: float = turn_rate * dt_sec
        turn: float = math.copysign(min(abs(angle_diff), max_turn), angle_diff)
        new_angle: float = cur_angle + turn
        self.velocity.x = math.cos(new_angle) * current_speed
        self.velocity.y = math.sin(new_angle) * current_speed

    def destroy(self) -> None:
        """
        Flags itself as dead, and also clears and destroys all attached emitters.
        """
        if self.is_dead:
            return
        self.is_dead = True
        for emitter in self.attached_emitters:
            emitter.destroy()
        self.attached_emitters.clear()
        if self.scene():
            self.scene().removeItem(self)
