from __future__ import annotations

from collections import OrderedDict
from typing import TYPE_CHECKING, Optional
from PySide6.QtCore import QRect

from .particle import Particle
from ..api import Pos2D

if TYPE_CHECKING:
    from PySide6.QtWidgets import QGraphicsItem
    from PySide6.QtGui import QPixmap
    from ..entity.base_entity import BaseEntity
    from ..window_tracker import WindowTracker
    from .particle_manager import ParticleManager
    from .types import ParticleConfig


class AnimatedParticle(Particle):
    """Lightweight particle subclass handling sprite sheet playback without entity FSM overhead."""

    _FRAME_CACHE: OrderedDict[tuple[int, int, int, int], tuple[QPixmap, ...]] = (
        OrderedDict()
    )
    _MAX_FRAME_CACHE_SIZE: int = 128

    @classmethod
    def clear_frame_cache(cls) -> None:
        """Clears cached sliced animation frame tuples."""
        cls._FRAME_CACHE.clear()

    @classmethod
    def _slice_frames(
        cls,
        sprite_sheet: QPixmap,
        frame_width: int,
        frame_height: int,
        frame_count: int,
    ) -> tuple[QPixmap, ...]:
        cache_key: tuple[int, int, int, int] = (
            sprite_sheet.cacheKey(),
            frame_width,
            frame_height,
            frame_count,
        )
        cached = cls._FRAME_CACHE.get(cache_key)
        if cached is not None:
            cls._FRAME_CACHE.move_to_end(cache_key)
            return cached

        frames: list[QPixmap] = []
        cols: int = max(1, sprite_sheet.width() // frame_width)
        for i in range(frame_count):
            col: int = i % cols
            row: int = i // cols
            frame_rect = QRect(
                col * frame_width,
                row * frame_height,
                frame_width,
                frame_height,
            )
            frames.append(sprite_sheet.copy(frame_rect))

        result: tuple[QPixmap, ...] = tuple(frames)
        cls._FRAME_CACHE[cache_key] = result
        while len(cls._FRAME_CACHE) > cls._MAX_FRAME_CACHE_SIZE:
            cls._FRAME_CACHE.popitem(last=False)
        return result

    def __init__(
        self,
        sprite_sheet: QPixmap,
        pos: Pos2D,
        velocity: Pos2D,
        frame_width: int,
        frame_height: int,
        frame_count: int,
        fps: float,
        loop: bool = True,
        config: Optional[ParticleConfig] = None,
        particle_manager: Optional[ParticleManager] = None,
        parent: Optional[QGraphicsItem] = None,
    ) -> None:
        self.frame_width: int = max(1, int(frame_width))
        self.frame_height: int = max(1, int(frame_height))
        self.frame_count: int = max(1, int(frame_count))
        self.fps: float = fps
        self.loop: bool = loop

        self.frames: tuple[QPixmap, ...] = self._slice_frames(
            sprite_sheet,
            self.frame_width,
            self.frame_height,
            self.frame_count,
        )

        initial_pixmap: QPixmap = self.frames[0] if self.frames else sprite_sheet

        super().__init__(
            pixmap=initial_pixmap,
            pos=pos,
            velocity=velocity,
            config=config,
            particle_manager=particle_manager,
            parent=parent,
        )

        self.setTransformOriginPoint(self.frame_width / 2.0, self.frame_height / 2.0)
        self.anim_time: float = 0.0
        self.current_frame_index: int = 0

    def update_systems(
        self,
        dt_sec: float,
        bounds_w: float,
        bounds_h: float,
        window_tracker: Optional[WindowTracker] = None,
        active_entities: Optional[list[BaseEntity]] = None,
        entity_aabbs: Optional[
            dict[BaseEntity, tuple[float, float, float, float]]
        ] = None,
    ) -> None:
        if self.is_dead:
            return

        cfg: ParticleConfig = self.config

        # Advance frame accumulation timer if animation is playable
        self._advance_frame_anim(dt_sec, cfg)

        super().update_systems(
            dt_sec=dt_sec,
            bounds_w=bounds_w,
            bounds_h=bounds_h,
            window_tracker=window_tracker,
            active_entities=active_entities,
            entity_aabbs=entity_aabbs,
        )

    def _advance_frame_anim(self, dt_sec: float, cfg: ParticleConfig) -> None:
        if self.fps <= 0 or len(self.frames) <= 1: return
        self.anim_time += dt_sec
        frame_duration: float = 1.0 / self.fps
        raw_index = int(self.anim_time / frame_duration)

        if not self.loop and raw_index >= self.frame_count:
            # Finished one-shot animation playback
            impact_point: Pos2D = (
                Pos2D(*self.sceneBoundingRect().center().toTuple())
                if self.scene() is not None
                else Pos2D(
                    self.x() + self.frame_width / 2,
                    self.y() + self.frame_height / 2
                )
            )
            if cfg.on_particle_expire_emitter is not None and self.particle_manager is not None:
                cfg.on_particle_expire_emitter(self.particle_manager, impact_point)
            if cfg.on_expire:
                cfg.on_expire(self)
            self.destroy()
            return
        
        target_frame: int = (
            raw_index % self.frame_count if self.loop
            else min(raw_index, self.frame_count - 1)
        )

        if target_frame != self.current_frame_index and target_frame < len(self.frames):
            self.current_frame_index = target_frame
            self.setPixmap(self.frames[self.current_frame_index])
