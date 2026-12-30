from __future__ import annotations

from typing import TYPE_CHECKING, Optional, cast

from PySide6.QtCore import QPointF, QRect, QRectF

from .base_mixin import BaseEntityMixin
from ..physics.helpers import get_effective_hitbox
from ..physics.hitbox_geometry import (
    EllipseParams, HitboxShape, hitbox_shapes_intersect,
)
from ...api import (
    BaseEntityBehavior,
    BaseItemBehavior,
    BaseStructureBehavior,
    Rect2D,
)
from ...constants import HitboxShapeKind, HitboxType

if TYPE_CHECKING:
    from PySide6.QtGui import QPolygonF
    from ..base_entity import BaseEntity
    from ...api import BaseBehavior, IBaseEntity, IEntity, IItem, IStructure
    from ...mod_manager import ModManager
    from ...world import WorldOverlay


def _is_valid_rect(rect: QRect) -> bool:
    return rect.width() > 0 and rect.height() > 0


class EntityHitboxMixin(BaseEntityMixin):
    """Encapsulates hitbox queries, tag intersection checks, and collision dispatch."""

    mod_manager: Optional[ModManager]
    world: Optional[WorldOverlay]
    is_paused: bool
    is_dragged: bool
    current_hitbox: QRect
    current_hitbox_shape: HitboxShapeKind
    current_hitbox_poly: Optional[QPolygonF]
    current_hitbox_ellipse: Optional[EllipseParams]
    current_attack_hitbox: QRect
    current_attack_hitbox_poly: Optional[QPolygonF]
    current_extra_hitboxes: list[tuple[str, QRect]]
    current_extra_hitbox_polys: list[Optional[QPolygonF]]
    current_extra_hitbox_shapes: list[HitboxShapeKind]
    current_extra_hitbox_ellipses: list[Optional[EllipseParams]]
    _suppressed_default_collisions: set[int]
    _setup_hitboxes_done: bool = False

    def _setup_hitboxes(self) -> None:
        self.current_hitbox = QRect()
        self.current_hitbox_shape = HitboxShapeKind.RECT
        self.current_hitbox_poly = None
        self.current_hitbox_ellipse = None
        self.current_attack_hitbox = QRect()
        self.current_attack_hitbox_poly = None
        self.current_extra_hitboxes = []
        self.current_extra_hitbox_polys = []
        self.current_extra_hitbox_shapes = []
        self.current_extra_hitbox_ellipses = []
        self._suppressed_default_collisions = set()
        self._setup_hitboxes_done = True

    def get_world_hitbox(self) -> QRectF:
        """
        Returns the entity's primary effective physics hitbox in world scene coordinates.
        """
        entity: BaseEntity = self._entity()
        return QRectF(get_effective_hitbox(entity)).translated(entity.pos())

    def get_body_hitboxes(self, *, world: bool = True) -> list[QRectF]:
        """
        Returns the primary hitbox plus any extra 'body' hitboxes as a compound shape.
        """
        entity: BaseEntity = self._entity()
        pos: QPointF = entity.pos()
        rects: list[QRectF] = [QRectF(get_effective_hitbox(entity))]
        for tag, rect in self.current_extra_hitboxes:
            if tag == HitboxType.BODY and _is_valid_rect(rect):
                rects.append(QRectF(rect))
        return [r.translated(pos) for r in rects] if world else rects

    def get_attack_hitboxes(self, *, world: bool = True) -> list[QRectF]:
        """Returns the primary attack hitbox plus any extra 'attack' hitboxes."""
        entity: BaseEntity = self._entity()
        pos: QPointF = entity.pos()
        rects: list[QRectF] = []
        if _is_valid_rect(self.current_attack_hitbox):
            rects.append(QRectF(self.current_attack_hitbox))
        for tag, rect in self.current_extra_hitboxes:
            if tag == HitboxType.ATTACK and _is_valid_rect(rect):
                rects.append(QRectF(rect))
        return [r.translated(pos) for r in rects] if world else rects

    @staticmethod
    def _translate_shape(
        rect: QRectF,
        poly: Optional[QPolygonF],
        ellipse: Optional[EllipseParams],
        pos: QPointF,
        world: bool,
    ) -> HitboxShape:
        if not world:
            return (rect, poly, ellipse)
        translated_ellipse: Optional[EllipseParams] = (
            (
                ellipse[0] + pos.x(),
                ellipse[1] + pos.y(),
                ellipse[2],
                ellipse[3],
                ellipse[4],
            )
            if ellipse is not None
            else None
        )
        return (
            rect.translated(pos),
            poly.translated(pos) if poly is not None else None,
            translated_ellipse,
        )

    def _get_extra_poly(self, index: int) -> Optional[QPolygonF]:
        polys: list[Optional[QPolygonF]] = self.current_extra_hitbox_polys
        return polys[index] if index < len(polys) else None

    def _get_extra_ellipse(self, index: int) -> Optional[EllipseParams]:
        ellipses: list[Optional[EllipseParams]] = self.current_extra_hitbox_ellipses
        return ellipses[index] if index < len(ellipses) else None

    def _collect_extra_shapes(
        self,
        *,
        pos: QPointF,
        world: bool,
        tag_filter: Optional[str] = None,
        exclude_builtin: bool = False,
    ) -> list[HitboxShape]:
        shapes: list[HitboxShape] = []
        for idx, (hb_tag, rect) in enumerate(self.current_extra_hitboxes):
            if not _is_valid_rect(rect):
                continue
            if exclude_builtin and hb_tag in (HitboxType.BODY, HitboxType.ATTACK):
                continue
            if tag_filter is not None and hb_tag != tag_filter:
                continue
            shapes.append(
                self._translate_shape(
                    QRectF(rect),
                    self._get_extra_poly(idx),
                    self._get_extra_ellipse(idx),
                    pos,
                    world,
                )
            )
        return shapes

    def get_body_hitbox_shapes(self, *, world: bool = True) -> list[HitboxShape]:
        """
        Returns compound 'body' hitbox shapes
        (AABB + optional rotated OBB polygon or ellipse).
        """
        entity: BaseEntity = self._entity()
        pos: QPointF = entity.pos()
        shapes: list[HitboxShape] = [
            self._translate_shape(
                QRectF(get_effective_hitbox(entity)),
                self.current_hitbox_poly,
                self.current_hitbox_ellipse,
                pos,
                world,
            )
        ]
        shapes.extend(
            self._collect_extra_shapes(
                pos=pos, world=world, tag_filter=HitboxType.BODY
            )
        )
        return shapes

    def get_attack_hitbox_shapes(self, *, world: bool = True) -> list[HitboxShape]:
        """
        Returns compound 'attack' hitbox shapes
        (AABB + optional rotated OBB polygon or ellipse).
        """
        entity: BaseEntity = self._entity()
        pos: QPointF = entity.pos()
        shapes: list[HitboxShape] = []
        if _is_valid_rect(self.current_attack_hitbox):
            shapes.append(
                self._translate_shape(
                    QRectF(self.current_attack_hitbox),
                    self.current_attack_hitbox_poly,
                    None,
                    pos,
                    world,
                )
            )
        shapes.extend(
            self._collect_extra_shapes(
                pos=pos, world=world, tag_filter=HitboxType.ATTACK
            )
        )
        return shapes

    def _get_hitbox_shapes(
        self, tag: Optional[str] = None, *, world: bool = True
    ) -> list[HitboxShape]:
        entity: BaseEntity = self._entity()
        pos: QPointF = entity.pos()
        if tag is None:
            shapes: list[HitboxShape] = self.get_body_hitbox_shapes(world=world)
            shapes.extend(self.get_attack_hitbox_shapes(world=world))
            shapes.extend(
                self._collect_extra_shapes(pos=pos, world=world, exclude_builtin=True)
            )
            return shapes

        norm_tag: str = str(tag).strip().lower()
        if norm_tag == HitboxType.BODY:
            return self.get_body_hitbox_shapes(world=world)
        if norm_tag == HitboxType.ATTACK:
            return self.get_attack_hitbox_shapes(world=world)
        return self._collect_extra_shapes(pos=pos, world=world, tag_filter=norm_tag)

    def _get_hitbox_qrects(
        self, tag: Optional[str] = None, *, world: bool = True
    ) -> list[QRectF]:
        entity: BaseEntity = self._entity()
        pos: QPointF = entity.pos()
        if tag is None:
            rects: list[QRectF] = self.get_body_hitboxes(world=False)
            rects.extend(self.get_attack_hitboxes(world=False))
            for hb_tag, rect in self.current_extra_hitboxes:
                if (
                    hb_tag not in (HitboxType.BODY, HitboxType.ATTACK)
                    and _is_valid_rect(rect)
                ):
                    rects.append(QRectF(rect))
            return [r.translated(pos) for r in rects] if world else rects

        norm_tag: str = str(tag).strip().lower()
        if norm_tag == HitboxType.BODY:
            return self.get_body_hitboxes(world=world)
        if norm_tag == HitboxType.ATTACK:
            return self.get_attack_hitboxes(world=world)

        matched: list[QRectF] = [
            QRectF(rect)
            for hb_tag, rect in self.current_extra_hitboxes
            if hb_tag == norm_tag and _is_valid_rect(rect)
        ]
        return [r.translated(pos) for r in matched] if world else matched

    def get_hitboxes(
        self, tag: Optional[str] = None, *, world: bool = True
    ) -> list[Rect2D]:
        """
        Returns hitboxes matching `tag` ('body', 'attack', or any custom tag),
        or all hitboxes when `tag` is None.
        """
        return [
            Rect2D(r.x(), r.y(), r.width(), r.height())
            for r in self._get_hitbox_qrects(tag, world=world)
        ]

    def get_hitbox_tags(self) -> set[str]:
        """Returns all active hitbox tags on this entity."""
        tags: set[str] = {HitboxType.BODY.value}
        if _is_valid_rect(self.current_attack_hitbox):
            tags.add(HitboxType.ATTACK.value)
        for hb_tag, rect in self.current_extra_hitboxes:
            if _is_valid_rect(rect):
                tags.add(hb_tag)
        return tags

    def check_hitbox_collision(
        self,
        other: BaseEntity,
        *,
        my_tag: Optional[str] = HitboxType.BODY,
        other_tag: Optional[str] = HitboxType.BODY,
    ) -> bool:
        """Checks whether any hitbox of `my_tag` overlaps any hitbox of `other_tag`
        on `other`.
        """
        my_shapes: list[HitboxShape] = self._get_hitbox_shapes(my_tag, world=True)
        other_shapes: list[HitboxShape] = other._get_hitbox_shapes(other_tag, world=True)
        if not my_shapes or not other_shapes:
            return False
        return hitbox_shapes_intersect(my_shapes, other_shapes)

    def get_colliding_hitbox_tags(self, other: BaseEntity) -> list[tuple[str, str]]:
        """Returns deduplicated `(my_tag, other_tag)` pairs that currently overlap."""
        my_tags: set[str] = self.get_hitbox_tags()
        other_tags: set[str] = other.get_hitbox_tags()
        pairs: list[tuple[str, str]] = []
        for my_t in sorted(my_tags):
            my_shapes: list[HitboxShape] = self._get_hitbox_shapes(my_t, world=True)
            if not my_shapes:
                continue
            for other_t in sorted(other_tags):
                other_shapes: list[HitboxShape] = other._get_hitbox_shapes(
                    other_t, world=True
                )
                if other_shapes and hitbox_shapes_intersect(my_shapes, other_shapes):
                    pairs.append((my_t, other_t))
        return pairs

    def _can_collide(self) -> bool:
        return not self.is_paused and not self.is_dragged
    
    def _ignores_collision_with(self, other: BaseEntity) -> bool:
        """Override this method."""
        return False

    def _should_collide_with(self, other: BaseEntity) -> bool:
        entity: BaseEntity = self._entity()
        return (
            other is not entity and
            other._can_collide() and
            not self._ignores_collision_with(other) and
            not other._ignores_collision_with(entity)
        )

    def _on_collision(self, other: BaseEntity) -> bool:
        entity: BaseEntity = self._entity()
        behavior: Optional[BaseBehavior] = entity.behavior
        if behavior is None:
            return False
        try:
            other_api: IBaseEntity = cast("IBaseEntity", other)
            if isinstance(behavior, BaseEntityBehavior):
                return bool(behavior.on_collision(cast("IEntity", entity), other_api))
            if isinstance(behavior, BaseStructureBehavior):
                return bool(behavior.on_collision(cast("IStructure", entity), other_api))
            if isinstance(behavior, BaseItemBehavior):
                return bool(behavior.on_collision(cast("IItem", entity), other_api))
        except Exception as e:
            print(f"Custom Behavior on_collision Error: {e}")
        return False
    
    def _handle_default_collision(self, other: BaseEntity) -> bool:
        """Override this method."""
        return False

    def _compute_union_aabb_world(self) -> tuple[float, float, float, float]:
        """Fast pure-float union AABB `(x0, y0, x1, y1)` for broad-phase culling."""
        entity: BaseEntity = self._entity()
        ox: float = entity.x()
        oy: float = entity.y()
        hb: QRect = get_effective_hitbox(entity)
        min_x: float = ox + hb.x()
        min_y: float = oy + hb.y()
        max_x: float = min_x + hb.width()
        max_y: float = min_y + hb.height()

        atk: QRect = self.current_attack_hitbox
        if atk.width() > 0 and atk.height() > 0:
            ax0: float = ox + atk.x()
            ay0: float = oy + atk.y()
            ax1: float = ax0 + atk.width()
            ay1: float = ay0 + atk.height()
            if ax0 < min_x:
                min_x = ax0
            if ay0 < min_y:
                min_y = ay0
            if ax1 > max_x:
                max_x = ax1
            if ay1 > max_y:
                max_y = ay1

        for _, ex in self.current_extra_hitboxes:
            if ex.width() > 0 and ex.height() > 0:
                ex0: float = ox + ex.x()
                ey0: float = oy + ex.y()
                ex1: float = ex0 + ex.width()
                ey1: float = ey0 + ex.height()
                if ex0 < min_x:
                    min_x = ex0
                if ey0 < min_y:
                    min_y = ey0
                if ex1 > max_x:
                    max_x = ex1
                if ey1 > max_y:
                    max_y = ey1

        return (min_x, min_y, max_x, max_y)

    @staticmethod
    def _single_behavior_overrides_collision(behavior: BaseBehavior) -> bool:
        b_dict = getattr(behavior, "__dict__", None)
        if b_dict and "on_collision" in b_dict and callable(b_dict["on_collision"]):
            return True
        cls_method = type(behavior).on_collision
        return cls_method not in (
            None,
            BaseEntityBehavior.on_collision,
            BaseItemBehavior.on_collision,
            BaseStructureBehavior.on_collision,
        )

    def _has_active_collision_handler(self) -> bool:
        entity: BaseEntity = self._entity()
        if (
            type(entity)._handle_default_collision
            is not EntityHitboxMixin._handle_default_collision
        ):
            return True
        behavior: Optional[BaseBehavior] = entity.behavior
        if behavior is None:
            return False
        children = getattr(behavior, "behaviors", None)
        if isinstance(children, list):
            return any(
                self._single_behavior_overrides_collision(child) for child in children
            )
        return self._single_behavior_overrides_collision(behavior)

    def _check_collisions(self) -> None:
        self._suppressed_default_collisions.clear()
        if self.world is None or not self._can_collide():
            return
        if not self._has_active_collision_handler():
            return
        entity: BaseEntity = self._entity()
        candidates: list[BaseEntity] = (
            self.world._frame_all_objects
            if self.world._frame_all_objects is not None
            else [
                *self.world.active_entities,
                *self.world.active_items,
                *self.world.active_structures,
            ]
        )
        my_x0, my_y0, my_x1, my_y1 = self._compute_union_aabb_world()
        my_all_shapes: Optional[list[HitboxShape]] = None
        my_body_shapes: Optional[list[HitboxShape]] = None

        for other in candidates:
            if not self._should_collide_with(other):
                continue
            ox0, oy0, ox1, oy1 = other._compute_union_aabb_world()
            if my_x0 >= ox1 or my_x1 <= ox0 or my_y0 >= oy1 or my_y1 <= oy0:
                continue
            if my_all_shapes is None:
                my_all_shapes = self._get_hitbox_shapes(None, world=True)
            other_all_shapes: list[HitboxShape] = other._get_hitbox_shapes(
                None, world=True
            )
            if not hitbox_shapes_intersect(my_all_shapes, other_all_shapes):
                continue
            handled: bool = self._on_collision(other)
            if self.world is None:
                return
            if handled:
                self._suppressed_default_collisions.add(id(other))
                continue
            if id(entity) in other._suppressed_default_collisions:
                continue
            if my_body_shapes is None:
                my_body_shapes = self.get_body_hitbox_shapes(world=True)
            other_body_shapes: list[HitboxShape] = other.get_body_hitbox_shapes(
                world=True
            )
            if (
                hitbox_shapes_intersect(my_body_shapes, other_body_shapes) and
                self._handle_default_collision(other)
            ):
                break
