from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Literal

from ...constants import EntityState
from .gravity import tick_gravity_and_collisions
from .helpers import get_compound_body_bounds
from .movement import tick_movement
from .repulsion import apply_soft_repulsion
from .solid_collision import get_entity_scene_hitboxes

if TYPE_CHECKING:
    from PySide6.QtCore import QPointF, QRect
    from ...entity import BaseEntity
    from ...mod_manager import ModManager


type _ClimbingSide = Literal["left", "right"] | str

class PhysicsSystem:
    """
    Manages translation, gravity, platform landing, window collisions,
    wall climbing, and repulsion for entities.
    """

    def __init__(self, entity: Optional[BaseEntity] = None) -> None:
        self.entity = entity
        self.gravity: float = 0.8
        mod_manager: Optional[ModManager] = (
            entity.mod_manager if entity is not None else None
        )
        if mod_manager is not None:
            self.move_speed: float = mod_manager.move_speed
        self.current_platform_rect: Optional[QRect] = None
        self.is_climbing: bool = False
        self.climbing_window: Optional[QRect] = None
        self.climbing_side: _ClimbingSide = ""
        self.climbing_solid: Optional[BaseEntity] = None
        self.is_grounded: bool = False
        self._ground_state_initialized: bool = False
        self.rolling_timer_ms: float = 0.0
        self.fall_distance: float = 0.0

    def update(
        self, dt: int, centers: Optional[dict[BaseEntity, QPointF]] = None
    ) -> None:
        """Processes physics calculations based on elapsed time."""
        if self.entity is None or self.entity.world is None:
            return
        if not self.entity.locks.physics:
            if self.is_climbing:
                self.stop_climb()
            self.rolling_timer_ms = 0.0
            self.fall_distance = 0.0
            self.entity.velocity_x = 0.0
            self.entity.velocity_y = 0.0
            return

        is_dead: bool = getattr(self.entity, "is_dead", False)
        if is_dead:
            self.rolling_timer_ms = 0.0
            self.fall_distance = 0.0
            if self.is_climbing:
                self.stop_climb()

        time_scale: float = dt / 16.0

        if self.is_climbing:
            self.rolling_timer_ms = 0.0
            self._tick_climb(time_scale)
            return

        ground_y: float = self.entity.world.scene.sceneRect().bottom()
        current_gravity: float = self.gravity * time_scale
        current_move_speed: float = self.move_speed * time_scale

        self._tick_gravity_and_collisions(ground_y, current_gravity, time_scale)

        is_dead = getattr(self.entity, "is_dead", False)
        if is_dead: return

        self._tick_soft_collision(current_move_speed, centers)
        self._tick_movement(current_move_speed)

    def start_climb(
        self,
        win: QRect,
        side: _ClimbingSide,
        solid_target: Optional[BaseEntity] = None,
    ) -> None:
        """Initiates wall climbing along the vertical edge of a window or solid object."""
        if self.entity is None or self.entity.anim_sys is None:
            return
        self.is_climbing = True
        self.climbing_window = win
        self.climbing_side = side
        self.climbing_solid = solid_target
        self.current_platform_rect = None
        self.is_grounded = False
        self._ground_state_initialized = True
        self.rolling_timer_ms = 0.0
        self.fall_distance = 0.0
        self.entity.velocity_y = 0.0
        self.entity._clear_target_pos()

        self.entity.facing_left = False if side == "left" else True
        self.entity.sprite_rotation = -90.0

        self.entity.anim_sys.set_state(EntityState.CLIMBING)
        self.entity.anim_sys.refresh_frame()

        hitbox: QRect = get_compound_body_bounds(self.entity)
        if side == "left":
            aligned_x = float(win.left() - hitbox.x() - hitbox.width())
        else:
            aligned_x = float(win.right() - hitbox.x())
        self.entity.setPos(aligned_x, self.entity.y())

    def stop_climb(self) -> None:
        """Cancels wall climbing, restoring normal rotation and gravity."""
        self.is_climbing = False
        self.climbing_window = None
        self.climbing_side = ""
        self.climbing_solid = None
        self.fall_distance = 0.0
        if self.entity is None: return
        
        self.entity.sprite_rotation = 0.0
        if self.entity.anim_sys is None: return
        
        self.entity.anim_sys.refresh_frame()
        if self.entity.state == EntityState.CLIMBING:
            self.entity.anim_sys.set_state(EntityState.IDLE)

    def _tick_climb(self, time_scale: float) -> None:
        """Processes vertical climbing movement along a window wall."""
        if (
            self.entity is None or
            self.entity.world is None or
            self.entity.anim_sys is None or
            self.climbing_window is None
        ):
            self.stop_climb()
            return

        active_win: Optional[QRect] = None
        if self.climbing_solid is not None:
            solid: BaseEntity = self.climbing_solid
            if (
                solid.scene() is not None and
                not solid.is_dragged and
                not getattr(solid, "is_dead", False) and
                solid.mod_manager is not None and
                solid.mod_manager.solid_collision and
                solid.mod_manager.allow_wall_climb
            ):
                solid_rects: list[QRect] = get_entity_scene_hitboxes(solid)
                for sr in solid_rects:
                    if sr == self.climbing_window or sr.intersects(self.climbing_window):
                        active_win = sr
                        break
                if active_win is None and solid_rects:
                    prev_center = self.climbing_window.center()
                    active_win = min(
                        solid_rects,
                        key=lambda r: (
                            (r.center().x() - prev_center.x()) ** 2
                            + (r.center().y() - prev_center.y()) ** 2
                        ),
                    )
        else:
            window_rects: list[QRect] = self.entity.world.active_window_rects
            for win in window_rects:
                if win == self.climbing_window or win.intersects(self.climbing_window):
                    active_win = win
                    break

        if active_win is None:
            self.stop_climb()
            return

        self.climbing_window = active_win
        self.entity.sprite_rotation = -90.0
        climb_step: float = self.move_speed * 1.0 * time_scale
        new_y: float = self.entity.y() - climb_step

        hitbox: QRect = get_compound_body_bounds(self.entity)

        if self.climbing_side == "left":
            new_x = float(active_win.left() - hitbox.x() - hitbox.width())
        else:
            new_x = float(active_win.right() - hitbox.x())

        # If at the very top of monitor, stop climbing
        if new_y + hitbox.y() <= 0:
            self.stop_climb()
            return

        # Check if reached top roof / ledge of window
        entity_top: float = new_y + hitbox.y()
        if entity_top <= active_win.top() + 4:
            climbing_side = self.climbing_side
            was_solid_climb = self.climbing_solid is not None
            self.is_climbing = False
            self.climbing_window = None
            self.climbing_side = ""
            self.climbing_solid = None
            self.entity.sprite_rotation = 0.0
            self.entity.velocity_y = 0.0
            self.entity.anim_sys.refresh_frame()
            self.entity._clear_target_pos()

            upright_hitbox: QRect = get_compound_body_bounds(self.entity)
            hitbox_bottom_offset: int = upright_hitbox.y() + upright_hitbox.height()
            roof_y: float = float(active_win.top() - hitbox_bottom_offset)

            if climbing_side == "left":
                roof_x = float(active_win.left() - upright_hitbox.x() + 8)
                self.entity.facing_left = False
            else:
                roof_x = float(active_win.right() - upright_hitbox.x() - upright_hitbox.width() - 8)
                self.entity.facing_left = True

            self.entity.setPos(roof_x, roof_y)
            self.current_platform_rect = None if was_solid_climb else active_win
            self.is_grounded = True
            self._ground_state_initialized = True
            self.entity.anim_sys.set_state(EntityState.IDLE)
            return

        self.entity.setPos(new_x, new_y)

    def _tick_soft_collision(
        self, current_move_speed: float, centers: Optional[dict[BaseEntity, QPointF]] = None
    ) -> None:
        """Gently repels overlapping entities to prevent dense clustering."""
        if self.entity is not None:
            apply_soft_repulsion(self.entity, current_move_speed, centers)

    def _tick_movement(self, current_move_speed: float) -> None:
        """Computes movement towards target position."""
        if self.entity is not None:
            tick_movement(self.entity, current_move_speed)

    def _tick_gravity_and_collisions(
        self, ground_y: float, current_gravity: float, time_scale: float = 1.0
    ) -> None:
        """Performs gravity, collision resolution, and platform detection."""
        tick_gravity_and_collisions(self, ground_y, current_gravity, time_scale)


