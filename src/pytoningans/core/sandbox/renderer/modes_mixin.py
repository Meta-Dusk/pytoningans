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

    def _paint_voxel_group(
        self, painter: QPainter, slot_map: SlotPointsMap, r_key: int, px_scale: int
    ) -> None:
        if not slot_map:
            return
        solver = self.simulation.solver
        sz: int = max(2, px_scale)
        occupied: set[GridCell] = set()
        draw_pix = painter.drawPixmap
        for sl, pts in slot_map.items():
            variants = self._ensure_slot_assets(
                sl, solver.get_material_by_slot(sl), r_key, px_scale
            ).voxel_pixmaps
            for idx, (px, py) in enumerate(pts):
                gx: int = int(px // sz)
                gy: int = int(py // sz)
                cell: GridCell = (gx, gy)
                if cell in occupied:
                    continue
                occupied.add(cell)
                draw_pix(gx * sz, gy * sz, variants[idx % len(variants)])

    def _paint_pixel_mode(
        self, painter: QPainter, r_key: int, px_scale: int
    ) -> None:
        solids, liquids, powders, gases = self._partition_by_phase()
        powder_map: SlotPointsMap = {}
        for _idx, px, py, sl in powders:
            powder_map.setdefault(sl, []).append((px, py))
        self._paint_voxel_group(painter, solids, r_key, px_scale)
        self._paint_liquid_density(
            painter, liquids, self._pixel_stamp, float(px_scale),
            r_key, px_scale, smooth=False,
        )
        self._paint_voxel_group(painter, powder_map, r_key, px_scale)
        self._paint_voxel_group(painter, gases, r_key, px_scale)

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

    def _paint_ascii(
        self, painter: QPainter, active: QRectF, r_key: int, px_scale: int
    ) -> None:
        solver = self.simulation.solver
        xs: list[float] = solver.xs
        ys: list[float] = solver.ys
        slots: list[int] = solver.type_slots
        if not xs:
            return
        cell: int = self._ascii_cell
        inv_cell: float = 1.0 / float(cell)
        min_x: float = active.left() - cell
        min_y: float = active.top() - cell
        max_x: float = active.right() + cell
        max_y: float = active.bottom() + cell

        counts: CellCounts = {}
        cell_slots: CellSlotCounts = {}
        get_cnt = counts.get
        for px, py, sl in zip(xs, ys, slots):
            if px < min_x or px > max_x or py < min_y or py > max_y:
                continue
            key: GridCell = (int(px * inv_cell), int(py * inv_cell))
            counts[key] = get_cnt(key, 0) + 1
            sc: dict[int, int] = cell_slots.setdefault(key, {})
            sc[sl] = sc.get(sl, 0) + 1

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
