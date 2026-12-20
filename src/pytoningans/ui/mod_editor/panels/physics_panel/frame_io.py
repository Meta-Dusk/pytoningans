from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Optional, TypeAlias

from PySide6.QtCore import QRect

from pytoningans.core.constants import HitboxShapeKind
from pytoningans.core.mod_manager import normalize_frame_triggers
from pytoningans.core.mod_manager.config_io import (
    normalize_extra_hitboxes, normalize_hitbox_shape,
)

if TYPE_CHECKING:
    from pytoningans.core.constants import AnimationMeta
    from pytoningans.core.mod_manager import ModManager

ExtraHitboxDict: TypeAlias = dict[str, Any]


@dataclass(frozen=True, slots=True, kw_only=True)
class FramePhysicsValues:
    """
    Immutable snapshot of a single frame's physics editor values
    (used for save/copy/paste).
    """

    anchor_x: int
    anchor_y: int
    hitbox_x: int
    hitbox_y: int
    hitbox_w: int
    hitbox_h: int
    hitbox_shape: str = HitboxShapeKind.RECT.value
    is_attack_frame: bool
    attack_x: int
    attack_y: int
    attack_w: int
    attack_h: int
    has_hold_point: bool
    hold_x: int
    hold_y: int
    triggers_text: str
    extra_hitboxes: tuple[ExtraHitboxDict, ...]

    def clone_extra_hitboxes(self) -> list[ExtraHitboxDict]:
        """Returns a deep-copied mutable list of extra hitbox dicts."""
        return [deepcopy(entry) for entry in self.extra_hitboxes]


@dataclass(frozen=True, slots=True, kw_only=True)
class FrameOverrideState:
    """Resolved per-frame metadata loaded into PhysicsPanel widgets."""

    total_frames: int
    is_attack: bool
    attack_hitbox: QRect
    has_hold: bool
    hold_x: int
    hold_y: int
    triggers: list[str]


def resolve_mapped_frame_index(meta: AnimationMeta, frame_idx: int) -> tuple[int, int]:
    """Returns `(mapped_index, total_frames)` accounting for loop and reverse flags."""
    total_frames: int = max(1, (meta.end_frame - meta.start_frame) + 1)
    mapped_index: int = (
        frame_idx % total_frames if meta.loop else min(frame_idx, total_frames - 1)
    )
    if meta.reverse:
        mapped_index = (total_frames - 1) - mapped_index
    return mapped_index, total_frames


def read_frame_override_state(
    meta: Optional[AnimationMeta], frame_idx: int
) -> FrameOverrideState:
    """Reads attack/hold/trigger overrides for `frame_idx` from `meta`."""
    if meta is None:
        return FrameOverrideState(
            total_frames=1,
            is_attack=False,
            attack_hitbox=QRect(0, 0, 0, 0),
            has_hold=False,
            hold_x=0,
            hold_y=0,
            triggers=[],
        )

    mapped_index, total_frames = resolve_mapped_frame_index(meta, frame_idx)
    has_hold: bool = meta.has_hold_point
    hold_x: int = meta.hold_x
    hold_y: int = meta.hold_y
    is_attack: bool = False
    atk_hitbox = QRect(0, 0, 0, 0)
    frame_triggers: list[str] = []

    overrides: Optional[dict[str, Any]] = meta.frame_overrides.get(str(mapped_index))
    if overrides is not None:
        is_attack = bool(overrides.get("is_attack_frame", False))
        atk_hitbox = QRect(
            overrides.get("attack_x", 0),
            overrides.get("attack_y", 0),
            overrides.get("attack_w", 0),
            overrides.get("attack_h", 0),
        )
        if "has_hold_point" in overrides:
            has_hold = bool(overrides["has_hold_point"])
        hold_x = overrides.get("hold_x", hold_x)
        hold_y = overrides.get("hold_y", hold_y)
        frame_triggers = normalize_frame_triggers(overrides.get("triggers"))

    return FrameOverrideState(
        total_frames=total_frames,
        is_attack=is_attack,
        attack_hitbox=atk_hitbox,
        has_hold=has_hold,
        hold_x=hold_x,
        hold_y=hold_y,
        triggers=frame_triggers,
    )


def apply_static_physics(
    manager: ModManager, values: FramePhysicsValues, *, is_living: bool
) -> None:
    """Applies shared physics values across all animation entries of a static mod."""
    has_hold: bool = values.has_hold_point if is_living else False
    normalized_extras = normalize_extra_hitboxes(values.clone_extra_hitboxes())
    for static_meta in manager.animations.values():
        static_meta.anchor_x = values.anchor_x
        static_meta.anchor_y = values.anchor_y
        static_meta.hitbox_x = values.hitbox_x
        static_meta.hitbox_y = values.hitbox_y
        static_meta.hitbox_w = values.hitbox_w
        static_meta.hitbox_h = values.hitbox_h
        static_meta.hitbox_shape = normalize_hitbox_shape(values.hitbox_shape).value
        static_meta.has_hold_point = has_hold
        static_meta.hold_x = values.hold_x
        static_meta.hold_y = values.hold_y
        static_meta.extra_hitboxes = deepcopy(normalized_extras)
        static_meta.frame_overrides.clear()
    manager._static_physics_cache = None
    manager._static_hitbox_shape_cache = None


def save_frame_override(
    meta: AnimationMeta,
    frame_idx: int,
    values: FramePhysicsValues,
    *,
    is_living: bool,
) -> None:
    """Writes `values` into `meta.frame_overrides` for the mapped frame index."""
    mapped_index, total_frames = resolve_mapped_frame_index(meta, frame_idx)
    override_dict: dict[str, Any] = {
        "anchor_x": values.anchor_x,
        "anchor_y": values.anchor_y,
        "hitbox_x": values.hitbox_x,
        "hitbox_y": values.hitbox_y,
        "hitbox_w": values.hitbox_w,
        "hitbox_h": values.hitbox_h,
        "hitbox_shape": normalize_hitbox_shape(values.hitbox_shape).value,
        "is_attack_frame": values.is_attack_frame,
        "attack_x": values.attack_x,
        "attack_y": values.attack_y,
        "attack_w": values.attack_w,
        "attack_h": values.attack_h,
    }
    if total_frames == 1:
        meta.anchor_x = values.anchor_x
        meta.anchor_y = values.anchor_y
        meta.hitbox_x = values.hitbox_x
        meta.hitbox_y = values.hitbox_y
        meta.hitbox_w = values.hitbox_w
        meta.hitbox_h = values.hitbox_h
        meta.hitbox_shape = override_dict["hitbox_shape"]
    if is_living:
        override_dict["has_hold_point"] = values.has_hold_point
        override_dict["hold_x"] = values.hold_x
        override_dict["hold_y"] = values.hold_y
    triggers: list[str] = normalize_frame_triggers(values.triggers_text)
    if triggers:
        override_dict["triggers"] = triggers
    extra_entries: list[ExtraHitboxDict] = values.clone_extra_hitboxes()
    if extra_entries or meta.extra_hitboxes:
        override_dict["extra_hitboxes"] = normalize_extra_hitboxes(extra_entries)

    meta.frame_overrides[str(mapped_index)] = override_dict


def apply_base_physics(
    meta: AnimationMeta, values: FramePhysicsValues, *, is_living: bool
) -> None:
    """Applies `values` as the base metadata of `meta`, preserving per-frame triggers."""
    meta.anchor_x = values.anchor_x
    meta.anchor_y = values.anchor_y
    meta.hitbox_x = values.hitbox_x
    meta.hitbox_y = values.hitbox_y
    meta.hitbox_w = values.hitbox_w
    meta.hitbox_h = values.hitbox_h
    meta.hitbox_shape = normalize_hitbox_shape(values.hitbox_shape).value
    if is_living:
        meta.has_hold_point = values.has_hold_point
        meta.hold_x = values.hold_x
        meta.hold_y = values.hold_y
    meta.extra_hitboxes = normalize_extra_hitboxes(values.clone_extra_hitboxes())

    preserved_triggers: dict[str, list[str]] = {
        k: trigs
        for k, ov in meta.frame_overrides.items()
        if (trigs := normalize_frame_triggers(ov.get("triggers")))
    }
    meta.frame_overrides.clear()
    for k, trig_list in preserved_triggers.items():
        meta.frame_overrides[k] = {"triggers": trig_list}


def magic_propagate_hitboxes(
    meta: AnimationMeta,
    target_hw: int,
    target_hh: int,
    *,
    hitbox_shape: str = HitboxShapeKind.RECT.value,
) -> None:
    """Bottom-centers a `target_hw x target_hh` hitbox on each frame's anchor."""
    def _calc_pos(ax: int, ay: int) -> tuple[int, int]:
        return ax - (target_hw // 2), ay - target_hh

    norm_shape: str = normalize_hitbox_shape(hitbox_shape).value
    meta.hitbox_w = target_hw
    meta.hitbox_h = target_hh
    meta.hitbox_shape = norm_shape
    meta.hitbox_x, meta.hitbox_y = _calc_pos(meta.anchor_x, meta.anchor_y)

    for override in meta.frame_overrides.values():
        ax: int = override.get("anchor_x", meta.anchor_x)
        ay: int = override.get("anchor_y", meta.anchor_y)
        hx, hy = _calc_pos(ax, ay)
        override["hitbox_w"] = target_hw
        override["hitbox_h"] = target_hh
        override["hitbox_shape"] = norm_shape
        override["hitbox_x"] = hx
        override["hitbox_y"] = hy
