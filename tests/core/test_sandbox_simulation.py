"""
Unit and headless Qt tests for the 2D multi-material sandbox engine, API, and visual UI.
"""
from __future__ import annotations

import json, math
from typing import TYPE_CHECKING, Any, cast

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QImage, QMouseEvent, QPainter
from PySide6.QtWidgets import QStyleOptionGraphicsItem

from pytoningans.core.api import (
    SANDBOX_PRESETS,
    BaseEntityBehavior,
    ISandboxSimulation,
    IUICollapsibleSection,
    IUISwatchButton,
    Pos2D,
    SandboxMaterialDTO,
    SandboxMaterialPhase,
    SandboxPresetId,
    SandboxRenderMode,
    SandboxToolMode,
    SwatchStyle,
)
from pytoningans.core.constants import EntityState, HitboxShapeKind
from pytoningans.core.custom_ui.windows import CustomModWindow
from pytoningans.core.entity.indicators.stats_overlay import StatsOverlayWindow
from pytoningans.core.entity.physics import PhysicsSystem
from pytoningans.core.entity.physics.solid_collision import resolve_solid_depenetration
from pytoningans.core.entity_manager import EntityManager
from pytoningans.core.mod_manager import (
    ModManager,
    ModPackRegistry,
    get_available_packs,
)
from pytoningans.core.sandbox import SandboxSolver
from pytoningans.core.sandbox.reactions import _set_particle_slot
from pytoningans.core.sandbox.solver.gpu_shaders import (
    MAT_TABLE_BYTE_SIZE,
    PARAMS_BYTE_SIZE,
    SHADER_BUILD_GRID,
    SHADER_CLEAR_GRID,
    SHADER_DENSITY,
    SHADER_FORCES_INTEGRATE,
    pack_material_table,
    pack_rects,
    pack_sim_params,
)
from pytoningans.core.settings import HardwareAccelerationMode
from pytoningans.ui.mod_editor.components.layout_widgets import CustomSizeGrip
from pytoningans.ui.mod_settings_dialog import ModSettingsDialog
from pytoningans.ui.settings_dialog import SettingsDialog, SettingsTab
from pytoningans.ui.theme import apply_theme

if TYPE_CHECKING:
    from pathlib import Path
    from PySide6.QtWidgets import QApplication
    from pytoningans.core.settings import SettingsManager


class _DummyLocks:
    physics: bool = True


class _DummyPhysicsSys:
    is_grounded: bool = True


class _DummyModManager:
    def get_hitbox_rect(self) -> QRect:
        return QRect(0, 0, 40, 40)


class _DummyEntity:
    """Minimal duck-typed body for testing 2-way sandbox coupling."""

    def __init__(
        self, x: float, y: float, vx: float = 0.0, vy: float = 0.0
    ) -> None:
        self._x: float = x
        self._y: float = y
        self.velocity_x: float = vx
        self.velocity_y: float = vy
        self.is_dragged: bool = False
        self.is_physics_enabled: bool = True
        self.is_dead: bool = False
        self.is_held: bool = False
        self.locks = _DummyLocks()
        self.physics_sys = _DummyPhysicsSys()
        self.mod_manager = _DummyModManager()
        self.body_rect = QRect(0, 0, 40, 40)
        self.current_hitbox = QRect(0, 0, 40, 40)
        self.current_extra_hitboxes: list[tuple[str, QRect]] = []

    def x(self) -> float:
        return self._x

    def y(self) -> float:
        return self._y

    def get_body_hitboxes_local(self) -> list[QRect]:
        return [QRect(0, 0, 40, 40)]

    def boundingRect(self) -> QRectF:
        return QRectF(0.0, 0.0, 40.0, 40.0)


def test_sandbox_presets_cover_all_four_phases() -> None:
    assert len(SANDBOX_PRESETS) == 14
    phases = {dto.phase for dto in SANDBOX_PRESETS.values()}
    assert phases == {
        SandboxMaterialPhase.LIQUID,
        SandboxMaterialPhase.POWDER,
        SandboxMaterialPhase.SOLID,
        SandboxMaterialPhase.GAS,
    }
    assert SandboxPresetId.OIL in SANDBOX_PRESETS
    assert SandboxPresetId.SAND in SANDBOX_PRESETS
    assert SandboxPresetId.STONE in SANDBOX_PRESETS
    assert SandboxPresetId.FIRE in SANDBOX_PRESETS
    assert all(dto.description for dto in SANDBOX_PRESETS.values())


def test_sandbox_solver_gravity_obstacles_pressure_and_tools() -> None:
    solver = SandboxSolver(
        material=SANDBOX_PRESETS[SandboxPresetId.WATER], max_particles=50
    )
    assert solver.spawn_burst(100.0, 50.0, count=80, radius=10.0, speed_spread=0.0) == 50
    assert solver.count == 50

    for _ in range(10):
        solver.step(0.016, 400.0, 300.0)
    assert max(solver.xs) - min(solver.xs) > 18.0

    obs = [(60.0, 140.0, 180.0, 180.0)]
    solver.clear()
    solver.spawn_burst(120.0, 110.0, count=12, radius=16.0, speed_spread=5.0)
    for _ in range(45):
        solver.step(0.016, 400.0, 300.0, obstacle_rects=obs)
        assert not any(
            60.0 < x < 180.0 and 140.0 < y < 180.0
            for x, y in zip(solver.xs, solver.ys)
        )
    assert any(y >= 120.0 for y in solver.ys)

    sample = solver.sample_at(120.0, 125.0, radius=80.0)
    assert sample.count > 0
    assert sample.density > 0.0
    assert solver.apply_radial_impulse(
        120.0, 125.0, radius=90.0, strength=200.0, swirl=300.0
    ) > 0
    assert solver.drain_circle(120.0, 125.0, radius=400.0) == 12
    assert solver.count == 0


def test_sandbox_oil_floats_sand_sinks_solid_pins_and_gas_rises() -> None:
    solver = SandboxSolver(max_particles=400)
    # Draw a solid Stone U-tank (bottom + left/right walls)
    for gx in range(90, 210, 10):
        solver.spawn_particle(float(gx), 220.0, material_type="stone")
    for gy in range(110, 220, 10):
        solver.spawn_particle(90.0, float(gy), material_type="stone")
        solver.spawn_particle(200.0, float(gy), material_type="stone")
    stone_orig_x = list(solver.xs)
    stone_orig_y = list(solver.ys)

    # Mix Oil, Water, and Sand inside the Stone tank (intentionally inverted!)
    for gx in range(112, 188, 12):
        for gy in range(178, 208, 12):
            solver.spawn_particle(float(gx), float(gy), material_type="oil")
    for gx in range(112, 188, 12):
        for gy in range(152, 178, 12):
            solver.spawn_particle(float(gx), float(gy), material_type="water")
    for gx in range(112, 188, 12):
        for gy in range(126, 152, 12):
            solver.spawn_particle(float(gx), float(gy), material_type="sand")
    # Spawn rising Fire outside
    solver.spawn_burst(
        280.0, 200.0, count=12, radius=10.0, speed_spread=0.0, material_type="fire"
    )

    # Apply impulse — Stone MUST remain pinned
    solver.apply_radial_impulse(145.0, 220.0, radius=120.0, strength=180.0)
    for _ in range(140):
        solver.step(0.016, 400.0, 300.0)

    mats = solver._materials
    slots = solver.type_slots
    stone_now = [
        (solver.xs[i], solver.ys[i])
        for i, s in enumerate(slots)
        if mats[s].id == "stone"
    ]
    assert stone_now == list(zip(stone_orig_x, stone_orig_y))

    oil_ys = [solver.ys[i] for i, s in enumerate(slots) if mats[s].id == "oil"]
    water_ys = [solver.ys[i] for i, s in enumerate(slots) if mats[s].id == "water"]
    sand_ys = [solver.ys[i] for i, s in enumerate(slots) if mats[s].id == "sand"]
    fire_ys = [solver.ys[i] for i, s in enumerate(slots) if mats[s].id == "fire"]
    assert sum(oil_ys) / len(oil_ys) < sum(water_ys) / len(water_ys)
    assert sum(water_ys) / len(water_ys) < sum(sand_ys) / len(sand_ys)
    assert sum(fire_ys) / len(fire_ys) < 160.0


def test_sandbox_material_chemistry_and_toggle(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        world = em.active_worlds[0]
        sb = world.sandbox

        # 1. Reactions OFF prevents transmutations
        sb.set_interaction_flags(material_reactions=False)
        sb.spawn_burst(
            100.0, 200.0, count=10, radius=6.0, speed_spread=0.0, material_type="fire"
        )
        sb.spawn_burst(
            104.0, 200.0, count=10, radius=6.0, speed_spread=0.0,
            material_type="gunpowder"
        )
        for _ in range(10):
            sb.update(0.02, 400.0, 300.0)
        assert sb.get_type_counts().get("gunpowder", 0) == 10

        # 2. Reactions ON: Fire + Gunpowder explodes into Fire + sparks
        sb.set_interaction_flags(material_reactions=True)
        for _ in range(12):
            sb.update(0.02, 400.0, 300.0)
        assert sb.get_type_counts().get("gunpowder", 0) < 10

        # 3. Lava + Water -> Stone + Steam
        sb.clear()
        sb.spawn_burst(
            140.0, 250.0, count=16, radius=8.0, speed_spread=0.0, material_type="lava"
        )
        sb.spawn_burst(
            146.0, 250.0, count=16, radius=8.0, speed_spread=0.0, material_type="water"
        )
        for _ in range(25):
            sb.update(0.02, 400.0, 300.0)
        counts = sb.get_type_counts()
        assert (
            counts.get("stone", 0) > 0 or
            counts.get("steam", 0) > 0 or
            world.batched_field.count > 0
        )

        # 4. Fire + Oil ignites Oil into Fire
        sb.clear()
        sb.spawn_burst(
            100.0, 250.0, count=12, radius=6.0, speed_spread=0.0, material_type="oil"
        )
        sb.spawn_burst(
            104.0, 250.0, count=10, radius=6.0, speed_spread=0.0, material_type="fire"
        )
        for _ in range(25):
            sb.update(0.02, 400.0, 300.0)
        assert sb.get_type_counts().get("oil", 0) < 12

        # 5. Fire + Ice melts Ice into Water
        sb.clear()
        for gx in range(100, 140, 8):
            sb.spawn_particle(float(gx), 250.0, material_type="ice")
        sb.spawn_burst(
            116.0, 246.0, count=10, radius=8.0, speed_spread=0.0, material_type="fire"
        )
        for _ in range(25):
            sb.update(0.02, 400.0, 300.0)
        assert sb.get_type_counts().get("water", 0) > 0

        # 6. Acid dissolves Stone
        sb.clear()
        for gx in range(100, 140, 8):
            sb.spawn_particle(float(gx), 260.0, material_type="stone")
        sb.spawn_burst(
            116.0, 254.0, count=12, radius=8.0, speed_spread=0.0, material_type="acid"
        )
        for _ in range(30):
            sb.update(0.02, 400.0, 300.0)
        assert sb.get_type_counts().get("stone", 0) < 5
    finally:
        em.shutdown()
        qapp.processEvents()


def test_sandbox_gas_decays_and_solid_brush_paints_cleanly(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        sb = em.active_worlds[0].sandbox
        sb.spawn_burst(100.0, 40.0, count=20, radius=8.0, material_type="steam")
        for _ in range(80):
            sb.update(0.025, 400.0, 300.0)
        assert sb.count < 20

        # Solid brush stroke paints pinned particles with zero velocity
        sb.clear()
        sb.set_active_material(SandboxPresetId.STONE)
        sb.set_active_tool(SandboxToolMode.POUR)
        sb._paint_solid_brush(100.0, 100.0, (140.0, 100.0))
        assert sb.count > 0
        assert all(
            vx == 0.0 and vy == 0.0 for vx, vy in zip(sb.solver.vxs, sb.solver.vys)
        )
    finally:
        em.shutdown()
        qapp.processEvents()


def test_sandbox_two_way_entity_coupling() -> None:
    solver = SandboxSolver(
        material=SANDBOX_PRESETS[SandboxPresetId.WATER], max_particles=200
    )
    for gx in range(102, 142, 8):
        for gy in range(102, 142, 8):
            solver.spawn_particle(float(gx), float(gy), 0.0, 0.0)
    solver.step(0.016, 400.0, 300.0)

    ent = _DummyEntity(100.0, 100.0, vx=4.0, vy=5.0)
    orig_vxs = list(solver.vxs)
    orig_vys = list(solver.vys)
    solver.couple_entities(0.016, [cast(Any, ent)], [])

    assert ent.velocity_y < 5.0
    assert ent.velocity_x < 4.0
    moved_particles: int = sum(
        1
        for i in range(solver.count)
        if abs(solver.vxs[i] - orig_vxs[i]) > 1.0
        or abs(solver.vys[i] - orig_vys[i]) > 1.0
    )
    assert moved_particles > 0

    rest_ent = _DummyEntity(100.0, 100.0, vx=0.5, vy=0.0)
    for _ in range(20):
        solver.step(0.016, 400.0, 300.0)
        solver.couple_entities(0.016, [cast(Any, rest_ent)], [])
    assert abs(rest_ent.velocity_x) < 1.0


def test_sandbox_renderer_all_four_phases_and_modes(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        sb = em.active_worlds[0].sandbox
        assert isinstance(sb, ISandboxSimulation)
        sb.spawn_burst(
            60.0, 120.0, count=20, radius=12.0, speed_spread=0.0, material_type="water"
        )
        sb.spawn_burst(
            130.0, 120.0, count=20, radius=12.0, speed_spread=0.0, material_type="sand"
        )
        sb.spawn_burst(
            200.0, 120.0, count=12, radius=10.0, speed_spread=0.0, material_type="stone"
        )
        sb.spawn_burst(
            260.0, 120.0, count=15, radius=12.0, speed_spread=0.0, material_type="fire"
        )
        sb.update(0.016, 320.0, 300.0)

        for mode in (
            SandboxRenderMode.METABALL,
            SandboxRenderMode.PIXEL,
            SandboxRenderMode.DROPLET,
            SandboxRenderMode.ASCII,
        ):
            sb.set_render_mode(mode)
            canvas = QImage(320, 300, QImage.Format.Format_ARGB32_Premultiplied)
            canvas.fill(0)
            painter = QPainter(canvas)
            opt = QStyleOptionGraphicsItem()
            opt.exposedRect = QRectF(0.0, 0.0, 320.0, 300.0)
            sb.graphics_item.paint(painter, opt, None)
            painter.end()

            non_zero: int = sum(
                1
                for y in range(60, 180, 4)
                for x in range(30, 290, 4)
                if canvas.pixelColor(x, y).alpha() > 0
            )
            assert non_zero > 10, f"Mode {mode} painted too few pixels"
    finally:
        em.shutdown()
        qapp.processEvents()


def test_single_occupancy_heterogeneous_renderer_no_superimposition(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        sb = em.active_worlds[0].sandbox
        sb.spawn_burst(
            110.0, 140.0, count=20, radius=10.0, speed_spread=0.0, material_type="water"
        )
        sb.spawn_burst(
            130.0, 140.0, count=20, radius=10.0, speed_spread=0.0, material_type="lava"
        )
        for _ in range(6):
            sb.spawn_particle(220.0, 140.0, material_type="water")
            sb.spawn_particle(220.0, 140.0, material_type="lava")
        sb.solver._last_active_bounds = QRectF(60.0, 90.0, 220.0, 100.0)

        for mode in (SandboxRenderMode.METABALL, SandboxRenderMode.PIXEL):
            sb.set_render_mode(mode)
            canvas = QImage(300, 300, QImage.Format.Format_ARGB32_Premultiplied)
            canvas.fill(0)
            painter = QPainter(canvas)
            opt = QStyleOptionGraphicsItem()
            opt.exposedRect = QRectF(0.0, 0.0, 300.0, 300.0)
            sb.graphics_item.paint(painter, opt, None)
            painter.end()

            has_water = False
            has_lava = False
            muddy_blend = 0
            for y in range(110, 170, 2):
                for x in range(85, 155, 2):
                    c = canvas.pixelColor(x, y)
                    if c.alpha() < 80:
                        continue
                    if c.blue() > c.red() + 40:
                        has_water = True
                    elif c.red() > c.blue() + 60:
                        has_lava = True
                    elif c.red() > 120 and c.blue() > 120 and c.green() < 110:
                        muddy_blend += 1
            assert has_water and has_lava, f"Missing pure hues in {mode}"
            assert muddy_blend == 0, f"Found {muddy_blend} superimposed pixels in {mode}"

            tie_col = canvas.pixelColor(220, 140)
            assert tie_col.alpha() > 150
            assert tie_col.red() > tie_col.blue() + 60
    finally:
        em.shutdown()
        qapp.processEvents()


def test_sandbox_emitters_taskbar_and_faucet_ux(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    isolated_settings.update_settings(enable_taskbar_physics=True)
    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        world = em.active_worlds[0]
        sb = world.sandbox
        sb.set_interaction_flags(collide_windows=False)

        for x in range(80, 220, 20):
            sb.spawn_particle(float(x), 275.0, 0.0, 50.0)
        sb.update(0.016, 400.0, 300.0, taskbar_rects=[QRect(0, 250, 400, 50)])
        r: float = sb.material.particle_radius
        assert all(y <= 250.0 - r + 0.5 for y in sb.solver.ys)
        assert sb.push_from_rising_floor(210.0, 40.0) > 0
        assert all(y <= 210.0 - r + 0.5 for y in sb.solver.ys)

        sb.clear()
        sb.set_active_tool(SandboxToolMode.FAUCET)
        pt = QPointF(150.0, 80.0)
        left_press = QMouseEvent(
            QEvent.Type.MouseButtonPress, pt, pt,
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        right_press = QMouseEvent(
            QEvent.Type.MouseButtonPress, pt, pt,
            Qt.MouseButton.RightButton, Qt.MouseButton.RightButton,
            Qt.KeyboardModifier.NoModifier,
        )
        assert sb.handle_mouse_press(left_press) is True
        assert len(sb.list_emitters()) == 1
        assert sb.handle_mouse_press(right_press) is True
        assert sb.is_tool_active is False
        assert len(sb.list_emitters()) == 1
        sb.set_active_tool(SandboxToolMode.FAUCET)
        assert sb.handle_mouse_press(left_press) is True
        assert len(sb.list_emitters()) == 0
    finally:
        em.shutdown()
        qapp.processEvents()


def test_sandbox_extension_pack_and_visual_custom_ui(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    mods_dir: Path = tmp_path / "mods"
    pack_dir: Path = mods_dir / "mini_sandbox_ext"
    pack_dir.mkdir(parents=True)
    (pack_dir / "pack.json").write_text(
        json.dumps(
            {
                "id": "mini_sandbox_ext",
                "name": "Mini Sandbox Ext",
                "pack_type": "extension",
                "version": "1.0.0",
                "app_version": "0.17.0",
                "author": "Tester",
                "description": "Test extension using world.sandbox",
                "shared_script": "pack.py",
                "sub_mods": [],
            }
        ),
        encoding="utf-8",
    )
    (pack_dir / "pack.py").write_text(
        (
            "from api import BaseModPack, PackMenuAction\n"
            "class MiniSandbox(BaseModPack):\n"
            "    def on_pack_loaded(self) -> None:\n"
            "        self.unloaded = False\n"
            "    def get_menu_actions(self) -> list[PackMenuAction]:\n"
            "        return [PackMenuAction(label='Splash', callback=self._splash)]\n"
            "    def _splash(self) -> None:\n"
            "        for w in self.entity_manager.active_worlds:\n"
            "            w.sandbox.spawn_burst(100.0, 100.0, count=8)\n"
            "    def build_settings_ui(self, ui) -> None:\n"
            "        ui.add_label('Sandbox Settings OK')\n"
            "    def on_pack_unloaded(self) -> None:\n"
            "        self.unloaded = True\n"
        ),
        encoding="utf-8",
    )

    ModPackRegistry.clear()
    em = EntityManager(ModManager(mods_dir.as_posix()))
    try:
        packs = get_available_packs(mods_dir)
        pack = packs["mini_sandbox_ext"]
        pack.get_menu_actions()[0].callback()
        assert em.active_worlds[0].sandbox.count == 8

        win = em.active_worlds[0].ui.create_window(
            "Sandbox Studio Test", width=480, height=640
        )
        assert isinstance(win, CustomModWindow)
        assert isinstance(win.grip, CustomSizeGrip)
        grid = win.add_grid(columns=3, spacing=6)
        sw = grid.add_swatch_button(
            "Water", "#38bdf8", style=SwatchStyle.LIQUID, selected=True
        )
        assert isinstance(sw, IUISwatchButton)
        assert sw.is_selected() is True
        sw.set_selected(False)
        assert sw.is_selected() is False
        btn = win.add_button("Pour & Draw", selected=True)
        assert btn.get_text() == "Pour & Draw"
        assert btn.is_selected() is True
        sec = win.add_collapsible_section("Physics", collapsed=True)
        assert isinstance(sec, IUICollapsibleSection)
        assert sec.is_collapsed() is True
        sec.set_collapsed(False)
        assert sec.is_collapsed() is False
        sec.add_label("Inside section")
        win.show()
        qapp.processEvents()
        win.close()

        ms_dlg = ModSettingsDialog(em)
        try:
            ms_dlg.refresh_panels(rescan=True)
            labels = [
                ms_dlg.panel_list.item(i).text()
                for i in range(ms_dlg.panel_list.count())
            ]
            assert "Mini Sandbox Ext" in labels
        finally:
            ms_dlg.close()
            ms_dlg.deleteLater()

        ctrl = pack.controller
        em.shutdown()
        assert ctrl is not None and getattr(ctrl, "unloaded", False) is True
    finally:
        ModPackRegistry.clear()
        ModPackRegistry.set_entity_manager(None)
        qapp.processEvents()


def test_sandbox_gpu_shaders_fallback_and_stats_overlay(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    assert PARAMS_BYTE_SIZE == 96
    assert MAT_TABLE_BYTE_SIZE == 1536
    for src in (SHADER_CLEAR_GRID, SHADER_BUILD_GRID, SHADER_DENSITY, SHADER_FORCES_INTEGRATE):
        assert "#version 430 core" in src
        assert "binding = 5" in src
        assert "std430" in src
    assert "binding = 10" in SHADER_DENSITY
    assert "binding = 11" in SHADER_DENSITY
    assert "min(0.65, fricW)" in SHADER_FORCES_INTEGRATE

    mat_table = pack_material_table(
        [SANDBOX_PRESETS[SandboxPresetId.WATER], SANDBOX_PRESETS[SandboxPresetId.SAND]], 0.016
    )
    assert len(mat_table) * 4 == 1536
    assert len(pack_rects([], [])) == 4
    assert len(pack_sim_params(
        count=10, cols=20, rows=15, total_cells=300, inv_cs=0.05, h2=400.0, inv_h=0.05,
        dt=0.016, grav_dy=15.0, damp=0.993, pressure_k=7.0, cohesion_k=0.5, visc_k=0.03,
        wall_pressure_k=6.0, wall_visc_k=0.04, rest_density2=6.0, wall_base_dens=9.0,
        radius=7.0, restitution=0.2, bounds_w=1920.0, bounds_h=1080.0,
        wall_count=0, taskbar_count=0, obstacle_count=0,
    )) == 96

    isolated_settings.update_settings(
        hardware_acceleration_mode=HardwareAccelerationMode.AUTO,
        hardware_accel_threshold=100,
        show_fps_verbose=True,
    )
    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        world = em.active_worlds[0]
        world.sandbox.spawn_burst(150.0, 150.0, count=120, radius=30.0)
        world.update_systems(16)
        assert world.get_acceleration_status().engaged is True

        overlay = StatsOverlayWindow(em)
        try:
            overlay.refresh_now()
            snap = overlay._snapshot
            assert snap.sandbox_count == 120
            assert snap.sandbox_backend in ("CPU", "GPU")
            overlay.grab()
        finally:
            overlay.cleanup()
            overlay.close()
            overlay.deleteLater()
    finally:
        em.shutdown()
        qapp.processEvents()


def test_entity_sandbox_reactions_and_behavior_override(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    class _DamageableEntity(_DummyEntity):
        def __init__(self, x: float, y: float, vx: float = 0.0, vy: float = 0.0) -> None:
            super().__init__(x, y, vx, vy)
            self.damage_taken: int = 0
            self.behavior: Any = None

        def take_damage(self, amount: int) -> None:
            self.damage_taken += int(amount)

    class _ImmuneBehavior(BaseEntityBehavior):
        def __init__(self) -> None:
            self.seen_types: list[str] = []

        def on_sandbox_contact(self, entity: Any, contact: Any) -> bool:
            self.seen_types.append(contact.dominant_type)
            return True

    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        sb = em.active_worlds[0].sandbox
        for gx in range(88, 160, 8):
            for gy in range(256, 296, 8):
                sb.spawn_particle(float(gx), float(gy), material_type="lava")
        victim = _DamageableEntity(100.0, 255.0, vy=1.0)
        for _ in range(45):
            sb.update(0.02, 400.0, 300.0, entities=[cast(Any, victim)])
        assert victim.damage_taken > 0

        sb.set_interaction_flags(sandbox_hazards=False)
        safe_ent = _DamageableEntity(100.0, 255.0, vy=1.0)
        for _ in range(45):
            sb.update(0.02, 400.0, 300.0, entities=[cast(Any, safe_ent)])
        assert safe_ent.damage_taken == 0

        sb.set_interaction_flags(sandbox_hazards=True)
        immune_ent = _DamageableEntity(100.0, 255.0, vy=1.0)
        beh = _ImmuneBehavior()
        immune_ent.behavior = beh
        for _ in range(45):
            sb.update(0.02, 400.0, 300.0, entities=[cast(Any, immune_ent)])
        assert "lava" in beh.seen_types
        assert immune_ent.damage_taken == 0

        sb.clear()
        for gx in range(88, 160, 8):
            for gy in range(256, 296, 8):
                sb.spawn_particle(float(gx), float(gy), material_type="slime")
        bouncer = _DamageableEntity(100.0, 255.0, vy=6.0)
        sb.update(0.016, 400.0, 300.0, entities=[cast(Any, bouncer)])
        assert bouncer.velocity_y < 0.0
    finally:
        em.shutdown()
        qapp.processEvents()


def test_settings_dialog_and_passthrough_shape(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    apply_theme("dark")
    dlg = SettingsDialog()
    try:
        dlg.tabs.setCurrentIndex(int(SettingsTab.DeveloperAndDebugging))
        dlg.show()
        qapp.processEvents()
        dev_tab = dlg._tabs_by_id[SettingsTab.DeveloperAndDebugging]
        dev_scroll = dlg._tab_scrolls[SettingsTab.DeveloperAndDebugging]
        assert not dev_tab.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        pix = dev_scroll.viewport().grab()
        sample = pix.toImage().pixelColor(
            max(1, pix.width() - 8), max(1, pix.height() - 8)
        )
        assert (sample.red(), sample.green(), sample.blue()) != (0, 0, 0)
    finally:
        dlg.close()
        dlg.deleteLater()

    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        world = em.active_worlds[0]
        assert world.sandbox.graphics_item.shape().isEmpty() is True
        world.sandbox.spawn_burst(120.0, 120.0, count=25, radius=20.0)
        world.sandbox.update(0.016, 400.0, 300.0)
        assert max(
            math.hypot(vx, vy)
            for vx, vy in zip(world.sandbox.solver.vxs, world.sandbox.solver.vys)
        ) < 500.0
        geom = world.geometry()
        global_pt = QPoint(geom.x() + 120, geom.y() + 120)
        assert world._should_capture_pointer(global_pt) is False
        world.sandbox.set_active_tool(SandboxToolMode.POUR)
        assert world._should_capture_pointer(global_pt) is True
        world.sandbox.set_active_tool(SandboxToolMode.NONE)
        assert world._should_capture_pointer(global_pt) is False
    finally:
        em.shutdown()
        qapp.processEvents()


def test_voxel_and_ascii_solid_walls_are_gapless_and_dense(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        sb = em.active_worlds[0].sandbox
        # Default appearance mode must be Pixel / Voxel Sandbox
        assert sb.render_mode == SandboxRenderMode.PIXEL

        # Draw a solid horizontal Stone wall via the stroke brush
        sb.set_active_material(SandboxPresetId.STONE)
        sb.set_active_tool(SandboxToolMode.POUR)
        sb._paint_solid_brush(80.0, 150.0, (220.0, 150.0))
        sb.update(0.016, 300.0, 300.0)

        # Voxel mode must paint ZERO alpha gaps along the wall centerline
        sb.set_render_mode(SandboxRenderMode.PIXEL)
        pix_canvas = QImage(300, 300, QImage.Format.Format_ARGB32_Premultiplied)
        pix_canvas.fill(0)
        p = QPainter(pix_canvas)
        opt = QStyleOptionGraphicsItem()
        opt.exposedRect = QRectF(0.0, 0.0, 300.0, 300.0)
        sb.graphics_item.paint(p, opt, None)
        p.end()
        gaps = [
            x for x in range(88, 213, 2)
            if pix_canvas.pixelColor(x, 150).alpha() == 0
        ]
        assert not gaps, f"Found voxel gaps along solid Stone wall at x={gaps[:10]}"

        # ASCII mode must paint dense glyphs in every 10 px column along the wall
        sb.set_render_mode(SandboxRenderMode.ASCII)
        ascii_canvas = QImage(300, 300, QImage.Format.Format_ARGB32_Premultiplied)
        ascii_canvas.fill(0)
        p2 = QPainter(ascii_canvas)
        sb.graphics_item.paint(p2, opt, None)
        p2.end()
        empty_cols: list[int] = []
        for col_x in range(88, 212, 10):
            has_ink = any(
                ascii_canvas.pixelColor(x, y).alpha() > 0
                for y in range(140, 162, 2)
                for x in range(col_x, col_x + 10, 2)
            )
            if not has_ink:
                empty_cols.append(col_x)
        assert not empty_cols, f"Found empty ASCII columns along solid Stone wall: {empty_cols}"
    finally:
        em.shutdown()
        qapp.processEvents()


def test_register_custom_sandbox_material(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        sb = em.active_worlds[0].sandbox
        honey = SandboxMaterialDTO(
            id="honey",
            name="Honey",
            color="#f59e0b",
            highlight_color="#fef3c7",
            core_color="#b45309",
            gravity=500.0,
            viscosity=0.45,
            density_mass=1.8,
        )
        assert sb.register_material("honey", honey) == "honey"
        sb.spawn_burst(120.0, 120.0, count=10, radius=10.0, material_type="honey")
        assert sb.get_type_counts()["honey"] == 10
        sb.replace_all_material(SandboxPresetId.SLIME)
        assert sb.get_type_counts() == {"slime": 10}
    finally:
        em.shutdown()
        qapp.processEvents()


def test_solid_hitbox_meshing_caching_and_no_double_walling(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        sb = em.active_worlds[0].sandbox
        sb.set_interaction_flags(collide_windows=False)

        # Non-solid phases produce zero solid hitboxes
        for mat_id in ("water", "sand", "fire"):
            sb.spawn_particle(120.0, 120.0, material_type=mat_id)
        assert sb.get_solid_hitboxes() == []
        assert sb.has_solid_hitboxes is False
        sb.clear()

        # Horizontal Stone floor merges into 1 QRect
        for x in range(60, 220, 10):
            sb.spawn_particle(float(x), 180.0, material_type="stone")
        floor_rects = sb.get_solid_hitboxes()
        assert len(floor_rects) == 1
        assert floor_rects is sb.get_solid_hitboxes()

        # Pouring Water must not invalidate the cached solid hitbox list
        sb.spawn_particle(100.0, 80.0, material_type="water")
        assert sb.get_solid_hitboxes() is floor_rects

        # Sandbox update with collide_windows=False must not double-wall its own solids
        sb.update(0.016, 400.0, 300.0)
        assert sb.solver.wall_particle_count == 0

        # Vertical Stone wall merges into 1 QRect
        sb.clear()
        for y in range(60, 200, 10):
            sb.spawn_particle(200.0, float(y), material_type="stone")
        assert len(sb.get_solid_hitboxes()) == 1

        # U-shaped Stone bowl merges into 3 QRects
        sb.clear()
        for x in range(100, 220, 10):
            sb.spawn_particle(float(x), 200.0, material_type="stone")
        for y in range(120, 200, 10):
            sb.spawn_particle(100.0, float(y), material_type="stone")
            sb.spawn_particle(210.0, float(y), material_type="stone")
        assert len(sb.get_solid_hitboxes()) == 3

        # Erasing Stone immediately updates hitboxes
        sb.drain_circle(100.0, 120.0, 20.0)
        after_drain = sb.get_solid_hitboxes()
        assert len(after_drain) == 3
        assert after_drain[0].top() > 115

        # Chemistry transmutation Stone -> Water immediately refreshes hitboxes
        water_slot = sb.solver.resolve_slot("water")
        for idx in range(sb.solver.count):
            _set_particle_slot(sb.solver, idx, water_slot)
        assert sb.get_solid_hitboxes() == []

        # Transmutation Water -> Stone immediately creates hitboxes again
        stone_slot = sb.solver.resolve_slot("stone")
        _set_particle_slot(sb.solver, 0, stone_slot)
        assert len(sb.get_solid_hitboxes()) == 1

        sb.clear()
        assert sb.get_solid_hitboxes() == []
    finally:
        em.shutdown()
        qapp.processEvents()


class _PhysicsAnimStub:
    def __init__(self, owner: _PhysicsBodyStub) -> None:
        self._owner = owner

    def set_state(self, state: str) -> None:
        self._owner._state = state

    def refresh_frame(self) -> None:
        return None


class _PhysicsModStub:
    move_speed: float = 12.0
    solid_collision: bool = False
    can_climb_walls: bool = False
    allow_wall_climb: bool = False
    can_fly: bool = False
    can_roll: bool = False
    can_move_windows: bool = False
    window_move_mode: str = "none"
    bounciness: float = 0.0
    is_bouncy: bool = False
    slipperiness: float = 0.0
    min_fall_distance: float = 4.0

    def get_hitbox_rect(self) -> QRect:
        return QRect(0, 0, 32, 32)

    def get_frame_hitbox_shape(self, state: str, frame: int) -> HitboxShapeKind:
        return HitboxShapeKind.RECT

    def resolve_animation_meta(
        self, state: str, *, fallback_first_frame: bool = False
    ) -> Any:
        return None


class _PhysicsBodyStub:
    """Lightweight entity stub exercising the real `PhysicsSystem`."""

    def __init__(self, world: Any, x: float, y: float) -> None:
        self.world = world
        self._x: float = x
        self._y: float = y
        self.velocity_x: float = 0.0
        self.velocity_y: float = 0.0
        self.is_dragged: bool = False
        self.is_physics_enabled: bool = True
        self.is_dead: bool = False
        self.is_held: bool = False
        self.is_static: bool = False
        self._is_living_entity: bool = True
        self.facing_left: bool = False
        self.sprite_rotation: float = 0.0
        self.should_use_window_physics: bool = False
        self._state: str = EntityState.IDLE
        self.target_pos: Pos2D | None = None
        self.locks = _DummyLocks()
        self.mod_manager = _PhysicsModStub()
        self.anim_sys = _PhysicsAnimStub(self)
        self.body_rect = QRect(0, 0, 32, 32)
        self.current_hitbox = QRect(0, 0, 32, 32)
        self.current_extra_hitboxes: list[tuple[str, QRect]] = []
        self.current_hitbox_shape = HitboxShapeKind.RECT
        self.physics_sys = PhysicsSystem(cast(Any, self))

    @property
    def state(self) -> str:
        return self._state

    def x(self) -> float:
        return self._x

    def y(self) -> float:
        return self._y

    def setPos(self, x: float, y: float) -> None:
        self._x = float(x)
        self._y = float(y)

    def _clear_target_pos(self) -> None:
        self.target_pos = None

    def _on_movement_arrived(self) -> None:
        self.target_pos = None

    def _on_land(self) -> None:
        return None

    def _on_settle(self) -> None:
        return None

    def _on_bounce(self) -> None:
        return None

    def _on_state_change(self, old_state: str, new_state: str) -> None:
        return None


def test_solid_sandbox_terrain_blocks_entities_with_physics(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        world = em.active_worlds[0]
        sb = world.sandbox
        sb.set_interaction_flags(collide_windows=False, entity_coupling=True)

        # 1. Falling entity lands cleanly on a drawn Stone floor with zero fluid drag
        for x in range(80, 260, 10):
            sb.spawn_particle(float(x), 200.0, material_type="stone")
        floor_top: int = sb.get_solid_hitboxes()[0].top()

        walker = _PhysicsBodyStub(world, 120.0, 100.0)
        for _ in range(30):
            walker.physics_sys.update(16)
        assert walker.physics_sys.is_grounded is True
        assert abs((walker.y() + 32.0) - floor_top) <= 1.0

        # Ensure sliding on Stone incurs no sandbox fluid drag
        walker.velocity_x = 5.0
        before_drag_vx = walker.velocity_x
        sb.update(0.016, 400.0, 300.0, entities=[cast(Any, walker)])
        assert walker.velocity_x == before_drag_vx

        # 2. Moving entity walking right into a vertical Stone wall is blocked & flips
        sb.clear()
        for y in range(100, 260, 10):
            sb.spawn_particle(220.0, float(y), material_type="stone")
        wall_left: int = sb.get_solid_hitboxes()[0].left()

        runner = _PhysicsBodyStub(world, float(wall_left - 42), 160.0)
        runner._state = EntityState.MOVING
        runner.target_pos = Pos2D(float(wall_left + 120), 160.0)
        runner.physics_sys._tick_movement(20.0)
        assert runner.x() + 32.0 <= wall_left
        assert runner.facing_left is True

        # 3. Upward-jumping entity stops at a Stone ceiling with velocity_y == 0
        sb.clear()
        for x in range(80, 240, 10):
            sb.spawn_particle(float(x), 120.0, material_type="stone")
        ceil_bottom: int = sb.get_solid_hitboxes()[0].bottom()

        jumper = _PhysicsBodyStub(world, 120.0, float(ceil_bottom + 2))
        jumper.velocity_y = -10.0
        jumper.physics_sys.update(16)
        assert jumper.y() >= ceil_bottom - 0.5
        assert jumper.velocity_y == 0.0

        # 4. Depenetration cases: feet in floor, head grazing ceiling, side in wall
        sb.clear()
        for x in range(80, 240, 10):
            sb.spawn_particle(float(x), 200.0, material_type="stone")
        f_top: int = sb.get_solid_hitboxes()[0].top()
        embedded_floor = _PhysicsBodyStub(world, 120.0, float(f_top - 24))
        assert resolve_solid_depenetration(cast(Any, embedded_floor)) is True
        assert abs((embedded_floor.y() + 32.0) - f_top) <= 0.5

        sb.clear()
        for x in range(80, 240, 10):
            sb.spawn_particle(float(x), 120.0, material_type="stone")
        c_rect: QRect = sb.get_solid_hitboxes()[0]
        embedded_ceil = _PhysicsBodyStub(world, 120.0, float(c_rect.bottom() - 8))
        assert resolve_solid_depenetration(cast(Any, embedded_ceil)) is True
        assert embedded_ceil.y() >= c_rect.bottom() - 0.5

        sb.clear()
        for y in range(80, 260, 10):
            sb.spawn_particle(200.0, float(y), material_type="stone")
        w_rect: QRect = sb.get_solid_hitboxes()[0]
        embedded_wall = _PhysicsBodyStub(world, float(w_rect.left() - 24), 160.0)
        assert resolve_solid_depenetration(cast(Any, embedded_wall)) is True
        assert embedded_wall.x() + 32.0 <= w_rect.left()

        # 5. Disabling entity_coupling or draining the floor removes blocking hitboxes
        sb.clear()
        for x in range(80, 240, 10):
            sb.spawn_particle(float(x), 200.0, material_type="stone")
        sb.set_interaction_flags(entity_coupling=False)
        assert sb.get_solid_hitboxes() == []
        sb.set_interaction_flags(entity_coupling=True)
        assert len(sb.get_solid_hitboxes()) == 1
        sb.drain_circle(160.0, 200.0, 200.0)
        assert sb.get_solid_hitboxes() == []
    finally:
        em.shutdown()
        qapp.processEvents()
