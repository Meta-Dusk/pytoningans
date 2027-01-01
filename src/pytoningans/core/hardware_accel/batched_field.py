"""Compact flat-array particle simulation buffer for high-density effects."""
from __future__ import annotations

import array, math, random
from typing import Optional

from PySide6.QtCore import QRect, QRectF
from PySide6.QtGui import QColor

from .constants import (
    _FLAG_BOUNCE,
    _FLAG_COLLIDE_WINDOWS,
    _FLAG_DESTROY_ON_WINDOW,
    _FLAG_FADE_OUT,
    _SHAPE_DOT,
)


class BatchedParticleField:
    """
    Compact flat-array particle simulation buffer designed for high-density effects
    (e.g. fluids, rain, snow, sparks) without per-particle QGraphicsItem overhead.
    """

    def __init__(self, *, max_particles: int = 8000) -> None:
        self.max_particles: int = max(1, int(max_particles))
        self.xs: array.array[float] = array.array("f")
        self.ys: array.array[float] = array.array("f")
        self.vxs: array.array[float] = array.array("f")
        self.vys: array.array[float] = array.array("f")
        self.radii: array.array[float] = array.array("f")
        self.lifetimes: array.array[float] = array.array("f")
        self.max_lifetimes: array.array[float] = array.array("f")
        self.colors_argb: array.array[int] = array.array("I")
        self.gravities: array.array[float] = array.array("f")
        self.flags: array.array[int] = array.array("B")
        self.shapes: array.array[int] = array.array("B")
        self.outer_colors_argb: array.array[int] = array.array("I")
        self.scale_targets: array.array[float] = array.array("f")
        self.dampings: array.array[float] = array.array("f")
        self.slot_ids: array.array[int] = array.array("I")
        self._id_to_index: dict[int, int] = {}
        self._next_slot_id: int = 1
        self._last_active_bounds: Optional[QRectF] = None

    @property
    def count(self) -> int:
        return len(self.xs)

    @property
    def active_bounds(self) -> Optional[QRectF]:
        return self._last_active_bounds

    def clear(self) -> None:
        del self.xs[:]
        del self.ys[:]
        del self.vxs[:]
        del self.vys[:]
        del self.radii[:]
        del self.lifetimes[:]
        del self.max_lifetimes[:]
        del self.colors_argb[:]
        del self.gravities[:]
        del self.flags[:]
        del self.shapes[:]
        del self.outer_colors_argb[:]
        del self.scale_targets[:]
        del self.dampings[:]
        del self.slot_ids[:]
        self._id_to_index.clear()
        self._last_active_bounds = None

    def resolve_slot(self, slot_id: int) -> int:
        if slot_id <= 0:
            return -1
        return self._id_to_index.get(slot_id, -1)

    def _swap_remove(self, i: int, last: int) -> None:
        dead_id: int = self.slot_ids[i]
        if dead_id:
            self._id_to_index.pop(dead_id, None)
        if i != last:
            moved_id: int = self.slot_ids[last]
            self.xs[i] = self.xs[last]
            self.ys[i] = self.ys[last]
            self.vxs[i] = self.vxs[last]
            self.vys[i] = self.vys[last]
            self.radii[i] = self.radii[last]
            self.lifetimes[i] = self.lifetimes[last]
            self.max_lifetimes[i] = self.max_lifetimes[last]
            self.colors_argb[i] = self.colors_argb[last]
            self.gravities[i] = self.gravities[last]
            self.flags[i] = self.flags[last]
            self.shapes[i] = self.shapes[last]
            self.outer_colors_argb[i] = self.outer_colors_argb[last]
            self.scale_targets[i] = self.scale_targets[last]
            self.dampings[i] = self.dampings[last]
            self.slot_ids[i] = moved_id
            if moved_id:
                self._id_to_index[moved_id] = i
        self.xs.pop()
        self.ys.pop()
        self.vxs.pop()
        self.vys.pop()
        self.radii.pop()
        self.lifetimes.pop()
        self.max_lifetimes.pop()
        self.colors_argb.pop()
        self.gravities.pop()
        self.flags.pop()
        self.shapes.pop()
        self.outer_colors_argb.pop()
        self.scale_targets.pop()
        self.dampings.pop()
        self.slot_ids.pop()

    def remove_by_id(self, slot_id: int) -> bool:
        idx: int = self._id_to_index.get(slot_id, -1)
        if idx < 0:
            return False
        self._swap_remove(idx, len(self.xs) - 1)
        return True

    def _append_particle(
        self,
        x: float,
        y: float,
        vx: float,
        vy: float,
        *,
        radius: float = 3.0,
        lifetime: float = 2.0,
        color: QColor | int = 0xFF60A5FA,
        outer_color: QColor | int = 0,
        shape: int = _SHAPE_DOT,
        scale_over_time: float = 1.0,
        gravity: Optional[float] = None,
        damping: Optional[float] = None,
        bounce_bounds: bool = True,
        collide_windows: bool = True,
        destroy_on_window: bool = False,
        fade_out: bool = True,
        track_handle: bool = False,
    ) -> int:
        idx: int = len(self.xs)
        if idx >= self.max_particles:
            return -1
        argb: int = (
            int(color.rgba())
            if isinstance(color, QColor)
            else (int(color) & 0xFFFFFFFF)
        )
        outer_argb: int = (
            int(outer_color.rgba())
            if isinstance(outer_color, QColor)
            else (int(outer_color) & 0xFFFFFFFF)
        )
        life: float = max(0.01, float(lifetime))
        rad: float = max(0.5, float(radius))
        mask: int = 0
        if bounce_bounds:
            mask |= _FLAG_BOUNCE
        if collide_windows:
            mask |= _FLAG_COLLIDE_WINDOWS
        if fade_out:
            mask |= _FLAG_FADE_OUT
        if destroy_on_window:
            mask |= _FLAG_DESTROY_ON_WINDOW

        slot_id: int = 0
        if track_handle:
            slot_id = self._next_slot_id
            self._next_slot_id += 1
            if self._next_slot_id >= 0xFFFFFFFE:
                self._next_slot_id = 1
            self._id_to_index[slot_id] = idx

        self.xs.append(float(x))
        self.ys.append(float(y))
        self.vxs.append(float(vx))
        self.vys.append(float(vy))
        self.radii.append(rad)
        self.lifetimes.append(life)
        self.max_lifetimes.append(life)
        self.colors_argb.append(argb)
        self.gravities.append(math.nan if gravity is None else float(gravity))
        self.flags.append(mask)
        self.shapes.append(int(shape) & 0xFF)
        self.outer_colors_argb.append(outer_argb)
        self.scale_targets.append(float(scale_over_time))
        self.dampings.append(math.nan if damping is None else float(damping))
        self.slot_ids.append(slot_id)

        pad: float = max(rad, rad * float(scale_over_time)) + 2.0
        pr = QRectF(float(x) - pad, float(y) - pad, pad * 2.0, pad * 2.0)
        if self._last_active_bounds is None:
            self._last_active_bounds = pr
        else:
            self._last_active_bounds = self._last_active_bounds.united(pr)
        return slot_id

    def add_particle(
        self,
        x: float,
        y: float,
        vx: float,
        vy: float,
        *,
        radius: float = 3.0,
        lifetime: float = 2.0,
        color: QColor | int = 0xFF60A5FA,
        outer_color: QColor | int = 0,
        shape: int = _SHAPE_DOT,
        scale_over_time: float = 1.0,
        gravity: Optional[float] = None,
        damping: Optional[float] = None,
        bounce_bounds: bool = True,
        collide_windows: bool = True,
        destroy_on_window: bool = False,
        fade_out: bool = True,
    ) -> bool:
        """Appends one particle if capacity allows."""
        return (
            self._append_particle(
                x,
                y,
                vx,
                vy,
                radius=radius,
                lifetime=lifetime,
                color=color,
                outer_color=outer_color,
                shape=shape,
                scale_over_time=scale_over_time,
                gravity=gravity,
                damping=damping,
                bounce_bounds=bounce_bounds,
                collide_windows=collide_windows,
                destroy_on_window=destroy_on_window,
                fade_out=fade_out,
                track_handle=False,
            )
            >= 0
        )

    def add_particle_tracked(
        self,
        x: float,
        y: float,
        vx: float,
        vy: float,
        *,
        radius: float = 3.0,
        lifetime: float = 2.0,
        color: QColor | int = 0xFF60A5FA,
        outer_color: QColor | int = 0,
        shape: int = _SHAPE_DOT,
        scale_over_time: float = 1.0,
        gravity: Optional[float] = None,
        damping: Optional[float] = None,
        bounce_bounds: bool = True,
        collide_windows: bool = True,
        destroy_on_window: bool = False,
        fade_out: bool = True,
    ) -> int:
        """Appends a tracked particle returning a positive slot_id, or 0 if full."""
        slot_id: int = self._append_particle(
            x,
            y,
            vx,
            vy,
            radius=radius,
            lifetime=lifetime,
            color=color,
            outer_color=outer_color,
            shape=shape,
            scale_over_time=scale_over_time,
            gravity=gravity,
            damping=damping,
            bounce_bounds=bounce_bounds,
            collide_windows=collide_windows,
            destroy_on_window=destroy_on_window,
            fade_out=fade_out,
            track_handle=True,
        )
        return slot_id if slot_id > 0 else 0

    def spawn_burst(
        self,
        x: float,
        y: float,
        count: int,
        *,
        speed_min: float = 40.0,
        speed_max: float = 220.0,
        radius: float = 3.0,
        lifetime: float = 2.0,
        color: QColor | int = 0xFF60A5FA,
    ) -> int:
        """Spawns a radial burst of batched particles and returns how many were added."""
        added: int = 0
        for _ in range(max(0, int(count))):
            angle: float = random.uniform(0.0, math.tau)
            speed: float = random.uniform(speed_min, speed_max)
            if not self.add_particle(
                x,
                y,
                math.cos(angle) * speed,
                math.sin(angle) * speed,
                radius=radius,
                lifetime=lifetime,
                color=color,
            ):
                break
            added += 1
        return added

    def step(
        self,
        dt_sec: float,
        bounds_w: float,
        bounds_h: float,
        *,
        gravity: float = 420.0,
        damping: float = 0.995,
        restitution: float = 0.55,
        obstacle_rects: Optional[list[QRect]] = None,
    ) -> int:
        """Advances all batched particles in place with swap-remove expiration."""
        n: int = len(self.xs)
        if n == 0 or dt_sec <= 0.0:
            return n

        xs: array.array[float] = self.xs
        ys: array.array[float] = self.ys
        vxs: array.array[float] = self.vxs
        vys: array.array[float] = self.vys
        radii: array.array[float] = self.radii
        lifetimes: array.array[float] = self.lifetimes
        gravities: array.array[float] = self.gravities
        flags: array.array[int] = self.flags
        scale_targets: array.array[float] = self.scale_targets
        dampings: array.array[float] = self.dampings
        isnan = math.isnan
        has_bounds: bool = bounds_w > 0.0 and bounds_h > 0.0

        obs: list[tuple[float, float, float, float]] = [
            (float(r.x()), float(r.y()), float(r.right()), float(r.bottom()))
            for r in (obstacle_rects or [])
        ]

        min_x: float = math.inf
        min_y: float = math.inf
        max_x: float = -math.inf
        max_y: float = -math.inf

        i: int = 0
        while i < n:
            rem: float = lifetimes[i] - dt_sec
            if rem <= 0.0:
                last: int = n - 1
                self._swap_remove(i, last)
                n = last
                continue

            lifetimes[i] = rem
            g: float = gravities[i]
            eff_g: float = gravity if isnan(g) else g
            d: float = dampings[i]
            eff_d: float = damping if isnan(d) else d
            pflags: int = flags[i]
            vx: float = vxs[i] * eff_d
            vy: float = (vys[i] + eff_g * dt_sec) * eff_d
            x: float = xs[i] + vx * dt_sec
            y: float = ys[i] + vy * dt_sec
            rad: float = radii[i]

            if pflags & _FLAG_BOUNCE:
                if x < rad:
                    x = rad
                    vx = abs(vx) * restitution
                elif bounds_w > 0.0 and x > bounds_w - rad:
                    x = bounds_w - rad
                    vx = -abs(vx) * restitution

                if y < rad:
                    y = rad
                    vy = abs(vy) * restitution
                elif bounds_h > 0.0 and y > bounds_h - rad:
                    y = bounds_h - rad
                    vy = -abs(vy) * restitution
            elif has_bounds and (
                (x < -128.0 and vx <= 0.0) or
                (x > bounds_w + 128.0 and vx >= 0.0) or
                (y < -128.0 and vy <= 0.0) or
                (y > bounds_h + 128.0 and vy >= 0.0)
            ):
                last = n - 1
                self._swap_remove(i, last)
                n = last
                continue

            if obs and (pflags & _FLAG_COLLIDE_WINDOWS):
                if pflags & _FLAG_DESTROY_ON_WINDOW:
                    destroyed: bool = False
                    for ox1, oy1, ox2, oy2 in obs:
                        if ox1 <= x <= ox2 and oy1 <= y <= oy2:
                            destroyed = True
                            break
                    if destroyed:
                        last = n - 1
                        self._swap_remove(i, last)
                        n = last
                        continue
                else:
                    for ox1, oy1, ox2, oy2 in obs:
                        if ox1 <= x <= ox2 and oy1 <= y + rad <= oy2 and vy > 0.0:
                            y = oy1 - rad
                            vy = -abs(vy) * restitution
                            break

            xs[i] = x
            ys[i] = y
            vxs[i] = vx
            vys[i] = vy

            st: float = scale_targets[i]
            pad: float = max(rad, rad * st) + 2.0
            if x - pad < min_x:
                min_x = x - pad
            if y - pad < min_y:
                min_y = y - pad
            if x + pad > max_x:
                max_x = x + pad
            if y + pad > max_y:
                max_y = y + pad
            i += 1

        if n > 0 and min_x <= max_x and min_y <= max_y:
            self._last_active_bounds = QRectF(
                min_x, min_y, max_x - min_x, max_y - min_y
            )
        else:
            self._last_active_bounds = None

        return n
