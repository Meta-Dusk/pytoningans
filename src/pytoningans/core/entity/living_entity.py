from __future__ import annotations

from typing import TYPE_CHECKING, Callable, Optional

from ..api import Pos2D
from ..constants import BehaviorType, EntityState, EntityType
from ..entity import AISystem, BaseEntity, SpeechBubble
from ..entity.indicators import HealthBarItem
from ..entity.mixins import (
    LivingCombatMixin,
    LivingCursorMixin,
    LivingDialogueMixin,
    LivingNavigationMixin,
)

if TYPE_CHECKING:
    from PySide6.QtCore import QPointF, QVariantAnimation
    from PySide6.QtWidgets import QGraphicsSceneContextMenuEvent

    from ..entity import BaseItem
    from ..entity_manager import EntityManager
    from ..mod_manager import ModManager
    from ..world import WorldOverlay


class Entity(
    LivingNavigationMixin,
    LivingCombatMixin,
    LivingDialogueMixin,
    LivingCursorMixin,
    BaseEntity,
):
    """Living entities with AI, health, dialogue, and combat."""

    _is_living_entity: bool = True

    def __init__(
        self,
        start_x: float,
        start_y: float,
        mod_manager: ModManager,
        world: WorldOverlay,
        entity_manager: EntityManager,
    ) -> None:
        super().__init__(start_x, start_y, mod_manager, world)
        self._setup_cursor()
        self.entity_manager = entity_manager

        self.is_dead: bool = False
        self.current_health: int = mod_manager.max_health
        self.regen_rate: float = mod_manager.regen_rate
        self._regen_accumulator: float = 0.0
        self.damage_tint_time_left: int = 0
        self.revive_time_left: int = 0
        self.held_item: Optional[BaseItem] = None
        self._rot_anim: Optional[QVariantAnimation] = None
        self._ai_disabled: bool = False
        self._speech_locked_animation: Optional[str] = None
        self._target_pos: Optional[Pos2D] = None
        self._seek_target: Optional[BaseEntity | Pos2D] = None
        self._seek_offset: Pos2D = Pos2D()
        self._seek_stop_distance: float = 0.0
        self._seek_follow: bool = True
        self._seek_on_arrived: Optional[Callable[[], None]] = None

        self.ai_sys: Optional[AISystem] = AISystem(self)
        self.bubble: Optional[SpeechBubble] = None
        self.health_bar: Optional[HealthBarItem] = HealthBarItem(self)

        if self.anim_sys is not None:
            self.anim_sys.attack_frame_hit.connect(self.ai_sys.process_combat)

    @property
    def entity_type(self) -> EntityType:
        return EntityType.ENTITY

    @property
    def behavior_type(self) -> BehaviorType:
        """Returns this entity's AI combat/targeting disposition."""
        if self.mod_manager is not None:
            return BehaviorType(self.mod_manager.behavior_type)
        return BehaviorType.NEUTRAL

    @behavior_type.setter
    def behavior_type(self, value: BehaviorType) -> None:
        if self.mod_manager is not None:
            self.mod_manager.behavior_type = BehaviorType(value)

    def on_hover_enter(self) -> None:
        super().on_hover_enter()
        if self.health_bar is not None and not self.is_dead:
            self.health_bar.set_hovered(True)

    def on_hover_leave(self) -> None:
        super().on_hover_leave()
        if self.health_bar is not None:
            self.health_bar.set_hovered(False)

    @property
    def is_interactable(self) -> bool:
        return (
            super().is_interactable and
            self.state not in (EntityState.DRAG, EntityState.INTERACT) and
            not self.is_dead
        )

    def _can_collide(self) -> bool:
        return super()._can_collide() and not self.is_dead

    def update_systems(
        self, dt: int, centers: Optional[dict[BaseEntity, QPointF]] = None
    ) -> None:
        if self.is_paused:
            return

        if self.bubble is not None:
            self.bubble.tick(dt)
        if self.health_bar is not None:
            self.health_bar.tick(dt)

        self._tick_health_and_revive(dt)
        self._update_cursor_interaction(dt)

        if self.is_dead:
            super().update_systems(dt, centers)
            return

        if (
            not self.is_force_idle and
            not self._ai_disabled and
            self.locks.ai and
            self.ai_sys is not None
        ):
            self.ai_sys.update(dt)
        super().update_systems(dt, centers)

        if not self.is_force_idle:
            self._on_update(dt)

    def on_moved(self) -> None:
        super().on_moved()
        if self.health_bar is not None and self.health_bar.isVisible():
            self.health_bar.update_position()
        if self.bubble is not None and self.bubble.isVisible():
            self.bubble.update_position()
        if self.held_item is not None:
            self.held_item._update_held_position()

    def on_instance_name_changed(self) -> None:
        super().on_instance_name_changed()
        if self.health_bar is not None:
            self.health_bar.update_position()
            self.health_bar.update()

    def pause_death_animations(self) -> None:
        """Pauses death fade/rotation animations while context menu is open."""
        super().pause_death_animations()
        self._pause_rot_anim()

    def resume_death_animations(self) -> None:
        """Resumes death fade/rotation animations when context menu is dismissed."""
        super().resume_death_animations()
        self._resume_rot_anim()

    def contextMenuEvent(self, event: QGraphicsSceneContextMenuEvent) -> None:
        if not self.is_dead:
            self.sprite_rotation = 0.0
        super().contextMenuEvent(event)

    def destroy(self) -> None:
        if self._is_destroyed or self._in_destroy:
            return
        self._in_destroy = True
        try:
            self._invoke_on_destroy_once()
        finally:
            if self.held_item is not None:
                self.held_item.drop(self)

            self.stop_seeking()
            try:
                self.release_cursor()
                self.follow_cursor(False)
            except Exception:
                pass
            self.is_dragged = False

            if self.health_bar is not None:
                self.health_bar.detach()
                self.health_bar = None

            if self.bubble is not None:
                self.bubble.detach()
                self.bubble = None

            if self._fade_anim is not None:
                self._fade_anim.stop()
                self._fade_anim = None

            if self._rot_anim is not None:
                self._rot_anim.stop()
                self._rot_anim = None

            if self.ai_sys is not None:
                if self.anim_sys is not None:
                    try:
                        self.anim_sys.attack_frame_hit.disconnect(
                            self.ai_sys.process_combat
                        )
                    except Exception:
                        pass
                self.ai_sys.entity = None
                self.ai_sys = None

            if self.entity_manager is not None:
                self.entity_manager.remove_entity(self)

            super().destroy()
            self.entity_manager = None
