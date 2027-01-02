"""Typed attribute base class shared by all SandboxSolver mixins."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from PySide6.QtCore import QRect, QRectF
    from ...api.sandbox import SandboxMaterialDTO


class SandboxSolverBase:
    """Declares flat-array buffers and spatial grid fields for strict mixin typing."""

    xs: list[float]
    ys: list[float]
    vxs: list[float]
    vys: list[float]
    densities: list[float]
    type_slots: list[int]
    _materials: list[SandboxMaterialDTO]
    _type_id_to_slot: dict[str, int]
    _active_slot: int
    max_particles: int
    _recycle_cursor: int

    # Cached static boundary particles sampled along obstacle perimeters
    _wall_xs: list[float]
    _wall_ys: list[float]
    _wall_cache_key: Optional[tuple[tuple[int, int, int, int], ...]]
    _wall_step_key: int

    # Flat spatial hash grids (mobile & static walls kept separate)
    _cell_head: list[int]
    _particle_next: list[int]
    _used_cells: list[int]
    _wall_head: list[int]
    _wall_next: list[int]
    _used_wall_cells: list[int]
    _grid_cols: int
    _grid_rows: int
    _cell_size: float
    _grid_count: int
    _wall_grid_dirty: bool
    _wall_version: int
    _last_backend: str

    # Cached active pairs from Pass 1 (reused across ticks)
    _pair_i: list[int]
    _pair_j: list[int]
    _pair_nx: list[float]
    _pair_ny: list[float]
    _pair_q: list[float]

    _wpair_i: list[int]
    _wpair_nx: list[float]
    _wpair_ny: list[float]
    _wpair_q: list[float]

    _last_active_bounds: Optional[QRectF]
    _solid_hitbox_rects: list[QRect]
    _solid_rects_dirty: bool
    _solid_hitbox_radius_key: int

    @property
    def material(self) -> SandboxMaterialDTO:
        return self._materials[self._active_slot]

    def _rebuild_mobile_grid(self) -> None:
        raise NotImplementedError
