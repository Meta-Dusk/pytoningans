"""Per-tick snapshot, physics/particle/sandbox orchestration, and floating text mixin."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional, cast

from PySide6.QtCore import QPoint, QPointF, QRect
from PySide6.QtGui import QCursor

from ..api.types import Pos2D
from ..entity.indicators import DamageNumberItem, FloatingTextItem
from ..entity.physics.helpers import get_body_hitboxes_local, get_compound_body_bounds
from ..hardware_accel import SpatialHashGrid, evaluate_accel_status
from .base import WorldOverlayBase

if TYPE_CHECKING:
    from PySide6.QtCore import QRectF
    from ..entity import BaseEntity
    from ..mod_manager import ModManager

__all__ = ["WorldSimulationMixin"]


def _register_solid_hitboxes(
    obj: BaseEntity,
    ox: float,
    oy: float,
    frame_solids: list[tuple[BaseEntity, QRect]],
    spatial_solids: Optional[SpatialHashGrid[tuple[Optional[BaseEntity], QRect]]],
) -> None:
    if (
        obj.is_dragged
        or getattr(obj, "is_dead", False)
        or getattr(obj, "is_held", False)
    ):
        return
    for lhb in get_body_hitboxes_local(obj):
        if lhb.width() <= 0 or lhb.height() <= 0:
            continue
        world_rect = QRect(
            int(round(ox + lhb.x())),
            int(round(oy + lhb.y())),
            lhb.width(),
            lhb.height(),
        )
        entry: tuple[BaseEntity, QRect] = (obj, world_rect)
        frame_solids.append(entry)
        if spatial_solids is not None:
            spatial_solids.insert_rect(
                entry,
                float(world_rect.left()),
                float(world_rect.top()),
                float(world_rect.right()),
                float(world_rect.bottom()),
            )


class WorldSimulationMixin(WorldOverlayBase):
    """Builds per-tick spatial snapshots and steps particles, sandbox, and floating text."""

    def spawn_damage_number(
        self, amount: int, scene_pos: QPointF, *, is_heal: bool = False
    ) -> None:
        indicator = DamageNumberItem(amount, scene_pos, is_heal)
        self.scene.addItem(indicator)
        self.active_floating_texts.append(indicator)

    def spawn_floating_text(
        self,
        text: str,
        pos: Pos2D | QPointF,
        *,
        color: Any = "#ffffff",
        outline_color: Optional[Any] = (12, 12, 12, 240),
        outline_width: float = 2.6,
        font_size: int = 11,
        font_family: str = "Pixel Code",
        bold: bool = True,
        duration_ms: int = 1000,
        rise_distance: float = 38.0,
        drift_x: float = 0.0,
        random_drift_x: float = 0.0,
        scale_pop: bool = True,
        fade_start: float = 0.6,
    ) -> None:
        """Spawns customizable floating text in world scene coordinates."""
        start_pos: QPointF = pos if isinstance(pos, QPointF) else QPointF(pos.x, pos.y)
        indicator = FloatingTextItem(
            text=text,
            start_pos=start_pos,
            color=color,
            outline_color=outline_color,
            outline_width=outline_width,
            font_size=font_size,
            font_family=font_family,
            bold=bold,
            duration_ms=duration_ms,
            rise_distance=rise_distance,
            drift_x=drift_x,
            random_drift_x=random_drift_x,
            scale_pop=scale_pop,
            fade_start=fade_start,
        )
        self.scene.addItem(indicator)
        self.active_floating_texts.append(indicator)

    def _build_frame_snapshot(self) -> dict[BaseEntity, QPointF]:
        """Builds reusable per-tick spatial lists, float centers, AABBs, and solid colliders."""
        all_objs: list[BaseEntity] = [
            *self.active_entities,
            *self.active_items,
            *self.active_structures,
        ]
        frame_centers: dict[BaseEntity, tuple[float, float]] = {}
        frame_aabbs: dict[BaseEntity, tuple[float, float, float, float]] = {}
        frame_solids: list[tuple[BaseEntity, QRect]] = []
        centers_qpt: dict[BaseEntity, QPointF] = {}

        use_spatial: bool = self._accel_status.engaged
        spatial_centers: Optional[SpatialHashGrid[tuple[BaseEntity, float, float]]] = (
            SpatialHashGrid(cell_size=128.0) if use_spatial else None
        )
        spatial_solids: Optional[SpatialHashGrid[tuple[Optional[BaseEntity], QRect]]] = (
            SpatialHashGrid(cell_size=128.0) if use_spatial else None
        )

        for obj in all_objs:
            ox: float = obj.x()
            oy: float = obj.y()
            hb: QRect = get_compound_body_bounds(obj)
            cx: float = ox + hb.x() + hb.width() * 0.5
            cy: float = oy + hb.y() + hb.height() * 0.5
            frame_centers[obj] = (cx, cy)
            centers_qpt[obj] = QPointF(cx, cy)
            frame_aabbs[obj] = obj._compute_union_aabb_world()

            mm: Optional[ModManager] = obj.mod_manager
            is_solid: bool = bool(mm is not None and mm.solid_collision)
            if (
                spatial_centers is not None and
                not is_solid and
                not getattr(obj, "is_dead", False)
            ):
                spatial_centers.insert_point((obj, cx, cy), cx, cy)
            if is_solid:
                _register_solid_hitboxes(obj, ox, oy, frame_solids, spatial_solids)

        sandbox_solids: list[QRect] = (
            self._sandbox.get_solid_hitboxes() if self._sandbox is not None else []
        )
        if spatial_solids is not None and sandbox_solids:
            for srect in sandbox_solids:
                spatial_solids.insert_rect(
                    (None, srect),
                    float(srect.left()),
                    float(srect.top()),
                    float(srect.right()),
                    float(srect.bottom()),
                )

        self._frame_all_objects = all_objs
        self._frame_centers = frame_centers
        self._frame_aabbs = frame_aabbs
        self._frame_solid_colliders = frame_solids
        self._frame_sandbox_solids = sandbox_solids
        self._frame_spatial_centers = spatial_centers
        self._frame_spatial_solids = spatial_solids
        return centers_qpt

    def _compute_total_load(self) -> int:
        return (
            len(self.active_entities)
            + len(self.active_structures)
            + len(self.active_items)
            + self.particle_count
            + self.batched_particle_count
            + self.sandbox_count
        )

    def _step_world_particles(
        self,
        dt: int,
        frame_aabbs_ref: Optional[dict[BaseEntity, tuple[float, float, float, float]]],
    ) -> None:
        if self._particle_manager is None and self._batched_field is None:
            return
        if not self.has_particle_activity:
            if (
                self._batched_field_item is not None
                and self._batched_field_item.isVisible()
            ):
                self._batched_field_item.setVisible(False)
            self._particles_idle_ms += dt
            if self._particles_idle_ms >= 5000:
                self._particles_idle_ms = 0
                self.deactivate_particle_system(force=False)
            return

        self._particles_idle_ms = 0
        if self._particle_manager is not None:
            self._particle_manager.set_world_accel_engaged(self._accel_status.engaged)
            if (
                self._particle_manager.active_particles
                or self._particle_manager.active_emitters
            ):
                scene_rect: QRectF = self.scene.sceneRect()
                self._particle_manager.update(
                    dt_sec=dt / 1000.0,
                    bounds_w=scene_rect.width(),
                    bounds_h=scene_rect.height(),
                    window_tracker=self.entity_manager.window_tracker,
                    active_entities=cast(list["BaseEntity"], self.active_entities),
                    entity_aabbs=frame_aabbs_ref,
                )

        if self._batched_field is not None and self._batched_field_item is not None:
            if self._batched_field.count > 0:
                scene_rect_bf: QRectF = self.scene.sceneRect()
                surviving: int = self._batched_field.step(
                    dt / 1000.0,
                    scene_rect_bf.width(),
                    scene_rect_bf.height(),
                    obstacle_rects=self.active_window_rects,
                )
                if surviving > 0 and not self._batched_field_item.isVisible():
                    self._batched_field_item.setVisible(True)
                self._batched_field_item.update_dirty_region()
                if surviving == 0:
                    self._batched_field_item.setVisible(False)
            elif self._batched_field_item.isVisible():
                self._batched_field_item.setVisible(False)

    def _step_world_sandbox(
        self,
        dt: int,
        frame_solids_ref: Optional[list[tuple[BaseEntity, QRect]]],
    ) -> None:
        if self._sandbox is None or not self._sandbox.has_activity:
            return
        self._accel_status = evaluate_accel_status(self._compute_total_load())
        scene_rect_sb: QRectF = self.scene.sceneRect()
        cursor_local: Optional[tuple[float, float]] = None
        if self._overlay().isVisible():
            g_pos: QPoint = QCursor.pos()
            geom: QRect = self._overlay().geometry()
            lx: float = float(g_pos.x() - geom.x())
            ly: float = float(g_pos.y() - geom.y())
            if 0.0 <= lx <= geom.width() and 0.0 <= ly <= geom.height():
                cursor_local = (lx, ly)
        self._sandbox.update(
            dt / 1000.0,
            scene_rect_sb.width(),
            scene_rect_sb.height(),
            window_rects=self.active_window_rects,
            taskbar_rects=self.active_taskbar_rects,
            solid_colliders=frame_solids_ref,
            entities=cast(list["BaseEntity"], self.active_entities),
            items=cast(list["BaseEntity"], self.active_items),
            cursor_local=cursor_local,
            use_gpu=self._accel_status.engaged,
        )

    def _step_floating_texts(self, dt: int) -> None:
        if not self.active_floating_texts:
            return
        surviving_texts: list[FloatingTextItem] = []
        for num in self.active_floating_texts:
            if num.tick(dt):
                if num.scene() is not None:
                    self.scene.removeItem(num)
            else:
                surviving_texts.append(num)
        self.active_floating_texts = surviving_texts
        self.active_damage_numbers = surviving_texts

    def update_systems(self, dt: int) -> None:
        has_objs: bool = bool(
            self.active_structures or self.active_entities or self.active_items
        )
        centers: Optional[dict[BaseEntity, QPointF]] = (
            self._build_frame_snapshot() if has_objs else None
        )
        frame_aabbs_ref: Optional[
            dict[BaseEntity, tuple[float, float, float, float]]
        ] = None
        frame_solids_ref: Optional[list[tuple[BaseEntity, QRect]]] = None
        try:
            for struct in list(self.active_structures):
                struct.update_systems(dt, centers)
            for entity in list(self.active_entities):
                entity.update_systems(dt, centers)
            for item in list(self.active_items):
                item.update_systems(dt, centers)
            frame_aabbs_ref = self._frame_aabbs
            frame_solids_ref = self._frame_solid_colliders
        finally:
            self._frame_all_objects = None
            self._frame_solid_colliders = None
            self._frame_sandbox_solids = None
            self._frame_centers = None
            self._frame_aabbs = None
            self._frame_spatial_centers = None
            self._frame_spatial_solids = None

        self._step_world_particles(dt, frame_aabbs_ref)
        self._step_world_sandbox(dt, frame_solids_ref)

        if self._overlay().isVisible():
            self._overlay()._sync_os_click_through()

        self._accel_status = evaluate_accel_status(self._compute_total_load())
        if self._particle_manager is not None:
            self._particle_manager.set_world_accel_engaged(self._accel_status.engaged)
        self._step_floating_texts(dt)
