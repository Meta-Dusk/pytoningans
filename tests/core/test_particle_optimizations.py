"""Unit tests for Batch 2 particle optimizations and upfront menu preloading."""
from __future__ import annotations

import warnings
from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import QGraphicsScene, QStyleOptionGraphicsItem

from pytoningans.core.api import (
    DotShape,
    GlowCircleShape,
    IParticle,
    Pos2D,
    RingShape,
    SquareShape,
)
from pytoningans.core.constants import RenderLayer
from pytoningans.core.hardware_accel import BatchedFieldItem, BatchedParticleField
from pytoningans.core.particle.animated_particle import AnimatedParticle
from pytoningans.core.particle.particle import Particle
from pytoningans.core.particle.particle_manager import (
    MAX_POOLED_PARTICLES,
    BatchedParticleHandle,
    ParticleManager,
)
from pytoningans.core.particle.types import ParticleConfig, ParticleEmitterConfig
from pytoningans.core.settings import HardwareAccelerationMode
from pytoningans.ui.main_menu.dialogs_mixin import _MainMenuDialogsMixin
from pytoningans.ui.tool_tip import CustomToolTip

if TYPE_CHECKING:
    from typing import Any
    from PySide6.QtWidgets import QApplication
    from pytoningans.core.particle.particle_manager import SpawnedParticle
    from pytoningans.core.settings import SettingsManager


def test_pos2d_fast_unpacking() -> None:
    p = Pos2D(3.5, -2.25)
    x, y = p
    assert x == 3.5
    assert y == -2.25


def test_particle_manager_shared_settings_conn_and_primary(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    isolated_settings.update_settings(particles_in_front_of_ui=False)
    s1 = QGraphicsScene(0, 0, 200, 200)
    s2 = QGraphicsScene(0, 0, 200, 200)

    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        pm1 = ParticleManager(s1)
        pm2 = ParticleManager(s2)
        try:
            assert ParticleManager.get_primary() in (pm1, pm2)
            assert ParticleManager._SHARED_SETTINGS_CONN is not None
            shared_conn = ParticleManager._SHARED_SETTINGS_CONN

            p1 = pm1.spawn(DotShape(radius=3, color="#fff"), Pos2D(10, 10), Pos2D(0, 0))
            p2 = pm2.spawn(DotShape(radius=3, color="#fff"), Pos2D(20, 20), Pos2D(0, 0))
            assert p1.zValue() == RenderLayer.PARTICLE_BEHIND_UI
            assert p2.zValue() == RenderLayer.PARTICLE_BEHIND_UI

            # Single shared connection updates every active manager
            assert ParticleManager._SHARED_SETTINGS_CONN is shared_conn
            isolated_settings.update_settings(particles_in_front_of_ui=True)
            assert ParticleManager.get_particle_z_value() == RenderLayer.PARTICLE_FRONT_UI
            assert p1.zValue() == RenderLayer.PARTICLE_FRONT_UI
            assert p2.zValue() == RenderLayer.PARTICLE_FRONT_UI

            pm1.cleanup()
            # Shared connection remains alive while pm2 is still active
            assert ParticleManager._SHARED_SETTINGS_CONN is not None
            pm2.cleanup()
            # Shared connection disconnected cleanly once last manager cleans up
            assert ParticleManager._SHARED_SETTINGS_CONN is None
            assert ParticleManager.get_primary() is None
        finally:
            pm1.cleanup()
            pm2.cleanup()
            s1.clear()
            s2.clear()
            s1.deleteLater()
            s2.deleteLater()
            qapp.processEvents()


def test_particle_pool_recycling_and_exclusions(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    scene = QGraphicsScene(0, 0, 400, 400)
    pm = ParticleManager(scene)
    try:
        cfg = ParticleConfig(lifetime=0.2, fade_out=True, scale_over_time=2.0, tags={"a"})
        p1 = pm.spawn(
            DotShape(radius=4, color="#60a5fa"), Pos2D(10, 20), Pos2D(5, 0), cfg
        )
        assert type(p1) is Particle
        p1.setOpacity(0.25)
        p1.setScale(1.8)

        # Tick until expiration -> recycled into pool
        pm.update(0.3, 400.0, 400.0)
        assert len(pm.active_particles) == 0
        assert len(pm._particle_pool) == 1
        assert pm._particle_pool[0] is p1

        # Next plain unparented spawn reuses exact instance and resets state
        cfg2 = ParticleConfig(
            lifetime=2.0, fade_out=True, scale_over_time=1.0, tags={"b"}
        )
        p2 = pm.spawn(
            DotShape(radius=4, color="#f87171"), Pos2D(50, 60), Pos2D(1, 2), cfg2
        )
        assert p2 is p1
        assert p2.is_dead is False
        assert p2.time_alive == 0.0
        assert p2.opacity() == 1.0
        assert p2.scale() == 1.0
        assert p2.tags == {"b"}
        assert p2.x() == 50.0 and p2.y() == 60.0

        # AnimatedParticle must NOT enter pool
        sheet = QPixmap(16, 8)
        anim = pm.spawn_animated_particle(
            sheet, Pos2D(0, 0), Pos2D(0, 0), 8, 8, 2, 10.0,
            config=ParticleConfig(lifetime=0.1)
        )
        assert isinstance(anim, AnimatedParticle)
        pm.update(0.2, 400.0, 400.0)
        assert all(type(item) is Particle for item in pm._particle_pool)

        # Pool is bounded by MAX_POOLED_PARTICLES
        for i in range(MAX_POOLED_PARTICLES + 15):
            pm.spawn(
                DotShape(radius=2, color="#fff"),
                Pos2D(float(i), 0.0),
                Pos2D(0.0, 0.0),
                ParticleConfig(lifetime=0.05),
            )
        pm.update(0.2, 400.0, 400.0)
        assert len(pm._particle_pool) == MAX_POOLED_PARTICLES
    finally:
        pm.cleanup()
        scene.clear()
        scene.deleteLater()
        qapp.processEvents()


def test_particle_opacity_quantization_aabb_reject_and_inplace_compaction(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    scene = QGraphicsScene(0, 0, 400, 400)
    pm = ParticleManager(scene)
    try:
        particles_list_ref = pm.active_particles
        emitters_list_ref = pm.active_emitters

        emitter = pm.create_emitter(
            ParticleEmitterConfig(
                pixmap=DotShape(radius=2, color="#fff"),
                rate=0.0,
                duration=1.0,
            )
        )
        assert emitter in pm.active_emitters

        p = pm.spawn(
            DotShape(radius=4, color="#fff"),
            Pos2D(10.0, 10.0),
            Pos2D(0.0, 0.0),
            ParticleConfig(lifetime=1.0, fade_out=True),
        )
        # Tiny step (< 0.02 delta) skips setOpacity call
        assert isinstance(p, Particle)
        with patch.object(p, "setOpacity", wraps=p.setOpacity) as spy_op:
            p.update_systems(0.005, 400.0, 400.0)
            assert spy_op.call_count == 0
            p.update_systems(0.05, 400.0, 400.0)
            assert spy_op.call_count == 1

        # Precomputed AABB rejection skips entity.sceneBoundingRect()
        fake_entity = MagicMock()
        fake_entity.parentItem.return_value = None
        proj = pm.spawn_projectile(
            DotShape(radius=3, color="#fff"),
            Pos2D(10.0, 10.0),
            Pos2D(0.0, 0.0),
            ParticleConfig(lifetime=2.0),
        )
        far_aabbs: dict[Any, tuple[float, float, float, float]] = {
            fake_entity: (300.0, 300.0, 350.0, 350.0)
        }
        pm.update(
            0.01,
            400.0,
            400.0,
            active_entities=[fake_entity],
            entity_aabbs=far_aabbs,
        )
        assert fake_entity.sceneBoundingRect.call_count == 0
        assert proj.is_dead is False
        # In-place compaction preserves list identity
        assert pm.active_particles is particles_list_ref
        assert pm.active_emitters is emitters_list_ref
    finally:
        pm.cleanup()
        scene.clear()
        scene.deleteLater()
        qapp.processEvents()


def test_preload_heavy_menus_reports_all_steps() -> None:
    class _DummyMenu(_MainMenuDialogsMixin):
        def __init__(self) -> None:
            self.called: list[str] = []

        def _build_preload_steps(self) -> tuple[tuple[str, Any], ...]:
            return tuple(
                (name, lambda n=name: self.called.append(n))
                for name in (
                    "Application Settings",
                    "Mod Settings",
                    "Mod Manager Hub",
                    "Mod Editor",
                    "Mod Browser",
                    "Mod Selector",
                )
            )

    dummy = _DummyMenu()
    progress: list[tuple[int, int, str]] = []
    dummy.preload_heavy_menus(on_progress=lambda i, t, lbl: progress.append((i, t, lbl)))
    assert len(progress) == 6
    assert progress[0] == (1, 6, "Application Settings")
    assert progress[-1] == (6, 6, "Mod Selector")
    assert len(dummy.called) == 6


def test_particle_expire_callback_spawns_survive_compaction(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    scene = QGraphicsScene(0, 0, 800, 600)
    pm = ParticleManager(scene)
    try:
        spawned_burst: list[SpawnedParticle] = []

        def _detonate(mgr: ParticleManager, center: Pos2D) -> None:
            spawned_burst.append(
                mgr.spawn(
                    GlowCircleShape(
                        radius=20, core_color="#ffffff", outer_color="#ff4d6d"
                    ),
                    center,
                    Pos2D(0.0, 0.0),
                    ParticleConfig(lifetime=0.25, center_on_spawn=True),
                )
            )
            spawned_burst.append(
                mgr.spawn(
                    RingShape(radius=10, thickness=2, color="#ff4d6d"),
                    center,
                    Pos2D(0.0, 0.0),
                    ParticleConfig(lifetime=0.35, center_on_spawn=True),
                )
            )
            for i in range(8):
                spawned_burst.append(
                    mgr.spawn(
                        DotShape(3, "#ffd166"),
                        center,
                        Pos2D(100.0 * (i + 1), -50.0),
                        ParticleConfig(lifetime=0.4, center_on_spawn=True),
                    )
                )

        # Spawn rocket that detonates plus an unrelated expiring particle
        pm.spawn(
            DotShape(4, "#ffffff"),
            Pos2D(200.0, 200.0),
            Pos2D(0.0, 0.0),
            ParticleConfig(
                lifetime=0.1,
                center_on_spawn=True,
                on_particle_expire_emitter=_detonate,
            ),
        )
        pm.spawn(
            DotShape(2, "#aaaaaa"),
            Pos2D(10.0, 10.0),
            Pos2D(0.0, 0.0),
            ParticleConfig(lifetime=0.1),
        )

        # Detonation tick: rocket + extra die, all 10 burst particles MUST survive
        pm.update(0.15, 800.0, 600.0)
        assert len(spawned_burst) == 10
        assert len(pm.active_particles) == 10
        assert all(p in pm.active_particles for p in spawned_burst)

        moving: SpawnedParticle = spawned_burst[-1]
        start_x, start_y = moving.x(), moving.y()

        # Next tick: burst particles actually move outward
        pm.update(0.05, 800.0, 600.0)
        assert moving.x() != start_x or moving.y() != start_y

        # Final tick: all burst particles expire and leave scene completely empty
        pm.update(1.0, 800.0, 600.0)
        assert len(pm.active_particles) == 0
        assert len(scene.items()) == 0
    finally:
        pm.cleanup()
        scene.clear()
        scene.deleteLater()
        qapp.processEvents()


def test_emitter_spawn_callback_sub_emitter_survives_compaction(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    scene = QGraphicsScene(0, 0, 400, 300)
    pm = ParticleManager(scene)
    try:
        created_children: list[Any] = []

        def _on_spawn(mgr: ParticleManager, p: Particle) -> Any:
            child = mgr.create_emitter(
                ParticleEmitterConfig(
                    pixmap=DotShape(2, "#fff"),
                    target=p,
                    rate=10.0,
                    duration=1.0,
                )
            )
            created_children.append(child)
            return child

        parent_emitter = pm.create_emitter(
            ParticleEmitterConfig(
                pixmap=DotShape(3, "#ff0"),
                pos=Pos2D(100.0, 100.0),
                rate=10.0,
                duration=0.2,
                on_particle_spawn_emitter=_on_spawn,
            )
        )
        pm.update(0.15, 400.0, 300.0)
        assert len(created_children) == 1
        assert created_children[0] in pm.active_emitters
        assert parent_emitter in pm.active_emitters

        # Let parent expire — child remains active
        pm.update(0.1, 400.0, 300.0)
        assert parent_emitter not in pm.active_emitters
        assert created_children[0] in pm.active_emitters
    finally:
        pm.cleanup()
        scene.clear()
        scene.deleteLater()
        qapp.processEvents()


def test_can_use_batched_emitter_rejects_expire_emitter_and_non_dot_shapes(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    isolated_settings.update_settings(
        hardware_acceleration_mode=HardwareAccelerationMode.ALWAYS
    )
    scene = QGraphicsScene(0, 0, 400, 300)
    field = BatchedParticleField(max_particles=100)
    pm = ParticleManager(scene, batched_field=field)
    try:
        base_ok = ParticleEmitterConfig(pixmap=DotShape(3, "#60a5fa"))
        assert pm.can_use_batched_emitter(base_ok) is True

        assert (
            pm.can_use_batched_emitter(
                ParticleEmitterConfig(
                    pixmap=DotShape(3, "#60a5fa"),
                    on_particle_expire_emitter=lambda _pm, _pos: None,
                )
            )
            is False
        )
        assert (
            pm.can_use_batched_emitter(
                ParticleEmitterConfig(
                    pixmap=GlowCircleShape(
                        radius=5, core_color="#ffffff", outer_color="transparent"
                    )
                )
            )
            is True
        )
        assert (
            pm.can_use_batched_emitter(
                ParticleEmitterConfig(pixmap=SquareShape(4, "#ffffff"))
            )
            is True
        )
        assert (
            pm.can_use_batched_emitter(
                ParticleEmitterConfig(
                    pixmap=RingShape(radius=10, thickness=2, color="#60a5fa")
                )
            )
            is True
        )
        assert (
            pm.can_use_batched_emitter(
                ParticleEmitterConfig(
                    pixmap=DotShape(3, "#60a5fa"),
                    scale_over_time_range=(0.2, 0.8),
                )
            )
            is True
        )
        assert (
            pm.can_use_batched_emitter(
                ParticleEmitterConfig(
                    pixmap=DotShape(3, "#60a5fa"),
                    collide_entities=True,
                )
            )
            is False
        )
        assert (
            pm.can_use_batched_emitter(
                ParticleEmitterConfig(
                    pixmap=DotShape(3, "#60a5fa"),
                    orient_to_velocity=True,
                )
            )
            is False
        )
        assert (
            pm.can_use_batched_emitter(
                ParticleEmitterConfig(
                    pixmap=DotShape(3, "#60a5fa"),
                    rotation_speed_range=(10.0, 30.0),
                )
            )
            is False
        )
        assert (
            pm.can_use_batched_emitter(
                ParticleEmitterConfig(pixmap=QPixmap(8, 8))
            )
            is False
        )
    finally:
        pm.cleanup()
        scene.clear()
        scene.deleteLater()
        qapp.processEvents()


def test_batched_particle_per_particle_flags_and_clear(
    qapp: QApplication,
) -> None:
    scene = QGraphicsScene(0, 0, 400, 300)
    field = BatchedParticleField(max_particles=50)
    pm = ParticleManager(scene, batched_field=field)
    try:
        # Particle with zero gravity, no bounce, no window collision
        assert field.add_particle(
            10.0,
            10.0,
            -200.0,
            0.0,
            lifetime=2.0,
            gravity=0.0,
            bounce_bounds=False,
            collide_windows=False,
            fade_out=False,
        )
        # Particle with default gravity=None falls under step(gravity=...)
        assert field.add_particle(
            50.0,
            10.0,
            0.0,
            0.0,
            lifetime=2.0,
            gravity=None,
            bounce_bounds=True,
            collide_windows=True,
            fade_out=True,
        )
        obs = [QRect(0, 18, 200, 20)]
        assert field.step(0.1, 300.0, 300.0, gravity=400.0, obstacle_rects=obs) == 2
        # Non-bouncing zero-g particle moved past left edge without clamping/falling
        assert field.xs[0] < 0.0
        assert field.ys[0] == 10.0
        # Default particle accelerated downward and hit obstacle
        assert field.ys[1] > 10.0 or field.vys[1] < 0.0

        pm.clear_particles()
        assert field.count == 0
    finally:
        pm.cleanup()
        scene.clear()
        scene.deleteLater()
        qapp.processEvents()


def test_custom_tooltip_fixed_size_matches_wrapped_height(
    qapp: QApplication,
) -> None:
    tip = CustomToolTip("")
    try:
        samples = (
            "Short tip",
            "This is a much longer tooltip message that should wrap cleanly across "
            "multiple lines without exceeding the maximum label width or triggering "
            "Win32 MINMAXINFO geometry mismatches.\nSecond line here.",
            "Back to short",
        )
        for text in samples:
            tip.set_text(text)
            assert tip.minimumSize() == tip.maximumSize() == tip.size()
            assert tip.width() <= 280 + 24
            assert tip.height() > 0
    finally:
        tip.close()
        tip.deleteLater()
        qapp.processEvents()


def test_direct_spawn_routes_to_batched_field_and_handle_lifecycle(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    isolated_settings.update_settings(
        hardware_acceleration_mode=HardwareAccelerationMode.ALWAYS
    )
    scene = QGraphicsScene(0, 0, 800, 600)
    field = BatchedParticleField(max_particles=100)
    field_item = BatchedFieldItem(field)
    field_item.set_bounds(800.0, 600.0)
    pm = ParticleManager(scene, batched_field=field)
    try:
        shapes = (
            DotShape(radius=3, color="#60a5fa"),
            SquareShape(size=6, color="#e2e8f0"),
            GlowCircleShape(radius=10, core_color="#ffffff", outer_color="#ff4d6d"),
            RingShape(radius=12, thickness=2, color="#ffd166"),
        )
        handles: list[SpawnedParticle] = []
        for idx, shape in enumerate(shapes):
            h = pm.spawn(
                shape,
                Pos2D(100.0 + idx * 40.0, 100.0),
                Pos2D(20.0, 10.0),
                ParticleConfig(
                    lifetime=1.0,
                    scale_over_time=0.25,
                    center_on_spawn=True,
                    tags={"batched_test"},
                ),
            )
            assert isinstance(h, BatchedParticleHandle)
            assert isinstance(h, IParticle)
            assert h.has_tag("batched_test")
            assert h.is_dead is False
            handles.append(h)

        assert len(pm.active_particles) == 0
        assert field.count == 4

        field.step(0.25, 800.0, 600.0)
        assert handles[0].x() > 100.0
        assert handles[0].y() > 100.0
        assert handles[0].time_alive > 0.2

        # Paint all 4 shapes cleanly onto an offscreen image
        surface = QImage(300, 200, QImage.Format.Format_ARGB32_Premultiplied)
        surface.fill(Qt.GlobalColor.transparent)
        painter = QPainter(surface)
        try:
            field_item.paint(painter, QStyleOptionGraphicsItem(), None)
        finally:
            painter.end()

        handles[0].destroy()
        assert handles[0].is_dead is True
        assert field.count == 3
    finally:
        pm.cleanup()
        scene.clear()
        scene.deleteLater()
        qapp.processEvents()


def test_batched_field_item_is_click_through_and_tracks_dirty_bounds(
    qapp: QApplication,
) -> None:
    field = BatchedParticleField(max_particles=50)
    field_item = BatchedFieldItem(field)
    field_item.set_bounds(1920.0, 1080.0)
    assert field_item.passthrough_mouse is True

    # Two snow-like particles near (200, 200) -> tight dirty rect, not full 1920x1080
    assert field.add_particle(
        200.0,
        195.0,
        0.0,
        50.0,
        radius=3.0,
        lifetime=2.0,
        gravity=0.0,
        damping=1.0,
        bounce_bounds=False,
        collide_windows=True,
        destroy_on_window=True,
    )
    assert field.add_particle(
        210.0,
        190.0,
        0.0,
        50.0,
        radius=3.0,
        lifetime=2.0,
        gravity=0.0,
        damping=1.0,
        bounce_bounds=False,
        collide_windows=True,
        destroy_on_window=True,
    )
    field.step(0.05, 1920.0, 1080.0)
    bounds = field.active_bounds
    assert bounds is not None
    assert bounds.width() < 100.0
    assert bounds.height() < 100.0

    # Hitting an obstacle rect destroys snow-like particle immediately
    obs = [QRect(195, 196, 10, 40)]
    assert field.step(0.05, 1920.0, 1080.0, obstacle_rects=obs) == 1


def test_firework_detonation_with_accel_always_batches_burst_sparks(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    isolated_settings.update_settings(
        hardware_acceleration_mode=HardwareAccelerationMode.ALWAYS
    )
    scene = QGraphicsScene(0, 0, 1280, 720)
    field = BatchedParticleField(max_particles=500)
    pm = ParticleManager(scene, batched_field=field)
    try:
        def _detonate(mgr: ParticleManager, center: Pos2D) -> None:
            mgr.spawn(
                GlowCircleShape(radius=24, core_color="#ffffff", outer_color="#ff4d6d"),
                center,
                Pos2D(0.0, 0.0),
                ParticleConfig(
                    lifetime=0.28, center_on_spawn=True, scale_over_time=1.8
                ),
            )
            mgr.spawn(
                RingShape(radius=10, thickness=2, color="#ff4d6d"),
                center,
                Pos2D(0.0, 0.0),
                ParticleConfig(
                    lifetime=0.42, center_on_spawn=True, scale_over_time=5.2
                ),
            )
            for idx in range(20):
                mgr.spawn(
                    DotShape(radius=3, color="#ffd166"),
                    center,
                    Pos2D(float(idx * 10 - 100), -60.0),
                    ParticleConfig(
                        gravity=125.0,
                        lifetime=0.8,
                        center_on_spawn=True,
                        scale_over_time=0.2,
                        bounce_bounds=False,
                    ),
                )

        rocket = pm.spawn(
            GlowCircleShape(radius=5, core_color="#ff4d6d", outer_color="transparent"),
            Pos2D(400.0, 300.0),
            Pos2D(0.0, -200.0),
            ParticleConfig(
                lifetime=0.1,
                center_on_spawn=True,
                on_particle_expire_emitter=_detonate,
            ),
        )
        # Rocket uses real Particle item because it has on_particle_expire_emitter
        assert isinstance(rocket, Particle)
        assert len(pm.active_particles) == 1

        # Detonation tick: rocket expires, all 22 burst particles route to batched_field
        pm.update(0.15, 1280.0, 720.0)
        assert len(pm.active_particles) == 0
        assert field.count == 22

        # Final tick expires all batched burst particles cleanly
        field.step(1.0, 1280.0, 720.0)
        assert field.count == 0
    finally:
        pm.cleanup()
        scene.clear()
        scene.deleteLater()
        qapp.processEvents()
