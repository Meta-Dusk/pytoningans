"""Behavior and physics editor panels for entities, structures, and items."""
from .object_panels import ItemBehaviorPanel, StructureBehaviorPanel
from .script_panel import BehaviorScriptPanel
from .stats_panel import BehaviorStatsPanel

__all__ = [
    "BehaviorScriptPanel",
    "BehaviorStatsPanel",
    "ItemBehaviorPanel",
    "StructureBehaviorPanel",
]
