"""Plain non-Qt typing base class shared by all WorldOverlay mixins."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional, cast

if TYPE_CHECKING:
    from PySide6.QtCore import QMetaObject, QRect
    from PySide6.QtGui import QScreen
    from PySide6.QtWidgets import QGraphicsRectItem, QGraphicsScene
    from ..custom_ui import CustomUIManager
    from ..entity import BaseEntity, BaseItem, BaseStructure, Entity
    from ..entity.indicators import FloatingTextItem
    from ..entity_manager import EntityManager
    from ..sandbox import SandboxSimulation
    from ..hardware_accel import (
        BatchedFieldItem,
        BatchedParticleField,
        HardwareAccelStatus,
        SpatialHashGrid,
    )
    from ..particle import ParticleManager
    from ..window_tracker import TrackedWindow
    from .overlay import WorldOverlay
    from .view import WorldView

__all__ = ["WorldOverlayBase"]


class WorldOverlayBase:
    """Declares shared overlay attributes without inheriting QMainWindow."""

    entity_manager: EntityManager
    target_screen: QScreen

    active_entities: list[Entity]
    active_structures: list[BaseStructure]
    active_items: list[BaseItem]
    active_floating_texts: list[FloatingTextItem]
    active_damage_numbers: list[FloatingTextItem]
    active_window_rects: list[QRect]
    active_windows: list[tuple[TrackedWindow, QRect]]
    active_taskbar_rects: list[QRect]
    _prev_taskbar_top: Optional[int]
    _last_scene_height: int

    _frame_all_objects: Optional[list[BaseEntity]]
    _frame_solid_colliders: Optional[list[tuple[BaseEntity, QRect]]]
    _frame_sandbox_solids: Optional[list[QRect]]
    _frame_centers: Optional[dict[BaseEntity, tuple[float, float]]]
    _frame_aabbs: Optional[dict[BaseEntity, tuple[float, float, float, float]]]
    _frame_spatial_centers: Optional[SpatialHashGrid[tuple[BaseEntity, float, float]]]
    _frame_spatial_solids: Optional[SpatialHashGrid[tuple[Optional[BaseEntity], QRect]]]

    scene: QGraphicsScene
    capture_item: QGraphicsRectItem
    _spawning_input_capture: bool
    _os_click_through: Optional[bool]

    _sandbox: Optional[SandboxSimulation]
    _batched_field: Optional[BatchedParticleField]
    _particle_manager: Optional[ParticleManager]
    _batched_field_item: Optional[BatchedFieldItem]
    _particles_idle_ms: int
    _accel_status: HardwareAccelStatus
    _accel_settings_conn: Optional[QMetaObject.Connection]
    ui: CustomUIManager
    view: WorldView

    @property
    def is_sandbox_active(self) -> bool:
        raise NotImplementedError

    @property
    def sandbox_count(self) -> int:
        raise NotImplementedError

    @property
    def has_sandbox_activity(self) -> bool:
        raise NotImplementedError

    @property
    def is_sandbox_tool_active(self) -> bool:
        raise NotImplementedError

    @property
    def is_particle_system_active(self) -> bool:
        raise NotImplementedError

    @property
    def has_particle_activity(self) -> bool:
        raise NotImplementedError

    @property
    def particle_count(self) -> int:
        raise NotImplementedError

    @property
    def batched_particle_count(self) -> int:
        raise NotImplementedError

    @property
    def emitter_count(self) -> int:
        raise NotImplementedError

    def deactivate_sandbox(self) -> bool:
        raise NotImplementedError

    def deactivate_particle_system(self, *, force: bool = False) -> bool:
        raise NotImplementedError

    def _overlay(self) -> WorldOverlay:
        """Returns `self` typed as the concrete `WorldOverlay` QMainWindow."""
        return cast("WorldOverlay", self)
