from __future__ import annotations

import json, re
from pathlib import Path
from typing import Any, Optional

from ..config_schema import ModConfig
from ..constants import (
    AnimationMeta, EntityState, EntityType, ItemState, StructureState,
)


def parse_animations(
    anim_data: dict[str, Any],
    entity_type: str,
    *,
    is_legacy: bool = False,
) -> dict[str, AnimationMeta]:
    """Parses raw animation dictionaries from config.json into AnimationMeta instances."""
    animations: dict[str, AnimationMeta] = {}
    item_valid_keys: set[str] = {s.value for s in ItemState}
    clean_keys: set[str] = {f.name for f in AnimationMeta.__dataclass_fields__.values()}

    for anim_key, raw_meta in anim_data.items():
        # For legacy item entities, ignore legacy living entity animation states
        if is_legacy and entity_type == EntityType.ITEM and anim_key not in item_valid_keys:
            continue
        meta_dict: dict[str, Any] = dict(raw_meta)
        if "frames" in meta_dict:
            meta_dict["start_frame"] = 0
            meta_dict["end_frame"] = max(0, meta_dict.pop("frames") - 1)
        # Remove any unwanted legacy fields before initializing AnimationMeta
        filtered: dict[str, Any] = {k: v for k, v in meta_dict.items() if k in clean_keys}
        animations[str(anim_key)] = AnimationMeta(**filtered)

    return animations


def parse_state_animations(
    raw_mapping: Any,
    animations: dict[str, AnimationMeta],
    *,
    is_legacy: bool = False,
) -> dict[str, str]:
    """Parses state -> animation name mapping, migrating legacy state-keyed configs."""
    if not is_legacy and isinstance(raw_mapping, dict):
        return {
            str(state_key): str(anim_name)
            for state_key, anim_name in raw_mapping.items()
            if isinstance(anim_name, str) and anim_name.strip()
        }
    return {key: key for key in animations.keys()}


def resolve_animation_meta(
    animations: dict[str, AnimationMeta],
    state_animations: Optional[dict[str, str]],
    state_or_anim: str,
    *,
    anim_override: Optional[str] = None,
    fallback_first_frame: bool = True,
) -> Optional[AnimationMeta]:
    """
    Resolves the AnimationMeta for an entity state or explicit visual animation override.
    Unmapped states fall back to the first frame (row 0, col 0) when fallback_first_frame is True.
    """
    if anim_override:
        override_meta: Optional[AnimationMeta] = animations.get(anim_override)
        if override_meta is not None:
            return override_meta

    if state_animations is not None:
        mapped_name: Optional[str] = state_animations.get(state_or_anim)
        if mapped_name:
            mapped_meta: Optional[AnimationMeta] = animations.get(mapped_name)
            if mapped_meta is not None:
                return mapped_meta
    elif state_or_anim in animations:
        return animations[state_or_anim]

    if not fallback_first_frame:
        return None

    idle_name: Optional[str] = (
        state_animations.get("idle") if state_animations is not None else None
    )
    ref_meta: Optional[AnimationMeta] = (
        (animations.get(idle_name) if idle_name else None) or
        animations.get("idle") or
        animations.get("default") or
        next(iter(animations.values()), None)
    )
    fallback = AnimationMeta(row=0, start_frame=0, end_frame=0, loop=False)
    if ref_meta is not None:
        fallback.base_h = ref_meta.base_h
        fallback.computed_w = ref_meta.computed_w
        fallback.computed_h = ref_meta.computed_h
        ov0: dict[str, Any] = ref_meta.frame_overrides.get("0", {})
        fallback.anchor_x = ref_meta.anchor_x or int(ov0.get("anchor_x", 0))
        fallback.anchor_y = ref_meta.anchor_y or int(ov0.get("anchor_y", 0))
        if ref_meta.hitbox_w > 0 and ref_meta.hitbox_h > 0:
            fallback.hitbox_x = ref_meta.hitbox_x
            fallback.hitbox_y = ref_meta.hitbox_y
            fallback.hitbox_w = ref_meta.hitbox_w
            fallback.hitbox_h = ref_meta.hitbox_h
        else:
            fallback.hitbox_x = int(ov0.get("hitbox_x", ref_meta.hitbox_x))
            fallback.hitbox_y = int(ov0.get("hitbox_y", ref_meta.hitbox_y))
            fallback.hitbox_w = int(ov0.get("hitbox_w", ref_meta.hitbox_w))
            fallback.hitbox_h = int(ov0.get("hitbox_h", ref_meta.hitbox_h))
    return fallback


def _to_enum_member_name(name: str, used: set[str]) -> str:
    sanitized: str = re.sub(r"[^0-9a-zA-Z_]+", "_", name.strip()).upper().strip("_")
    if not sanitized:
        sanitized = "ANIMATION"
    if sanitized[0].isdigit():
        sanitized = f"ANIM_{sanitized}"
    candidate: str = sanitized
    suffix: int = 2
    while candidate in used:
        candidate = f"{sanitized}_{suffix}"
        suffix += 1
    used.add(candidate)
    return candidate


def generate_animations_enum(mod_path: Path, animations: dict[str, AnimationMeta]) -> None:
    """
    Generates `animations.py` in the mod directory with a StrEnum of all named animations.
    """
    lines: list[str] = [
        '"""Auto-generated animation enum for this mod. Do not edit manually."""',
        "from enum import StrEnum",
        "",
        "",
        "class Animations(StrEnum):",
    ]
    if not animations:
        lines.append("    pass")
    else:
        used: set[str] = set()
        for anim_name in animations.keys():
            member: str = _to_enum_member_name(anim_name, used)
            escaped: str = anim_name.replace("\\", "\\\\").replace('"', '\\"')
            lines.append(f'    {member} = "{escaped}"')
    lines.append("")
    (mod_path / "animations.py").write_text("\n".join(lines), encoding="utf-8")


def ensure_fallback_animations(
    animations: dict[str, AnimationMeta],
    entity_type: str,
    global_columns: int,
) -> None:
    """Ensures standard enum states exist as fallbacks for the entity type."""
    if entity_type == EntityType.STRUCTURE:
        state_enum = StructureState
    elif entity_type == EntityType.ITEM:
        state_enum = ItemState
    else:
        state_enum = EntityState

    cols: int = max(1, global_columns)
    base_meta: Optional[AnimationMeta] = (
        animations.get("idle") or animations.get(EntityState.IDLE)
        or next(iter(animations.values()), None)
    )

    for state in state_enum:
        key_str: str = state.value
        if key_str in animations: continue
        fallback_meta = AnimationMeta(
            row=0,
            start_frame=0,
            end_frame=max(0, cols - 1),
            loop=True,
        )
        if base_meta is not None:
            fallback_meta.anchor_x = base_meta.anchor_x
            fallback_meta.anchor_y = base_meta.anchor_y
            fallback_meta.hitbox_x = base_meta.hitbox_x
            fallback_meta.hitbox_y = base_meta.hitbox_y
            fallback_meta.hitbox_w = base_meta.hitbox_w
            fallback_meta.hitbox_h = base_meta.hitbox_h
            fallback_meta.computed_w = base_meta.computed_w
            fallback_meta.computed_h = base_meta.computed_h
            fallback_meta.base_h = base_meta.base_h
        animations[key_str] = fallback_meta


def sync_static_physics(animations: dict[str, AnimationMeta]) -> None:
    """For static entities/items/structures, ensures baseline physics match across all states and clears overrides."""
    if not animations: return
    base_meta: Optional[AnimationMeta] = (
        animations.get(ItemState.IDLE)
        or animations.get("idle")
        or animations.get("default")
        or next(iter(animations.values()), None)
    )
    if base_meta is None:
        return

    for meta in animations.values():
        if meta is base_meta:
            continue
        meta.anchor_x = base_meta.anchor_x
        meta.anchor_y = base_meta.anchor_y
        meta.hitbox_x = base_meta.hitbox_x
        meta.hitbox_y = base_meta.hitbox_y
        meta.hitbox_w = base_meta.hitbox_w
        meta.hitbox_h = base_meta.hitbox_h
        meta.has_hold_point = base_meta.has_hold_point
        meta.hold_x = base_meta.hold_x
        meta.hold_y = base_meta.hold_y
        meta.frame_overrides.clear()


sync_static_item_physics = sync_static_physics


def ensure_config_file(config_path: Path, mod_folder_name: str) -> None:
    """Auto-scaffolds a default config.json using ModConfig if none exists."""
    if not config_path.exists():
        new_config = ModConfig(name=mod_folder_name)
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(new_config.to_dict(), f, indent=4)


def save_config_file(config_path: Path, config: ModConfig) -> None:
    """Serializes a ModConfig instance to config.json with indentation."""
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(config.to_dict(), f, indent=4)

