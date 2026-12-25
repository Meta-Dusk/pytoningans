"""Tag context registry aggregating engine, preset, and modpack tag docs."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

from .modpack import ModPackRegistry

if TYPE_CHECKING:
    from pathlib import Path
    from ..api import TagContext, BaseModPack


@dataclass(frozen=True, slots=True, kw_only=True)
class TagInfo:
    """Resolved documentation entry for a single tag."""

    tag: str
    description: str
    applies_to: tuple[str, ...] = ()
    source: str = ""
    is_engine_behavior: bool = False
    is_preset: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class TagConflict:
    """Represents a collision between an engine tag and a pack, or multiple packs."""

    tag: str
    sources: tuple[str, ...]
    entries: tuple[TagInfo, ...]
    reason: str


@dataclass(frozen=True, slots=True, kw_only=True)
class TagRegistrySnapshot:
    """Immutable view of all known tags and detected conflicts."""

    by_tag: dict[str, TagInfo]
    all_entries: dict[str, list[TagInfo]]
    conflicts: dict[str, TagConflict]


ENGINE_TAG_CONTEXTS: tuple[TagInfo, ...] = (
    TagInfo(
        tag="consumable",
        description=(
            "Engine behavior: automatically calls item.use() when colliding with a "
            "living entity unless suppressed by on_collision()."
        ),
        applies_to=("item",),
        source="Engine",
        is_engine_behavior=True,
    ),
    TagInfo(
        tag="healing",
        description=(
            "Engine behavior: when combined with 'consumable', injured living "
            "entities (below 50% HP) actively seek and consume this item for +25 HP."
        ),
        applies_to=("item",),
        source="Engine",
        is_engine_behavior=True,
    ),
)

PRESET_TAG_CONTEXTS: tuple[TagInfo, ...] = (
    TagInfo(
        tag="food",
        description="Marks an edible item or treat for mod scripts to recognize.",
        applies_to=("item",),
        source="Preset",
        is_preset=True,
    ),
    TagInfo(
        tag="potion",
        description="Marks a brew or elixir item for custom mod scripts.",
        applies_to=("item",),
        source="Preset",
        is_preset=True,
    ),
    TagInfo(
        tag="weapon",
        description="Marks an item as a weapon for custom combat behaviors.",
        applies_to=("item",),
        source="Preset",
        is_preset=True,
    ),
    TagInfo(
        tag="armor",
        description="Marks protective gear or equipment for custom scripts.",
        applies_to=("item",),
        source="Preset",
        is_preset=True,
    ),
    TagInfo(
        tag="currency",
        description="Marks coins or tokens used in custom shops or minigames.",
        applies_to=("item",),
        source="Preset",
        is_preset=True,
    ),
    TagInfo(
        tag="key",
        description="Marks a key item that can unlock doors or events.",
        applies_to=("item",),
        source="Preset",
        is_preset=True,
    ),
    TagInfo(
        tag="equipment",
        description="General wearable or holdable gear tag.",
        applies_to=("item",),
        source="Preset",
        is_preset=True,
    ),
    TagInfo(
        tag="boss",
        description="Identifies a boss-tier living entity.",
        applies_to=("entity",),
        source="Preset",
        is_preset=True,
    ),
    TagInfo(
        tag="undead",
        description="Semantic faction or creature classification tag.",
        applies_to=("entity",),
        source="Preset",
        is_preset=True,
    ),
    TagInfo(
        tag="hostile",
        description="Semantic tag denoting hostile creatures or hazards.",
        applies_to=("entity",),
        source="Preset",
        is_preset=True,
    ),
    TagInfo(
        tag="friendly",
        description="Semantic tag denoting friendly or allied entities.",
        applies_to=("entity",),
        source="Preset",
        is_preset=True,
    ),
    TagInfo(
        tag="passive",
        description="Semantic tag denoting non-aggressive entities.",
        applies_to=("entity",),
        source="Preset",
        is_preset=True,
    ),
    TagInfo(
        tag="structure",
        description="Semantic tag denoting a static or world structure.",
        applies_to=("structure",),
        source="Preset",
        is_preset=True,
    ),
    TagInfo(
        tag="portal",
        description="Identifies a teleportation or gateway structure.",
        applies_to=("structure",),
        source="Preset",
        is_preset=True,
    ),
    TagInfo(
        tag="interactable",
        description="Marks objects intended for direct entity or player interaction.",
        applies_to=("entity", "item", "structure"),
        source="Preset",
        is_preset=True,
    ),
    TagInfo(
        tag="collectible",
        description="Marks items intended to be picked up or collected.",
        applies_to=("item",),
        source="Preset",
        is_preset=True,
    ),
)

_LOGGED_CONFLICT_SIGNATURES: set[tuple[str, tuple[str, ...]]] = set()


def _normalize_tag(raw: str) -> str:
    return str(raw or "").strip().lower()


def _normalize_applies_to(applies_to: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    cleaned: list[str] = []
    for item in applies_to:
        token = str(item or "").strip().lower()
        if token and token not in cleaned:
            cleaned.append(token)
    return tuple(cleaned)


def collect_tag_registry(mods_dir: Optional[Path] = None) -> TagRegistrySnapshot:
    """Aggregates engine, preset, and modpack tag metadata with conflict detection."""
    by_tag: dict[str, TagInfo] = {}
    all_entries: dict[str, list[TagInfo]] = {}
    conflicts: dict[str, TagConflict] = {}

    for info in ENGINE_TAG_CONTEXTS:
        by_tag[info.tag] = info
        all_entries[info.tag] = [info]

    if mods_dir is not None and not ModPackRegistry.get_all_packs():
        from .discovery import get_available_packs

        get_available_packs(mods_dir)

    pack_entries_by_tag: dict[str, list[TagInfo]] = {}
    for pack in ModPackRegistry.get_all_packs().values():
        controller: Optional[BaseModPack] = pack.controller
        if controller is None:
            continue
        try:
            raw_contexts: list[TagContext] = controller.get_tag_contexts()
        except Exception as e:
            print(f"Warning: Failed reading tag contexts from '{pack.id}': {e}")
            continue

        for ctx in raw_contexts:
            tag: str = _normalize_tag(ctx.tag)
            if not tag:
                continue
            source: str = ctx.source.strip() if ctx.source else pack.name
            info = TagInfo(
                tag=tag,
                description=str(ctx.description or "").strip(),
                applies_to=_normalize_applies_to(ctx.applies_to),
                source=source,
                is_engine_behavior=False,
                is_preset=False,
            )
            all_entries.setdefault(tag, []).append(info)
            pack_entries_by_tag.setdefault(tag, []).append(info)
            if tag not in by_tag:
                by_tag[tag] = info

    for tag, pack_infos in pack_entries_by_tag.items():
        entries: list[TagInfo] = all_entries[tag]
        engine_info: Optional[TagInfo] = (
            next((e for e in entries if e.is_engine_behavior), None)
        )
        unique_sources: tuple[str, ...] = tuple(dict.fromkeys(e.source for e in entries))
        if engine_info is not None:
            conflicts[tag] = TagConflict(
                tag=tag,
                sources=unique_sources,
                entries=tuple(entries),
                reason=(
                    f"Conflicts with built-in Engine behavior tag "
                    f"(also declared by: {', '.join(i.source for i in pack_infos)})."
                ),
            )
        elif len(pack_infos) > 1:
            conflicts[tag] = TagConflict(
                tag=tag,
                sources=unique_sources,
                entries=tuple(entries),
                reason=(
                    f"Defined by multiple modpacks: {', '.join(unique_sources)}."
                ),
            )

    for info in PRESET_TAG_CONTEXTS:
        all_entries.setdefault(info.tag, []).append(info)
        if info.tag not in by_tag:
            by_tag[info.tag] = info

    return TagRegistrySnapshot(
        by_tag=by_tag,
        all_entries=all_entries,
        conflicts=conflicts,
    )


def log_tag_conflicts(snapshot: TagRegistrySnapshot) -> None:
    """Logs each unique tag conflict once as a warning."""
    for conflict in snapshot.conflicts.values():
        sig: tuple[str, tuple[str, ...]] = (conflict.tag, conflict.sources)
        if sig in _LOGGED_CONFLICT_SIGNATURES:
            continue
        _LOGGED_CONFLICT_SIGNATURES.add(sig)
        print(f"Warning: Tag conflict for '{conflict.tag}': {conflict.reason}")
