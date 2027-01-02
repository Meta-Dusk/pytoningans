"""Single-occupancy density-field and metaball compositing mixin."""
from __future__ import annotations

import math
from typing import Optional

from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage, QPainter

from .base import SandboxRendererBase
from .types import (
    WINNER_MASK_LUT,
    ColorLUT,
    PointStream,
    SlotPointsMap,
    SlotRegion,
    StampedLayer,
)

__all__ = ["DensityRenderMixin"]


class DensityRenderMixin(SandboxRendererBase):
    """Renders liquid density fields with winner-take-all single-occupancy compositing."""

    def _stamp_density_buf(
        self,
        buf: QImage,
        stamp: QImage,
        roi_x: int,
        roi_y: int,
        field_scale: float,
        points: PointStream,
    ) -> None:
        buf.fill(0)
        p = QPainter(buf)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        half: int = stamp.width() // 2
        draw_img = p.drawImage
        for px, py in points:
            draw_img(
                int((px - roi_x) * field_scale) - half,
                int((py - roi_y) * field_scale) - half,
                stamp,
            )
        p.end()

    def _blit_density_layer(
        self,
        painter: QPainter,
        buf: QImage,
        stamp: QImage,
        lut: ColorLUT,
        roi_x: int,
        roi_y: int,
        roi_w: int,
        roi_h: int,
        field_scale: float,
        points: PointStream,
    ) -> None:
        self._stamp_density_buf(buf, stamp, roi_x, roi_y, field_scale, points)
        idx_img = QImage(
            buf.constBits(),
            buf.width(),
            buf.height(),
            buf.bytesPerLine(),
            QImage.Format.Format_Indexed8,
        )
        idx_img.setColorTable(lut)
        painter.drawImage(
            QRectF(float(roi_x), float(roi_y), float(roi_w), float(roi_h)),
            idx_img,
        )

    def _paint_single_occupancy_group(
        self,
        painter: QPainter,
        group: list[SlotRegion],
        stamp: QImage,
        snap: int,
        field_scale: float,
        r_key: int,
        px_scale: int,
    ) -> None:
        solver = self.simulation.solver
        ux: int = min(roi[0] for _, _, roi in group)
        uy: int = min(roi[1] for _, _, roi in group)
        ur: int = max(roi[0] + roi[2] for _, _, roi in group)
        ub: int = max(roi[1] + roi[3] for _, _, roi in group)
        uw: int = max(snap, ur - ux)
        uh: int = max(snap, ub - uy)
        bw: int = max(4, int(math.ceil(uw * field_scale)))
        bh: int = max(4, int(math.ceil(uh * field_scale)))

        ordered: list[SlotRegion] = sorted(
            group,
            key=lambda item: -float(solver.get_material_by_slot(item[0]).density_mass),
        )
        max_buf: QImage = self._ensure_image("_max_buf", bw, bh, QImage.Format.Format_Grayscale8)
        diff_buf: QImage = self._ensure_image("_diff_buf", bw, bh, QImage.Format.Format_Grayscale8)
        layer_buf: QImage = self._ensure_image(
            "_layer_buf", bw, bh, QImage.Format.Format_ARGB32_Premultiplied
        )
        comp_buf: QImage = self._ensure_image(
            "_comp_buf", bw, bh, QImage.Format.Format_ARGB32_Premultiplied
        )

        max_buf.fill(0)
        pm = QPainter(max_buf)
        pm.setCompositionMode(QPainter.CompositionMode.CompositionMode_Lighten)
        stamped: list[StampedLayer] = []
        for sl, pts, _roi in ordered:
            sbuf = self._ensure_slot_buf(sl, bw, bh)
            self._stamp_density_buf(sbuf, stamp, ux, uy, field_scale, pts)
            pm.drawImage(0, 0, sbuf)
            assets = self._ensure_slot_assets(
                sl, solver.get_material_by_slot(sl), r_key, px_scale
            )
            stamped.append((sbuf, assets))
        pm.end()

        comp_buf.fill(0)
        pc = QPainter(comp_buf)
        pc.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOver)
        for sbuf, assets in stamped:
            pd = QPainter(diff_buf)
            pd.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            pd.drawImage(0, 0, sbuf)
            pd.setCompositionMode(QPainter.CompositionMode.CompositionMode_Difference)
            pd.drawImage(0, 0, max_buf)
            pd.end()

            idx_col = QImage(
                sbuf.constBits(), bw, bh, sbuf.bytesPerLine(), QImage.Format.Format_Indexed8,
            )
            idx_col.setColorTable(assets.opaque_lut)
            idx_mask = QImage(
                diff_buf.constBits(), bw, bh, diff_buf.bytesPerLine(), QImage.Format.Format_Indexed8,
            )
            idx_mask.setColorTable(WINNER_MASK_LUT)

            pl = QPainter(layer_buf)
            pl.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            pl.drawImage(0, 0, idx_col)
            pl.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
            pl.drawImage(0, 0, idx_mask)
            pl.end()

            pc.drawImage(0, 0, layer_buf)
        pc.end()

        prev_opacity: float = painter.opacity()
        painter.setOpacity(prev_opacity * 0.90)
        painter.drawImage(QRectF(float(ux), float(uy), float(uw), float(uh)), comp_buf)
        painter.setOpacity(prev_opacity)

    def _paint_liquid_density(
        self,
        painter: QPainter,
        by_slot: SlotPointsMap,
        stamp: Optional[QImage],
        block_size: float,
        r_key: int,
        px_scale: int,
        *,
        smooth: bool,
    ) -> None:
        if stamp is None or not by_slot:
            return
        solver = self.simulation.solver
        snap: int = max(2, int(round(block_size)))
        field_scale: float = 1.0 / block_size
        pad_px: float = (stamp.width() * 0.5) * block_size + snap
        prev_smooth: bool = painter.testRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, smooth)

        if len(by_slot) == 1:
            only_slot, pts = next(iter(by_slot.items()))
            min_x: float = min(p[0] for p in pts)
            min_y: float = min(p[1] for p in pts)
            s_roi = self._snap_roi(
                QRectF(
                    min_x - pad_px,
                    min_y - pad_px,
                    (max(p[0] for p in pts) - min_x) + pad_px * 2.0,
                    (max(p[1] for p in pts) - min_y) + pad_px * 2.0,
                ),
                snap,
            )
            if s_roi is not None:
                rx, ry, rw, rh = s_roi
                bw: int = max(4, int(math.ceil(rw * field_scale)))
                bh: int = max(4, int(math.ceil(rh * field_scale)))
                buf = self._ensure_image("_field_buf", bw, bh, QImage.Format.Format_Grayscale8)
                assets = self._ensure_slot_assets(
                    only_slot, solver.get_material_by_slot(only_slot), r_key, px_scale
                )
                self._blit_density_layer(
                    painter, buf, stamp, assets.lut, rx, ry, rw, rh, field_scale, pts
                )
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, prev_smooth)
            return

        entries: list[SlotRegion] = []
        for sl, pts in by_slot.items():
            s_min_x: float = min(p[0] for p in pts) - pad_px
            s_min_y: float = min(p[1] for p in pts) - pad_px
            s_max_x: float = max(p[0] for p in pts) + pad_px
            s_max_y: float = max(p[1] for p in pts) + pad_px
            s_roi = self._snap_roi(
                QRectF(s_min_x, s_min_y, s_max_x - s_min_x, s_max_y - s_min_y), snap
            )
            if s_roi is not None:
                entries.append((sl, pts, s_roi))

        overlapping: list[SlotRegion] = []
        for idx, entry in enumerate(entries):
            r_a = QRectF(
                float(entry[2][0]), float(entry[2][1]),
                float(entry[2][2]), float(entry[2][3]),
            )
            overlaps: bool = any(
                j != idx and r_a.intersects(
                    QRectF(
                        float(other[2][0]), float(other[2][1]),
                        float(other[2][2]), float(other[2][3]),
                    )
                )
                for j, other in enumerate(entries)
            )
            if overlaps:
                overlapping.append(entry)
                continue
            sl, pts, (srx, sry, srw, srh) = entry
            sbw: int = max(4, int(math.ceil(srw * field_scale)))
            sbh: int = max(4, int(math.ceil(srh * field_scale)))
            sbuf = self._ensure_slot_buf(sl, sbw, sbh)
            assets = self._ensure_slot_assets(sl, solver.get_material_by_slot(sl), r_key, px_scale)
            self._blit_density_layer(
                painter, sbuf, stamp, assets.lut, srx, sry, srw, srh, field_scale, pts
            )

        if overlapping:
            self._paint_single_occupancy_group(
                painter, overlapping, stamp, snap, field_scale, r_key, px_scale
            )
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, prev_smooth)
