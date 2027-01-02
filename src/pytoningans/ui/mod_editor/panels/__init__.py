from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .animation_panel import AnimationSubsystem as AnimationSubsystem
    from .base_panel import BasePanel as BasePanel
    from .behavior_panel import (
        BehaviorScriptPanel as BehaviorScriptPanel,
        BehaviorStatsPanel as BehaviorStatsPanel,
        ItemBehaviorPanel as ItemBehaviorPanel,
        StructureBehaviorPanel as StructureBehaviorPanel,
    )
    from .dependencies_panel import DependenciesPanel as DependenciesPanel
    from .dialogue_panel import DialoguePanel as DialoguePanel
    from .instance_names_panel import InstanceNamesPanel as InstanceNamesPanel
    from .modpack_panel import ModPackControllerPanel as ModPackControllerPanel
    from .physics_panel import PhysicsPanel as PhysicsPanel
    from .sound_panel import SoundPanel as SoundPanel
    from .tags_panel import TagsPanel as TagsPanel

__all__ = [
    "BasePanel",
    "AnimationSubsystem",
    "BehaviorStatsPanel",
    "BehaviorScriptPanel",
    "StructureBehaviorPanel",
    "ItemBehaviorPanel",
    "DialoguePanel",
    "SoundPanel",
    "PhysicsPanel",
    "InstanceNamesPanel",
    "TagsPanel",
    "DependenciesPanel",
    "ModPackControllerPanel",
]


def __getattr__(name: str) -> Any:
    match name:
        case "BasePanel":
            from .base_panel import BasePanel as val
        case "AnimationSubsystem":
            from .animation_panel import AnimationSubsystem as val
        case "BehaviorStatsPanel":
            from .behavior_panel import BehaviorStatsPanel as val
        case "BehaviorScriptPanel":
            from .behavior_panel import BehaviorScriptPanel as val
        case "StructureBehaviorPanel":
            from .behavior_panel import StructureBehaviorPanel as val
        case "ItemBehaviorPanel":
            from .behavior_panel import ItemBehaviorPanel as val
        case "DialoguePanel":
            from .dialogue_panel import DialoguePanel as val
        case "SoundPanel":
            from .sound_panel import SoundPanel as val
        case "PhysicsPanel":
            from .physics_panel import PhysicsPanel as val
        case "InstanceNamesPanel":
            from .instance_names_panel import InstanceNamesPanel as val
        case "TagsPanel":
            from .tags_panel import TagsPanel as val
        case "DependenciesPanel":
            from .dependencies_panel import DependenciesPanel as val
        case "ModPackControllerPanel":
            from .modpack_panel import ModPackControllerPanel as val
        case _:
            raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    globals()[name] = val
    return val
