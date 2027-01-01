"""Unit tests for Batch 2 particle optimizations and upfront menu preloading."""
from __future__ import annotations

import warnings
from typing import Any
from unittest.mock import MagicMock, patch

from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QGraphicsScene

from pytoningans.core.api import DotShape, Pos2D
from pytoningans.core.constants import RenderLayer
from pytoningans.core.particle.animated_particle import AnimatedParticle
from pytoningans.core.particle.particle import Particle
from pytoningans.core.particle.particle_manager import (
    MAX_POOLED_PARTICLES,
    ParticleManager,
)
from pytoningans.core.particle.types import ParticleConfig, ParticleEmitterConfig
from pytoningans.core.settings import SettingsManager
from pytoningans.ui.main_menu.dialogs_mixin import _MainMenuDialogsMixin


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
