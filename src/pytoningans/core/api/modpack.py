"""
PyToNingans Modding API - Modpack Base Classes and Protocols
==========================================================
Enables grouping entities, items, and structures into cohesive modpacks
with shared runtime state, inter-entity communication, and custom context menus.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, Optional
from dataclasses import asdict, dataclass, field

if TYPE_CHECKING:
    from pathlib import Path
    from .behaviors import BaseBehavior
    from .protocol import IBaseEntity, IEntityManager
    from .tags import TagContext
    from .ui import IUIContainer


@dataclass(slots=True, kw_only=True)
class PackMenuAction:
    """Action button added to an entity's desktop context menu by its parent modpack."""
    label: str
    callback: Callable[[], None]
    tooltip: str = ""


@dataclass(slots=True, kw_only=True)
class ModPackConfig:
    id: str
    name: str
    version: str = "1.0.0"
    app_version: str = ""
    author: str = ""
    description: str = ""
    shared_script: str = "pack.py"
    tags: list[str] = field(default_factory=list)
    sub_mods: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    optional_dependencies: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class BaseModPack:
    """
    Base class for shared modpack logic in `pack.py`.
    Provides shared state, lifecycle hooks, and context menu actions for all child entities.
    """

    def __init__(self, pack_info: Optional[ModPackConfig] = None) -> None:
        self.pack_info: Optional[ModPackConfig] = pack_info
        self.shared_state: dict[str, Any] = {}
        self.entity_manager: Optional[IEntityManager] = None
        self._pack_dir: Optional[Path] = None

    def play_sound(
        self,
        sound_rel_path: str,
        *,
        volume: float = 1.0,
        cooldown_ms: int = 45,
        loop: bool = False,
        allow_overlap: bool = True,
        playback_rate: float = 1.0,
    ) -> bool:
        """Plays a pack-owned audio file relative to the modpack root directory."""
        if self.entity_manager is None or self._pack_dir is None:
            return False
        return self.entity_manager.audio.play_mod_sound(
            self._pack_dir,
            sound_rel_path,
            volume=volume,
            cooldown_ms=cooldown_ms,
            loop=loop,
            allow_overlap=allow_overlap,
            playback_rate=playback_rate,
        )

    def stop_sounds(self) -> None:
        """Stops any active audio streams owned by this modpack."""
        if self.entity_manager is not None:
            self.entity_manager.audio.stop_owned(id(self))

    def on_pack_loaded(self) -> None:
        """Called when the modpack manifest and controller are loaded into memory."""
        pass

    def on_update(self, dt: int) -> None:
        """Called on every global engine tick with elapsed milliseconds `dt`."""
        pass

    def on_entity_spawned(self, entity: IBaseEntity) -> None:
        """Called whenever any child entity belonging to this pack is spawned on screen."""
        pass

    def get_context_menu_actions(self, entity: IBaseEntity) -> list[PackMenuAction]:
        """
        Returns custom context menu action buttons to display when right-clicking
        an entity belonging to this pack.
        """
        return []

    def build_settings_ui(self, ui: IUIContainer) -> None:
        """
        Optional hook to populate this modpack's section inside the Control Panel's
        **Mod Settings** window with custom buttons, toggles, sliders, and inputs.
        """
        pass

    def get_tag_contexts(self) -> list[TagContext]:
        """
        Optional hook returning descriptions for custom tags introduced by this
        modpack, shown in the Mod Editor with automatic conflict detection.
        """
        return []

    def get_entity_integrations(self, entity: IBaseEntity) -> list[BaseBehavior]:
        """
        Optional hook returning additional `BaseBehavior` instances to attach
        to *any* spawning entity, item, or structure in the world (including
        from other mods). The entity's primary `behavior.py` always runs first.
        """
        return []

    def get_public_api(self) -> Optional[Any]:
        """
        Optional hook returning a public integration API object that other mods
        can retrieve via `entity_manager.get_mod_api(pack_id)`.
        """
        return None
