from __future__ import annotations

import math
from typing import TYPE_CHECKING, Optional
from PySide6.QtCore import QPointF

from ...constants import EntityState
from .helpers import get_compound_body_bounds
from .solid_collision import resolve_solid_depenetration

if TYPE_CHECKING:
    from PySide6.QtCore import QRect
    from ...entity import BaseEntity, BaseStructure, Entity


def apply_soft_repulsion(
    entity: BaseEntity,
    current_move_speed: float,
    centers: Optional[dict[BaseEntity, QPointF]] = None,
) -> None:
    """
    Gently repels overlapping entities and structures to prevent dense clustering.
    """
    if entity.mod_manager is None or entity.world is None:
        return
    if entity.mod_manager.solid_collision:
        return
    if entity.state in (EntityState.DRAG, EntityState.MOVING):
        return

    frame_solids = entity.world._frame_solid_colliders
    frame_sandbox = entity.world._frame_sandbox_solids
    if (
        frame_solids is None or frame_solids or
        (frame_sandbox is None and entity.world.sandbox.has_solid_hitboxes) or
        bool(frame_sandbox)
    ):
        resolve_solid_depenetration(entity)

    frame_centers: Optional[dict[BaseEntity, tuple[float, float]]] = (
        entity.world._frame_centers
    )
    hitbox: QRect = get_compound_body_bounds(entity)

    my_cx: float
    my_cy: float
    if frame_centers is not None and entity in frame_centers:
        my_cx, my_cy = frame_centers[entity]
    elif centers is not None and entity in centers:
        mc: QPointF = centers[entity]
        my_cx, my_cy = mc.x(), mc.y()
    else:
        my_cx = entity.x() + hitbox.x() + hitbox.width() * 0.5
        my_cy = entity.y() + hitbox.y() + hitbox.height() * 0.5

    repel_x, repel_y = 0.0, 0.0
    min_dist: float = hitbox.width() * 0.6
    if min_dist <= 0.0:
        return
    min_dist_sq: float = min_dist * min_dist
    can_fly: bool = entity.mod_manager.can_fly
    push_scale: float = current_move_speed * 1.5

    spatial_centers = entity.world._frame_spatial_centers
    if spatial_centers is not None:
        for other, other_cx, other_cy in spatial_centers.query_radius(
            my_cx, my_cy, min_dist
        ):
            if other is entity:
                continue
            dx: float = my_cx - other_cx
            dy: float = my_cy - other_cy
            dist_sq: float = dx * dx + dy * dy
            if 0.0 < dist_sq < min_dist_sq:
                dist: float = math.sqrt(dist_sq)
                force: float = ((min_dist - dist) / min_dist) * push_scale
                repel_x += (dx / dist) * force
                if can_fly:
                    repel_y += (dy / dist) * force
    else:
        all_entities: list[BaseStructure | Entity] = (
            entity.world.active_entities + entity.world.active_structures
        )
        for other in all_entities:
            is_other_dead: bool = getattr(other, "is_dead", False)
            if other is entity or is_other_dead:
                continue
            if (
                other.mod_manager is not None and
                other.mod_manager.solid_collision
            ):
                continue

            if frame_centers is not None and other in frame_centers:
                other_cx, other_cy = frame_centers[other]
            elif centers is not None and other in centers:
                oc: QPointF = centers[other]
                other_cx, other_cy = oc.x(), oc.y()
            else:
                other_hb: QRect = get_compound_body_bounds(other)
                other_cx = other.x() + other_hb.x() + other_hb.width() * 0.5
                other_cy = other.y() + other_hb.y() + other_hb.height() * 0.5

            dx = my_cx - other_cx
            dy = my_cy - other_cy
            dist_sq = dx * dx + dy * dy

            if 0.0 < dist_sq < min_dist_sq:
                dist = math.sqrt(dist_sq)
                force = ((min_dist - dist) / min_dist) * push_scale
                repel_x += (dx / dist) * force

                if can_fly:
                    repel_y += (dy / dist) * force

    if repel_x != 0.0 or repel_y != 0.0:
        new_x: float = entity.x() + repel_x
        new_y: float = entity.y() + repel_y if can_fly else entity.y()
        entity.setPos(new_x, new_y)

