"""Concrete SandboxFieldItem QGraphicsItem composing density and mode render mixins."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath
from PySide6.QtWidgets import QGraphicsItem

from ...api.sandbox import SandboxMaterialDTO, SandboxRenderMode, SandboxToolMode
from .density_mixin import DensityRenderMixin
from .modes_mixin import RenderModesMixin
from .types import Point2D

if TYPE_CHECKING:
    from PySide6.QtWidgets import QStyleOptionGraphicsItem, QWidget
    from ..manager import SandboxSimulation

__all__ = ["SandboxFieldItem"]


class SandboxFieldItem(DensityRenderMixin, RenderModesMixin, QGraphicsItem):
    """Single click-through QGraphicsItem rendering all 4 sandbox phases, emitters, and reticle."""

    def __init__(
        self,
        simulation: SandboxSimulation,
        parent: Optional[QGraphicsItem] = None,
    ) -> None:
        super().__init__(parent)
        self.simulation = simulation
        self._bounds = QRectF(0.0, 0.0, 1.0, 1.0)
        self._prev_dirty_rect = None
        self.passthrough_mouse = True
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.setAcceptHoverEvents(False)

        self._stamp_key = None
        self._metaball_stamp = None
        self._pixel_stamp = None
        self._field_buf = None
        self._slot_bufs = {}
        self._max_buf = None
        self._diff_buf = None
        self._layer_buf = None
        self._comp_buf = None
        self._ascii_cell = 12
        self._slot_assets = {}

    def set_bounds(self, width: float, height: float) -> None:
        self.prepareGeometryChange()
        self._bounds = QRectF(0.0, 0.0, max(1.0, float(width)), max(1.0, float(height)))

    def boundingRect(self) -> QRectF:
        return self._bounds

    def shape(self) -> QPainterPath:
        return QPainterPath()

    def _compute_overlay_dirty_rect(self) -> Optional[QRectF]:
        rect: Optional[QRectF] = self.simulation.solver.active_bounds
        for em in self.simulation.list_emitters():
            er = QRectF(em.x - 20.0, em.y - 20.0, 40.0, 40.0)
            rect = er if rect is None else rect.united(er)
        if self.simulation.is_tool_active:
            cursor: Optional[Point2D] = self.simulation.cursor_pos
            if cursor is not None:
                rad: float = self.simulation.brush_radius + 10.0
                if self.simulation.active_tool == SandboxToolMode.VORTEX:
                    rad = self.simulation.brush_radius * 1.6 + 10.0
                cr = QRectF(cursor[0] - rad, cursor[1] - rad, rad * 2.0, rad * 2.0)
                rect = cr if rect is None else rect.united(cr)
        return rect

    def update_dirty_region(self) -> None:
        curr: Optional[QRectF] = self._compute_overlay_dirty_rect()
        prev: Optional[QRectF] = self._prev_dirty_rect
        self._prev_dirty_rect = curr
        dirty: Optional[QRectF] = None
        if prev is not None and curr is not None:
            dirty = prev.united(curr)
        elif curr is not None:
            dirty = curr
        elif prev is not None:
            dirty = prev
        if dirty is not None:
            clipped: QRectF = dirty.intersected(self._bounds)
            if not clipped.isEmpty():
                self.update(clipped)
                return
        if curr is not None:
            self.update()

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        /,
        widget: Optional[QWidget] = None,
    ) -> None:
        mat: SandboxMaterialDTO = self.simulation.solver.material
        r_key, px_scale = self._ensure_stamps(mat)

        if self.simulation.solver.count > 0:
            mode: SandboxRenderMode = self.simulation.render_mode
            active = self.simulation.solver.active_bounds
            if mode == SandboxRenderMode.METABALL and active is not None:
                self._paint_hybrid_smooth(painter, r_key, px_scale)
            elif mode == SandboxRenderMode.PIXEL and active is not None:
                self._paint_pixel_mode(painter, r_key, px_scale)
            elif mode == SandboxRenderMode.DROPLET:
                self._paint_droplets(painter, option.exposedRect, r_key, px_scale)
            elif mode == SandboxRenderMode.ASCII and active is not None:
                self._paint_ascii(painter, active, r_key, px_scale)

        self._paint_emitters(painter)
        self._paint_tool_reticle(painter)
