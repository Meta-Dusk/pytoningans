"""Uniform spatial hash grid for fast O(N) broad-phase proximity and rect queries."""
from __future__ import annotations

import math
from typing import Optional


class SpatialHashGrid[T]:
    """Uniform spatial hash grid for fast O(N) broad-phase proximity and rect queries."""

    def __init__(self, *, cell_size: float = 128.0) -> None:
        self.cell_size: float = max(8.0, float(cell_size))
        self._inv_cell: float = 1.0 / self.cell_size
        self._cells: dict[tuple[int, int], list[T]] = {}

    def clear(self) -> None:
        self._cells.clear()

    def insert_point(self, item: T, x: float, y: float) -> None:
        key: tuple[int, int] = (
            math.floor(x * self._inv_cell),
            math.floor(y * self._inv_cell),
        )
        bucket: Optional[list[T]] = self._cells.get(key)
        if bucket is None:
            self._cells[key] = [item]
        else:
            bucket.append(item)

    def query_radius(self, x: float, y: float, radius: float) -> list[T]:
        inv: float = self._inv_cell
        min_cx: int = math.floor((x - radius) * inv)
        max_cx: int = math.floor((x + radius) * inv)
        min_cy: int = math.floor((y - radius) * inv)
        max_cy: int = math.floor((y + radius) * inv)
        results: list[T] = []
        cells = self._cells
        for cx in range(min_cx, max_cx + 1):
            for cy in range(min_cy, max_cy + 1):
                bucket = cells.get((cx, cy))
                if bucket is not None:
                    results.extend(bucket)
        return results

    def insert_rect(
        self,
        item: T,
        left: float,
        top: float,
        right: float,
        bottom: float,
    ) -> None:
        inv: float = self._inv_cell
        min_cx: int = math.floor(left * inv)
        max_cx: int = math.floor(right * inv)
        min_cy: int = math.floor(top * inv)
        max_cy: int = math.floor(bottom * inv)
        cells = self._cells
        for cx in range(min_cx, max_cx + 1):
            for cy in range(min_cy, max_cy + 1):
                key: tuple[int, int] = (cx, cy)
                bucket = cells.get(key)
                if bucket is None:
                    cells[key] = [item]
                else:
                    bucket.append(item)

    def query_rect(
        self,
        left: float,
        top: float,
        right: float,
        bottom: float,
    ) -> list[T]:
        inv: float = self._inv_cell
        min_cx: int = math.floor(left * inv)
        max_cx: int = math.floor(right * inv)
        min_cy: int = math.floor(top * inv)
        max_cy: int = math.floor(bottom * inv)
        results: list[T] = []
        seen: set[int] = set()
        cells = self._cells
        for cx in range(min_cx, max_cx + 1):
            for cy in range(min_cy, max_cy + 1):
                bucket = cells.get((cx, cy))
                if bucket is None:
                    continue
                for item in bucket:
                    item_id: int = id(item)
                    if item_id not in seen:
                        seen.add(item_id)
                        results.append(item)
        return results
