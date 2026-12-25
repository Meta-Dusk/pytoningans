"""Dialogue, held-item interactions, and behavior hook dispatch for living entities."""
from __future__ import annotations

import random
from typing import TYPE_CHECKING, Callable, Optional, cast

from ...api import BaseEntityBehavior, Pos2D
from ...constants import EntityState
from ..speech_bubble import SpeechBubble
from .base_mixin import BaseEntityMixin

if TYPE_CHECKING:
    from ...api import BaseBehavior, IEntity
    from .. import BaseItem
    from ..living_entity import Entity


class LivingDialogueMixin(BaseEntityMixin):
    """Speech bubble control, held-item methods, and BaseEntityBehavior hooks."""

    def _living(self) -> Entity:
        return cast("Entity", self)

    def pick_up(self, item: BaseItem) -> bool:
        """Picks up the specified item if possible."""
        return item.pick_up(self._living())

    def drop_item(self) -> Optional[BaseItem]:
        """Drops the currently held item onto the ground."""
        ent = self._living()
        if ent.held_item is not None:
            item: BaseItem = ent.held_item
            item.drop(ent)
            return item
        return None

    def use_item(self) -> bool:
        """Uses the currently held item."""
        ent = self._living()
        if ent.held_item is not None:
            return ent.held_item.use(ent)
        return False

    def say(
        self,
        text: str,
        /,
        duration_ms: int = 4000,
        is_death: bool = False,
        *,
        animation: Optional[str] = None,
        on_finished: Optional[Callable[[], None]] = None,
    ) -> None:
        """Displays a speech bubble and optionally locks a visual animation."""
        ent = self._living()
        if ent.is_dead and not is_death:
            return
        if ent._speech_locked_animation is not None:
            prev_locked: str = ent._speech_locked_animation
            ent._speech_locked_animation = None
            if (
                ent.anim_sys is not None
                and ent.anim_sys.animation_override == prev_locked
            ):
                ent.unlock_animation()

        if animation is not None:
            anim_key: str = str(animation)
            ent.lock_animation(anim_key)
            ent._speech_locked_animation = anim_key

        def _handle_speech_finished() -> None:
            if ent._speech_locked_animation is not None:
                locked_key: str = ent._speech_locked_animation
                ent._speech_locked_animation = None
                if (
                    ent.anim_sys is not None
                    and ent.anim_sys.animation_override == locked_key
                ):
                    ent.unlock_animation()
            if on_finished is not None:
                on_finished()

        if ent.bubble is None:
            ent.bubble = SpeechBubble(ent, on_finished_speak=_handle_speech_finished)
        else:
            ent.bubble._on_finished_speak = _handle_speech_finished

        ent.bubble.speak(text, duration_ms)
        try:
            self._on_speak(text)
        except Exception as e:
            print(f"Error when calling 'on_speak()': {e}")

    def force_talk(self) -> None:
        ent = self._living()
        if ent.mod_manager is None or ent.is_dead or not ent.mod_manager.plain_dialogue:
            return
        self.say(random.choice(ent.mod_manager.plain_dialogue), 4000)
        if ent.anim_sys:
            ent.anim_sys.set_state(EntityState.IDLE)
        ent.target_pos = None

    def _on_update(self, dt: int) -> None:
        ent = self._living()
        behavior: Optional[BaseBehavior] = ent.behavior
        if not isinstance(behavior, BaseEntityBehavior):
            return
        try:
            behavior.on_update(cast("IEntity", ent), dt)
        except Exception as e:
            print(f"Custom Entity on_update Error: {e}")

    def _on_die(self) -> None:
        ent = self._living()
        if not isinstance(ent.behavior, BaseEntityBehavior):
            return
        ent.behavior.on_death(cast("IEntity", ent))

    def _on_revive(self) -> None:
        ent = self._living()
        if not isinstance(ent.behavior, BaseEntityBehavior):
            return
        ent.behavior.on_revive(cast("IEntity", ent))

    def _on_speak(self, text: str) -> None:
        ent = self._living()
        if not isinstance(ent.behavior, BaseEntityBehavior):
            return
        try:
            ent.behavior.on_speak(cast("IEntity", ent), text)
        except Exception as e:
            print(f"Custom Entity on_speak Error: {e}")

    def _on_damage(self, amount: int) -> None:
        ent = self._living()
        if not isinstance(ent.behavior, BaseEntityBehavior):
            return
        try:
            ent.behavior.on_damage(cast("IEntity", ent), amount)
        except Exception as e:
            print(f"Custom Entity on_damage Error: {e}")

    def _on_flung(self, velocity: Pos2D) -> None:
        ent = self._living()
        if not isinstance(ent.behavior, BaseEntityBehavior):
            return
        try:
            ent.behavior.on_flung(cast("IEntity", ent), velocity)
        except Exception as e:
            print(f"Custom Entity on_flung Error: {e}")
