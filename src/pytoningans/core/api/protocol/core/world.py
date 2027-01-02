from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Protocol, runtime_checkable

if TYPE_CHECKING:
    from .entity_manager import IEntityManager
    from ..particle import IParticleManager
    from ..entity import IEntity, IItem, IStructure
    from ...sandbox import ISandboxSimulation
    from ...types import ColorType, IRect, Pos2D, Rect2D
    from ...ui import IUIManager


@runtime_checkable
class IWorld(Protocol):
    """Represents a fullscreen monitor overlay containing active entities."""
    entity_manager: IEntityManager
    particle_manager: IParticleManager
    sandbox: ISandboxSimulation
    ui: IUIManager
    active_entities: list[IEntity]
    active_structures: list[IStructure]
    active_items: list[IItem]
    active_window_rects: list[IRect]

    @property
    def screen_name(self) -> str:
        """Human-readable label for the monitor hosting this world overlay."""
        ...

    @property
    def bounds(self) -> Rect2D:
        """Local world scene bounds `(0, 0, width, height)` for this monitor."""
        ...

    @property
    def screen_rect(self) -> Rect2D:
        """Global desktop geometry `(x, y, width, height)` of this monitor overlay."""
        ...

    def scene_to_global(self, pos: Pos2D) -> Pos2D:
        """Converts a world scene coordinate to global desktop screen coordinates."""
        ...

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

