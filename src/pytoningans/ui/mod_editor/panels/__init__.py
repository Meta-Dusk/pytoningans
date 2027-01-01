from __future__ import annotations

from importlib import import_module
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

_PANEL_EXPORTS: dict[str, tuple[str, str]] = {
    "BasePanel": (".base_panel", "BasePanel"),
    "AnimationSubsystem": (".animation_panel", "AnimationSubsystem"),
    "BehaviorStatsPanel": (".behavior_panel", "BehaviorStatsPanel"),
    "BehaviorScriptPanel": (".behavior_panel", "BehaviorScriptPanel"),
    "StructureBehaviorPanel": (".behavior_panel", "StructureBehaviorPanel"),
    "ItemBehaviorPanel": (".behavior_panel", "ItemBehaviorPanel"),
    "DialoguePanel": (".dialogue_panel", "DialoguePanel"),
    "SoundPanel": (".sound_panel", "SoundPanel"),
    "PhysicsPanel": (".physics_panel", "PhysicsPanel"),
    "InstanceNamesPanel": (".instance_names_panel", "InstanceNamesPanel"),
    "TagsPanel": (".tags_panel", "TagsPanel"),
    "DependenciesPanel": (".dependencies_panel", "DependenciesPanel"),
    "ModPackControllerPanel": (".modpack_panel", "ModPackControllerPanel"),
}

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
    target = _PANEL_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    mod_name, attr_name = target
    mod = import_module(mod_name, __name__)
    val = getattr(mod, attr_name)
    globals()[name] = val
    return val
