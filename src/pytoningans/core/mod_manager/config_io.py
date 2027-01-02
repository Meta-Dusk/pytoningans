from __future__ import annotations

import importlib
import json, re, sys
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from ..config_schema import ModConfig
from ..constants import (
    AnimationMeta, EntityState, EntityType, HitboxShapeKind, HitboxType,
    ItemState, StructureState,
)

if TYPE_CHECKING:
    from .discovery import ModEntryInfo
    from .modpack import ModPack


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
        meta = AnimationMeta(**filtered)
        meta.hitbox_shape = normalize_hitbox_shape(meta.hitbox_shape).value
        if meta.extra_hitboxes:
            meta.extra_hitboxes = normalize_extra_hitboxes(meta.extra_hitboxes)
        for ov in meta.frame_overrides.values():
            if "hitbox_shape" in ov:
                ov["hitbox_shape"] = normalize_hitbox_shape(ov["hitbox_shape"]).value
            if "extra_hitboxes" in ov:
                ov["extra_hitboxes"] = normalize_extra_hitboxes(ov["extra_hitboxes"])
        animations[str(anim_key)] = meta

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


def normalize_frame_triggers(raw_triggers: Any) -> list[str]:
    """
    Normalizes frame trigger input (str, list, tuple) into a deduplicated
    list of event names.
    """
    if raw_triggers is None:
        return []
    tokens: list[str]
    if isinstance(raw_triggers, str):
        tokens = raw_triggers.split(",")
    elif isinstance(raw_triggers, (list, tuple, set)):
        tokens = [str(item) for item in raw_triggers]
    else:
        return []

    seen: set[str] = set()
    result: list[str] = []
    for token in tokens:
        cleaned: str = token.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


def normalize_hitbox_tag(raw: Any) -> str:
    """Normalizes a hitbox type tag to a non-empty lowercase string."""
    tag: str = str(raw or "").strip().lower()
    return tag or HitboxType.BODY.value


def normalize_hitbox_shape(raw: Any) -> HitboxShapeKind:
    """Normalizes a hitbox shape value to `HitboxShapeKind`."""
    value: str = str(raw or "").strip().lower()
    if value in (HitboxShapeKind.ELLIPSE.value, "circle"):
        return HitboxShapeKind.ELLIPSE
    return HitboxShapeKind.RECT


def normalize_extra_hitboxes(raw: Any) -> list[dict[str, Any]]:
    """Validates and normalizes a list of extra/tagged hitbox dictionaries."""
    if not isinstance(raw, list):
        return []
    result: list[dict[str, Any]] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        try:
            w: int = int(entry.get("w", 0))
            h: int = int(entry.get("h", 0))
            if w <= 0 or h <= 0:
                continue
            result.append({
                "tag": normalize_hitbox_tag(entry.get("tag", HitboxType.BODY.value)),
                "x": int(entry.get("x", 0)),
                "y": int(entry.get("y", 0)),
                "w": w,
                "h": h,
                "shape": normalize_hitbox_shape(entry.get("shape")).value,
            })
        except (TypeError, ValueError):
            continue
    return result


def resolve_animation_name(
    animations: dict[str, AnimationMeta],
    state_animations: Optional[dict[str, str]],
    state_or_anim: str,
    *,
    anim_override: Optional[str] = None,
) -> str:
    """Resolves the concrete animation key name for a state or explicit animation override."""
    if anim_override and anim_override in animations:
        return anim_override
    if state_animations is not None:
        mapped_name: Optional[str] = state_animations.get(state_or_anim)
        if mapped_name and mapped_name in animations:
            return mapped_name
    if state_or_anim in animations:
        return state_or_anim
    return anim_override or state_or_anim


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
        fallback.base_w = ref_meta.base_w
        fallback.base_h = ref_meta.base_h
        fallback.computed_stride_x = ref_meta.computed_stride_x
        fallback.computed_stride_y = ref_meta.computed_stride_y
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
            fallback.hitbox_shape = normalize_hitbox_shape(ref_meta.hitbox_shape).value
        else:
            fallback.hitbox_x = int(ov0.get("hitbox_x", ref_meta.hitbox_x))
            fallback.hitbox_y = int(ov0.get("hitbox_y", ref_meta.hitbox_y))
            fallback.hitbox_w = int(ov0.get("hitbox_w", ref_meta.hitbox_w))
            fallback.hitbox_h = int(ov0.get("hitbox_h", ref_meta.hitbox_h))
            fallback.hitbox_shape = normalize_hitbox_shape(
                ov0.get("hitbox_shape", ref_meta.hitbox_shape)
            ).value
        if ref_meta.extra_hitboxes:
            fallback.extra_hitboxes = deepcopy(ref_meta.extra_hitboxes)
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


def generate_animations_enum(
    mod_path: Path, animations: dict[str, AnimationMeta]
) -> None:
    """
    Generates `animations.py` in the mod directory with `Animations(StrEnum)` and
    `Triggers(StrEnum)` for all named animations and frame triggers.
    """
    lines: list[str] = [
        '"""Auto-generated animation and trigger enums for this mod. Do not edit manually."""',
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

    trigger_names: list[str] = []
    seen_triggers: set[str] = set()
    for meta in animations.values():
        for frame_ov in meta.frame_overrides.values():
            if not isinstance(frame_ov, dict):
                continue
            for trig in normalize_frame_triggers(frame_ov.get("triggers")):
                if trig not in seen_triggers:
                    seen_triggers.add(trig)
                    trigger_names.append(trig)

    lines.extend(["", "", "class Triggers(StrEnum):"])
    if not trigger_names:
        lines.append("    pass")
    else:
        used_triggers: set[str] = set()
        for trig_name in trigger_names:
            member = _to_enum_member_name(trig_name, used_triggers)
            escaped = trig_name.replace("\\", "\\\\").replace('"', '\\"')
            lines.append(f'    {member} = "{escaped}"')

    hitbox_tags: list[str] = [HitboxType.BODY.value, HitboxType.ATTACK.value]
    seen_hb_tags: set[str] = set(hitbox_tags)
    for meta in animations.values():
        for entry in meta.extra_hitboxes:
            tag: str = str(entry.get("tag", "")).strip().lower()
            if tag and tag not in seen_hb_tags:
                seen_hb_tags.add(tag)
                hitbox_tags.append(tag)
        for frame_ov in meta.frame_overrides.values():
            if not isinstance(frame_ov, dict):
                continue
            ov_list = frame_ov.get("extra_hitboxes")
            if not isinstance(ov_list, list): continue
            for entry in ov_list:
                if not isinstance(entry, dict): continue
                tag: str = str(entry.get("tag", "")).strip().lower()
                if tag and tag not in seen_hb_tags:
                    seen_hb_tags.add(tag)
                    hitbox_tags.append(tag)

    lines.extend(["", "", "class Hitboxes(StrEnum):"])
    used_hb_members: set[str] = set()
    for hb_tag in hitbox_tags:
        member = _to_enum_member_name(hb_tag, used_hb_members)
        escaped = hb_tag.replace("\\", "\\\\").replace('"', '\\"')
        lines.append(f'    {member} = "{escaped}"')

    lines.append("")
    (mod_path / "animations.py").write_text("\n".join(lines), encoding="utf-8")


def _to_pascal_class_name(name: str, used: set[str]) -> str:
    tokens: list[str] = [t for t in re.split(r"[^0-9a-zA-Z]+", name.strip()) if t]
    base: str = "".join(t[0].upper() + t[1:] for t in tokens) or "ModPack"
    if base[0].isdigit():
        base = f"Pack{base}"
    candidate: str = base
    suffix: int = 2
    while candidate in used:
        candidate = f"{base}{suffix}"
        suffix += 1
    used.add(candidate)
    return candidate


def generate_mods_enum(
    mods_dir: Path,
    entries: list[ModEntryInfo],
    packs: Optional[dict[str, ModPack]] = None,
) -> Path:
    """
    Generates `<mods_dir>/mods.py` with `StandaloneMods` and one `StrEnum` class
    per modpack so modders can spawn entities with full IDE autocomplete.
    """
    mods_dir.mkdir(parents=True, exist_ok=True)
    target_path: Path = mods_dir / "mods.py"

    standalone_entries: list[ModEntryInfo] = [e for e in entries if not e.pack_id]
    pack_groups: dict[str, list[ModEntryInfo]] = {}
    pack_names: dict[str, str] = {}
    for e in entries:
        if not e.pack_id:
            continue
        pack_groups.setdefault(e.pack_id, []).append(e)
        if e.pack_id not in pack_names:
            pack_obj: Optional[ModPack] = packs.get(e.pack_id) if packs is not None else None
            pack_names[e.pack_id] = (
                pack_obj.name if pack_obj is not None else (e.pack_name or e.pack_id)
            )

    lines: list[str] = [
        '"""Auto-generated mod & modpack ID enums. Do not edit manually."""',
        "from enum import StrEnum",
        "",
        "",
        "class StandaloneMods(StrEnum):",
    ]
    if not standalone_entries:
        lines.append("    pass")
    else:
        used_members: set[str] = set()
        for entry in sorted(standalone_entries, key=lambda x: x.display_name.lower()):
            member: str = _to_enum_member_name(entry.display_name or entry.mod_id, used_members)
            escaped: str = entry.mod_id.replace("\\", "\\\\").replace('"', '\\"')
            lines.append(f'    {member} = "{escaped}"')

    used_classes: set[str] = {"StandaloneMods"}
    for pack_id in sorted(pack_groups.keys(), key=lambda pid: pack_names[pid].lower()):
        class_name: str = _to_pascal_class_name(pack_names[pack_id], used_classes)
        lines.extend(["", "", f"class {class_name}(StrEnum):"])
        used_members = set()
        for entry in sorted(pack_groups[pack_id], key=lambda x: x.display_name.lower()):
            member = _to_enum_member_name(entry.display_name or entry.mod_id, used_members)
            escaped = entry.mod_id.replace("\\", "\\\\").replace('"', '\\"')
            lines.append(f'    {member} = "{escaped}"')

    lines.append("")
    content: str = "\n".join(lines)
    existing: Optional[str] = (
        target_path.read_text(encoding="utf-8") if target_path.is_file() else None
    )
    if existing != content:
        target_path.write_text(content, encoding="utf-8")
        loaded_mods_mod = sys.modules.get("mods")
        if loaded_mods_mod is not None:
            mod_file = getattr(loaded_mods_mod, "__file__", None)
            if mod_file and Path(mod_file).resolve() == target_path.resolve():
                try:
                    importlib.reload(loaded_mods_mod)
                except Exception:
                    pass
    return target_path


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
            fallback_meta.hitbox_shape = normalize_hitbox_shape(base_meta.hitbox_shape).value
            fallback_meta.computed_w = base_meta.computed_w
            fallback_meta.computed_h = base_meta.computed_h
            fallback_meta.base_h = base_meta.base_h
            if base_meta.extra_hitboxes:
                fallback_meta.extra_hitboxes = deepcopy(base_meta.extra_hitboxes)
        animations[key_str] = fallback_meta


def sync_static_physics(animations: dict[str, AnimationMeta]) -> None:
    """
    For static entities/items/structures, ensures baseline physics match
    across all states and clears overrides.
    """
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
        meta.hitbox_shape = normalize_hitbox_shape(base_meta.hitbox_shape).value
        meta.has_hold_point = base_meta.has_hold_point
        meta.hold_x = base_meta.hold_x
        meta.hold_y = base_meta.hold_y
        meta.extra_hitboxes = deepcopy(base_meta.extra_hitboxes)
        meta.frame_overrides.clear()


def ensure_config_file(config_path: Path, mod_folder_name: str) -> None:
    """Auto-scaffolds a default config.json using ModConfig if none exists."""
    if config_path.exists(): return
    new_config = ModConfig(name=mod_folder_name)
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(new_config.to_dict(), f, indent=4)


_PRESERVED_STANDALONE_META_KEYS: tuple[str, ...] = (
    "mod_version",
    "author",
    "author_id",
    "description",
)


def save_config_file(config_path: Path, config: ModConfig) -> None:
    """Serializes a ModConfig instance to config.json with indentation."""
    payload: dict[str, Any] = config.to_dict()
    if config_path.is_file():
        try:
            existing: Any = json.loads(config_path.read_text(encoding="utf-8"))
            if isinstance(existing, dict):
                for key in _PRESERVED_STANDALONE_META_KEYS:
                    if (
                        key not in payload and
                        key in existing and existing[key] is not None
                    ):
                        payload[key] = existing[key]
        except Exception:
            pass
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=4)

