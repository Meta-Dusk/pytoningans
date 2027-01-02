"""Unit and headless Qt tests for the 2D fluid simulation engine and API."""
from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, cast

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QImage, QMouseEvent, QPainter
from PySide6.QtWidgets import QStyleOptionGraphicsItem

from pytoningans.core.api import (
    FLUID_PRESETS,
    FluidPresetId,
    FluidRenderMode,
    FluidToolMode,
    IFluidSimulation,
)
from pytoningans.core.custom_ui.windows import CustomModWindow
from pytoningans.core.entity_manager import EntityManager
from pytoningans.core.fluid import FluidSolver
from pytoningans.core.mod_manager import (
    ModManager,
    ModPackRegistry,
    get_available_packs,
)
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
    """Minimal duck-typed body for testing 2-way fluid coupling."""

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


def test_fluid_solver_gravity_obstacles_pressure_and_tools() -> None:
    solver = FluidSolver(
        material=FLUID_PRESETS[FluidPresetId.WATER], max_particles=50
    )
    # Max particle cap honored
    assert solver.spawn_burst(100.0, 50.0, count=80, radius=10.0, speed_spread=0.0) == 50
    assert solver.count == 50

    # Pressure separates tightly stacked particles
    for _ in range(10):
        solver.step(0.016, 400.0, 300.0)
    spread_x: float = max(solver.xs) - min(solver.xs)
    assert spread_x > 18.0

    # 4-sided obstacle rect holds pooling fluid out of its interior (particles may cascade off edges)
    obs = [(60.0, 140.0, 180.0, 180.0)]
    solver.clear()
    solver.spawn_burst(120.0, 110.0, count=12, radius=16.0, speed_spread=5.0)
    for _ in range(45):
        solver.step(0.016, 400.0, 300.0, obstacle_rects=obs)
        assert not any(
            60.0 < x < 180.0 and 140.0 < y < 180.0
            for x, y in zip(solver.xs, solver.ys)
        )
    # Verify fluid settled onto the obstacle or cascaded off its edges
    assert any(y >= 120.0 for y in solver.ys)

    # Sample, radial impulse, and drain tools
    sample = solver.sample_at(120.0, 125.0, radius=80.0)
    assert sample.count > 0
    assert sample.density > 0.0

    affected: int = solver.apply_radial_impulse(
        120.0, 125.0, radius=90.0, strength=200.0, swirl=300.0
    )
    assert affected > 0

    removed: int = solver.drain_circle(120.0, 125.0, radius=400.0)
    assert removed == 12
    assert solver.count == 0


def test_fluid_two_way_entity_coupling() -> None:
    solver = FluidSolver(
        material=FLUID_PRESETS[FluidPresetId.WATER], max_particles=200
    )
    # Dense pool around (100..140, 100..140)
    for gx in range(102, 142, 8):
        for gy in range(102, 142, 8):
            solver.spawn_particle(float(gx), float(gy), 0.0, 0.0)
    solver.step(0.016, 400.0, 300.0)

    ent = _DummyEntity(100.0, 100.0, vx=4.0, vy=5.0)
    orig_vxs = list(solver.vxs)
    orig_vys = list(solver.vys)
    solver.couple_entities(0.016, [cast(Any, ent)], [])

    # Fluid applies buoyancy (reduces downward speed) and drag (reduces horizontal speed)
    assert ent.velocity_y < 5.0
    assert ent.velocity_x < 4.0
    # Entity splashes/displaces fluid particles
    moved_particles: int = sum(
        1
        for i in range(solver.count)
        if abs(solver.vxs[i] - orig_vxs[i]) > 1.0
        or abs(solver.vys[i] - orig_vys[i]) > 1.0
    )
    assert moved_particles > 0

    # Zero ping-pong: horizontal velocity settles calmly over 20 ticks
    rest_ent = _DummyEntity(100.0, 100.0, vx=0.5, vy=0.0)
    for _ in range(20):
        solver.step(0.016, 400.0, 300.0)
        solver.couple_entities(0.016, [cast(Any, rest_ent)], [])
    assert abs(rest_ent.velocity_x) < 1.0


def test_fluid_renderer_all_three_modes_paint_cleanly(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        world = em.active_worlds[0]
        fl = world.fluid
        assert isinstance(fl, IFluidSimulation)
        fl.spawn_burst(120.0, 120.0, count=40, radius=24.0, speed_spread=20.0)
        fl.update(0.016, 300.0, 300.0)

        for mode in (
            FluidRenderMode.METABALL,
            FluidRenderMode.DROPLET,
            FluidRenderMode.PIXEL,
            FluidRenderMode.ASCII,
        ):
            fl.set_render_mode(mode)
            canvas = QImage(300, 300, QImage.Format.Format_ARGB32_Premultiplied)
            canvas.fill(0)
            painter = QPainter(canvas)
            opt = QStyleOptionGraphicsItem()
            opt.exposedRect = QRectF(0.0, 0.0, 300.0, 300.0)
            fl.graphics_item.paint(painter, opt, None)
            painter.end()

            non_zero_alpha: int = 0
            for y in range(60, 180, 4):
                for x in range(60, 180, 4):
                    if canvas.pixelColor(x, y).alpha() > 0:
                        non_zero_alpha += 1
            assert non_zero_alpha > 0, f"Mode {mode} painted no visible pixels"
    finally:
        em.shutdown()
        qapp.processEvents()


def test_fluid_simulation_emitters_tools_and_cleanup(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        world = em.active_worlds[0]
        fl = world.fluid
        assert isinstance(fl, IFluidSimulation)

        # Emitter spawns particles over ticks
        eid: int = fl.add_emitter(100.0, 40.0, rate=120.0, spread=10.0)
        assert len(fl.list_emitters()) == 1
        fl.update(0.02, 400.0, 300.0)
        fl.update(0.02, 400.0, 300.0)
        assert fl.count > 0
        assert em._has_active_world_objects() is True

        # Tool activation toggles world capture backing
        fl.set_active_tool(FluidToolMode.POUR, brush_radius=40.0, brush_rate=60.0)
        assert fl.is_tool_active is True
        assert world.capture_item.isVisible() is True

        # Removing emitter works
        assert fl.remove_emitter(eid) is True
        assert len(fl.list_emitters()) == 0

        # Cleanup resets tool, emitters, particles, and capture backing
        fl.cleanup()
        assert fl.count == 0
        assert fl.is_tool_active is False
        assert world.capture_item.isVisible() is False
    finally:
        em.shutdown()
        qapp.processEvents()


def test_fluid_taskbar_clamping_rising_floor_and_faucet_ux(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    isolated_settings.update_settings(enable_taskbar_physics=True)
    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        world = em.active_worlds[0]
        fl = world.fluid
        fl.set_interaction_flags(collide_windows=False)

        # Spawn particles inside and below a bottom taskbar rect
        for x in range(80, 220, 20):
            fl.spawn_particle(float(x), 275.0, 0.0, 50.0)
        fl.update(
            0.016,
            400.0,
            300.0,
            taskbar_rects=[QRect(0, 250, 400, 50)],
        )
        r: float = fl.material.particle_radius
        assert all(y <= 250.0 - r + 0.5 for y in fl.solver.ys)

        # Rising taskbar lifts particles above new floor
        lifted: int = fl.push_from_rising_floor(210.0, 40.0)
        assert lifted > 0
        assert all(y <= 210.0 - r + 0.5 for y in fl.solver.ys)

        # Faucet UX: Right-Click exits tool mode WITHOUT deleting placed faucets
        fl.clear()
        fl.set_active_tool(FluidToolMode.FAUCET)
        pt_faucet = QPointF(150.0, 80.0)
        left_press = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            pt_faucet,
            pt_faucet,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        right_press = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            pt_faucet,
            pt_faucet,
            Qt.MouseButton.RightButton,
            Qt.MouseButton.RightButton,
            Qt.KeyboardModifier.NoModifier,
        )
        assert fl.handle_mouse_press(left_press) is True
        assert len(fl.list_emitters()) == 1
        assert fl.handle_mouse_press(right_press) is True
        assert fl.is_tool_active is False
        assert len(fl.list_emitters()) == 1

        # Left-Click directly on existing faucet removes it (toggle off)
        fl.set_active_tool(FluidToolMode.FAUCET)
        assert fl.handle_mouse_press(left_press) is True
        assert len(fl.list_emitters()) == 0

        # Recycling lets emitters continue updating after hitting max_particles
        fl.update_physics(max_particles=12)
        fl.spawn_burst(100.0, 100.0, count=12, radius=10.0)
        assert fl.count == 12
        assert fl.spawn_particle(200.0, 50.0, 0.0, 0.0, recycle=True) is True
        assert fl.count == 12
    finally:
        em.shutdown()
        qapp.processEvents()


def test_fluid_extension_pack_lifecycle(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    mods_dir: Path = tmp_path / "mods"
    pack_dir: Path = mods_dir / "mini_fluid_ext"
    pack_dir.mkdir(parents=True)
    (pack_dir / "pack.json").write_text(
        json.dumps(
            {
                "id": "mini_fluid_ext",
                "name": "Mini Fluid Ext",
                "pack_type": "extension",
                "version": "1.0.0",
                "app_version": "0.17.0",
                "author": "Tester",
                "description": "Test extension using world.fluid",
                "shared_script": "pack.py",
                "sub_mods": [],
            }
        ),
        encoding="utf-8",
    )
    (pack_dir / "pack.py").write_text(
        (
            "from api import BaseModPack, PackMenuAction\n"
            "class MiniFluid(BaseModPack):\n"
            "    def on_pack_loaded(self) -> None:\n"
            "        self.unloaded = False\n"
            "    def get_menu_actions(self) -> list[PackMenuAction]:\n"
            "        return [PackMenuAction(label='Splash', callback=self._splash)]\n"
            "    def _splash(self) -> None:\n"
            "        for w in self.entity_manager.active_worlds:\n"
            "            w.fluid.spawn_burst(100.0, 100.0, count=8)\n"
            "    def on_pack_unloaded(self) -> None:\n"
            "        self.unloaded = True\n"
        ),
        encoding="utf-8",
    )

    ModPackRegistry.clear()
    em = EntityManager(ModManager(mods_dir.as_posix()))
    try:
        packs = get_available_packs(mods_dir)
        assert "mini_fluid_ext" in packs
        pack = packs["mini_fluid_ext"]
        actions = pack.get_menu_actions()
        assert len(actions) == 1
        actions[0].callback()
        assert em.active_worlds[0].fluid.count == 8

        ctrl = pack.controller
        em.shutdown()
        assert ctrl is not None and getattr(ctrl, "unloaded", False) is True
    finally:
        ModPackRegistry.clear()
        ModPackRegistry.set_entity_manager(None)
        qapp.processEvents()


def test_settings_dialog_lazy_tabs_avoid_translucent_black_background(
    qapp: QApplication, isolated_settings: SettingsManager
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
        assert dev_tab.objectName() == "SettingsTabContent"
        assert dev_scroll.objectName() == "SettingsTabScroll"
        assert dev_scroll.viewport().objectName() == "SettingsTabViewport"

        pix = dev_scroll.viewport().grab()
        img = pix.toImage()
        # Verify viewport background is themed (not pure black from WA_TranslucentBackground)
        sample = img.pixelColor(max(1, img.width() - 8), max(1, img.height() - 8))
        assert (sample.red(), sample.green(), sample.blue()) != (0, 0, 0)
    finally:
        dlg.close()
        dlg.deleteLater()
        qapp.processEvents()


def test_custom_mod_window_has_resize_grip_and_mod_settings_discovers_extension(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    mods_dir: Path = tmp_path / "mods"
    pack_dir: Path = mods_dir / "settings_fluid_ext"
    pack_dir.mkdir(parents=True)
    (pack_dir / "pack.json").write_text(
        json.dumps(
            {
                "id": "settings_fluid_ext",
                "name": "Settings Fluid Ext",
                "pack_type": "extension",
                "version": "1.0.0",
                "app_version": "0.17.0",
                "author": "Tester",
                "description": "Test extension exposing build_settings_ui",
                "shared_script": "pack.py",
                "sub_mods": [],
            }
        ),
        encoding="utf-8",
    )
    (pack_dir / "pack.py").write_text(
        (
            "from api import BaseModPack\n"
            "class ExtWithSettings(BaseModPack):\n"
            "    def build_settings_ui(self, ui) -> None:\n"
            "        ui.add_label('Extension Settings OK')\n"
        ),
        encoding="utf-8",
    )

    ModPackRegistry.clear()
    em = EntityManager(ModManager(mods_dir.as_posix()))
    try:
        world = em.active_worlds[0]
        win = world.ui.create_window("Fluid Studio Test", width=460, height=640)
        assert isinstance(win, CustomModWindow)
        assert isinstance(win.grip, CustomSizeGrip)
        win.show()
        win.resize(520, 700)
        qapp.processEvents()
        assert win.grip.x() == win.width() - win.grip.width() - 2
        assert win.grip.y() == win.height() - win.grip.height() - 2
        win.close()

        ms_dlg = ModSettingsDialog(em)
        try:
            ms_dlg.refresh_panels(rescan=True)
            labels = [ms_dlg.panel_list.item(i).text() for i in range(ms_dlg.panel_list.count())]
            assert "Settings Fluid Ext" in labels
        finally:
            ms_dlg.close()
            ms_dlg.deleteLater()
    finally:
        em.shutdown()
        ModPackRegistry.clear()
        ModPackRegistry.set_entity_manager(None)
        qapp.processEvents()


def test_fluid_passthrough_shape_and_pointer_capture(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        world = em.active_worlds[0]
        assert world.fluid.graphics_item.shape().isEmpty() is True
        assert world._batched_field_item.shape().isEmpty() is True

        world.fluid.spawn_burst(120.0, 120.0, count=25, radius=20.0)
        world.fluid.update(0.016, 400.0, 300.0)
        geom = world.geometry()
        global_pt = QPoint(geom.x() + 120, geom.y() + 120)
        # Click-through when no tool is active even directly over fluid
        assert world._should_capture_pointer(global_pt) is False

        # Captures pointer when a fluid brush tool is active
        world.fluid.set_active_tool(FluidToolMode.POUR)
        assert world._should_capture_pointer(global_pt) is True
        world.fluid.set_active_tool(FluidToolMode.NONE)
        assert world._should_capture_pointer(global_pt) is False
    finally:
        em.shutdown()
        qapp.processEvents()


def test_fluid_v2_calm_pile_no_popcorn_and_voxel_scale(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    import math

    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        world = em.active_worlds[0]
        fl = world.fluid
        fl.spawn_burst(150.0, 100.0, count=60, radius=14.0, speed_spread=0.0)
        for _ in range(90):
            fl.update(0.016, 400.0, 300.0)
        max_spd: float = max(
            math.hypot(fl.solver.vxs[i], fl.solver.vys[i])
            for i in range(fl.count)
        )
        assert max_spd < 400.0, f"Popcorn instability detected: max_spd={max_spd:.1f}"

        # Larger particle radius + pixel/voxel block size render cleanly
        fl.update_physics(particle_radius=24.0, pixel_scale=10)
        assert fl.material.particle_radius == 24.0
        assert fl.material.pixel_scale == 10
        fl.update(0.016, 400.0, 300.0)
        for mode in (FluidRenderMode.METABALL, FluidRenderMode.PIXEL):
            fl.set_render_mode(mode)
            canvas = QImage(400, 300, QImage.Format.Format_ARGB32_Premultiplied)
            canvas.fill(0)
            painter = QPainter(canvas)
            opt = QStyleOptionGraphicsItem()
            opt.exposedRect = QRectF(0.0, 0.0, 400.0, 300.0)
            fl.graphics_item.paint(painter, opt, None)
            painter.end()

        # Spatial-grid cursor wake, sample, and drain
        cx, cy = fl.solver.xs[0], fl.solver.ys[0]
        assert fl.solver.apply_cursor_wake(cx, cy, 8.0, 0.0, radius=40.0) > 0
        assert fl.sample_at(cx, cy, radius=40.0).count > 0
        assert fl.drain_circle(cx, cy, radius=45.0) > 0
    finally:
        em.shutdown()
        qapp.processEvents()


def test_fluid_gpu_shader_sources_and_param_packing() -> None:
    from pytoningans.core.fluid.solver.gpu_shaders import (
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

    assert PARAMS_BYTE_SIZE == 96
    assert MAT_TABLE_BYTE_SIZE == 768
    for src in (
        SHADER_CLEAR_GRID,
        SHADER_BUILD_GRID,
        SHADER_DENSITY,
        SHADER_FORCES_INTEGRATE,
    ):
        assert "#version 430 core" in src
        assert "binding = 5" in src
        assert "std430" in src

    assert "binding = 9" in SHADER_FORCES_INTEGRATE
    assert "binding = 10" in SHADER_FORCES_INTEGRATE
    assert "binding = 11" in SHADER_FORCES_INTEGRATE
    assert "min(0.55, viscW)" in SHADER_FORCES_INTEGRATE

    mat_table = pack_material_table(
        [FLUID_PRESETS[FluidPresetId.WATER], FLUID_PRESETS[FluidPresetId.LAVA]],
        0.016,
    )
    assert len(mat_table) * 4 == 768

    packed: bytes = pack_sim_params(
        count=10,
        cols=20,
        rows=15,
        total_cells=300,
        inv_cs=0.05,
        h2=400.0,
        inv_h=0.05,
        dt=0.016,
        grav_dy=15.0,
        damp=0.993,
        pressure_k=7.0,
        cohesion_k=0.5,
        visc_k=0.03,
        wall_pressure_k=6.0,
        wall_visc_k=0.04,
        rest_density2=6.0,
        wall_base_dens=9.0,
        radius=7.0,
        restitution=0.2,
        bounds_w=1920.0,
        bounds_h=1080.0,
        wall_count=0,
        taskbar_count=0,
        obstacle_count=0,
    )
    assert len(packed) == 96

    empty_rects = pack_rects([], [])
    assert len(empty_rects) == 4
    pop_rects = pack_rects(
        [(0.0, 1040.0, 1920.0, 1080.0)],
        [(100.0, 200.0, 300.0, 400.0)],
    )
    assert len(pop_rects) == 8
    assert list(pop_rects) == [
        0.0, 1040.0, 1920.0, 1080.0, 100.0, 200.0, 300.0, 400.0
    ]


def test_fluid_gpu_fallback_and_lazy_entity_coupling() -> None:
    solver = FluidSolver(
        material=FLUID_PRESETS[FluidPresetId.WATER], max_particles=200
    )
    for gx in range(102, 142, 8):
        for gy in range(102, 142, 8):
            solver.spawn_particle(float(gx), float(gy), 0.0, 0.0)

    # Under offscreen CI, use_gpu=True cleanly falls back to CPU with valid bounds
    surviving: int = solver.step(0.016, 400.0, 300.0, use_gpu=True)
    assert surviving == solver.count
    assert solver.active_bounds is not None
    assert solver.last_backend in ("CPU", "GPU (GL 4.3)")

    # Simulate post-GPU stale CPU spatial grid (_grid_count = 0) before entity coupling
    solver._grid_count = 0
    ent = _DummyEntity(100.0, 100.0, vx=4.0, vy=5.0)
    orig_vxs = list(solver.vxs)
    orig_vys = list(solver.vys)
    solver.couple_entities(0.016, [cast(Any, ent)], [])
    assert solver._grid_count == solver.count
    assert ent.velocity_y < 5.0
    assert ent.velocity_x < 4.0
    moved: int = sum(
        1
        for i in range(solver.count)
        if abs(solver.vxs[i] - orig_vxs[i]) > 1.0
        or abs(solver.vys[i] - orig_vys[i]) > 1.0
    )
    assert moved > 0


def test_fluid_smart_accel_mode_and_stats_overlay(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    from pytoningans.core.entity.indicators.stats_overlay import StatsOverlayWindow
    from pytoningans.core.settings import HardwareAccelerationMode

    isolated_settings.update_settings(
        hardware_acceleration_mode=HardwareAccelerationMode.AUTO,
        hardware_accel_threshold=100,
        show_fps_verbose=True,
    )
    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        world = em.active_worlds[0]
        world.fluid.spawn_burst(150.0, 150.0, count=120, radius=30.0)
        world.update_systems(16)
        assert world.get_acceleration_status().engaged is True

        overlay = StatsOverlayWindow(em)
        try:
            overlay.refresh_now()
            snap = overlay._snapshot
            assert snap.fluid_count == 120
            assert snap.fluid_backend in ("CPU", "GPU")
            assert snap.accel_engaged is True
            overlay.grab()
        finally:
            overlay.cleanup()
            overlay.close()
            overlay.deleteLater()

        isolated_settings.update_settings(
            hardware_acceleration_mode=HardwareAccelerationMode.OFF
        )
        world.update_systems(16)
        assert world.get_acceleration_status().engaged is False
        assert world.fluid.active_backend == "CPU"

        isolated_settings.update_settings(
            hardware_acceleration_mode=HardwareAccelerationMode.ALWAYS
        )
        world.update_systems(16)
        assert world.get_acceleration_status().engaged is True
    finally:
        em.shutdown()
        qapp.processEvents()


def test_multi_fluid_coexistence_stratification_and_replace_all(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    from pytoningans.core.api import FluidMaterialDTO

    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        fl = em.active_worlds[0].fluid
        fl.spawn_burst(
            120.0, 120.0, count=20, radius=16.0, speed_spread=0.0, fluid_type="water"
        )
        fl.apply_preset(FluidPresetId.LAVA)
        fl.spawn_burst(
            120.0, 120.0, count=20, radius=16.0, speed_spread=0.0, fluid_type="lava"
        )
        # apply_preset must NOT overwrite existing fluid types
        counts = fl.get_type_counts()
        assert counts.get("water") == 20
        assert counts.get("lava") == 20

        fl.spawn_burst(
            240.0, 120.0, count=15, radius=12.0, speed_spread=0.0, fluid_type="zero_g"
        )
        # Register a custom fluid material
        honey = FluidMaterialDTO(
            id="honey",
            name="Honey",
            color="#f59e0b",
            highlight_color="#fef3c7",
            core_color="#b45309",
            gravity=500.0,
            viscosity=0.45,
            density_mass=1.8,
        )
        reg_id = fl.register_fluid_type("honey", honey)
        assert reg_id == "honey"
        fl.spawn_burst(
            320.0, 120.0, count=5, radius=8.0, speed_spread=0.0, fluid_type="honey"
        )
        assert fl.get_type_counts()["honey"] == 5

        for _ in range(30):
            fl.update(0.016, 400.0, 300.0)

        # Zero-G stays near its spawn height while Water and Lava fall
        solver = fl.solver
        mats = solver._materials
        zero_g_ys = [
            solver.ys[i]
            for i, sl in enumerate(solver.type_slots)
            if mats[sl].id == "zero_g"
        ]
        lava_ys = [
            solver.ys[i]
            for i, sl in enumerate(solver.type_slots)
            if mats[sl].id == "lava"
        ]
        assert sum(zero_g_ys) / len(zero_g_ys) < sum(lava_ys) / len(lava_ys) - 30.0

        sample = fl.sample_at(240.0, 120.0, radius=60.0)
        assert sample.dominant_type == "zero_g"
        assert dict(sample.type_counts).get("zero_g", 0) > 0

        # Replace All converts every existing particle to Slime
        fl.replace_all_fluid_type(FluidPresetId.SLIME)
        assert fl.get_type_counts() == {"slime": 60}
    finally:
        em.shutdown()
        qapp.processEvents()


def test_multi_fluid_renderer_all_four_modes(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        fl = em.active_worlds[0].fluid
        fl.spawn_burst(
            70.0, 120.0, count=25, radius=14.0, speed_spread=0.0, fluid_type="water"
        )
        fl.spawn_burst(
            150.0, 120.0, count=25, radius=14.0, speed_spread=0.0, fluid_type="slime"
        )
        fl.spawn_burst(
            230.0, 120.0, count=25, radius=14.0, speed_spread=0.0, fluid_type="lava"
        )
        fl.update(0.016, 300.0, 300.0)

        for mode in (
            FluidRenderMode.METABALL,
            FluidRenderMode.PIXEL,
            FluidRenderMode.DROPLET,
            FluidRenderMode.ASCII,
        ):
            fl.set_render_mode(mode)
            canvas = QImage(300, 300, QImage.Format.Format_ARGB32_Premultiplied)
            canvas.fill(0)
            painter = QPainter(canvas)
            opt = QStyleOptionGraphicsItem()
            opt.exposedRect = QRectF(0.0, 0.0, 300.0, 300.0)
            fl.graphics_item.paint(painter, opt, None)
            painter.end()

            has_blue = False
            has_green = False
            has_red_orange = False
            for y in range(60, 180, 3):
                for x in range(30, 270, 3):
                    c = canvas.pixelColor(x, y)
                    if c.alpha() < 40:
                        continue
                    if c.blue() > c.red() + 40:
                        has_blue = True
                    elif c.green() > c.red() + 40 and c.green() > c.blue() + 20:
                        has_green = True
                    elif c.red() > c.blue() + 60:
                        has_red_orange = True
            assert has_blue and has_green and has_red_orange, (
                f"Mode {mode} missing distinct hues: "
                f"blue={has_blue}, green={has_green}, lava={has_red_orange}"
            )
    finally:
        em.shutdown()
        qapp.processEvents()


def test_entity_fluid_reactions_lava_damage_slime_bounce_and_behavior_override(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    from pytoningans.core.api import BaseEntityBehavior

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

        def on_fluid_contact(self, entity: Any, contact: Any) -> bool:
            self.seen_types.append(contact.dominant_type)
            return True

    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        fl = em.active_worlds[0].fluid

        # 1. Lava damages entities by default (pool rests on bottom floor at y=250..296)
        for gx in range(88, 160, 8):
            for gy in range(256, 296, 8):
                fl.spawn_particle(float(gx), float(gy), fluid_type="lava")
        victim = _DamageableEntity(100.0, 255.0, vy=1.0)
        for _ in range(45):
            fl.update(0.02, 400.0, 300.0, entities=[cast(Any, victim)])
        assert victim.damage_taken > 0

        # 2. Disabling fluid_hazards suppresses Lava damage
        fl.set_interaction_flags(fluid_hazards=False)
        safe_ent = _DamageableEntity(100.0, 255.0, vy=1.0)
        for _ in range(45):
            fl.update(0.02, 400.0, 300.0, entities=[cast(Any, safe_ent)])
        assert safe_ent.damage_taken == 0

        # 3. Behavior on_fluid_contact returning True suppresses built-in damage even when enabled
        fl.set_interaction_flags(fluid_hazards=True)
        immune_ent = _DamageableEntity(100.0, 255.0, vy=1.0)
        beh = _ImmuneBehavior()
        immune_ent.behavior = beh
        for _ in range(45):
            fl.update(0.02, 400.0, 300.0, entities=[cast(Any, immune_ent)])
        assert "lava" in beh.seen_types
        assert immune_ent.damage_taken == 0

        # 4. Slime bounces a falling body upward
        fl.clear()
        for gx in range(88, 160, 8):
            for gy in range(256, 296, 8):
                fl.spawn_particle(float(gx), float(gy), fluid_type="slime")
        bouncer = _DamageableEntity(100.0, 255.0, vy=6.0)
        fl.update(0.016, 400.0, 300.0, entities=[cast(Any, bouncer)])
        assert bouncer.velocity_y < 0.0
    finally:
        em.shutdown()
        qapp.processEvents()


def test_single_occupancy_heterogeneous_renderer_no_superimposition(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        fl = em.active_worlds[0].fluid
        # Overlapping Water & Lava bursts placed side-by-side AND exactly coincident
        fl.spawn_burst(110.0, 140.0, count=20, radius=10.0, speed_spread=0.0, fluid_type="water")
        fl.spawn_burst(130.0, 140.0, count=20, radius=10.0, speed_spread=0.0, fluid_type="lava")
        # Exact tie at (220, 140): winner-take-all must pick heaviest (Lava) with 0% blue bleed
        for _ in range(6):
            fl.spawn_particle(220.0, 140.0, fluid_type="water")
            fl.spawn_particle(220.0, 140.0, fluid_type="lava")
        fl.solver._last_active_bounds = QRectF(60.0, 90.0, 220.0, 100.0)

        for mode in (FluidRenderMode.METABALL, FluidRenderMode.PIXEL):
            fl.set_render_mode(mode)
            canvas = QImage(300, 300, QImage.Format.Format_ARGB32_Premultiplied)
            canvas.fill(0)
            painter = QPainter(canvas)
            opt = QStyleOptionGraphicsItem()
            opt.exposedRect = QRectF(0.0, 0.0, 300.0, 300.0)
            fl.graphics_item.paint(painter, opt, None)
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

            # Exact tie spot (220, 140) must resolve cleanly to Lava (red dominant, no purple blend)
            tie_col = canvas.pixelColor(220, 140)
            assert tie_col.alpha() > 150
            assert tie_col.red() > tie_col.blue() + 60
    finally:
        em.shutdown()
        qapp.processEvents()


def test_multi_point_water_lava_steam_spreads_across_all_contacts(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    em = EntityManager(ModManager(tmp_path.as_posix()))
    try:
        world = em.active_worlds[0]
        fl = world.fluid
        # Two separate Water+Lava contact zones far apart (x=80 and x=320)
        for cx in (80.0, 320.0):
            fl.spawn_burst(cx - 4.0, 250.0, count=8, radius=6.0, speed_spread=0.0, fluid_type="water")
            fl.spawn_burst(cx + 4.0, 250.0, count=8, radius=6.0, speed_spread=0.0, fluid_type="lava")

        for _ in range(15):
            fl.update(0.025, 400.0, 300.0)

        left_steam = sum(1 for x in world.batched_field.xs if x < 160.0)
        right_steam = sum(1 for x in world.batched_field.xs if x > 240.0)
        assert left_steam > 0, "Expected steam near left Water+Lava contact"
        assert right_steam > 0, "Expected steam near right Water+Lava contact"
    finally:
        em.shutdown()
        qapp.processEvents()
