from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Optional

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QPainter, QPixmap

from .cache import clear_shared_cache, shared_frame_cache
from .config_io import resolve_animation_meta
from .discovery import resolve_mod_path

if TYPE_CHECKING:
    from ..constants import AnimationMeta
    from .cache import CacheKey


@dataclass(frozen=True, slots=True, kw_only=True)
class BakeSheetResult:
    """Lightweight DTO describing the outcome of baking a sprite sheet."""

    success: bool
    sheet: Optional[QPixmap] = None
    columns: int = 0
    rows: int = 0


def _resolve_mod_dir(mods_dir: Path, current_mod_folder: str) -> Path:
    resolved_path = resolve_mod_path(mods_dir, current_mod_folder).mod_dir
    return (
        resolved_path if resolved_path is not None
        else (mods_dir / current_mod_folder)
    )


def resolve_dimensions(
    global_sheet: Optional[QPixmap],
    global_columns: int,
    global_rows: int,
    animations: dict[str, AnimationMeta],
) -> None:
    """Pre-computes tile, stride, and frame extraction dimensions for all animations."""
    if not global_sheet:
        return
    base_w: int = global_sheet.width() // max(1, global_columns)
    base_h: int = global_sheet.height() // max(1, global_rows)

    for meta in animations.values():
        meta.base_w = base_w
        meta.base_h = base_h
        meta.computed_stride_x = meta.cell_width if meta.cell_width > 0 else base_w
        meta.computed_stride_y = meta.cell_height if meta.cell_height > 0 else base_h
        meta.computed_w = meta.override_width if meta.override_width > 0 else meta.computed_stride_x
        meta.computed_h = meta.override_height if meta.override_height > 0 else meta.computed_stride_y


def get_frame(
    global_sheet: Optional[QPixmap],
    current_mod_name: str,
    animations: dict[str, AnimationMeta],
    state: str,
    tick_index: int,
    *,
    state_animations: Optional[dict[str, str]] = None,
    anim_override: Optional[str] = None,
) -> Optional[QPixmap]:
    """Crops and returns the specific animation frame from the sprite sheet with caching."""
    if not global_sheet:
        return None
    anim_meta: Optional[AnimationMeta] = resolve_animation_meta(
        animations,
        state_animations,
        state,
        anim_override=anim_override,
        fallback_first_frame=True,
    )
    if anim_meta is None:
        return None

    total_play_frames: int = max(1, (anim_meta.end_frame - anim_meta.start_frame) + 1)

    mapped_index: int = 0
    if anim_meta.loop:
        mapped_index = tick_index % total_play_frames
    else:
        mapped_index = min(tick_index, total_play_frames - 1)

    if anim_meta.reverse:
        mapped_index = (total_play_frames - 1) - mapped_index

    actual_sheet_index: int = anim_meta.start_frame + mapped_index

    final_w: int = anim_meta.computed_w
    final_h: int = anim_meta.computed_h
    stride_x: int = anim_meta.computed_stride_x or final_w
    stride_y: int = anim_meta.computed_stride_y or anim_meta.base_h

    x_pos: int = (actual_sheet_index * stride_x) + anim_meta.offset_x
    y_pos: int = (anim_meta.row * stride_y) + anim_meta.offset_y

    crop_rect = QRect(x_pos, y_pos, final_w, final_h)
    safe_rect: QRect = crop_rect.intersected(global_sheet.rect())

    if safe_rect.isEmpty(): return None

    cache_key: CacheKey = (
        current_mod_name,
        safe_rect.x(),
        safe_rect.y(),
        safe_rect.width(),
        safe_rect.height(),
    )

    if cache_key in shared_frame_cache:
        return shared_frame_cache[cache_key]

    frame: QPixmap = global_sheet.copy(safe_rect)
    shared_frame_cache[cache_key] = frame

    return frame


def bake_sprite_sheet(
    mods_dir: Path,
    current_mod_folder: str,
    global_sheet: Optional[QPixmap],
    global_columns: int,
    global_rows: int,
    animations: dict[str, AnimationMeta],
    save_callback: Optional[Callable[[], None]] = None,
) -> BakeSheetResult:
    """Permanently bakes all crop/stride settings into a new uniform sprite sheet file."""
    if not global_sheet:
        return BakeSheetResult(
            success=False, columns=global_columns, rows=global_rows
        )

    cols: int = max(1, global_columns)
    rows: int = max(1, global_rows)
    base_w: int = global_sheet.width() // cols
    base_h: int = global_sheet.height() // rows

    out_cols: int = max(
        cols,
        max((meta.end_frame + 1 for meta in animations.values()), default=cols),
    )
    out_rows: int = max(
        rows,
        max((meta.row + 1 for meta in animations.values()), default=rows),
    )

    new_cell_w, new_cell_h = 1, 1
    for meta in animations.values():
        stride_x: int = meta.cell_width if meta.cell_width > 0 else base_w
        stride_y: int = meta.cell_height if meta.cell_height > 0 else base_h
        w: int = meta.override_width if meta.override_width > 0 else stride_x
        h: int = meta.override_height if meta.override_height > 0 else stride_y
        new_cell_w = max(new_cell_w, w)
        new_cell_h = max(new_cell_h, h)

    new_sheet = QPixmap(new_cell_w * out_cols, new_cell_h * out_rows)
    new_sheet.fill(Qt.GlobalColor.transparent)
    painter = QPainter(new_sheet)

    painted_cells: set[tuple[int, int]] = set()

    for _, meta in animations.items():
        stride_x = meta.cell_width if meta.cell_width > 0 else base_w
        stride_y = meta.cell_height if meta.cell_height > 0 else base_h
        w = meta.override_width if meta.override_width > 0 else stride_x
        h = meta.override_height if meta.override_height > 0 else stride_y

        for sheet_idx in range(meta.start_frame, meta.end_frame + 1):
            cell_key: tuple[int, int] = (meta.row, sheet_idx)
            if cell_key in painted_cells:
                continue

            x_pos: int = (sheet_idx * stride_x) + meta.offset_x
            y_pos: int = (meta.row * stride_y) + meta.offset_y
            crop_rect = QRect(x_pos, y_pos, w, h).intersected(global_sheet.rect())

            if not crop_rect.isEmpty():
                frame: QPixmap = global_sheet.copy(crop_rect)
                dest_x: int = (sheet_idx * new_cell_w) + ((new_cell_w - frame.width()) // 2)
                dest_y: int = (meta.row * new_cell_h) + ((new_cell_h - frame.height()) // 2)
                painter.drawPixmap(dest_x, dest_y, frame)

            painted_cells.add(cell_key)

    painter.end()

    mod_path: Path = _resolve_mod_dir(mods_dir, current_mod_folder)
    sprite_path: Path = mod_path / "sprite_sheet.png"
    success: bool = new_sheet.save(str(sprite_path), "PNG")
    if not success:
        return BakeSheetResult(
            success=False, columns=global_columns, rows=global_rows
        )

    clear_shared_cache()

    for meta in animations.values():
        meta.offset_x = 0
        meta.offset_y = 0
        meta.override_width = 0
        meta.override_height = 0
        meta.cell_width = 0
        meta.cell_height = 0

    if save_callback is not None:
        save_callback()
    return BakeSheetResult(
        success=True, sheet=new_sheet, columns=out_cols, rows=out_rows
    )


def _scale_dim(value: int, factor: float) -> int:
    if value == 0:
        return 0
    return max(1, int(round(value * factor)))


def _scale_coord(value: int, factor: float) -> int:
    return int(round(value * factor))


def resize_sprite_sheet(
    mods_dir: Path,
    current_mod_folder: str,
    global_sheet: Optional[QPixmap],
    new_width: int,
    new_height: int,
    animations: dict[str, AnimationMeta],
    *,
    smooth: bool = False,
    scale_metadata: bool = True,
) -> tuple[bool, Optional[QPixmap]]:
    """Resizes sprite_sheet.png and optionally scales animation metadata proportionally."""
    if not global_sheet or global_sheet.isNull():
        return False, None
    if new_width < 1 or new_height < 1:
        return False, None

    old_w: int = max(1, global_sheet.width())
    old_h: int = max(1, global_sheet.height())
    transform_mode: Qt.TransformationMode = (
        Qt.TransformationMode.SmoothTransformation
        if smooth
        else Qt.TransformationMode.FastTransformation
    )
    scaled_img = global_sheet.toImage().scaled(
        new_width,
        new_height,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        transform_mode,
    )
    if scaled_img.isNull():
        return False, None

    scaled_pixmap: QPixmap = QPixmap.fromImage(scaled_img)
    mod_path: Path = _resolve_mod_dir(mods_dir, current_mod_folder)
    sprite_path: Path = mod_path / "sprite_sheet.png"
    if not scaled_pixmap.save(str(sprite_path), "PNG"):
        return False, None

    if scale_metadata:
        sx: float = new_width / old_w
        sy: float = new_height / old_h
        for meta in animations.values():
            meta.override_width = _scale_dim(meta.override_width, sx)
            meta.override_height = _scale_dim(meta.override_height, sy)
            meta.cell_width = _scale_dim(meta.cell_width, sx)
            meta.cell_height = _scale_dim(meta.cell_height, sy)
            meta.hitbox_w = _scale_dim(meta.hitbox_w, sx)
            meta.hitbox_h = _scale_dim(meta.hitbox_h, sy)

            meta.offset_x = _scale_coord(meta.offset_x, sx)
            meta.offset_y = _scale_coord(meta.offset_y, sy)
            meta.anchor_x = _scale_coord(meta.anchor_x, sx)
            meta.anchor_y = _scale_coord(meta.anchor_y, sy)
            meta.hitbox_x = _scale_coord(meta.hitbox_x, sx)
            meta.hitbox_y = _scale_coord(meta.hitbox_y, sy)
            meta.hold_x = _scale_coord(meta.hold_x, sx)
            meta.hold_y = _scale_coord(meta.hold_y, sy)

            for entry in meta.extra_hitboxes:
                if not isinstance(entry, dict): continue
                if "x" in entry:
                    entry["x"] = _scale_coord(int(entry["x"]), sx)
                if "y" in entry:
                    entry["y"] = _scale_coord(int(entry["y"]), sy)
                if "w" in entry:
                    entry["w"] = _scale_dim(int(entry["w"]), sx)
                if "h" in entry:
                    entry["h"] = _scale_dim(int(entry["h"]), sy)

            for ov in meta.frame_overrides.values():
                if not isinstance(ov, dict):
                    continue
                for key in ("anchor_x", "hitbox_x", "hold_x", "attack_x"):
                    if key in ov:
                        ov[key] = _scale_coord(int(ov[key]), sx)
                for key in ("anchor_y", "hitbox_y", "hold_y", "attack_y"):
                    if key in ov:
                        ov[key] = _scale_coord(int(ov[key]), sy)
                for key in ("hitbox_w", "attack_w"):
                    if key in ov:
                        ov[key] = _scale_dim(int(ov[key]), sx)
                for key in ("hitbox_h", "attack_h"):
                    if key in ov:
                        ov[key] = _scale_dim(int(ov[key]), sy)
                ov_extras = ov.get("extra_hitboxes")
                if not isinstance(ov_extras, list): continue
                for entry in ov_extras:
                    if not isinstance(entry, dict): continue
                    if "x" in entry:
                        entry["x"] = _scale_coord(int(entry["x"]), sx)
                    if "y" in entry:
                        entry["y"] = _scale_coord(int(entry["y"]), sy)
                    if "w" in entry:
                        entry["w"] = _scale_dim(int(entry["w"]), sx)
                    if "h" in entry:
                        entry["h"] = _scale_dim(int(entry["h"]), sy)

    clear_shared_cache()
    return True, scaled_pixmap

