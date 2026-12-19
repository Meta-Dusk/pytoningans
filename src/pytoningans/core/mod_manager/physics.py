from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Any
from PySide6.QtCore import QPoint, QRect

from ..constants import EntityType, ItemState
from .config_io import normalize_extra_hitboxes, resolve_animation_meta

if TYPE_CHECKING:
    from ..constants import AnimationMeta


# TODO: Remove entity_type parameter if can't be used in any way
def get_frame_physics(
    animations: dict[str, AnimationMeta],
    state: str,
    tick_index: int,
    is_static: bool = False,
    entity_type: str = EntityType.ENTITY,
    *,
    state_animations: Optional[dict[str, str]] = None,
    anim_override: Optional[str] = None,
) -> tuple[QPoint, QRect]:
    """Returns the (Anchor Point, Hitbox Rect) for the current frame."""
    anim_meta: Optional[AnimationMeta] = resolve_animation_meta(
        animations,
        state_animations,
        state,
        anim_override=anim_override,
        fallback_first_frame=not is_static,
    )
    if is_static:
        if anim_meta is None:
            anim_meta = (
                animations.get(ItemState.IDLE) or
                animations.get("idle") or
                animations.get("default") or
                next(iter(animations.values()), None)
            )
        if anim_meta is None:
            return QPoint(0, 0), QRect(0, 0, 50, 50)
        hw: int = anim_meta.hitbox_w if anim_meta.hitbox_w > 0 else anim_meta.computed_w
        hh: int = anim_meta.hitbox_h if anim_meta.hitbox_h > 0 else anim_meta.computed_h
        return QPoint(anim_meta.anchor_x, anim_meta.anchor_y), QRect(
            anim_meta.hitbox_x, anim_meta.hitbox_y, hw, hh
        )

    # Fallback defaults if state doesn't exist
    if anim_meta is None:
        return QPoint(0, 0), QRect(0, 0, 50, 50)

    total_play_frames: int = max(1, (anim_meta.end_frame - anim_meta.start_frame) + 1)

    # Calculate exactly which relative frame index we are playing
    mapped_index: int = (
        tick_index % total_play_frames
        if anim_meta.loop else
        min(tick_index, total_play_frames - 1)
    )
    if anim_meta.reverse:
        mapped_index = (total_play_frames - 1) - mapped_index

    # Start with the state's baseline physics
    ax, ay = anim_meta.anchor_x, anim_meta.anchor_y
    hx, hy = anim_meta.hitbox_x, anim_meta.hitbox_y
    hw, hh = anim_meta.hitbox_w, anim_meta.hitbox_h

    idle_name: Optional[str] = state_animations.get("idle") if state_animations else None
    idle_meta: Optional[AnimationMeta] = (
        (animations.get(idle_name) if idle_name else None)
        or animations.get("idle")
        or animations.get("default")
    )

    # If baseline anchor or hitbox is unset (0, 0), fallback to frame 0 override or idle state
    if ax == 0 and ay == 0:
        if "0" in anim_meta.frame_overrides:
            fo0 = anim_meta.frame_overrides["0"]
            ax = fo0.get("anchor_x", ax)
            ay = fo0.get("anchor_y", ay)
        if ax == 0 and ay == 0:
            if idle_meta is not None and idle_meta is not anim_meta:
                ax = idle_meta.anchor_x
                ay = idle_meta.anchor_y
                if ax == 0 and ay == 0 and "0" in idle_meta.frame_overrides:
                    ax = idle_meta.frame_overrides["0"].get("anchor_x", 0)
                    ay = idle_meta.frame_overrides["0"].get("anchor_y", 0)

    if hw == 0 or hh == 0:
        if "0" in anim_meta.frame_overrides:
            fo0 = anim_meta.frame_overrides["0"]
            hx = fo0.get("hitbox_x", hx)
            hy = fo0.get("hitbox_y", hy)
            hw = fo0.get("hitbox_w", hw)
            hh = fo0.get("hitbox_h", hh)
        if hw == 0 or hh == 0:
            if idle_meta is not None and idle_meta is not anim_meta:
                hx = idle_meta.hitbox_x
                hy = idle_meta.hitbox_y
                hw = idle_meta.hitbox_w
                hh = idle_meta.hitbox_h
                if (hw == 0 or hh == 0) and "0" in idle_meta.frame_overrides:
                    fo0 = idle_meta.frame_overrides["0"]
                    hx = fo0.get("hitbox_x", hx)
                    hy = fo0.get("hitbox_y", hy)
                    hw = fo0.get("hitbox_w", hw)
                    hh = fo0.get("hitbox_h", hh)

    # Apply per-frame overrides if the user edited this specific frame
    frame_key: str = str(mapped_index)
    if frame_key in anim_meta.frame_overrides:
        override = anim_meta.frame_overrides[frame_key]
        ax = override.get("anchor_x", ax)
        ay = override.get("anchor_y", ay)
        hx = override.get("hitbox_x", hx)
        hy = override.get("hitbox_y", hy)
        hw = override.get("hitbox_w", hw)
        hh = override.get("hitbox_h", hh)

    # If hitbox width/height are 0 (unconfigured), default to the full image cell
    if hw == 0 or hh == 0:
        hw = anim_meta.computed_w
        hh = anim_meta.computed_h

    return QPoint(ax, ay), QRect(hx, hy, hw, hh)


def get_frame_hold_point(
    animations: dict[str, AnimationMeta],
    state: str,
    tick_index: int,
    is_static: bool = False,
    entity_type: str = EntityType.ENTITY,
    *,
    state_animations: Optional[dict[str, str]] = None,
    anim_override: Optional[str] = None,
) -> Optional[QPoint]:
    """
    Returns the custom Item Hold Anchor Point for the current frame if configured, or None.
    """
    anim_meta: Optional[AnimationMeta] = resolve_animation_meta(
        animations,
        state_animations,
        state,
        anim_override=anim_override,
        fallback_first_frame=False,
    )
    if is_static:
        if anim_meta is None:
            anim_meta = (
                animations.get(ItemState.IDLE)
                or animations.get("idle")
                or animations.get("default")
                or next(iter(animations.values()), None)
            )
        if anim_meta is None or not anim_meta.has_hold_point:
            return None
        return QPoint(anim_meta.hold_x, anim_meta.hold_y)

    if anim_meta is None:
        return None

    total_play_frames: int = max(1, (anim_meta.end_frame - anim_meta.start_frame) + 1)
    mapped_index: int = (
        tick_index % total_play_frames
        if anim_meta.loop else
        min(tick_index, total_play_frames - 1)
    )
    if anim_meta.reverse:
        mapped_index = (total_play_frames - 1) - mapped_index

    has_hold: bool = anim_meta.has_hold_point
    hx, hy = anim_meta.hold_x, anim_meta.hold_y

    frame_key: str = str(mapped_index)
    if frame_key in anim_meta.frame_overrides:
        override: dict[str, Any] = anim_meta.frame_overrides[frame_key]
        if "has_hold_point" in override:
            has_hold = bool(override["has_hold_point"])
        hx = override.get("hold_x", hx)
        hy = override.get("hold_y", hy)

    if not has_hold:
        return None

    return QPoint(hx, hy)


# TODO: Remove entity_type parameter if can't be used in any way
def get_frame_extra_hitboxes(
    animations: dict[str, AnimationMeta],
    state: str,
    tick_index: int,
    is_static: bool = False,
    entity_type: str = EntityType.ENTITY,
    *,
    state_animations: Optional[dict[str, str]] = None,
    anim_override: Optional[str] = None,
) -> list[tuple[str, QRect]]:
    """Returns normalized (tag, QRect) extra/compound hitboxes for the current frame."""
    anim_meta: Optional[AnimationMeta] = resolve_animation_meta(
        animations,
        state_animations,
        state,
        anim_override=anim_override,
        fallback_first_frame=not is_static,
    )
    if is_static:
        if anim_meta is None:
            anim_meta = (
                animations.get(ItemState.IDLE) or
                animations.get("idle") or
                animations.get("default") or
                next(iter(animations.values()), None)
            )
        if anim_meta is None:
            return []
        return [
            (e["tag"], QRect(e["x"], e["y"], e["w"], e["h"]))
            for e in normalize_extra_hitboxes(anim_meta.extra_hitboxes)
        ]

    if anim_meta is None:
        return []

    total_play_frames: int = max(1, (anim_meta.end_frame - anim_meta.start_frame) + 1)
    mapped_index: int = (
        tick_index % total_play_frames
        if anim_meta.loop else
        min(tick_index, total_play_frames - 1)
    )
    if anim_meta.reverse:
        mapped_index = (total_play_frames - 1) - mapped_index

    raw_list: Any = anim_meta.extra_hitboxes
    frame_key: str = str(mapped_index)
    if frame_key in anim_meta.frame_overrides:
        override: dict[str, Any] = anim_meta.frame_overrides[frame_key]
        if "extra_hitboxes" in override:
            raw_list = override["extra_hitboxes"]

    return [
        (e["tag"], QRect(e["x"], e["y"], e["w"], e["h"]))
        for e in normalize_extra_hitboxes(raw_list)
    ]
