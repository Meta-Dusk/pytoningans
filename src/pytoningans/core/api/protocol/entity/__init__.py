from __future__ import annotations

from typing import TypeGuard

from .base_entity import IBaseEntity
from .base_item import IItem
from .base_structure import IStructure
from .living_entity import IEntity
from ...types import EntityType


def is_base_entity(obj: object) -> TypeGuard[IBaseEntity]:
    """Returns True if `obj` implements the `IBaseEntity` API protocol."""
    return isinstance(obj, IBaseEntity)


def is_entity(obj: object) -> TypeGuard[IEntity]:
    """Returns True if `obj` is a living entity implementing `IEntity`."""
    return (
        getattr(obj, "entity_type", None) == EntityType.ENTITY
        and isinstance(obj, IEntity)
    )


def is_item(obj: object) -> TypeGuard[IItem]:
    """Returns True if `obj` is an item implementing `IItem`."""
    return (
        getattr(obj, "entity_type", None) == EntityType.ITEM
        and isinstance(obj, IItem)
    )


def is_structure(obj: object) -> TypeGuard[IStructure]:
    """Returns True if `obj` is a structure implementing `IStructure`."""
    return (
        getattr(obj, "entity_type", None) == EntityType.STRUCTURE
        and isinstance(obj, IStructure)
    )


__all__ = [
    "IBaseEntity",
    "IItem",
    "IStructure",
    "IEntity",
    "is_base_entity",
    "is_entity",
    "is_item",
    "is_structure",
]
