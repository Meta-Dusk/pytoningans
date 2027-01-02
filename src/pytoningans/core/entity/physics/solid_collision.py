from __future__ import annotations

from typing import TYPE_CHECKING, Optional
from PySide6.QtCore import QRect

from ...constants import EntityState
from .helpers import (
    get_body_hitboxes_local,
    get_compound_body_bounds,
    get_world_horizontal_range,
)

if TYPE_CHECKING:
    from ...entity import BaseEntity

type SolidCollider = tuple[Optional[BaseEntity], QRect]


def get_entity_scene_hitboxes(entity: BaseEntity) -> list[QRect]:
    """Returns all effective 'body' collision hitboxes in world scene coordinates."""
    ex: float = entity.x()
    ey: float = entity.y()
    return [
        QRect(
            int(round(ex + hb.x())),
            int(round(ey + hb.y())),
            hb.width(), hb.height(),
        )
        for hb in get_body_hitboxes_local(entity)
    ]


def get_entity_scene_hitbox(entity: BaseEntity) -> QRect:
    """Returns the entity's compound 'body' collision bounds in world scene coordinates."""
    hb: QRect = get_compound_body_bounds(entity)
    return QRect(
        int(round(entity.x() + hb.x())),
        int(round(entity.y() + hb.y())),
        hb.width(), hb.height(),
    )


def get_solid_colliders(
    entity: BaseEntity,
    *,
    query_rect: Optional[QRect] = None,
) -> list[SolidCollider]:
    """
    Returns `(other_entity_or_none, scene_hitbox)` for every 'body' hitbox of all active
    solid-collision objects and sandbox solid terrain rects in the same world as `entity`.
    """
    if entity.world is None:
        return []

    if query_rect is not None and entity.world._frame_spatial_solids is not None:
        candidates_spatial = entity.world._frame_spatial_solids.query_rect(
            float(query_rect.left()),
            float(query_rect.top()),
            float(query_rect.right()),
            float(query_rect.bottom()),
        )
        return [(other, rect) for other, rect in candidates_spatial if other is not entity]

    frame_solids: Optional[list[tuple[BaseEntity, QRect]]] = (
        entity.world._frame_solid_colliders
    )
    if frame_solids is not None:
        result: list[SolidCollider] = [
            (other, rect) for other, rect in frame_solids if other is not entity
        ]
        frame_sandbox: Optional[list[QRect]] = entity.world._frame_sandbox_solids
        if frame_sandbox:
            for rect in frame_sandbox:
                if query_rect is None or rect.intersects(query_rect):
                    result.append((None, rect))
        return result

    colliders: list[SolidCollider] = []
    candidates: list[BaseEntity] = [
        *entity.world.active_structures,
        *entity.world.active_entities,
        *entity.world.active_items,
    ]
    for other in candidates:
        if other is entity:
            continue
        if (
            other.mod_manager is None or
            not other.mod_manager.solid_collision
        ):
            continue
        if (
            other.is_dragged or
            getattr(other, "is_dead", False) or
            getattr(other, "is_held", False)
        ):
            continue
        for rect in get_entity_scene_hitboxes(other):
            if rect.width() > 0 and rect.height() > 0:
                colliders.append((other, rect))

    sandbox = getattr(entity.world, "sandbox", None)
    if sandbox is not None:
        for rect in sandbox.get_solid_hitboxes():
            if query_rect is None or rect.intersects(query_rect):
                colliders.append((None, rect))
    return colliders


def find_solid_platforms(
    entity: BaseEntity, ground_y: float, current_gravity: float
) -> tuple[float, Optional[QRect]]:
    """
    Finds the highest solid top surface beneath or crossed by any of `entity`'s
    compound 'body' hitboxes this frame.
    Returns `(effective_ground_y, matched_solid_rect)`.
    """
    bounds: QRect = get_compound_body_bounds(entity)
    compound_bottom_offset: int = bounds.y() + bounds.height()
    fall_step: float = max(8.0, entity.velocity_y + current_gravity + 4.0)
    sweep_rect = QRect(
        int(round(entity.x() + bounds.x())) - 4,
        int(round(entity.y() + bounds.y())) - 12,
        bounds.width() + 8,
        bounds.height() + int(round(fall_step)) + 20,
    )
    colliders: list[SolidCollider] = get_solid_colliders(
        entity, query_rect=sweep_rect
    )
    if not colliders:
        return ground_y, None

    best_floor: float = ground_y
    matched_rect: Optional[QRect] = None

    for hitbox in get_body_hitboxes_local(entity):
        hb_bottom_offset: int = hitbox.y() + hitbox.height()
        entity_bottom: float = entity.y() + hb_bottom_offset
        entity_left: float = entity.x() + hitbox.x()
        entity_right: float = entity_left + hitbox.width()

        for _other, solid_rect in colliders:
            if (
                entity_right <= solid_rect.left() + 4 or
                entity_left >= solid_rect.right() - 4
            ):
                continue

            solid_top: float = float(solid_rect.top())
            if entity_bottom > solid_top + fall_step:
                continue

            if solid_top >= entity_bottom - 12.0:
                effective_floor: float = solid_top + (
                    compound_bottom_offset - hb_bottom_offset
                )
                if (
                    effective_floor < ground_y and
                    effective_floor < best_floor
                ):
                    best_floor = effective_floor
                    matched_rect = solid_rect

    return best_floor, matched_rect


def resolve_solid_side_collisions(
    entity: BaseEntity,
    curr_x: float,
    step_x: float,
    dx: float,
    *,
    allow_climb: bool = True,
    turn_on_block: bool = True,
) -> tuple[float, bool]:
    """
    Checks horizontal movement against solid-collision entities/structures and
    sandbox solid terrain. Returns `(adjusted_step_x, did_collide)`.
    """
    if dx == 0 or entity.mod_manager is None or entity.world is None:
        return step_x, False

    bounds: QRect = get_compound_body_bounds(entity)
    min_x: float = min(curr_x, step_x) + bounds.x() - 8.0
    max_x: float = max(curr_x, step_x) + bounds.x() + bounds.width() + 8.0
    sweep_rect = QRect(
        int(round(min_x)),
        int(round(entity.y() + bounds.y())) - 8,
        max(1, int(round(max_x - min_x))),
        bounds.height() + 16,
    )
    colliders: list[SolidCollider] = get_solid_colliders(
        entity, query_rect=sweep_rect
    )
    if not colliders:
        return step_x, False

    can_climb: bool = (
        allow_climb
        and entity.mod_manager.can_climb_walls
        and not entity.mod_manager.can_fly
        and entity.physics_sys is not None
        and not getattr(entity, "is_dead", False)
        and not entity.is_dragged
    )

    best_hit: Optional[
        tuple[float, float, str, bool, Optional[BaseEntity], QRect]
    ] = None

    for hitbox in get_body_hitboxes_local(entity):
        curr_left: float = curr_x + hitbox.x()
        curr_right: float = curr_left + hitbox.width()
        feet_y: float = entity.y() + hitbox.y() + hitbox.height()
        top_y: float = entity.y() + hitbox.y()
        step_left: float = step_x + hitbox.x()
        step_right: float = step_left + hitbox.width()

        for other, solid_rect in colliders:
            if (
                feet_y <= solid_rect.top() + 8 or
                top_y >= solid_rect.bottom() - 4
            ):
                continue

            if (
                dx > 0 and
                curr_right <= solid_rect.left() + 6 and
                step_right >= solid_rect.left()
            ):
                side = "left"
                aligned_x = float(solid_rect.left() - hitbox.x() - hitbox.width())
                adjusted_x = aligned_x - 1.0
                block_facing_left = True
                if best_hit is None or adjusted_x < best_hit[1]:
                    best_hit = (aligned_x, adjusted_x, side, block_facing_left, other, solid_rect)
            elif (
                dx < 0 and
                curr_left >= solid_rect.right() - 6 and
                step_left <= solid_rect.right()
            ):
                side = "right"
                aligned_x = float(solid_rect.right() - hitbox.x())
                adjusted_x = aligned_x + 1.0
                block_facing_left = False
                if best_hit is None or adjusted_x > best_hit[1]:
                    best_hit = (aligned_x, adjusted_x, side, block_facing_left, other, solid_rect)

    if best_hit is None:
        return step_x, False

    aligned_x, adjusted_x, side, block_facing_left, hit_other, hit_rect = best_hit
    other_allow_climb: bool = (
        False
        if hit_other is None
        else (
            hit_other.mod_manager.allow_wall_climb
            if hit_other.mod_manager is not None
            else True
        )
    )
    if (
        can_climb and
        other_allow_climb and
        hit_other is not None and
        entity.physics_sys is not None
    ):
        entity.physics_sys.start_climb(
            hit_rect, side=side, solid_target=hit_other
        )
        return aligned_x, True

    if turn_on_block:
        entity.facing_left = block_facing_left
        entity._clear_target_pos()
        entity.sprite_rotation = 0.0
        if entity.anim_sys is not None:
            entity.anim_sys.set_state(EntityState.IDLE)
    return adjusted_x, True


def check_solid_ceiling_collision(entity: BaseEntity, new_y: float) -> tuple[float, bool]:
    """
    Checks if an upward moving entity hits the bottom of a solid-collision object or
    sandbox solid terrain. Returns `(adjusted_new_y, did_collide)`.
    """
    if entity.velocity_y >= 0 or entity.world is None:
        return new_y, False

    bounds: QRect = get_compound_body_bounds(entity)
    top_curr: float = entity.y() + bounds.y()
    top_next: float = top_curr + entity.velocity_y
    sweep_rect = QRect(
        int(round(entity.x() + bounds.x())) - 4,
        int(round(min(top_curr, top_next))) - 8,
        bounds.width() + 8,
        max(1, int(round(abs(entity.velocity_y)))) + bounds.height() + 16,
    )
    colliders: list[SolidCollider] = get_solid_colliders(
        entity, query_rect=sweep_rect
    )
    if not colliders:
        return new_y, False

    best_y: Optional[float] = None
    for hitbox in get_body_hitboxes_local(entity):
        entity_top: float = entity.y() + hitbox.y()
        entity_left: float = entity.x() + hitbox.x()
        entity_right: float = entity_left + hitbox.width()

        for _, solid_rect in colliders:
            if (
                entity_right <= solid_rect.left() + 4 or
                entity_left >= solid_rect.right() - 4
            ):
                continue

            solid_bottom: float = float(solid_rect.bottom())
            if (
                solid_bottom - 6 <= entity_top and
                (entity_top + entity.velocity_y) <= solid_bottom
            ):
                cand_y: float = solid_bottom - hitbox.y()
                if best_y is None or cand_y > best_y:
                    best_y = cand_y

    if best_y is not None:
        return best_y, True
    return new_y, False


def resolve_solid_vertical_collisions(
    entity: BaseEntity,
    curr_y: float,
    step_y: float,
    dy: float,
    step_x: Optional[float] = None,
    *,
    stop_on_block: bool = True,
) -> tuple[float, bool]:
    """
    Checks vertical movement against solid-collision objects and sandbox solid terrain
    (used for flying entities). Returns `(adjusted_step_y, did_collide)`.
    """
    if dy == 0 or entity.world is None:
        return step_y, False

    ref_x: float = step_x if step_x is not None else entity.x()
    bounds: QRect = get_compound_body_bounds(entity)
    min_y: float = min(curr_y, step_y) + bounds.y() - 8.0
    max_y: float = max(curr_y, step_y) + bounds.y() + bounds.height() + 8.0
    sweep_rect = QRect(
        int(round(ref_x + bounds.x())) - 4,
        int(round(min_y)),
        bounds.width() + 8,
        max(1, int(round(max_y - min_y))),
    )
    colliders: list[SolidCollider] = get_solid_colliders(
        entity, query_rect=sweep_rect
    )
    if not colliders:
        return step_y, False

    best_y: Optional[float] = None
    for hitbox in get_body_hitboxes_local(entity):
        curr_top: float = curr_y + hitbox.y()
        curr_bottom: float = curr_top + hitbox.height()
        left_x: float = ref_x + hitbox.x()
        right_x: float = left_x + hitbox.width()
        step_top: float = step_y + hitbox.y()
        step_bottom: float = step_top + hitbox.height()

        for _, solid_rect in colliders:
            if (
                right_x <= solid_rect.left() + 4 or
                left_x >= solid_rect.right() - 4
            ):
                continue

            if (
                dy > 0 and
                curr_bottom <= solid_rect.top() + 6 and
                step_bottom >= solid_rect.top()
            ):
                cand_y: float = float(
                    solid_rect.top() - hitbox.y() - hitbox.height()
                ) - 1.0
                if best_y is None or cand_y < best_y:
                    best_y = cand_y
            elif (
                dy < 0 and
                curr_top >= solid_rect.bottom() - 6 and
                step_top <= solid_rect.bottom()
            ):
                cand_y = float(solid_rect.bottom() - hitbox.y()) + 1.0
                if best_y is None or cand_y > best_y:
                    best_y = cand_y

    if best_y is None:
        return step_y, False
    if stop_on_block:
        entity._clear_target_pos()
        entity.sprite_rotation = 0.0
        if entity.anim_sys is not None:
            entity.anim_sys.set_state(EntityState.IDLE)
    return best_y, True


def _depenetrate_from_sandbox_rect(
    entity: BaseEntity, hitbox: QRect, solid_rect: QRect
) -> None:
    hitbox_bottom_offset: int = hitbox.y() + hitbox.height()
    entity_left: float = entity.x() + hitbox.x()
    entity_right: float = entity_left + hitbox.width()
    entity_top: float = entity.y() + hitbox.y()
    entity_bottom: float = entity.y() + hitbox_bottom_offset

    push_up: float = entity_bottom - float(solid_rect.top())
    if push_up <= 14.0:
        entity.setPos(entity.x(), float(solid_rect.top() - hitbox_bottom_offset))
        entity.velocity_y = 0.0
        return

    push_down: float = float(solid_rect.bottom()) - entity_top
    push_left: float = entity_right - float(solid_rect.left())
    push_right: float = float(solid_rect.right()) - entity_left
    min_push: float = min(push_up, push_down, push_left, push_right)

    new_x: float = entity.x()
    new_y: float = entity.y()
    if min_push == push_up:
        new_y = float(solid_rect.top() - hitbox_bottom_offset)
        entity.velocity_y = 0.0
    elif min_push == push_down:
        new_y = float(solid_rect.bottom() - hitbox.y())
        if entity.velocity_y < 0.0:
            entity.velocity_y = 0.0
    elif min_push == push_left:
        new_x = float(solid_rect.left() - hitbox.x() - hitbox.width() - 1)
    else:
        new_x = float(solid_rect.right() - hitbox.x() + 1)

    x_range: Optional[tuple[float, float]] = get_world_horizontal_range(entity)
    if x_range is not None:
        new_x = max(x_range[0], min(new_x, x_range[1]))
    if entity.world is not None:
        scene_rect = entity.world.scene.sceneRect()
        min_y: float = float(scene_rect.top() - hitbox.y())
        max_y: float = float(scene_rect.bottom() - hitbox_bottom_offset)
        new_y = max(min_y, min(new_y, max_y))
    entity.setPos(new_x, new_y)


def resolve_solid_depenetration(entity: BaseEntity) -> bool:
    """
    Pushes a non-solid entity out of any solid-collision object or sandbox solid
    terrain it overlaps. Returns True if depenetration occurred.
    """
    if (
        entity.world is None or
        entity.mod_manager is None or
        entity.mod_manager.solid_collision or
        (
            entity.physics_sys is not None and
            entity.physics_sys.is_climbing
        ) or
        entity.is_dragged or
        getattr(entity, "is_dead", False)
    ):
        return False

    bounds: QRect = get_compound_body_bounds(entity)
    query_rect = QRect(
        int(round(entity.x() + bounds.x())) - 4,
        int(round(entity.y() + bounds.y())) - 4,
        bounds.width() + 8,
        bounds.height() + 8,
    )
    colliders: list[SolidCollider] = get_solid_colliders(
        entity, query_rect=query_rect
    )
    if not colliders:
        return False

    for hitbox in get_body_hitboxes_local(entity):
        hitbox_bottom_offset: int = hitbox.y() + hitbox.height()
        entity_left: float = entity.x() + hitbox.x()
        entity_right: float = entity_left + hitbox.width()
        entity_top: float = entity.y() + hitbox.y()
        entity_bottom: float = entity.y() + hitbox_bottom_offset

        for other, solid_rect in colliders:
            if (
                entity_right <= solid_rect.left() + 4 or
                entity_left >= solid_rect.right() - 4
            ):
                continue
            if (
                entity_bottom <= solid_rect.top() + 6 or
                entity_top >= solid_rect.bottom() - 4
            ):
                continue

            if other is None:
                _depenetrate_from_sandbox_rect(entity, hitbox, solid_rect)
                return True

            if entity_top < solid_rect.top() + 24:
                new_y: float = float(solid_rect.top() - hitbox_bottom_offset)
                entity.setPos(entity.x(), new_y)
                entity.velocity_y = 0.0
                return True

            dist_left: float = abs(entity_right - solid_rect.left())
            dist_right: float = abs(solid_rect.right() - entity_left)
            if dist_left < dist_right:
                eject_x: float = float(solid_rect.left() - hitbox.x() - hitbox.width() - 2)
            else:
                eject_x = float(solid_rect.right() - hitbox.x() + 2)

            x_range: Optional[tuple[float, float]] = get_world_horizontal_range(entity)
            if x_range is not None:
                min_x, max_x = x_range
                eject_x = max(min_x, min(eject_x, max_x))

            entity.setPos(eject_x, entity.y())
            return True

    return False
