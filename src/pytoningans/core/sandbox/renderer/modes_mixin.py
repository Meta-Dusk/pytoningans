"""Hybrid smooth, pixel/voxel, droplet, ASCII, emitter, and reticle render modes mixin."""
from __future__ import annotations

import math
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap

from ...api.sandbox import SandboxMaterialPhase, SandboxToolMode
from .base import SandboxRendererBase
from .types import (
    METABALL_SCALE,
    TOOL_RETICLE_COLORS,
    CellCounts,
    CellSlotCounts,
    GridCell,
    PowderPoint,
    SlotPointsMap,
)

if TYPE_CHECKING:
    from ...api import SandboxEmitterInfo

__all__ = ["RenderModesMixin"]


class RenderModesMixin(SandboxRendererBase):
    """Implements phase-aware sprite, voxel, droplet, ASCII, and overlay rendering."""

    def _paint_sprite_slots(
        self, painter: QPainter, slot_map: SlotPointsMap, r_key: int, px_scale: int, attr: str
    ) -> None:
        solver = self.simulation.solver
        draw_pix = painter.drawPixmap
        for sl, pts in slot_map.items():
            pix: QPixmap = getattr(
                self._ensure_slot_assets(sl, solver.get_material_by_slot(sl), r_key, px_scale),
                attr,
            )
            half_w: int = pix.width() // 2
            half_h: int = pix.height() // 2
            for px, py in pts:
                draw_pix(int(px) - half_w, int(py) - half_h, pix)

    def _paint_powders(
        self,
        painter: QPainter,
        powders: list[PowderPoint],
        r_key: int,
        px_scale: int,
    ) -> None:
        if not powders:
            return
        solver = self.simulation.solver
        grain_map: dict[int, list[QPixmap]] = {
            sl: self._ensure_slot_assets(
                sl, solver.get_material_by_slot(sl), r_key, px_scale
            ).grain_pixmaps
            for sl in {entry[3] for entry in powders}
        }
        draw_pix = painter.drawPixmap
        for idx, px, py, sl in powders:
            variants = grain_map[sl]
            pix = variants[idx % len(variants)]
            draw_pix(int(px) - pix.width() // 2, int(py) - pix.height() // 2, pix)

    def _paint_hybrid_smooth(
        self, painter: QPainter, r_key: int, px_scale: int
    ) -> None:
        solids, liquids, powders, gases = self._partition_by_phase()
        self._paint_sprite_slots(painter, solids, r_key, px_scale, "solid_pixmap")
        self._paint_liquid_density(
            painter, liquids, self._metaball_stamp, 1.0 / METABALL_SCALE,
            r_key, px_scale, smooth=True,
        )
        self._paint_powders(painter, powders, r_key, px_scale)
        self._paint_sprite_slots(painter, gases, r_key, px_scale, "gas_pixmap")

    def _stamp_voxel_footprint(
        self,
        draw_pix,
        occupied: set[GridCell],
        variants: list[QPixmap],
        px: float,
        py: float,
        sz: int,
        cover_r: float,
        is_solid: bool,
    ) -> None:
        gx0: int = int(math.floor((px - cover_r) / sz))
        gx1: int = int(math.floor((px + cover_r) / sz))
        gy0: int = int(math.floor((py - cover_r) / sz))
        gy1: int = int(math.floor((py + cover_r) / sz))
        thresh2: float = (cover_r + sz * 0.35) ** 2
        vlen: int = len(variants)
        for gy in range(gy0, gy1 + 1):
            cy: float = (gy + 0.5) * sz
            dy: float = cy - py
            dy2: float = dy * dy
            for gx in range(gx0, gx1 + 1):
                cell: GridCell = (gx, gy)
                if cell in occupied:
                    continue
                cx: float = (gx + 0.5) * sz
                dx: float = cx - px
                if dx * dx + dy2 > thresh2:
                    continue
                occupied.add(cell)
                v_idx: int = (gx + gy) % vlen if is_solid else (gx * 7 + gy * 13) % vlen
                draw_pix(gx * sz, gy * sz, variants[v_idx])

    def _paint_voxel_group(
        self,
        painter: QPainter,
        slot_map: SlotPointsMap,
        occupied: set[GridCell],
        r_key: int,
        px_scale: int,
    ) -> None:
        if not slot_map:
            return
        solver = self.simulation.solver
        sz: int = max(2, px_scale)
        draw_pix = painter.drawPixmap
        for sl, pts in slot_map.items():
            mat = solver.get_material_by_slot(sl)
            phase: SandboxMaterialPhase = mat.phase
            is_solid: bool = phase == SandboxMaterialPhase.SOLID
            if is_solid:
                cover_r: float = max(float(r_key) * 0.90, float(sz) * 0.50)
            elif phase == SandboxMaterialPhase.GAS:
                cover_r = max(float(r_key) * 0.85, float(sz) * 0.50)
            else:
                cover_r = max(float(r_key) * 0.65, float(sz) * 0.50)
            variants = self._ensure_slot_assets(sl, mat, r_key, px_scale).voxel_pixmaps
            for px, py in pts:
                self._stamp_voxel_footprint(
                    draw_pix, occupied, variants, px, py, sz, cover_r, is_solid
                )

    def _paint_pixel_mode(
        self, painter: QPainter, r_key: int, px_scale: int
    ) -> None:
        solids, liquids, powders, gases = self._partition_by_phase()
        powder_map: SlotPointsMap = {}
        for _idx, px, py, sl in powders:
            powder_map.setdefault(sl, []).append((px, py))
        occupied: set[GridCell] = set()
        self._paint_voxel_group(painter, solids, occupied, r_key, px_scale)
        self._paint_liquid_density(
            painter, liquids, self._pixel_stamp, float(px_scale),
            r_key, px_scale, smooth=False,
        )
        self._paint_voxel_group(painter, powder_map, occupied, r_key, px_scale)
        self._paint_voxel_group(painter, gases, occupied, r_key, px_scale)

    def _paint_droplets(
        self, painter: QPainter, exposed: QRectF, r_key: int, px_scale: int
    ) -> None:
        solver = self.simulation.solver
        xs: list[float] = solver.xs
        ys: list[float] = solver.ys
        slots: list[int] = solver.type_slots
        if not xs:
            return
        has_clip: bool = not exposed.isEmpty()
        pad: float = max(6.0, float(r_key) * 2.0)
        cl: float = exposed.left() - pad if has_clip else 0.0
        ct: float = exposed.top() - pad if has_clip else 0.0
        cr: float = exposed.right() + pad if has_clip else 0.0
        cb: float = exposed.bottom() + pad if has_clip else 0.0
        pix_map: dict[int, QPixmap] = {}
        for sl in set(slots):
            mat = solver.get_material_by_slot(sl)
            assets = self._ensure_slot_assets(sl, mat, r_key, px_scale)
            if mat.phase == SandboxMaterialPhase.SOLID:
                pix_map[sl] = assets.solid_pixmap
            elif mat.phase == SandboxMaterialPhase.POWDER:
                pix_map[sl] = assets.grain_pixmaps[0]
            elif mat.phase == SandboxMaterialPhase.GAS:
                pix_map[sl] = assets.gas_pixmap
            else:
                pix_map[sl] = assets.droplet_pixmap
        draw_pix = painter.drawPixmap
        for px, py, sl in zip(xs, ys, slots):
            if has_clip and (px < cl or px > cr or py < ct or py > cb):
                continue
            pix = pix_map[sl]
            draw_pix(int(px) - pix.width() // 2, int(py) - pix.height() // 2, pix)

    def _accumulate_ascii_cells(
        self, active: QRectF, cell: int, r_key: int
    ) -> tuple[CellCounts, CellSlotCounts]:
        solver = self.simulation.solver
        mats = solver._materials
        inv_cell: float = 1.0 / float(cell)
        min_x: float = active.left() - cell
        min_y: float = active.top() - cell
        max_x: float = active.right() + cell
        max_y: float = active.bottom() + cell
        solid_r: float = max(float(r_key) * 0.80, float(cell) * 0.50)

        counts: CellCounts = {}
        cell_slots: CellSlotCounts = {}
        get_cnt = counts.get
        for px, py, sl in zip(solver.xs, solver.ys, solver.type_slots):
            if px < min_x or px > max_x or py < min_y or py > max_y:
                continue
            if mats[sl].phase == SandboxMaterialPhase.SOLID:
                gx0: int = int(math.floor((px - solid_r) * inv_cell))
                gx1: int = int(math.floor((px + solid_r) * inv_cell))
                gy0: int = int(math.floor((py - solid_r) * inv_cell))
                gy1: int = int(math.floor((py + solid_r) * inv_cell))
                for gy in range(gy0, gy1 + 1):
                    for gx in range(gx0, gx1 + 1):
                        key: GridCell = (gx, gy)
                        counts[key] = get_cnt(key, 0) + 2
                        sc: dict[int, int] = cell_slots.setdefault(key, {})
                        sc[sl] = sc.get(sl, 0) + 2
                continue
            key = (int(px * inv_cell), int(py * inv_cell))
            counts[key] = get_cnt(key, 0) + 1
            sc = cell_slots.setdefault(key, {})
            sc[sl] = sc.get(sl, 0) + 1
        return counts, cell_slots

    def _paint_ascii(
        self, painter: QPainter, active: QRectF, r_key: int, px_scale: int
    ) -> None:
        solver = self.simulation.solver
        if not solver.xs:
            return
        cell: int = self._ascii_cell
        counts, cell_slots = self._accumulate_ascii_cells(active, cell, r_key)
        if not counts:
            return

        dom_slot: CellCounts = {
            k: max(sc, key=lambda s: sc[s]) for k, sc in cell_slots.items()
        }
        glyph_map: dict[int, list[QPixmap]] = {
            sl: self._ensure_slot_assets(
                sl, solver.get_material_by_slot(sl), r_key, px_scale
            ).ascii_glyphs
            for sl in set(dom_slot.values())
        }
        draw_pix = painter.drawPixmap
        for cell_key, cnt in counts.items():
            if cnt <= 0:
                continue
            glyphs = glyph_map[dom_slot[cell_key]]
            idx: int = cnt if cnt < len(glyphs) - 1 else len(glyphs) - 1
            draw_pix(cell_key[0] * cell, cell_key[1] * cell, glyphs[idx])

    def _paint_emitters(self, painter: QPainter) -> None:
        emitters: list[SandboxEmitterInfo] = self.simulation.list_emitters()
        if not emitters:
            return
        solver = self.simulation.solver
        for em in emitters:
            em_mat = solver.get_material(em.material_type)
            color = QColor(em_mat.highlight_color)
            color.setAlpha(210)
            painter.setPen(QPen(color, 2.0))
            painter.setBrush(QColor(em_mat.core_color))
            painter.drawEllipse(QPointF(em.x, em.y), 7.0, 7.0)
            mag: float = math.hypot(em.vx, em.vy)
            if mag > 1.0:
                dx: float = (em.vx / mag) * 12.0
                dy: float = (em.vy / mag) * 12.0
                painter.drawLine(QPointF(em.x, em.y), QPointF(em.x + dx, em.y + dy))

    def _paint_tool_reticle(self, painter: QPainter) -> None:
        tool: SandboxToolMode = self.simulation.active_tool
        cursor = self.simulation.cursor_pos
        if tool == SandboxToolMode.NONE or cursor is None:
            return
        col = QColor(TOOL_RETICLE_COLORS.get(tool, "#38bdf8"))
        col.setAlpha(215)
        painter.setPen(QPen(col, 2.0, Qt.PenStyle.DashLine))
        fill = QColor(col)
        fill.setAlpha(28)
        painter.setBrush(fill)
        rad: float = (
            self.simulation.brush_radius * 1.6
            if tool == SandboxToolMode.VORTEX
            else (16.0 if tool == SandboxToolMode.FAUCET else self.simulation.brush_radius)
        )
        painter.drawEllipse(QPointF(cursor[0], cursor[1]), rad, rad)
