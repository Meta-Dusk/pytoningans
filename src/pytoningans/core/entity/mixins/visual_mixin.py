from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import QPointF, QRectF, QVariantAnimation

from .base_mixin import BaseEntityMixin
from ..indicators import DebugHitboxOverlayItem, HighlightOutlineItem
from ...constants import RenderLayer

if TYPE_CHECKING:
    from ..base_entity import BaseEntity
    from ...api import Pos2D
    from ...mod_manager import ModManager
    from ...world import WorldOverlay


class EntityVisualMixin(BaseEntityMixin):
    """
    Encapsulates highlights, debug overlays, fade animations, z-ordering, and floating text.
    """

    mod_manager: Optional[ModManager]
    world: Optional[WorldOverlay]
    fade_in_on_spawn: bool
    _fade_anim: Optional[QVariantAnimation]
    _highlight_item: Optional[HighlightOutlineItem]
    _debug_overlay: Optional[DebugHitboxOverlayItem]
    _setup_visuals_done: bool = False

    def _setup_visuals(self) -> None:
        self.fade_in_on_spawn = (
            self.mod_manager.fade_in_on_spawn
            if self.mod_manager is not None else False
        )
        self._fade_anim = None
        self._highlight_item = None
        self._debug_overlay = None
        self._setup_visuals_done = True

    def pause_death_animations(self) -> None:
        """Pauses active fade/death animations while context menu is open."""
        if (
            self._fade_anim is not None
            and self._fade_anim.state() == QVariantAnimation.State.Running
        ):
            self._fade_anim.pause()

    def resume_death_animations(self) -> None:
        """Resumes active fade/death animations when context menu is closed."""
        if (
            self._fade_anim is not None
            and self._fade_anim.state() == QVariantAnimation.State.Paused
        ):
            self._fade_anim.resume()

    def set_highlighted(self, enabled: bool) -> None:
        """Toggles visual selection highlight outline around this entity."""
        if not enabled:
            if self._highlight_item is not None:
                self._highlight_item.setVisible(False)
            return
        if self._highlight_item is None:
            self._highlight_item = HighlightOutlineItem(self._entity())
        self._highlight_item.setVisible(True)

    @property
    def is_debug_hitbox_visible(self) -> bool:
        """Returns whether physics/attack hitboxes are visually displayed."""
        return self._debug_overlay is not None and self._debug_overlay.show_hitboxes

    @property
    def is_debug_attack_range_visible(self) -> bool:
        """Returns whether the aggro/attack range circle is visually displayed."""
        return self._debug_overlay is not None and self._debug_overlay.show_attack_range

    def _ensure_debug_overlay(self) -> DebugHitboxOverlayItem:
        if self._debug_overlay is None:
            self._debug_overlay = DebugHitboxOverlayItem(self._entity())
        return self._debug_overlay

    def _sync_debug_overlay_visibility(self, overlay: DebugHitboxOverlayItem) -> None:
        is_active: bool = overlay.show_hitboxes or overlay.show_attack_range
        overlay.setVisible(is_active)
        if is_active:
            overlay.update_overlay()

    def toggle_debug_hitboxes(self) -> None:
        """Toggles visual debug display for physics collision and attack hitboxes."""
        overlay = self._ensure_debug_overlay()
        overlay.show_hitboxes = not overlay.show_hitboxes
        self._sync_debug_overlay_visibility(overlay)

    def toggle_debug_attack_range(self) -> None:
        """Toggles visual debug display for attack/aggro range circle."""
        overlay = self._ensure_debug_overlay()
        overlay.show_attack_range = not overlay.show_attack_range
        self._sync_debug_overlay_visibility(overlay)

    def _stop_fade_anim(self) -> None:
        if self._fade_anim is not None:
            self._fade_anim.stop()
            self._fade_anim = None

    def fade_in(self, duration_ms: int = 200) -> None:
        """Smoothly fades in the entity from current opacity (or 0.0) to 1.0."""
        entity: BaseEntity = self._entity()
        self._stop_fade_anim()

        start_val: float = entity.opacity()
        if start_val >= 1.0:
            start_val = 0.0
            entity.setOpacity(0.0)

        anim = QVariantAnimation(self.world if self.world is not None else None)
        anim.setDuration(duration_ms)
        anim.setStartValue(start_val)
        anim.setEndValue(1.0)
        anim.valueChanged.connect(entity.setOpacity)

        def _on_finish() -> None:
            entity.setOpacity(1.0)
            self._fade_anim = None

        anim.finished.connect(_on_finish)
        self._fade_anim = anim
        anim.start()

    def fade_out(
        self, duration_ms: int = 500, destroy_on_complete: bool = False
    ) -> None:
        """Smoothly fades out the entity from current opacity to 0.0."""
        entity: BaseEntity = self._entity()
        self._stop_fade_anim()

        start_val: float = entity.opacity()
        anim = QVariantAnimation(self.world if self.world is not None else None)
        anim.setDuration(duration_ms)
        anim.setStartValue(start_val)
        anim.setEndValue(0.0)
        anim.valueChanged.connect(entity.setOpacity)

        def _on_finish() -> None:
            entity.setOpacity(0.0)
            self._fade_anim = None
            if destroy_on_complete:
                entity.destroy()

        anim.finished.connect(_on_finish)
        self._fade_anim = anim
        anim.start()

    @staticmethod
    def _repack_entity_z_values(others: list[BaseEntity]) -> float:
        sorted_others: list[BaseEntity] = sorted(others, key=lambda item: item.zValue())
        for idx, other in enumerate(sorted_others):
            repacked_z: float = RenderLayer.ENTITY_BASE + (idx * RenderLayer.ENTITY_STEP)
            other.setZValue(repacked_z)
            other_held = getattr(other, "held_item", None)
            if other_held is not None:
                other_held.setZValue(repacked_z + 0.05)
        if not sorted_others:
            return RenderLayer.ENTITY_BASE - RenderLayer.ENTITY_STEP
        return RenderLayer.ENTITY_BASE + ((len(sorted_others) - 1) * RenderLayer.ENTITY_STEP)

    def bring_to_front(self) -> None:
        """
        Brings this entity in front of all other entities, structures, and items
        in its world, staying strictly below the particle and UI render layers.
        """
        entity: BaseEntity = self._entity()
        if self.world is None:
            new_z: float = min(
                entity.zValue() + RenderLayer.ENTITY_STEP,
                RenderLayer.ENTITY_MAX - RenderLayer.ENTITY_STEP,
            )
            entity.setZValue(new_z)
            return

        all_items: list[BaseEntity] = [
            *self.world.active_entities,
            *self.world.active_structures,
            *self.world.active_items,
        ]
        others: list[BaseEntity] = [item for item in all_items if item is not entity]
        max_z: float = max(
            (item.zValue() for item in others),
            default=RenderLayer.ENTITY_BASE - RenderLayer.ENTITY_STEP,
        )

        if max_z + RenderLayer.ENTITY_STEP >= RenderLayer.ENTITY_MAX:
            max_z = self._repack_entity_z_values(others)

        current_z: float = entity.zValue()
        already_on_top: bool = (
            current_z > max_z
            and RenderLayer.ENTITY_BASE <= current_z < RenderLayer.ENTITY_MAX
        )
        new_z = current_z if already_on_top else max(
            RenderLayer.ENTITY_BASE, max_z + RenderLayer.ENTITY_STEP
        )

        entity.setZValue(new_z)
        held_item = getattr(entity, "held_item", None)
        if held_item is not None:
            held_item.setZValue(new_z + 0.05)

    def toFront(self) -> None:
        """Brings this entity in front of other entities in the scene."""
        self.bring_to_front()

    def spawn_floating_text(
        self,
        text: str,
        *,
        offset: Optional[Pos2D] = None,
        color: Any = "#ffffff",
        outline_color: Optional[Any] = (12, 12, 12, 240),
        outline_width: float = 2.6,
        font_size: int = 11,
        font_family: str = "Pixel Code",
        bold: bool = True,
        duration_ms: int = 1000,
        rise_distance: float = 38.0,
        drift_x: float = 0.0,
        random_drift_x: float = 0.0,
        scale_pop: bool = True,
        fade_start: float = 0.6,
    ) -> None:
        """Spawns customizable floating text above this entity (shifted by optional `offset`)."""
        if self.world is None:
            return
        rect: QRectF = self._entity().sceneBoundingRect()
        anchor_x: float = rect.center().x()
        anchor_y: float = rect.top()
        if offset is not None:
            anchor_x += float(offset.x)
            anchor_y += float(offset.y)
        self.world.spawn_floating_text(
            text=text,
            pos=QPointF(anchor_x, anchor_y),
            color=color,
            outline_color=outline_color,
            outline_width=outline_width,
            font_size=font_size,
            font_family=font_family,
            bold=bold,
            duration_ms=duration_ms,
            rise_distance=rise_distance,
            drift_x=drift_x,
            random_drift_x=random_drift_x,
            scale_pop=scale_pop,
            fade_start=fade_start,
        )

    def _cleanup_visuals(self) -> None:
        """Stops active fade animations and detaches visual overlay items."""
        self._stop_fade_anim()

        if self._highlight_item is not None:
            self._highlight_item.setVisible(False)
            hl_scene = self._highlight_item.scene()
            if hl_scene is not None:
                hl_scene.removeItem(self._highlight_item)
            self._highlight_item = None

        if self._debug_overlay is not None:
            self._debug_overlay.setVisible(False)
            dbg_scene = self._debug_overlay.scene()
            if dbg_scene is not None:
                dbg_scene.removeItem(self._debug_overlay)
            self._debug_overlay = None
