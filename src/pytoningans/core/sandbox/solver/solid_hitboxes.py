"""Greedy-meshed axis-aligned hitbox builder for static sandbox solid particles."""
from __future__ import annotations

import math
from typing import TYPE_CHECKING, Sequence

from PySide6.QtCore import QRect

from ...api.sandbox import SandboxMaterialPhase

if TYPE_CHECKING:
    from ...api.sandbox import SandboxMaterialDTO

__all__ = ["build_solid_hitbox_rects"]


def _row_to_runs(cols: set[int]) -> list[tuple[int, int]]:
    """Converts a set of integer column indices into maximal half-open runs `(x0, x1)`."""
    if not cols:
        return []
    ordered: list[int] = sorted(cols)
    runs: list[tuple[int, int]] = []
    start: int = ordered[0]
    prev: int = start
    for gx in ordered[1:]:
        if gx == prev + 1:
            prev = gx
            continue
        runs.append((start, prev + 1))
        start = gx
        prev = gx
    runs.append((start, prev + 1))
    return runs


def _collect_solid_rows(
    xs: Sequence[float],
    ys: Sequence[float],
    type_slots: Sequence[int],
    solid_flags: tuple[bool, ...],
    inv_cell: float,
    half: float,
) -> dict[int, set[int]]:
    row_cells: dict[int, set[int]] = {}
    slot_count: int = len(solid_flags)
    for px, py, sl in zip(xs, ys, type_slots):
        if sl < 0 or sl >= slot_count or not solid_flags[sl]:
            continue
        gx0: int = int(math.floor((px - half) * inv_cell))
        gx1: int = int(math.floor((px + half) * inv_cell))
        gy0: int = int(math.floor((py - half) * inv_cell))
        gy1: int = int(math.floor((py + half) * inv_cell))
        for gy in range(gy0, gy1 + 1):
            row: set[int] = row_cells.setdefault(gy, set())
            row.update(range(gx0, gx1 + 1))
    return row_cells


def _merge_rows_to_rects(
    row_cells: dict[int, set[int]], cell: int
) -> list[QRect]:
    if not row_cells:
        return []
    rects: list[QRect] = []
    active: dict[tuple[int, int], tuple[int, int]] = {}
    for gy in sorted(row_cells):
        runs: list[tuple[int, int]] = _row_to_runs(row_cells[gy])
        next_active: dict[tuple[int, int], tuple[int, int]] = {}
        for run in runs:
            span: tuple[int, int] | None = active.pop(run, None)
            if span is not None and span[1] == gy:
                next_active[run] = (span[0], gy + 1)
                continue
            if span is not None:
                rects.append(
                    QRect(
                        run[0] * cell,
                        span[0] * cell,
                        (run[1] - run[0]) * cell,
                        (span[1] - span[0]) * cell,
                    )
                )
            next_active[run] = (gy, gy + 1)
        for run, span in active.items():
            rects.append(
                QRect(
                    run[0] * cell,
                    span[0] * cell,
                    (run[1] - run[0]) * cell,
                    (span[1] - span[0]) * cell,
                )
            )
        active = next_active

    for run, span in active.items():
        rects.append(
            QRect(
                run[0] * cell,
                span[0] * cell,
                (run[1] - run[0]) * cell,
                (span[1] - span[0]) * cell,
            )
        )
    return rects


def build_solid_hitbox_rects(
    xs: Sequence[float],
    ys: Sequence[float],
    type_slots: Sequence[int],
    materials: Sequence[SandboxMaterialDTO],
    particle_radius: float,
) -> list[QRect]:
    """
    Rasterizes `SandboxMaterialPhase.SOLID` particles onto a coarse grid and
    greedy-merges adjacent cells into minimal axis-aligned `QRect` colliders.
    """
    if not xs or not materials:
        return []
    solid_flags: tuple[bool, ...] = tuple(
        mat.phase == SandboxMaterialPhase.SOLID for mat in materials
    )
    if not any(solid_flags):
        return []

    r: float = max(3.0, float(particle_radius))
    cell: int = max(4, int(round(r * 0.85)))
    inv_cell: float = 1.0 / float(cell)
    half: float = max(2.5, r * 0.62)
    row_cells: dict[int, set[int]] = _collect_solid_rows(
        xs, ys, type_slots, solid_flags, inv_cell, half
    )
    return _merge_rows_to_rects(row_cells, cell)
