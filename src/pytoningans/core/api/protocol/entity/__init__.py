from __future__ import annotations

from typing import TypeGuard, Optional

from .base_entity import IBaseEntity
from .base_item import IItem
from .base_structure import IStructure
from .living_entity import IEntity
from ...types import EntityType

_MAX_TYPE_CACHE: int = 256
_UNCACHEABLE_MODULES: frozenset[str] = frozenset({"types", "unittest.mock"})

_BASE_ENTITY_CACHE: dict[type, bool] = {}
_ENTITY_CACHE: dict[type, bool] = {}
_ITEM_CACHE: dict[type, bool] = {}
_STRUCTURE_CACHE: dict[type, bool] = {}


def _matches_protocol(obj: object, proto: type, cache: dict[type, bool]) -> bool:
    cls: type = type(obj)
    cached: Optional[bool] = cache.get(cls)
    if cached is not None:
        return cached
    result: bool = isinstance(obj, proto)
    if cls.__module__ not in _UNCACHEABLE_MODULES and len(cache) < _MAX_TYPE_CACHE:
        cache[cls] = result
    return result


def is_base_entity(obj: object) -> TypeGuard[IBaseEntity]:
    """Returns True if `obj` implements the `IBaseEntity` API protocol."""
    return _matches_protocol(obj, IBaseEntity, _BASE_ENTITY_CACHE)


def is_entity(obj: object) -> TypeGuard[IEntity]:
    """Returns True if `obj` is a living entity implementing `IEntity`."""
    return (
        getattr(obj, "entity_type", None) == EntityType.ENTITY
        and _matches_protocol(obj, IEntity, _ENTITY_CACHE)
    )


def is_item(obj: object) -> TypeGuard[IItem]:
    """Returns True if `obj` is an item implementing `IItem`."""
    return (
        getattr(obj, "entity_type", None) == EntityType.ITEM
        and _matches_protocol(obj, IItem, _ITEM_CACHE)
    )


def is_structure(obj: object) -> TypeGuard[IStructure]:
    """Returns True if `obj` is a structure implementing `IStructure`."""
    return (
        getattr(obj, "entity_type", None) == EntityType.STRUCTURE
        and _matches_protocol(obj, IStructure, _STRUCTURE_CACHE)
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
