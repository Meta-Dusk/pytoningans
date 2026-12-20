from __future__ import annotations

import math, random
from typing import TYPE_CHECKING, Optional, cast, Callable

from PySide6.QtCore import QEasingCurve, QPoint, QPointF, QVariantAnimation

from ..api import BaseEntityBehavior, Pos2D
from ..constants import (
    AnimationMeta, BehaviorType, DeathAnimation, EntityState, EntityType
)
from ..settings import SettingsManager

from ..entity import AISystem, BaseEntity, SpeechBubble
from ..entity.mixins import LivingCursorMixin
from ..entity.indicators import HealthBarItem
from ..entity.physics.helpers import get_compound_body_bounds, get_effective_hitbox
from ..entity.physics.window_collision import find_candidate_platforms

if TYPE_CHECKING:
    from PySide6.QtCore import QRect
    from PySide6.QtWidgets import QGraphicsSceneContextMenuEvent
    from ..entity_manager import EntityManager
    from ..entity import BaseItem
    from ..mod_manager import ModManager
    from ..world import WorldOverlay
    from ..api import BaseBehavior, IBaseEntity, IEntity


# TODO: Refactor Entity class to be more modular or have mixins
class Entity(LivingCursorMixin, BaseEntity):
    """Living entities with AI, health, dialogue, and combat."""

    _is_living_entity: bool = True
    def __init__(
        self, start_x: float, start_y: float,
        mod_manager: ModManager, world: WorldOverlay, entity_manager: EntityManager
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

    @property
    def target_pos(self) -> Optional[Pos2D]:
        """Destination point the entity is currently moving towards, or None."""
        return self._target_pos

    @target_pos.setter
    def target_pos(self, pos: Optional[Pos2D | QPointF | QPoint]) -> None:
        if pos is None:
            self._target_pos = None
        elif isinstance(pos, Pos2D):
            self._target_pos = Pos2D(float(pos.x), float(pos.y))
        elif isinstance(pos, (QPointF, QPoint)):
            self._target_pos = Pos2D(float(pos.x()), float(pos.y()))
        else:
            self._target_pos = None

    def _clear_target_pos(self) -> None:
        self._target_pos = None
        self._seek_target = None
        self._seek_on_arrived = None

    def _on_movement_arrived(self) -> None:
        cb: Optional[Callable[[], None]] = self._seek_on_arrived
        self._target_pos = None
        self._seek_target = None
        self._seek_on_arrived = None
        if cb is not None:
            try:
                cb()
            except Exception as e:
                print(f"Seek on_arrived Callback Error: {e}")

    @property
    def is_seeking(self) -> bool:
        """Returns True if the entity is actively seeking a target."""
        return self._seek_target is not None

    @property
    def ai_override(self) -> bool:
        """When True, suppresses default desktop wandering/idling, environment
        dialogue, and socializing.
        """
        return self.ai_sys.override_default_ai if self.ai_sys is not None else False

    @ai_override.setter
    def ai_override(self, enabled: bool) -> None:
        if self.ai_sys is not None:
            self.ai_sys.override_default_ai = bool(enabled)

    @property
    def ai_decision_interval_ms(self) -> int:
        """Milliseconds between `on_decision_tick` and seeking evaluations
        (default 2500, min 100).
        """
        return self.ai_sys.decision_interval_ms if self.ai_sys is not None else 2500

    @ai_decision_interval_ms.setter
    def ai_decision_interval_ms(self, interval_ms: int) -> None:
        if self.ai_sys is None:
            return
        clamped: int = max(100, int(interval_ms))
        self.ai_sys.decision_interval_ms = clamped
        if self.ai_sys.decision_accumulator > clamped:
            self.ai_sys.decision_accumulator = clamped

    def seek(
        self,
        target: IBaseEntity | BaseEntity | Pos2D,
        *,
        offset: Optional[Pos2D] = None,
        stop_distance: float = 0.0,
        follow: bool = True,
        on_arrived: Optional[Callable[[], None]] = None,
    ) -> None:
        """Pathfinds toward an entity or world point, aligning effective body hitbox
        centers.
        """
        from .ai.item_seeking import compute_seek_destination

        self._seek_target = cast("BaseEntity | Pos2D", target)
        self._seek_offset = (
            Pos2D(float(offset.x), float(offset.y)) if offset is not None else Pos2D()
        )
        self._seek_stop_distance = max(0.0, float(stop_distance))
        self._seek_follow = bool(follow)
        self._seek_on_arrived = on_arrived

        dest: Pos2D = compute_seek_destination(
            self, self._seek_target, offset=self._seek_offset
        )
        can_fly: bool = self.mod_manager is not None and self.mod_manager.can_fly
        remaining: float = (
            math.hypot(dest.x - self.x(), dest.y - self.y())
            if can_fly
            else abs(dest.x - self.x())
        )
        threshold: float = max(self._seek_stop_distance, 5.0)
        if remaining <= threshold:
            self._finish_seek(dest)
            return

        self._target_pos = dest
        if (
            self.anim_sys is not None and
            not self.is_dead and
            not self.is_dragged and
            not self.is_climbing and
            self.state not in (
                EntityState.FALLING, EntityState.JUMPING,
                EntityState.ATTACK, EntityState.DYING
            )
        ):
            self.anim_sys.set_state(EntityState.MOVING)

    def stop_seeking(self) -> None:
        """Cancels any active seek target and clears `target_pos`."""
        self._seek_target = None
        self._seek_on_arrived = None
        self._target_pos = None

    def _finish_seek(self, dest: Pos2D) -> None:
        cb: Optional[Callable[[], None]] = self._seek_on_arrived
        stop_dist: float = self._seek_stop_distance
        target_ref: Optional[BaseEntity | Pos2D] = self._seek_target
        self._seek_target = None
        self._seek_on_arrived = None
        self._target_pos = None

        if stop_dist <= 0.0:
            self.setPos(dest.x, dest.y)
        if target_ref is not None:
            my_bounds = get_compound_body_bounds(self)
            my_cx: float = self.x() + my_bounds.x() + my_bounds.width() / 2.0
            if isinstance(target_ref, Pos2D):
                goal_cx: float = float(target_ref.x) + self._seek_offset.x
            else:
                t_bounds = get_compound_body_bounds(target_ref)
                goal_cx = (
                    target_ref.x() + t_bounds.x() +
                    t_bounds.width() / 2.0 + self._seek_offset.x
                )
            if abs(goal_cx - my_cx) > 1.0:
                self.facing_left = goal_cx < my_cx

        if self.anim_sys is not None and self.state == EntityState.MOVING:
            self.anim_sys.set_state(EntityState.IDLE)

        if cb is not None:
            try:
                cb()
            except Exception as e:
                print(f"Seek on_arrived Callback Error: {e}")

    def update_seeking(self) -> None:
        """
        Refreshes active seek destination (for moving targets) and handles arrival.
        """
        target: Optional[BaseEntity | Pos2D] = self._seek_target
        if target is None:
            return
        if self.is_dead or self.is_dragged or self.is_climbing:
            return

        if not isinstance(target, Pos2D):
            if (
                target._is_destroyed or
                target.scene() is None or
                getattr(target, "is_dead", False) or
                getattr(target, "is_held", False) or
                target.world is not self.world
            ):
                self.stop_seeking()
                if self.anim_sys is not None and self.state == EntityState.MOVING:
                    self.anim_sys.set_state(EntityState.IDLE)
                return

        from .ai.item_seeking import compute_seek_destination

        dest: Pos2D = compute_seek_destination(self, target, offset=self._seek_offset)
        if self._seek_follow or self._target_pos is None:
            self._target_pos = dest

        can_fly: bool = self.mod_manager is not None and self.mod_manager.can_fly
        remaining: float = (
            math.hypot(dest.x - self.x(), dest.y - self.y())
            if can_fly
            else abs(dest.x - self.x())
        )
        threshold: float = max(self._seek_stop_distance, 5.0)
        if remaining <= threshold:
            self._finish_seek(dest)
        elif (
            self.anim_sys is not None and
            self.state == EntityState.IDLE and
            self._target_pos is not None
        ):
            self.anim_sys.set_state(EntityState.MOVING)

    def get_nearby_entities(
        self,
        radius: Optional[float] = None,
        *,
        include_items: bool = False,
        include_structures: bool = False,
    ) -> list[IBaseEntity]:
        """
        Returns active objects within `radius` (defaults to `attack_range`),
        sorted nearest-first.
        """
        if self.world is None:
            return []
        max_dist: float = (
            float(radius)
            if radius is not None
            else float(
                self.mod_manager.attack_range
                if self.mod_manager is not None else 50.0
            )
        )
        if max_dist <= 0.0:
            return []

        my_bounds = get_compound_body_bounds(self)
        my_cx: float = self.x() + my_bounds.x() + my_bounds.width() / 2.0
        my_cy: float = self.y() + my_bounds.y() + my_bounds.height() / 2.0

        candidates: list[BaseEntity] = list(self.world.active_entities)
        if include_items:
            candidates.extend(self.world.active_items)
        if include_structures:
            candidates.extend(self.world.active_structures)

        matches: list[tuple[float, IBaseEntity]] = []
        for other in candidates:
            if other is self or other._is_destroyed:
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

    def on_hover_enter(self) -> None:
        super().on_hover_enter()
        if self.health_bar is not None and not self.is_dead:
            self.health_bar.set_hovered(True)

    def on_hover_leave(self) -> None:
        super().on_hover_leave()
        if self.health_bar is not None:
            self.health_bar.set_hovered(False)

    @property
    def is_ai_disabled(self) -> bool:
        """Whether autonomous AI decisions and combat are disabled for this entity."""
        return self._ai_disabled

    @is_ai_disabled.setter
    def is_ai_disabled(self, value: bool) -> None:
        self._ai_disabled = bool(value)
        if not self._ai_disabled: return
        self.vx = 0.0
        if self.mod_manager is not None and self.mod_manager.can_fly:
            self.vy = 0.0
        if self.ai_sys is not None:
            self.ai_sys.retaliate_target = None
            self.ai_sys.retaliate_time_left = 0
            self.ai_sys.attack_time_left = 0
            self.ai_sys.interact_time_left = 0
        if self.anim_sys is not None and not self.is_dead and not self.is_dragged:
            self.anim_sys.set_state(EntityState.IDLE)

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
        if self.is_paused: return

        if self.bubble is not None: self.bubble.tick(dt)
        if self.health_bar is not None: self.health_bar.tick(dt)

        if self.revive_time_left > 0:
            self.revive_time_left -= dt
            if self.revive_time_left <= 0:
                if self.anim_sys is not None: self.anim_sys.set_state(EntityState.IDLE)
                self.locks.ai = True
                self.locks.physics = self.is_physics_enabled
                self._clamp_to_ground()

        if self.damage_tint_time_left > 0 and self.tint_effect is not None:
            self.damage_tint_time_left -= dt
            if self.damage_tint_time_left <= 0:
                self.tint_effect.setEnabled(False)
            else:
                fade_strength: float = 0.7 * (self.damage_tint_time_left / 300.0)
                self.tint_effect.setStrength(fade_strength)

        self._update_cursor_interaction(dt)

        if self.is_dead:
            super().update_systems(dt, centers)
            return

        if self.regen_rate > 0.0:
            max_hp: int = self.mod_manager.max_health if self.mod_manager else 100
            if self.current_health < max_hp:
                self._regen_accumulator += self.regen_rate * (dt / 1000.0)
                if self._regen_accumulator >= 1.0:
                    heal_amt: int = int(self._regen_accumulator)
                    self._regen_accumulator -= heal_amt
                    self.heal(heal_amt)
            else:
                self._regen_accumulator = 0.0

        if (
            not self.is_force_idle and
            not self._ai_disabled and
            self.locks.ai and
            self.ai_sys is not None
        ):
            self.ai_sys.update(dt)
        super().update_systems(dt, centers)

        if not self.is_force_idle:
            return self._on_update(dt)

    def _on_update(self, dt: int) -> None:
        behavior: Optional[BaseBehavior] = self.behavior
        if behavior is None: return
        if not isinstance(behavior, BaseEntityBehavior): return
        try:
            behavior.on_update(cast("IEntity", self), dt)
        except Exception as e:
            print(f"Custom Entity on_update Error: {e}")

    def on_moved(self) -> None:
        super().on_moved()
        if self.health_bar is not None:
            self.health_bar.update_position()
        if self.bubble is not None:
            self.bubble.update_position()
        if self.held_item is not None:
            self.held_item._update_held_position()

    def pick_up(self, item: BaseItem) -> bool:
        """Picks up the specified item if possible."""
        return item.pick_up(self)

    def drop_item(self) -> Optional[BaseItem]:
        """Drops the currently held item onto the ground."""
        if self.held_item is not None:
            item: BaseItem = self.held_item
            item.drop(self)
            return item
        return None

    def use_item(self) -> bool:
        """Uses the currently held item."""
        if self.held_item is not None:
            return self.held_item.use(self)
        return False

    def on_instance_name_changed(self) -> None:
        super().on_instance_name_changed()
        if self.health_bar is not None:
            self.health_bar.update_position()
            self.health_bar.update()

    def take_damage(self, amount: int, attacker: Optional[Entity] = None) -> None:
        if self.is_dead: return
        old_hp: int = self.current_health
        self.current_health = max(0, self.current_health - amount)
        actual_damage: int = old_hp - self.current_health

        self.damage_tint_time_left = 300
        if self.tint_effect is not None:
            self.tint_effect.setEnabled(True)
            self.tint_effect.setStrength(0.85)

        if self.health_bar is not None:
            self.health_bar.on_damage_taken(actual_damage, self.current_health, old_hp)

        if self.bubble is not None and self.bubble.isVisible():
            max_hp: int = self.mod_manager.max_health if self.mod_manager else 100
            ratio: float = min(1.0, max(0.1, actual_damage / max(1, max_hp)))
            amp: float = 3.0 + (ratio * 6.0)
            self.bubble.shake(amplitude=amp, duration_ms=250)

        if self.world is not None and SettingsManager.get().settings.show_damage_numbers:
            head_pos: QPointF = self.pos() + QPointF(self.width() / 2.0, -10.0)
            self.world.spawn_damage_number(actual_damage, head_pos, is_heal=False)

        self._on_damage(amount)

        if self.current_health <= 0:
            self.die()
        elif (
            attacker is not None and
            attacker is not self and
            not attacker.is_dead and
            self.ai_sys is not None and
            self.mod_manager is not None and
            self.mod_manager.behavior_type is BehaviorType.NEUTRAL
        ):
            self.ai_sys.retaliate_target = attacker
            self.ai_sys.retaliate_time_left = 10000
            if self.state == EntityState.INTERACT and self.anim_sys is not None:
                self.ai_sys.interact_time_left = 0
                self.anim_sys.set_state(EntityState.IDLE)

    def heal(self, amount: int) -> None:
        if self.is_dead or amount <= 0: return
        old_hp: int = self.current_health
        max_hp: int = self.mod_manager.max_health if self.mod_manager else 100
        self.current_health = min(max_hp, self.current_health + amount)
        actual_heal: int = self.current_health - old_hp
        if actual_heal <= 0: return

        if self.health_bar:
            self.health_bar.on_heal(actual_heal, self.current_health, old_hp)

        if self.world is not None and SettingsManager.get().settings.show_damage_numbers:
            head_pos: QPointF = self.pos() + QPointF(self.width() / 2.0, -10.0)
            self.world.spawn_damage_number(actual_heal, head_pos, is_heal=True)

    def jump(self) -> None:
        if self.mod_manager is None: return
        if self.is_dead or self.mod_manager.can_fly: return
        if self.velocity_y != 0: return

        self.velocity_y = -self.mod_manager.jump_height
        if self.anim_sys: self.anim_sys.set_state(EntityState.JUMPING)

    def die(self) -> None:
        if self.is_dead or self.mod_manager is None: return
        self.release_cursor()
        self.follow_cursor(False)
        self.current_health = 0
        self._regen_accumulator = 0.0
        self.is_dead = True
        if self.ai_sys is not None:
            self.ai_sys.retaliate_target = None
            self.ai_sys.retaliate_time_left = 0
        
        if self.held_item is not None:
            self.held_item.drop(self)
            
        self.sprite_rotation = 0.0
        if self._speech_locked_animation is not None:
            self._speech_locked_animation = None
            self.unlock_animation()
        if self.anim_sys: self.anim_sys.set_state(EntityState.DYING)
        self.stop_seeking()

        if self.health_bar is not None:
            self.health_bar.on_die()

        # Trigger death dialogue, overriding or interrupting any active speech bubble
        death_lines: list[str] = self.mod_manager.death_dialogue
        if death_lines:
            death_text: str = random.choice(death_lines)
            if self.bubble is not None and self.bubble.isVisible():
                self.bubble.interrupt_with(death_text, duration_ms=3500)
            else:
                self.say(death_text, duration_ms=3500, is_death=True)
        elif self.bubble is not None and self.bubble.isVisible():
            self.bubble.interrupt_with(None)

        death_type: DeathAnimation = self.mod_manager.death_animation
        target_rot: float = 0.0

        match death_type:
            case DeathAnimation.ROTATE_LEFT:
                target_rot = -90.0
            case DeathAnimation.ROTATE_RIGHT:
                target_rot = 90.0
            case DeathAnimation.ROTATE_LEFT_OR_RIGHT:
                target_rot = -90.0 if random.random() > 0.5 else 90.0

        if target_rot != 0.0:
            self._rot_anim = QVariantAnimation(
                self.world if self.world is not None else None
            )
            self._rot_anim.setDuration(600)
            self._rot_anim.setStartValue(self.sprite_rotation)
            self._rot_anim.setEndValue(target_rot)
            self._rot_anim.setEasingCurve(QEasingCurve.Type.OutBounce)

            def _on_rot_change(val: float):
                self.sprite_rotation = val
                if self.anim_sys: self.anim_sys.refresh_frame()

            self._rot_anim.valueChanged.connect(_on_rot_change)
            self._rot_anim.start()

        self._on_die()

        if self.mod_manager.auto_close_on_death:
            fade_duration: int = 3500 if death_lines else 3000
            self.fade_out(duration_ms=fade_duration, destroy_on_complete=True)

    def revive(self) -> None:
        if self.mod_manager is None or not self.is_dead: return

        self.current_health = self.mod_manager.max_health
        self._regen_accumulator = 0.0
        self.is_dead = False
        self.velocity_y = 0.0
        if self.ai_sys is not None:
            self.ai_sys.retaliate_target = None
            self.ai_sys.retaliate_time_left = 0

        if self.health_bar is not None:
            self.health_bar.on_revive()

        if self.bubble is not None:
            self.bubble.reset()
            self.bubble.hide()

        if self._fade_anim is not None:
            self._fade_anim.stop()
            self._fade_anim = None

        if self._rot_anim is not None:
            self._rot_anim.stop()
            self._rot_anim = None

        self.setOpacity(1.0)
        self.sprite_rotation = 0.0

        anim_meta: Optional[AnimationMeta] = self.mod_manager.animations.get(
            EntityState.REVIVING
        )

        if anim_meta is not None:
            total_frames: int = (anim_meta.end_frame - anim_meta.start_frame) + 1
            ms_per_frame: int = 1000 // max(1, anim_meta.fps)

            self.revive_time_left = total_frames * ms_per_frame
            if self.anim_sys: self.anim_sys.set_state(EntityState.REVIVING)

            self.locks.ai = False
            self.locks.physics = False
        else:
            if self.anim_sys: self.anim_sys.set_state(EntityState.IDLE)
        self._clamp_to_ground()
        self._on_revive()

    def _clamp_to_ground(self) -> None:
        """Clamps entity's position above platforms or monitor floor if penetrated."""
        if self.world is not None and self.world.scene is not None:
            ground_y: float = self.world.scene.sceneRect().bottom()
            effective_ground_y, _ = find_candidate_platforms(self, ground_y, 0.0)
            hitbox: QRect = get_effective_hitbox(self)
            hitbox_bottom_offset: int = hitbox.y() + hitbox.height()
            if self.y() + hitbox_bottom_offset > effective_ground_y:
                self.setPos(self.x(), effective_ground_y - hitbox_bottom_offset)

    def say(
        self, text: str, /, duration_ms: int = 4000, is_death: bool = False, *,
        animation: Optional[str] = None,
        on_finished: Optional[Callable[[], None]] = None
    ) -> None:
        """
        Displays a speech bubble with the given text and notifies custom behavior.
        If `animation` is specified, locks that visual animation until speaking finishes.
        """
        if self.is_dead and not is_death: return
        if self._speech_locked_animation is not None:
            prev_locked: str = self._speech_locked_animation
            self._speech_locked_animation = None
            if (
                self.anim_sys is not None and
                self.anim_sys.animation_override == prev_locked
            ):
                self.unlock_animation()

        if animation is not None:
            anim_key: str = str(animation)
            self.lock_animation(anim_key)
            self._speech_locked_animation = anim_key

        def _handle_speech_finished() -> None:
            if self._speech_locked_animation is not None:
                locked_key: str = self._speech_locked_animation
                self._speech_locked_animation = None
                if (
                    self.anim_sys is not None and
                    self.anim_sys.animation_override == locked_key
                ):
                    self.unlock_animation()
            if on_finished is not None:
                on_finished()

        if self.bubble is None:
            self.bubble = SpeechBubble(self, on_finished_speak=_handle_speech_finished)
        else:
            self.bubble._on_finished_speak = _handle_speech_finished

        self.bubble.speak(text, duration_ms)
        try:
            self._on_speak(text)
        except Exception as e:
            print(f"Error when calling 'on_speak()': {e}")

    def force_talk(self) -> None:
        if self.mod_manager is None: return
        if self.is_dead or not self.mod_manager.plain_dialogue: return

        text: str = random.choice(self.mod_manager.plain_dialogue)
        self.say(text, 4000)

        if self.anim_sys: self.anim_sys.set_state(EntityState.IDLE)
        self.target_pos = None

    def pause_death_animations(self) -> None:
        """Pauses death fade/rotation animations while context menu is open."""
        super().pause_death_animations()
        if (
            self._rot_anim is not None and
            self._rot_anim.state() == QVariantAnimation.State.Running
        ):
            self._rot_anim.pause()

    def resume_death_animations(self) -> None:
        """Resumes death fade/rotation animations when context menu is dismissed."""
        super().resume_death_animations()
        if (
            self._rot_anim is not None and
            self._rot_anim.state() == QVariantAnimation.State.Paused
        ):
            self._rot_anim.resume()

    def contextMenuEvent(self, event: QGraphicsSceneContextMenuEvent) -> None:
        if not self.is_dead:
            self.sprite_rotation = 0.0
        super().contextMenuEvent(event)

    def _on_die(self) -> None:
        behavior: Optional[BaseBehavior] = self.behavior
        if not isinstance(behavior, BaseEntityBehavior): return

        entity_api: IEntity = cast("IEntity", self)
        behavior.on_death(entity_api)

    def _on_revive(self) -> None:
        behavior: Optional[BaseBehavior] = self.behavior
        if not isinstance(behavior, BaseEntityBehavior): return

        entity_api: IEntity = cast("IEntity", self)
        behavior.on_revive(entity_api)

    def _on_speak(self, text: str) -> None:
        behavior: Optional[BaseBehavior] = self.behavior
        if not isinstance(behavior, BaseEntityBehavior): return
        try:
            behavior.on_speak(cast("IEntity", self), text)
        except Exception as e:
            print(f"Custom Entity on_speak Error: {e}")

    def _on_damage(self, amount: int) -> None:
        behavior: Optional[BaseBehavior] = self.behavior
        if not isinstance(behavior, BaseEntityBehavior): return
        try:
            behavior.on_damage(cast("IEntity", self), amount)
        except Exception as e:
            print(f"Custom Entity on_damage Error: {e}")

    def _on_flung(self, velocity: Pos2D) -> None:
        behavior: Optional[BaseBehavior] = self.behavior
        if not isinstance(behavior, BaseEntityBehavior): return
        try:
            behavior.on_flung(cast("IEntity", self), velocity)
        except Exception as e:
            print(f"Custom Entity on_flung Error: {e}")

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
