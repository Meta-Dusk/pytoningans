"""Spatial hash grid management and static boundary particle sampling."""
from __future__ import annotations

import math
from typing import TYPE_CHECKING, Sequence

from .base import SandboxSolverBase
from .constants import MAX_WALL_PARTICLES

if TYPE_CHECKING:
    from .constants import RectBounds


def _clamp_cell(coord: float, inv_cs: float, max_idx: int) -> int:
    idx: int = int(coord * inv_cs)
    if idx < 0:
        return 0
    if idx > max_idx:
        return max_idx
    return idx


def _append_rect_perimeter(
    wxs: list[float],
    wys: list[float],
    ol: int,
    ot: int,
    or_: int,
    ob: int,
    step: float,
) -> None:
    fl: float = float(ol)
    ft: float = float(ot)
    fr: float = float(or_)
    fb: float = float(ob)
    nx_count: int = max(1, int(round((fr - fl) / step)))
    ny_count: int = max(1, int(round((fb - ft) / step)))
    dx: float = (fr - fl) / float(nx_count)
    dy: float = (fb - ft) / float(ny_count)

    for k in range(nx_count + 1):
        px: float = fl + k * dx
        wxs.append(px)
        wys.append(ft)
        wxs.append(px)
        wys.append(fb)
    for k in range(1, ny_count):
        py: float = ft + k * dy
        wxs.append(fl)
        wys.append(py)
        wxs.append(fr)
        wys.append(py)


class SandboxGridMixin(SandboxSolverBase):
    """Handles flat mobile/wall spatial hash grids and circle neighborhood queries."""

    def _clear_mobile_grid(self) -> None:
        head: list[int] = self._cell_head
        used: list[int] = self._used_cells
        if not used:
            return
        for cell_idx in used:
            head[cell_idx] = -1
        used.clear()

    def _clear_wall_grid(self) -> None:
        whead: list[int] = self._wall_head
        wused: list[int] = self._used_wall_cells
        if not wused:
            return
        for cell_idx in wused:
            whead[cell_idx] = -1
        wused.clear()

    def _sync_wall_particles(
        self,
        rects: Sequence[RectBounds],
        wall_step: float,
    ) -> None:
        step_i: int = max(8, int(round(wall_step)))
        key: tuple[tuple[int, int, int, int], ...] = tuple(
            (int(round(ol)), int(round(ot)), int(round(or_)), int(round(ob)))
            for ol, ot, or_, ob in rects
            if or_ > ol and ob > ot
        )
        if key == self._wall_cache_key and step_i == self._wall_step_key:
            return
        self._wall_cache_key = key
        self._wall_step_key = step_i
        self._wall_grid_dirty = True

        wxs: list[float] = []
        wys: list[float] = []
        if not key:
            self._wall_xs = wxs
            self._wall_ys = wys
            return

        total_perim: float = sum(
            2.0 * ((or_ - ol) + (ob - ot)) for ol, ot, or_, ob in key
        )
        step: float = float(step_i)
        if total_perim / step > MAX_WALL_PARTICLES:
            step = total_perim / float(MAX_WALL_PARTICLES)

        for ol, ot, or_, ob in key:
            _append_rect_perimeter(wxs, wys, ol, ot, or_, ob, step)

        self._wall_xs = wxs
        self._wall_ys = wys

    def _ensure_grid_dims(
        self, bounds_w: float, bounds_h: float, cell_size: float
    ) -> None:
        cols: int = max(1, int(math.ceil(max(1.0, bounds_w) / cell_size)) + 2)
        rows: int = max(1, int(math.ceil(max(1.0, bounds_h) / cell_size)) + 2)
        needed: int = cols * rows
        if (
            cols == self._grid_cols and
            rows == self._grid_rows and
            abs(cell_size - self._cell_size) <= 1e-3 and
            len(self._cell_head) >= needed
        ):
            return
        self._grid_cols = cols
        self._grid_rows = rows
        self._cell_size = cell_size
        self._cell_head = [-1] * needed
        self._used_cells.clear()
        self._wall_head = [-1] * needed
        self._used_wall_cells.clear()
        self._wall_grid_dirty = True

    def _rebuild_mobile_grid(self) -> None:
        self._clear_mobile_grid()
        n_total: int = len(self.xs)
        if len(self._particle_next) < n_total:
            self._particle_next.extend([-1] * (n_total - len(self._particle_next)))

        inv_cs: float = 1.0 / self._cell_size
        cols: int = self._grid_cols
        max_cx: int = cols - 1
        max_cy: int = self._grid_rows - 1
        head: list[int] = self._cell_head
        pnext: list[int] = self._particle_next
        used: list[int] = self._used_cells
        xs: list[float] = self.xs
        ys: list[float] = self.ys

        used_app = used.append
        for i in range(n_total):
            cx: int = int(xs[i] * inv_cs)
            if cx < 0:
                cx = 0
            elif cx > max_cx:
                cx = max_cx
            cy: int = int(ys[i] * inv_cs)
            if cy < 0:
                cy = 0
            elif cy > max_cy:
                cy = max_cy
            cell_idx: int = cy * cols + cx
            prev: int = head[cell_idx]
            if prev == -1:
                used_app(cell_idx)
            pnext[i] = prev
            head[cell_idx] = i

        self._grid_count = n_total

    def _rebuild_wall_grid_if_dirty(self) -> None:
        if not self._wall_grid_dirty:
            return
        self._wall_grid_dirty = False
        self._wall_version += 1
        self._clear_wall_grid()
        n_wall: int = len(self._wall_xs)
        if n_wall == 0:
            return
        if len(self._wall_next) < n_wall:
            self._wall_next.extend([-1] * (n_wall - len(self._wall_next)))

        inv_cs: float = 1.0 / self._cell_size
        cols: int = self._grid_cols
        max_cx: int = cols - 1
        max_cy: int = self._grid_rows - 1
        whead: list[int] = self._wall_head
        wnext: list[int] = self._wall_next
        wused: list[int] = self._used_wall_cells
        wxs: list[float] = self._wall_xs
        wys: list[float] = self._wall_ys

        for wi in range(n_wall):
            cx: int = _clamp_cell(wxs[wi], inv_cs, max_cx)
            cy: int = _clamp_cell(wys[wi], inv_cs, max_cy)
            cell_idx: int = cy * cols + cx
            prev: int = whead[cell_idx]
            if prev == -1:
                wused.append(cell_idx)
            wnext[wi] = prev
            whead[cell_idx] = wi

    def _append_cell_circle_hits(
        self,
        cell_idx: int,
        x: float,
        y: float,
        r2: float,
        hits: list[int],
    ) -> None:
        xs: list[float] = self.xs
        ys: list[float] = self.ys
        pnext: list[int] = self._particle_next
        i: int = self._cell_head[cell_idx]
        while i != -1:
            dx: float = xs[i] - x
            dy: float = ys[i] - y
            if dx * dx + dy * dy <= r2:
                hits.append(i)
            i = pnext[i]

    def _collect_in_circle_grid(self, x: float, y: float, radius: float) -> list[int]:
        inv_cs: float = 1.0 / self._cell_size
        cols: int = self._grid_cols
        max_cx: int = cols - 1
        max_cy: int = self._grid_rows - 1
        x0: int = _clamp_cell(x - radius, inv_cs, max_cx)
        x1: int = _clamp_cell(x + radius, inv_cs, max_cx)
        y0: int = _clamp_cell(y - radius, inv_cs, max_cy)
        y1: int = _clamp_cell(y + radius, inv_cs, max_cy)
        r2: float = radius * radius
        hits: list[int] = []
        for ny_cell in range(y0, y1 + 1):
            row_off: int = ny_cell * cols
            for nx_cell in range(x0, x1 + 1):
                self._append_cell_circle_hits(row_off + nx_cell, x, y, r2, hits)
        return hits

    def _collect_in_circle(self, x: float, y: float, radius: float) -> list[int]:
        """Returns particle indices within circle, using spatial grid when valid."""
        n: int = len(self.xs)
        if n == 0 or radius <= 0.0:
            return []
        if self._grid_count == n and self._grid_cols > 0:
            return self._collect_in_circle_grid(x, y, radius)
        r2: float = radius * radius
        xs: list[float] = self.xs
        ys: list[float] = self.ys
        return [
            i for i in range(n) if (xs[i] - x) ** 2 + (ys[i] - y) ** 2 <= r2
        ]
