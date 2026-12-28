"""Health, damage, regeneration, death, and revival helpers for living entities."""
from __future__ import annotations

import random
from typing import TYPE_CHECKING, Optional, cast

from PySide6.QtCore import QEasingCurve, QPointF, QVariantAnimation

from ...audio import ModSoundEvent
from ...constants import AnimationMeta, BehaviorType, DeathAnimation, EntityState
from ...settings import SettingsManager
from .base_mixin import BaseEntityMixin

if TYPE_CHECKING:
    from ..living_entity import Entity


class LivingCombatMixin(BaseEntityMixin):
    """Handles damage, healing, regen, death/revive animations, and state."""

    def _living(self) -> Entity:
        return cast("Entity", self)

    def _tick_health_and_revive(self, dt: int) -> None:
        ent: Entity = self._living()
        if ent.revive_time_left > 0:
            ent.revive_time_left -= dt
            if ent.revive_time_left <= 0:
                if ent.anim_sys is not None:
                    ent.anim_sys.set_state(EntityState.IDLE)
                ent.locks.ai = True
                ent.locks.physics = ent.is_physics_enabled
                ent._clamp_to_ground()

        if ent.damage_tint_time_left > 0 and ent.tint_effect is not None:
            ent.damage_tint_time_left -= dt
            if ent.damage_tint_time_left <= 0:
                ent.tint_effect.setEnabled(False)
            else:
                fade_strength: float = 0.7 * (ent.damage_tint_time_left / 300.0)
                ent.tint_effect.setStrength(fade_strength)

        if ent.is_dead or ent.regen_rate <= 0.0:
            return
        max_hp: int = ent.mod_manager.max_health if ent.mod_manager else 100
        if ent.current_health < max_hp:
            ent._regen_accumulator += ent.regen_rate * (dt / 1000.0)
            if ent._regen_accumulator >= 1.0:
                heal_amt: int = int(ent._regen_accumulator)
                ent._regen_accumulator -= heal_amt
                self.heal(heal_amt)
        else:
            ent._regen_accumulator = 0.0

    def take_damage(self, amount: int, attacker: Optional[Entity] = None) -> None:
        ent: Entity = self._living()
        if ent.is_dead:
            return
        old_hp: int = ent.current_health
        ent.current_health = max(0, ent.current_health - amount)
        actual_damage: int = old_hp - ent.current_health

        ent.damage_tint_time_left = 300
        if ent.tint_effect is not None:
            ent.tint_effect.setEnabled(True)
            ent.tint_effect.setStrength(0.85)

        if ent.health_bar is not None:
            ent.health_bar.on_damage_taken(actual_damage, ent.current_health, old_hp)

        if ent.bubble is not None and ent.bubble.isVisible():
            max_hp: int = ent.mod_manager.max_health if ent.mod_manager else 100
            ratio: float = min(1.0, max(0.1, actual_damage / max(1, max_hp)))
            ent.bubble.shake(amplitude=3.0 + (ratio * 6.0), duration_ms=250)

        if ent.world is not None and SettingsManager.get().settings.show_damage_numbers:
            head_pos: QPointF = ent.pos() + QPointF(ent.width() / 2.0, -10.0)
            ent.world.spawn_damage_number(actual_damage, head_pos, is_heal=False)

        ent._on_damage(amount)

        if actual_damage > 0 and ent.current_health > 0:
            ent._play_sound_event(ModSoundEvent.HURT)

        if ent.current_health <= 0:
            self.die()
        elif (
            attacker is not None and
            attacker is not ent and
            not attacker.is_dead and
            ent.ai_sys is not None and
            ent.mod_manager is not None and
            ent.mod_manager.behavior_type is BehaviorType.NEUTRAL
        ):
            ent.ai_sys.retaliate_target = attacker
            ent.ai_sys.retaliate_time_left = 10000
            if ent.state == EntityState.INTERACT and ent.anim_sys is not None:
                ent.ai_sys.interact_time_left = 0
                ent.anim_sys.set_state(EntityState.IDLE)

    def heal(self, amount: int) -> None:
        ent: Entity = self._living()
        if ent.is_dead or amount <= 0:
            return
        old_hp: int = ent.current_health
        max_hp: int = ent.mod_manager.max_health if ent.mod_manager else 100
        ent.current_health = min(max_hp, ent.current_health + amount)
        actual_heal: int = ent.current_health - old_hp
        if actual_heal <= 0:
            return

        if ent.health_bar:
            ent.health_bar.on_heal(actual_heal, ent.current_health, old_hp)

        if ent.world is not None and SettingsManager.get().settings.show_damage_numbers:
            head_pos: QPointF = ent.pos() + QPointF(ent.width() / 2.0, -10.0)
            ent.world.spawn_damage_number(actual_heal, head_pos, is_heal=True)

    def die(self) -> None:
        ent: Entity = self._living()
        if ent.is_dead or ent.mod_manager is None:
            return
        ent.release_cursor()
        ent.follow_cursor(False)
        ent.current_health = 0
        ent._regen_accumulator = 0.0
        ent.is_dead = True
        ent._play_sound_event(ModSoundEvent.DEATH)
        if ent.ai_sys is not None:
            ent.ai_sys.retaliate_target = None
            ent.ai_sys.retaliate_time_left = 0

        if ent.held_item is not None:
            ent.held_item.drop(ent)

        ent.sprite_rotation = 0.0
        if ent._speech_locked_animation is not None:
            ent._speech_locked_animation = None
            ent.unlock_animation()
        if ent.anim_sys:
            ent.anim_sys.set_state(EntityState.DYING)
        ent.stop_seeking()

        if ent.health_bar is not None:
            ent.health_bar.on_die()

        death_lines: list[str] = ent.mod_manager.death_dialogue
        if death_lines:
            death_text: str = random.choice(death_lines)
            if ent.bubble is not None and ent.bubble.isVisible():
                ent.bubble.interrupt_with(death_text, duration_ms=3500)
            else:
                ent.say(death_text, duration_ms=3500, is_death=True)
        elif ent.bubble is not None and ent.bubble.isVisible():
            ent.bubble.interrupt_with(None)

        death_type: DeathAnimation = ent.mod_manager.death_animation
        target_rot: float = 0.0
        match death_type:
            case DeathAnimation.ROTATE_LEFT:
                target_rot = -90.0
            case DeathAnimation.ROTATE_RIGHT:
                target_rot = 90.0
            case DeathAnimation.ROTATE_LEFT_OR_RIGHT:
                target_rot = -90.0 if random.random() > 0.5 else 90.0

        if target_rot != 0.0:
            ent._rot_anim = QVariantAnimation(
                ent.world if ent.world is not None else None
            )
            ent._rot_anim.setDuration(600)
            ent._rot_anim.setStartValue(ent.sprite_rotation)
            ent._rot_anim.setEndValue(target_rot)
            ent._rot_anim.setEasingCurve(QEasingCurve.Type.OutBounce)

            def _on_rot_change(val: float) -> None:
                ent.sprite_rotation = val
                if ent.anim_sys:
                    ent.anim_sys.refresh_frame()

            ent._rot_anim.valueChanged.connect(_on_rot_change)
            ent._rot_anim.start()

        ent._on_die()

        if ent.mod_manager.auto_close_on_death:
            fade_duration: int = 3500 if death_lines else 3000
            ent.fade_out(duration_ms=fade_duration, destroy_on_complete=True)

    def revive(self) -> None:
        ent: Entity = self._living()
        if ent.mod_manager is None or not ent.is_dead:
            return

        ent.current_health = ent.mod_manager.max_health
        ent._regen_accumulator = 0.0
        ent.is_dead = False
        ent._play_sound_event(ModSoundEvent.REVIVE)
        ent.velocity_y = 0.0
        if ent.ai_sys is not None:
            ent.ai_sys.retaliate_target = None
            ent.ai_sys.retaliate_time_left = 0

        if ent.health_bar is not None:
            ent.health_bar.on_revive()
        if ent.bubble is not None:
            ent.bubble.reset()
            ent.bubble.hide()
        if ent._fade_anim is not None:
            ent._fade_anim.stop()
            ent._fade_anim = None
        if ent._rot_anim is not None:
            ent._rot_anim.stop()
            ent._rot_anim = None

        ent.setOpacity(1.0)
        ent.sprite_rotation = 0.0

        anim_meta: Optional[AnimationMeta] = ent.mod_manager.animations.get(
            EntityState.REVIVING
        )
        if anim_meta is not None:
            total_frames: int = (anim_meta.end_frame - anim_meta.start_frame) + 1
            ms_per_frame: int = 1000 // max(1, anim_meta.fps)
            ent.revive_time_left = total_frames * ms_per_frame
            if ent.anim_sys:
                ent.anim_sys.set_state(EntityState.REVIVING)
            ent.locks.ai = False
            ent.locks.physics = False
        elif ent.anim_sys:
            ent.anim_sys.set_state(EntityState.IDLE)

        ent._clamp_to_ground()
        ent._on_revive()

    def _pause_rot_anim(self) -> None:
        ent: Entity = self._living()
        if (
            ent._rot_anim is not None and
            ent._rot_anim.state() == QVariantAnimation.State.Running
        ):
            ent._rot_anim.pause()

    def _resume_rot_anim(self) -> None:
        ent: Entity = self._living()
        if (
            ent._rot_anim is not None and
            ent._rot_anim.state() == QVariantAnimation.State.Paused
        ):
            ent._rot_anim.resume()
