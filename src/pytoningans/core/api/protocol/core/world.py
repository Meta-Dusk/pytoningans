from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Protocol, runtime_checkable

if TYPE_CHECKING:
    from .entity_manager import IEntityManager
    from ..particle import IParticleManager
    from ..entity import IEntity, IItem, IStructure
    from ...types import ColorType, IRect, Pos2D
    from ...ui import IUIManager


@runtime_checkable
class IWorld(Protocol):
    """Represents a fullscreen monitor overlay containing active entities."""
    entity_manager: IEntityManager
    particle_manager: IParticleManager
    ui: IUIManager
    active_entities: list[IEntity]
    active_structures: list[IStructure]
    active_items: list[IItem]
    active_window_rects: list[IRect]

    def move_window(self, win_rect: IRect, dx: int, dy: int) -> bool:
        """Moves the desktop window associated with win_rect by (dx, dy) pixels."""
        ...

    def spawn_floating_text(
        self,
        text: str,
        pos: Pos2D,
        *,
        color: ColorType = "#ffffff",
        outline_color: Optional[ColorType] = (12, 12, 12, 240),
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
        """Spawns customizable floating text at the specified world scene position."""
        ...

