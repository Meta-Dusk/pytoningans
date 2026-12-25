"""Navigation, seeking, AI override, and movement helpers for living entities."""
from __future__ import annotations

import math
from typing import TYPE_CHECKING, Callable, Optional, cast

from PySide6.QtCore import QPoint, QPointF

from ...api import Pos2D
from ...constants import EntityState
from ..physics.helpers import get_compound_body_bounds, get_effective_hitbox
from ..physics.window_collision import find_candidate_platforms
from .base_mixin import BaseEntityMixin

if TYPE_CHECKING:
    from PySide6.QtCore import QRect

    from ...api import IBaseEntity
    from ..base_entity import BaseEntity
    from ..living_entity import Entity


class LivingNavigationMixin(BaseEntityMixin):
    """Seeking, target positioning, AI override toggles, proximity, and jump."""

    def _living(self) -> Entity:
        return cast("Entity", self)

    @property
    def target_pos(self) -> Optional[Pos2D]:
        """Destination point the entity is currently moving towards, or None."""
        return self._living()._target_pos

    @target_pos.setter
    def target_pos(self, pos: Optional[Pos2D | QPointF | QPoint]) -> None:
        ent: Entity = self._living()
        if isinstance(pos, Pos2D):
            ent._target_pos = Pos2D(float(pos.x), float(pos.y))
        elif isinstance(pos, (QPointF, QPoint)):
            ent._target_pos = Pos2D(float(pos.x()), float(pos.y()))
        else:
            ent._target_pos = None

    def _clear_target_pos(self) -> None:
        ent: Entity = self._living()
        ent._target_pos = None
        ent._seek_target = None
        ent._seek_on_arrived = None

    def _on_movement_arrived(self) -> None:
        ent: Entity = self._living()
        cb: Optional[Callable[[], None]] = ent._seek_on_arrived
        ent._target_pos = None
        ent._seek_target = None
        ent._seek_on_arrived = None
        if cb is not None:
            try:
                cb()
            except Exception as e:
                print(f"Seek on_arrived Callback Error: {e}")

    @property
    def is_seeking(self) -> bool:
        """Returns True if the entity is actively seeking a target."""
        return self._living()._seek_target is not None

    @property
    def ai_override(self) -> bool:
        """When True, suppresses default desktop wandering, idling, and socializing."""
        ent: Entity = self._living()
        return ent.ai_sys.override_default_ai if ent.ai_sys is not None else False

    @ai_override.setter
    def ai_override(self, enabled: bool) -> None:
        ent: Entity = self._living()
        if ent.ai_sys is not None:
            ent.ai_sys.override_default_ai = bool(enabled)

    @property
    def ai_decision_interval_ms(self) -> int:
        """Milliseconds between `on_decision_tick` and seeking evaluations."""
        ent: Entity = self._living()
        return ent.ai_sys.decision_interval_ms if ent.ai_sys is not None else 2500

    @ai_decision_interval_ms.setter
    def ai_decision_interval_ms(self, interval_ms: int) -> None:
        ent: Entity = self._living()
        if ent.ai_sys is None:
            return
        clamped: int = max(100, int(interval_ms))
        ent.ai_sys.decision_interval_ms = clamped
        if ent.ai_sys.decision_accumulator > clamped:
            ent.ai_sys.decision_accumulator = clamped

    @property
    def is_ai_disabled(self) -> bool:
        """Whether autonomous AI decisions and combat are disabled for this entity."""
        return self._living()._ai_disabled

    @is_ai_disabled.setter
    def is_ai_disabled(self, value: bool) -> None:
        ent: Entity = self._living()
        ent._ai_disabled = bool(value)
        if not ent._ai_disabled:
            return
        ent.velocity_x = 0.0
        if ent.mod_manager is not None and ent.mod_manager.can_fly:
            ent.velocity_y = 0.0
        if ent.ai_sys is not None:
            ent.ai_sys.retaliate_target = None
            ent.ai_sys.retaliate_time_left = 0
            ent.ai_sys.attack_time_left = 0
            ent.ai_sys.interact_time_left = 0
        if ent.anim_sys is not None and not ent.is_dead and not ent.is_dragged:
            ent.anim_sys.set_state(EntityState.IDLE)

    def seek(
        self,
        target: IBaseEntity | BaseEntity | Pos2D,
        *,
        offset: Optional[Pos2D] = None,
        stop_distance: float = 0.0,
        follow: bool = True,
        on_arrived: Optional[Callable[[], None]] = None,
    ) -> None:
        """Pathfinds toward an entity or world point, aligning body hitbox centers."""
        from ..ai.item_seeking import compute_seek_destination

        ent: Entity = self._living()
        ent._seek_target = cast("BaseEntity | Pos2D", target)
        ent._seek_offset = (
            Pos2D(float(offset.x), float(offset.y)) if offset is not None else Pos2D()
        )
        ent._seek_stop_distance = max(0.0, float(stop_distance))
        ent._seek_follow = bool(follow)
        ent._seek_on_arrived = on_arrived

        dest: Pos2D = compute_seek_destination(
            ent, ent._seek_target, offset=ent._seek_offset
        )
        can_fly: bool = ent.mod_manager is not None and ent.mod_manager.can_fly
        remaining: float = (
            math.hypot(dest.x - ent.x(), dest.y - ent.y())
            if can_fly
            else abs(dest.x - ent.x())
        )
        threshold: float = max(ent._seek_stop_distance, 5.0)
        if remaining <= threshold:
            self._finish_seek(dest)
            return

        ent._target_pos = dest
        if (
            ent.anim_sys is not None and
            not ent.is_dead and
            not ent.is_dragged and
            not ent.is_climbing and
            ent.state not in (
                EntityState.FALLING,
                EntityState.JUMPING,
                EntityState.ATTACK,
                EntityState.DYING,
            )
        ):
            ent.anim_sys.set_state(EntityState.MOVING)

    def stop_seeking(self) -> None:
        """Cancels any active seek target and clears `target_pos`."""
        ent: Entity = self._living()
        ent._seek_target = None
        ent._seek_on_arrived = None
        ent._target_pos = None

    def _finish_seek(self, dest: Pos2D) -> None:
        ent: Entity = self._living()
        cb: Optional[Callable[[], None]] = ent._seek_on_arrived
        stop_dist: float = ent._seek_stop_distance
        target_ref: Optional[BaseEntity | Pos2D] = ent._seek_target
        ent._seek_target = None
        ent._seek_on_arrived = None
        ent._target_pos = None

        if stop_dist <= 0.0:
            ent.setPos(dest.x, dest.y)
        if target_ref is not None:
            my_bounds = get_compound_body_bounds(ent)
            my_cx: float = ent.x() + my_bounds.x() + my_bounds.width() / 2.0
            if isinstance(target_ref, Pos2D):
                goal_cx: float = float(target_ref.x) + ent._seek_offset.x
            else:
                t_bounds = get_compound_body_bounds(target_ref)
                goal_cx = (
                    target_ref.x() + t_bounds.x()
                    + t_bounds.width() / 2.0 + ent._seek_offset.x
                )
            if abs(goal_cx - my_cx) > 1.0:
                ent.facing_left = goal_cx < my_cx

        if ent.anim_sys is not None and ent.state == EntityState.MOVING:
            ent.anim_sys.set_state(EntityState.IDLE)

        if cb is not None:
            try:
                cb()
            except Exception as e:
                print(f"Seek on_arrived Callback Error: {e}")

    def update_seeking(self) -> None:
        """Refreshes active seek destination (for moving targets) and handles arrival."""
        ent: Entity = self._living()
        target: Optional[BaseEntity | Pos2D] = ent._seek_target
        if target is None or ent.is_dead or ent.is_dragged or ent.is_climbing:
            return

        if not isinstance(target, Pos2D) and (
            target._is_destroyed or
            target.scene() is None or
            getattr(target, "is_dead", False) or
            getattr(target, "is_held", False) or
            target.world is not ent.world
        ):
            self.stop_seeking()
            if ent.anim_sys is not None and ent.state == EntityState.MOVING:
                ent.anim_sys.set_state(EntityState.IDLE)
            return

        from ..ai.item_seeking import compute_seek_destination

        dest: Pos2D = compute_seek_destination(ent, target, offset=ent._seek_offset)
        if ent._seek_follow or ent._target_pos is None:
            ent._target_pos = dest

        can_fly: bool = ent.mod_manager is not None and ent.mod_manager.can_fly
        remaining: float = (
            math.hypot(dest.x - ent.x(), dest.y - ent.y())
            if can_fly
            else abs(dest.x - ent.x())
        )
        threshold: float = max(ent._seek_stop_distance, 5.0)
        if remaining <= threshold:
            self._finish_seek(dest)
        elif (
            ent.anim_sys is not None and
            ent.state == EntityState.IDLE and
            ent._target_pos is not None
        ):
            ent.anim_sys.set_state(EntityState.MOVING)

    def get_nearby_entities(
        self,
        radius: Optional[float] = None,
        *,
        include_items: bool = False,
        include_structures: bool = False,
    ) -> list[IBaseEntity]:
        """Returns active objects within `radius` (defaults to `attack_range`)."""
        ent: Entity = self._living()
        if ent.world is None:
            return []
        max_dist: float = (
            float(radius)
            if radius is not None
            else float(
                ent.mod_manager.attack_range if ent.mod_manager is not None else 50.0
            )
        )
        if max_dist <= 0.0:
            return []

        my_bounds = get_compound_body_bounds(ent)
        my_cx: float = ent.x() + my_bounds.x() + my_bounds.width() / 2.0
        my_cy: float = ent.y() + my_bounds.y() + my_bounds.height() / 2.0

        candidates: list[BaseEntity] = list(ent.world.active_entities)
        if include_items:
            candidates.extend(ent.world.active_items)
        if include_structures:
            candidates.extend(ent.world.active_structures)

        matches: list[tuple[float, IBaseEntity]] = []
        for other in candidates:
            if other is ent or other._is_destroyed:
                continue
            if getattr(other, "is_dead", False) or getattr(other, "is_held", False):
                continue
            o_bounds = get_compound_body_bounds(other)
            o_cx: float = other.x() + o_bounds.x() + o_bounds.width() / 2.0
            o_cy: float = other.y() + o_bounds.y() + o_bounds.height() / 2.0
            dist: float = math.hypot(o_cx - my_cx, o_cy - my_cy)
            if dist <= max_dist:
                matches.append((dist, cast("IBaseEntity", other)))

        matches.sort(key=lambda pair: pair[0])
        return [obj for _, obj in matches]

    def jump(self) -> None:
        ent: Entity = self._living()
        if ent.mod_manager is None or ent.is_dead or ent.mod_manager.can_fly:
            return
        if ent.velocity_y != 0:
            return
        ent.velocity_y = -ent.mod_manager.jump_height
        if ent.anim_sys:
            ent.anim_sys.set_state(EntityState.JUMPING)

    def _clamp_to_ground(self) -> None:
        """Clamps entity above platforms or monitor floor if penetrated."""
        ent: Entity = self._living()
        if ent.world is None or ent.world.scene is None:
            return
        ground_y: float = ent.world.scene.sceneRect().bottom()
        effective_ground_y, _ = find_candidate_platforms(ent, ground_y, 0.0)
        hitbox: QRect = get_effective_hitbox(ent)
        hitbox_bottom_offset: int = hitbox.y() + hitbox.height()
        if ent.y() + hitbox_bottom_offset > effective_ground_y:
            ent.setPos(ent.x(), effective_ground_y - hitbox_bottom_offset)
