from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional, Protocol, runtime_checkable

if TYPE_CHECKING:
    from ...types import ModId, Pos2D
    from ..entity import IBaseEntity, IEntity, IItem, IStructure
    from .audio import IAudioManager
    from .world import IWorld


@runtime_checkable
class IEntityManager(Protocol):
    """Global entity coordinator across all active monitor screens."""
    active_worlds: list[IWorld]
    active_entities: list[IEntity]
    active_structures: list[IStructure]
    active_items: list[IItem]
    audio: IAudioManager

    def spawn_entity(
        self,
        mod_id: ModId,
        pos: Optional[Pos2D] = None,
        *,
        target_world: Optional[IWorld] = None,
        instance_name: Optional[str] = None,
        fade_in: Optional[bool] = None,
        custom_data: Optional[dict[str, Any]] = None,
    ) -> Optional[IBaseEntity]:
        """Spawns an entity, item, or structure into the game world."""
        ...

    def remove_entity(self, entity: IBaseEntity) -> None:
        """Removes an entity or structure from all tracking and world scenes."""
        ...

    def has_mod(self, spec: str) -> bool:
        """
        Returns True if the specified mod or modpack is installed, enabled,
        and satisfies any PEP 440 version constraint in `spec` (e.g.
        `'basketball_stuff>=1.0.0'`).
        """
        ...

    def get_mod_version(self, mod_id: str) -> Optional[str]:
        """Returns the installed version string for `mod_id`, or None if missing."""
        ...

    def get_mod_api(self, pack_id: str) -> Optional[Any]:
        """
        Returns the public integration API exposed by a loaded modpack's
        `get_public_api()` hook, or None if the pack is not loaded or exposes none.
        """
        ...

    def get_loaded_pack_ids(self) -> list[str]:
        """Returns the sorted list of currently loaded modpack IDs."""
        ...
