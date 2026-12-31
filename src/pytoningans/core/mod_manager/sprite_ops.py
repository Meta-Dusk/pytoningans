"""Pure-core sprite sheet combining, trimming, resizing, padding, and flipping helpers."""
from __future__ import annotations

import math, shutil
from dataclasses import dataclass
from enum import StrEnum, unique
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QImage, QPainter

from .cache import clear_shared_cache

MAX_SPRITE_SHEET_DIM: int = 16384
MAX_CELL_PADDING_PX: int = 64


@unique
class CombineLayoutMode(StrEnum):
    """Layout strategies for combining multiple sprite sheets into one grid."""

    STACK_ROWS = "stack_rows"
    APPEND_HORIZONTAL = "append_horizontal"
    PACK_GRID = "pack_grid"


@unique
class CellAlignment(StrEnum):
    """Alignment of sliced frame content inside normalized output cells."""

    BOTTOM_CENTER = "bottom_center"
    CENTER = "center"
    TOP_LEFT = "top_left"


@dataclass(frozen=True, slots=True, kw_only=True)
class CombineSourceSheet:
    """Single source sprite sheet and its grid dimensions for combining."""

    label: str
    image: QImage
    columns: int = 1
    rows: int = 1
    source_path: Optional[Path] = None


@dataclass(frozen=True, slots=True, kw_only=True)
class CombineRowMapping:
    """Tracks where a source sheet row landed in the combined output grid."""

    label: str
    row_index: int
    start_frame: int
    end_frame: int


@dataclass(frozen=True, slots=True, kw_only=True)
class CombineSheetSpec:
    """Configuration describing how source sheets are combined into a single sheet."""

    sources: tuple[CombineSourceSheet, ...]
    layout_mode: CombineLayoutMode = CombineLayoutMode.STACK_ROWS
    alignment: CellAlignment = CellAlignment.BOTTOM_CENTER
    target_columns: int = 4
    padding_px: int = 0
    cell_width: int = 0
    cell_height: int = 0


@dataclass(frozen=True, slots=True, kw_only=True)
class CombineSheetResult:
    """Outcome of combining multiple sprite sheets."""

    success: bool
    image: Optional[QImage] = None
    columns: int = 0
    rows: int = 0
    cell_width: int = 0
    cell_height: int = 0
    row_mappings: tuple[CombineRowMapping, ...] = ()
    error: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class SheetTransformResult:
    """Outcome of a single-sheet trim, pad/crop, flip, or scale transform."""

    success: bool
    image: Optional[QImage] = None
    cell_width: int = 0
    cell_height: int = 0
    error: str = ""


def _compute_aligned_offset(
    cell_w: int,
    cell_h: int,
    content_w: int,
    content_h: int,
    padding_px: int,
    alignment: CellAlignment,
) -> tuple[int, int]:
    """Computes (dx, dy) to align content of size (content_w, content_h) in a cell."""
    if alignment == CellAlignment.TOP_LEFT:
        return padding_px, padding_px
    if alignment == CellAlignment.CENTER:
        return (cell_w - content_w) // 2, (cell_h - content_h) // 2
    # BOTTOM_CENTER
    return (cell_w - content_w) // 2, cell_h - padding_px - content_h


def _slice_source_cells(
    source: CombineSourceSheet,
) -> tuple[list[list[QImage]], int, int]:
    """Slices a source sheet into a rows x cols matrix of cell QImages."""
    cols: int = max(1, int(source.columns))
    rows: int = max(1, int(source.rows))
    img: QImage = source.image
    cell_w: int = max(1, img.width() // cols)
    cell_h: int = max(1, img.height() // rows)

    matrix: list[list[QImage]] = []
    for r in range(rows):
        row_cells: list[QImage] = []
        for c in range(cols):
            rect = QRect(c * cell_w, r * cell_h, cell_w, cell_h)
            row_cells.append(img.copy(rect))
        matrix.append(row_cells)
    return matrix, cell_w, cell_h


def combine_sprite_sheets(spec: CombineSheetSpec) -> CombineSheetResult:
    """Combines multiple sprite sheets into a single uniform ARGB32 grid sheet."""
    if not spec.sources:
        return CombineSheetResult(
            success=False, error="No source sprite sheets provided."
        )

    padding: int = max(0, min(MAX_CELL_PADDING_PX, int(spec.padding_px)))
    sliced_sources: list[tuple[CombineSourceSheet, list[list[QImage]], int, int]] = []
    max_src_w: int = 1
    max_src_h: int = 1

    for src in spec.sources:
        if src.image.isNull() or src.image.width() < 1 or src.image.height() < 1:
            return CombineSheetResult(
                success=False,
                error=f"Source '{src.label}' has an empty or invalid image.",
            )
        matrix, cw, ch = _slice_source_cells(src)
        sliced_sources.append((src, matrix, cw, ch))
        max_src_w = max(max_src_w, cw)
        max_src_h = max(max_src_h, ch)

    cell_w: int = (
        int(spec.cell_width) if spec.cell_width > 0 else max_src_w + (2 * padding)
    )
    cell_h: int = (
        int(spec.cell_height) if spec.cell_height > 0 else max_src_h + (2 * padding)
    )
    if cell_w < 1 or cell_h < 1:
        return CombineSheetResult(
            success=False, error="Output cell size must be positive."
        )

    row_mappings: list[CombineRowMapping] = []
    placements: list[tuple[int, int, QImage]] = []

    if spec.layout_mode == CombineLayoutMode.STACK_ROWS:
        out_cols: int = max(len(m[0]) for _, m, _, _ in sliced_sources)
        out_rows: int = sum(len(m) for _, m, _, _ in sliced_sources)
        cur_row: int = 0
        for src, matrix, _, _ in sliced_sources:
            for r_idx, row_cells in enumerate(matrix):
                for c_idx, cell_img in enumerate(row_cells):
                    placements.append((cur_row, c_idx, cell_img))
                label: str = (
                    src.label if len(matrix) == 1 else f"{src.label}_r{r_idx}"
                )
                row_mappings.append(
                    CombineRowMapping(
                        label=label,
                        row_index=cur_row,
                        start_frame=0,
                        end_frame=max(0, len(row_cells) - 1),
                    )
                )
                cur_row += 1
    elif spec.layout_mode == CombineLayoutMode.APPEND_HORIZONTAL:
        out_cols = sum(len(m[0]) for _, m, _, _ in sliced_sources)
        out_rows = max(len(m) for _, m, _, _ in sliced_sources)
        cur_col: int = 0
        for src, matrix, _, _ in sliced_sources:
            src_cols: int = len(matrix[0])
            for r_idx, row_cells in enumerate(matrix):
                for c_idx, cell_img in enumerate(row_cells):
                    placements.append((r_idx, cur_col + c_idx, cell_img))
            row_mappings.append(
                CombineRowMapping(
                    label=src.label,
                    row_index=0,
                    start_frame=cur_col,
                    end_frame=max(cur_col, cur_col + src_cols - 1),
                )
            )
            cur_col += src_cols
    else:  # PACK_GRID
        flat_cells: list[QImage] = [
            cell_img
            for _, matrix, _, _ in sliced_sources
            for row_cells in matrix
            for cell_img in row_cells
        ]
        total: int = len(flat_cells)
        out_cols = max(1, min(max(1, int(spec.target_columns)), total))
        out_rows = math.ceil(total / out_cols)
        for idx, cell_img in enumerate(flat_cells):
            placements.append((idx // out_cols, idx % out_cols, cell_img))

    out_w: int = out_cols * cell_w
    out_h: int = out_rows * cell_h
    if out_w > MAX_SPRITE_SHEET_DIM or out_h > MAX_SPRITE_SHEET_DIM:
        return CombineSheetResult(
            success=False,
            error=(
                f"Combined sheet ({out_w} x {out_h} px) exceeds maximum allowed "
                f"dimension ({MAX_SPRITE_SHEET_DIM} px)."
            ),
        )

    out_img = QImage(out_w, out_h, QImage.Format.Format_ARGB32)
    out_img.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out_img)
    for row_idx, col_idx, cell_img in placements:
        dx, dy = _compute_aligned_offset(
            cell_w, cell_h, cell_img.width(), cell_img.height(), padding, spec.alignment
        )
        cell_rect = QRect(col_idx * cell_w, row_idx * cell_h, cell_w, cell_h)
        painter.setClipRect(cell_rect)
        painter.drawImage(cell_rect.x() + dx, cell_rect.y() + dy, cell_img)
    painter.end()

    return CombineSheetResult(
        success=True,
        image=out_img,
        columns=out_cols,
        rows=out_rows,
        cell_width=cell_w,
        cell_height=cell_h,
        row_mappings=tuple(row_mappings),
    )


def _find_opaque_bounds(cell: QImage) -> Optional[QRect]:
    """Finds the tight bounding rectangle of non-transparent pixels in `cell`."""
    if cell.isNull() or cell.width() < 1 or cell.height() < 1:
        return None
    rgba: QImage = cell.convertToFormat(QImage.Format.Format_RGBA8888)
    w: int = rgba.width()
    h: int = rgba.height()
    bpl: int = rgba.bytesPerLine()
    raw = bytes(rgba.constBits())

    min_x: int = w
    max_x: int = -1
    min_y: int = h
    max_y: int = -1

    row_len: int = w * 4
    for y in range(h):
        start: int = y * bpl
        alpha_slice: bytes = raw[start + 3 : start + row_len : 4]
        if not any(alpha_slice):
            continue
        if y < min_y:
            min_y = y
        max_y = y
        for x, a in enumerate(alpha_slice):
            if a:
                if x < min_x:
                    min_x = x
                if x > max_x:
                    max_x = x

    if max_x < min_x or max_y < min_y:
        return None
    return QRect(min_x, min_y, (max_x - min_x) + 1, (max_y - min_y) + 1)


def trim_and_normalize_cells(
    image: QImage,
    columns: int,
    rows: int,
    *,
    padding_px: int = 0,
    alignment: CellAlignment = CellAlignment.BOTTOM_CENTER,
) -> SheetTransformResult:
    """Tightly trims transparent borders per cell and normalizes all cells uniformly."""
    if image.isNull() or image.width() < 1 or image.height() < 1:
        return SheetTransformResult(success=False, error="Sprite sheet image is empty.")

    cols: int = max(1, int(columns))
    r_count: int = max(1, int(rows))
    padding: int = max(0, min(MAX_CELL_PADDING_PX, int(padding_px)))
    src_cell_w: int = max(1, image.width() // cols)
    src_cell_h: int = max(1, image.height() // r_count)

    cropped_cells: list[tuple[int, int, Optional[QImage]]] = []
    max_w: int = 0
    max_h: int = 0

    for r in range(r_count):
        for c in range(cols):
            cell_img: QImage = image.copy(
                QRect(c * src_cell_w, r * src_cell_h, src_cell_w, src_cell_h)
            )
            bounds: Optional[QRect] = _find_opaque_bounds(cell_img)
            if bounds is None:
                cropped_cells.append((r, c, None))
                continue
            trimmed: QImage = cell_img.copy(bounds)
            max_w = max(max_w, trimmed.width())
            max_h = max(max_h, trimmed.height())
            cropped_cells.append((r, c, trimmed))

    if max_w < 1 or max_h < 1:
        return SheetTransformResult(
            success=True,
            image=image.copy(),
            cell_width=src_cell_w,
            cell_height=src_cell_h,
        )

    new_cell_w: int = max_w + (2 * padding)
    new_cell_h: int = max_h + (2 * padding)
    out_w: int = cols * new_cell_w
    out_h: int = r_count * new_cell_h
    if out_w > MAX_SPRITE_SHEET_DIM or out_h > MAX_SPRITE_SHEET_DIM:
        return SheetTransformResult(
            success=False,
            error=(
                f"Trimmed sheet ({out_w} x {out_h} px) exceeds maximum allowed "
                f"dimension ({MAX_SPRITE_SHEET_DIM} px)."
            ),
        )

    out_img = QImage(out_w, out_h, QImage.Format.Format_ARGB32)
    out_img.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out_img)
    for r, c, trimmed_opt in cropped_cells:
        if trimmed_opt is None:
            continue
        dx, dy = _compute_aligned_offset(
            new_cell_w,
            new_cell_h,
            trimmed_opt.width(),
            trimmed_opt.height(),
            padding,
            alignment,
        )
        painter.drawImage((c * new_cell_w) + dx, (r * new_cell_h) + dy, trimmed_opt)
    painter.end()

    return SheetTransformResult(
        success=True,
        image=out_img,
        cell_width=new_cell_w,
        cell_height=new_cell_h,
    )


def pad_or_crop_cells(
    image: QImage,
    columns: int,
    rows: int,
    *,
    new_cell_w: int,
    new_cell_h: int,
    alignment: CellAlignment = CellAlignment.BOTTOM_CENTER,
) -> SheetTransformResult:
    """Resizes each cell canvas (padding or cropping without stretching content)."""
    if image.isNull() or image.width() < 1 or image.height() < 1:
        return SheetTransformResult(success=False, error="Sprite sheet image is empty.")
    if new_cell_w < 1 or new_cell_h < 1:
        return SheetTransformResult(success=False, error="Cell dimensions must be >= 1.")

    cols: int = max(1, int(columns))
    r_count: int = max(1, int(rows))
    out_w: int = cols * int(new_cell_w)
    out_h: int = r_count * int(new_cell_h)
    if out_w > MAX_SPRITE_SHEET_DIM or out_h > MAX_SPRITE_SHEET_DIM:
        return SheetTransformResult(
            success=False,
            error=(
                f"Output sheet ({out_w} x {out_h} px) exceeds maximum allowed "
                f"dimension ({MAX_SPRITE_SHEET_DIM} px)."
            ),
        )

    src_cell_w: int = max(1, image.width() // cols)
    src_cell_h: int = max(1, image.height() // r_count)

    out_img = QImage(out_w, out_h, QImage.Format.Format_ARGB32)
    out_img.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out_img)
    for r in range(r_count):
        for c in range(cols):
            cell_img: QImage = image.copy(
                QRect(c * src_cell_w, r * src_cell_h, src_cell_w, src_cell_h)
            )
            dx, dy = _compute_aligned_offset(
                new_cell_w, new_cell_h, src_cell_w, src_cell_h, 0, alignment
            )
            dest_rect = QRect(c * new_cell_w, r * new_cell_h, new_cell_w, new_cell_h)
            painter.setClipRect(dest_rect)
            painter.drawImage(dest_rect.x() + dx, dest_rect.y() + dy, cell_img)
    painter.end()

    return SheetTransformResult(
        success=True,
        image=out_img,
        cell_width=int(new_cell_w),
        cell_height=int(new_cell_h),
    )


def transform_sheet_cells(
    image: QImage,
    columns: int,
    rows: int,
    *,
    flip_horizontal: bool = False,
    flip_vertical: bool = False,
) -> SheetTransformResult:
    """Flips each cell individually in place without reordering cells in the grid."""
    if image.isNull() or image.width() < 1 or image.height() < 1:
        return SheetTransformResult(success=False, error="Sprite sheet image is empty.")

    cols: int = max(1, int(columns))
    r_count: int = max(1, int(rows))
    cell_w: int = max(1, image.width() // cols)
    cell_h: int = max(1, image.height() // r_count)

    if not flip_horizontal and not flip_vertical:
        return SheetTransformResult(
            success=True,
            image=image.copy(),
            cell_width=cell_w,
            cell_height=cell_h,
        )

    out_img = QImage(image.width(), image.height(), QImage.Format.Format_ARGB32)
    out_img.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out_img)
    for r in range(r_count):
        for c in range(cols):
            cell_img: QImage = image.copy(
                QRect(c * cell_w, r * cell_h, cell_w, cell_h)
            )
            if flip_horizontal:
                cell_img = cell_img.flipped(Qt.Orientation.Horizontal)
            if flip_vertical:
                cell_img = cell_img.flipped(Qt.Orientation.Vertical)
            painter.drawImage(c * cell_w, r * cell_h, cell_img)
    painter.end()

    return SheetTransformResult(
        success=True,
        image=out_img,
        cell_width=cell_w,
        cell_height=cell_h,
    )


def scale_sheet_image(
    image: QImage,
    new_width: int,
    new_height: int,
    *,
    smooth: bool = False,
) -> SheetTransformResult:
    """Scales a sprite sheet image with nearest-neighbor or smooth resampling."""
    if image.isNull() or image.width() < 1 or image.height() < 1:
        return SheetTransformResult(success=False, error="Sprite sheet image is empty.")
    target_w: int = int(new_width)
    target_h: int = int(new_height)
    if target_w < 1 or target_h < 1:
        return SheetTransformResult(success=False, error="Output size must be >= 1 px.")
    if target_w > MAX_SPRITE_SHEET_DIM or target_h > MAX_SPRITE_SHEET_DIM:
        return SheetTransformResult(
            success=False,
            error=(
                f"Target size ({target_w} x {target_h} px) exceeds maximum allowed "
                f"dimension ({MAX_SPRITE_SHEET_DIM} px)."
            ),
        )

    mode: Qt.TransformationMode = (
        Qt.TransformationMode.SmoothTransformation
        if smooth
        else Qt.TransformationMode.FastTransformation
    )
    scaled: QImage = image.scaled(
        target_w,
        target_h,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        mode,
    )
    if scaled.isNull():
        return SheetTransformResult(success=False, error="Failed to scale sprite sheet.")
    return SheetTransformResult(
        success=True,
        image=scaled,
        cell_width=target_w,
        cell_height=target_h,
    )


def save_sheet_image(
    target_path: Path,
    image: QImage,
    *,
    create_backup: bool = False,
) -> tuple[bool, str]:
    """Saves `image` to `target_path` as PNG and clears shared frame caches."""
    if image.isNull() or image.width() < 1 or image.height() < 1:
        return False, "Cannot save an empty sprite sheet."
    try:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        if create_backup and target_path.is_file():
            backup_path: Path = target_path.with_name(f"{target_path.name}.bak")
            shutil.copy2(target_path, backup_path)
        if not image.save(str(target_path), b"PNG"):
            return False, f"Failed to save image to '{target_path.name}'."
        clear_shared_cache()
        return True, f"Saved sprite sheet to '{target_path.name}'."
    except Exception as exc:
        return False, f"Failed to save sprite sheet: {exc}"
