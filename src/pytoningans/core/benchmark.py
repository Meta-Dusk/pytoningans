"""Isolated synthetic simulation benchmark for recommending performance limits."""
from __future__ import annotations

import math, os, time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Callable, Optional

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QGraphicsPixmapItem, QGraphicsScene, QStyleOptionGraphicsItem

from .api import DotShape, SANDBOX_PRESETS, SandboxPresetId, Pos2D
from .sandbox import SandboxSolver
from .hardware_accel import BatchedFieldItem, BatchedParticleField, SpatialHashGrid
from .particle.particle_manager import ParticleManager

DEFAULT_BENCHMARK_COUNTS: tuple[int, ...] = (5, 20, 50, 200, 500, 1000)
DEFAULT_TICKS_PER_STAGE: int = 24
DEFAULT_ACCEL_ENTITY_COUNT: int = 500
DEFAULT_ACCEL_PARTICLE_COUNT: int = 1000
DEFAULT_ACCEL_SANDBOX_COUNT: int = 700

type BenchmarkProgressCallback = Callable[[int, int, str], None]


@dataclass(frozen=True, slots=True, kw_only=True)
class BenchmarkStageResult:
    """Timing summary for a single synthetic entity-count benchmark stage."""

    entity_count: int
    ticks_run: int
    avg_tick_ms: float
    p95_tick_ms: float
    estimated_fps: float
    used_spatial_hash: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class AccelComparisonResult:
    """Side-by-side timing comparison between standard and accelerated pipelines."""

    label: str
    object_count: int
    standard_avg_ms: float
    accelerated_avg_ms: float
    standard_fps: float
    accelerated_fps: float
    speedup_factor: float


@dataclass(frozen=True, slots=True, kw_only=True)
class BenchmarkRecommendation:
    """Recommended performance limits and visual toggles derived from benchmark data."""

    tier: str
    summary: str
    max_entities: int
    max_structures: int
    max_items: int
    preload_menus_on_startup: bool
    enable_ui_animations: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class BenchmarkReport:
    """Complete system benchmark report across all tested entity counts."""

    cpu_count: int
    stages: tuple[BenchmarkStageResult, ...]
    recommendation: BenchmarkRecommendation
    total_elapsed_s: float
    comparisons: tuple[AccelComparisonResult, ...] = ()


@dataclass(slots=True)
class _BenchActor:
    x: float
    y: float
    vx: float
    vy: float
    w: float
    h: float
    item: QGraphicsPixmapItem


def run_benchmark_stage(
    entity_count: int,
    *,
    ticks: int = DEFAULT_TICKS_PER_STAGE,
    use_spatial_hash: bool = False,
) -> BenchmarkStageResult:
    """Runs an isolated off-screen simulation loop measuring per-tick cost."""
    count: int = max(1, int(entity_count))
    tick_total: int = max(1, int(ticks))
    scene = QGraphicsScene(0, 0, 1920, 1080)
    scene.setItemIndexMethod(QGraphicsScene.ItemIndexMethod.NoIndex)
    sprite = QPixmap(64, 64)
    sprite.fill(QColor(110, 175, 255, 255))

    actors: list[_BenchActor] = []
    for i in range(count):
        item = QGraphicsPixmapItem(sprite)
        x = float((i * 73) % 1800)
        y = float((i * 41) % 900)
        item.setPos(x, y)
        scene.addItem(item)
        vx: float = 2.5 if (i % 2 == 0) else -2.5
        vy: float = 1.5 if (i % 3 == 0) else -1.5
        actors.append(_BenchActor(x=x, y=y, vx=vx, vy=vy, w=64.0, h=64.0, item=item))

    world_w: float = 1920.0
    world_h: float = 1080.0
    tick_ms_samples: list[float] = []
    spatial: Optional[SpatialHashGrid[tuple[int, float, float]]] = (
        SpatialHashGrid(cell_size=128.0) if use_spatial_hash else None
    )

    try:
        for _ in range(tick_total):
            t0: float = time.perf_counter()

            # 1. Velocity integration + boundary bounce
            aabbs: list[QRectF] = []
            centers: list[tuple[float, float]] = []
            if spatial is not None:
                spatial.clear()
            for idx, a in enumerate(actors):
                a.x += a.vx
                a.y += a.vy
                if a.x < 0.0:
                    a.x = 0.0
                    a.vx = abs(a.vx)
                elif a.x + a.w > world_w:
                    a.x = world_w - a.w
                    a.vx = -abs(a.vx)
                if a.y < 0.0:
                    a.y = 0.0
                    a.vy = abs(a.vy)
                elif a.y + a.h > world_h:
                    a.y = world_h - a.h
                    a.vy = -abs(a.vy)
                cx: float = a.x + a.w * 0.5
                cy: float = a.y + a.h * 0.5
                centers.append((cx, cy))
                if spatial is not None:
                    spatial.insert_point((idx, cx, cy), cx, cy)
                else:
                    aabbs.append(QRectF(a.x, a.y, a.w, a.h))

            # 2. Broad-phase overlap & repulsion scan (O(N^2) scalar vs O(N) spatial hash)
            if spatial is not None:
                for i, ai in enumerate(actors):
                    cx1, cy1 = centers[i]
                    for j, cx2, cy2 in spatial.query_radius(cx1, cy1, 64.0):
                        if j <= i:
                            continue
                        dx: float = cx2 - cx1
                        dy: float = cy2 - cy1
                        dist_sq: float = dx * dx + dy * dy
                        if 0.001 < dist_sq < 4096.0:
                            aj: _BenchActor = actors[j]
                            push: float = 0.25 / math.sqrt(dist_sq)
                            ai.vx -= dx * push
                            aj.vx += dx * push
            else:
                n: int = len(actors)
                for i in range(n):
                    ai: _BenchActor = actors[i]
                    ri: QRectF = aabbs[i]
                    cx1, cy1 = centers[i]
                    for j in range(i + 1, n):
                        rj = aabbs[j]
                        if not ri.intersects(rj):
                            continue
                        cx2, cy2 = centers[j]
                        dx = cx2 - cx1
                        dy = cy2 - cy1
                        dist_sq = dx * dx + dy * dy
                        if 0.001 < dist_sq < 4096.0:
                            aj = actors[j]
                            push = 0.25 / math.sqrt(dist_sq)
                            ai.vx -= dx * push
                            aj.vx += dx * push

            # 3. Graphics scene transform updates
            for a in actors:
                a.item.setPos(a.x, a.y)

            elapsed_ms: float = (time.perf_counter() - t0) * 1000.0
            tick_ms_samples.append(elapsed_ms)
    finally:
        scene.clear()
        scene.deleteLater()

    avg_ms: float = sum(tick_ms_samples) / max(1, len(tick_ms_samples))
    sorted_samples: list[float] = sorted(tick_ms_samples)
    p95_idx: int = min(len(sorted_samples) - 1, int(len(sorted_samples) * 0.95))
    p95_ms: float = sorted_samples[p95_idx]
    est_fps: float = min(60.0, 1000.0 / max(avg_ms, 0.001))

    return BenchmarkStageResult(
        entity_count=count,
        ticks_run=tick_total,
        avg_tick_ms=round(avg_ms, 3),
        p95_tick_ms=round(p95_ms, 3),
        estimated_fps=round(est_fps, 1),
        used_spatial_hash=use_spatial_hash,
    )


def run_entity_accel_comparison(
    entity_count: int = DEFAULT_ACCEL_ENTITY_COUNT,
    *,
    ticks: int = 10,
) -> AccelComparisonResult:
    """
    Compares O(N^2) scalar broad-phase vs SpatialHashGrid on `entity_count` entities.
    """
    count: int = max(10, int(entity_count))
    std_res = run_benchmark_stage(count, ticks=ticks, use_spatial_hash=False)
    acc_res = run_benchmark_stage(count, ticks=ticks, use_spatial_hash=True)
    speedup: float = round(std_res.avg_tick_ms / max(acc_res.avg_tick_ms, 0.001), 2)
    return AccelComparisonResult(
        label=f"{count} Entities (Spatial Hash)",
        object_count=count,
        standard_avg_ms=std_res.avg_tick_ms,
        accelerated_avg_ms=acc_res.avg_tick_ms,
        standard_fps=std_res.estimated_fps,
        accelerated_fps=acc_res.estimated_fps,
        speedup_factor=speedup,
    )


def run_particle_accel_comparison(
    particle_count: int = DEFAULT_ACCEL_PARTICLE_COUNT,
    *,
    ticks: int = 16,
) -> AccelComparisonResult:
    """Compares real `ParticleManager` QGraphicsItem particles vs flat `BatchedParticleField`."""
    count: int = max(20, int(particle_count))
    tick_total: int = max(1, int(ticks))
    canvas_w: int = 320
    canvas_h: int = 180

    # --- Standard ParticleManager + QGraphicsScene pass ---
    scene = QGraphicsScene(0, 0, canvas_w, canvas_h)
    scene.setItemIndexMethod(QGraphicsScene.ItemIndexMethod.NoIndex)
    pm = ParticleManager(scene)
    shape = DotShape(radius=3, color="#60a5fa")
    for i in range(count):
        pm.spawn(
            shape,
            Pos2D(float((i * 19) % canvas_w), float((i * 11) % canvas_h)),
            Pos2D(25.0 if (i % 2 == 0) else -25.0, 15.0 + float(i % 7) * 6.0),
        )

    surface = QImage(canvas_w, canvas_h, QImage.Format.Format_ARGB32_Premultiplied)
    std_samples: list[float] = []
    try:
        for _ in range(tick_total):
            t0: float = time.perf_counter()
            pm.update(0.016, float(canvas_w), float(canvas_h))
            surface.fill(Qt.GlobalColor.transparent)
            painter = QPainter(surface)
            try:
                scene.render(
                    painter,
                    QRectF(0, 0, canvas_w, canvas_h),
                    QRectF(0, 0, canvas_w, canvas_h),
                )
            finally:
                painter.end()
            std_samples.append((time.perf_counter() - t0) * 1000.0)
    finally:
        pm.cleanup()
        scene.clear()
        scene.deleteLater()

    # --- Accelerated BatchedParticleField pass ---
    field = BatchedParticleField(max_particles=count)
    for i in range(count):
        field.add_particle(
            float((i * 19) % canvas_w),
            float((i * 11) % canvas_h),
            25.0 if (i % 2 == 0) else -25.0,
            15.0 + float(i % 7) * 6.0,
            radius=3.0,
            lifetime=10.0,
            color=0xFF60A5FA,
        )
    field_item = BatchedFieldItem(field)
    field_item.set_bounds(float(canvas_w), float(canvas_h))
    opt = QStyleOptionGraphicsItem()
    acc_samples: list[float] = []
    for _ in range(tick_total):
        t0 = time.perf_counter()
        field.step(0.016, float(canvas_w), float(canvas_h))
        surface.fill(Qt.GlobalColor.transparent)
        painter = QPainter(surface)
        try:
            field_item.paint(painter, opt, None)
        finally:
            painter.end()
        acc_samples.append((time.perf_counter() - t0) * 1000.0)

    std_avg: float = round(sum(std_samples) / max(1, len(std_samples)), 3)
    acc_avg: float = round(sum(acc_samples) / max(1, len(acc_samples)), 3)
    std_fps: float = round(min(60.0, 1000.0 / max(std_avg, 0.001)), 1)
    acc_fps: float = round(min(60.0, 1000.0 / max(acc_avg, 0.001)), 1)
    speedup: float = round(std_avg / max(acc_avg, 0.001), 2)

    return AccelComparisonResult(
        label=f"{count} Particles (Batched Field)",
        object_count=count,
        standard_avg_ms=std_avg,
        accelerated_avg_ms=acc_avg,
        standard_fps=std_fps,
        accelerated_fps=acc_fps,
        speedup_factor=speedup,
    )


def run_sandbox_accel_comparison(
    particle_count: int = DEFAULT_ACCEL_SANDBOX_COUNT,
    *,
    ticks: int = 16,
) -> AccelComparisonResult:
    """Compares CPU `SandboxSolver` vs OpenGL 4.3 Compute GPU path (with fallback)."""
    count: int = max(20, int(particle_count))
    tick_total: int = max(1, int(ticks))
    material = SANDBOX_PRESETS[SandboxPresetId.WATER]
    taskbars = [(0.0, 1040.0, 1920.0, 1080.0)]

    def _populate(solver: SandboxSolver) -> None:
        for i in range(count):
            solver.spawn_particle(
                300.0 + (i % 50) * 14.0,
                200.0 + (i // 50) * 14.0,
            )

    std_solver = SandboxSolver(material=material, max_particles=count)
    _populate(std_solver)
    std_solver.step(0.016, 1920.0, 1080.0, taskbar_rects=taskbars, use_gpu=False)
    std_samples: list[float] = []
    for _ in range(tick_total):
        t0: float = time.perf_counter()
        std_solver.step(0.016, 1920.0, 1080.0, taskbar_rects=taskbars, use_gpu=False)
        std_samples.append((time.perf_counter() - t0) * 1000.0)

    acc_solver = SandboxSolver(material=material, max_particles=count)
    _populate(acc_solver)
    acc_solver.step(0.016, 1920.0, 1080.0, taskbar_rects=taskbars, use_gpu=True)
    acc_samples: list[float] = []
    for _ in range(tick_total):
        t0 = time.perf_counter()
        acc_solver.step(0.016, 1920.0, 1080.0, taskbar_rects=taskbars, use_gpu=True)
        acc_samples.append((time.perf_counter() - t0) * 1000.0)

    std_avg: float = round(sum(std_samples) / max(1, len(std_samples)), 3)
    acc_avg: float = round(sum(acc_samples) / max(1, len(acc_samples)), 3)
    std_fps: float = round(min(60.0, 1000.0 / max(std_avg, 0.001)), 1)
    acc_fps: float = round(min(60.0, 1000.0 / max(acc_avg, 0.001)), 1)
    speedup: float = round(std_avg / max(acc_avg, 0.001), 2)
    label: str = (
        f"{count} Sandbox (GL 4.3 Compute)"
        if acc_solver.last_backend.startswith("GPU")
        else f"{count} Sandbox (CPU Fallback)"
    )
    return AccelComparisonResult(
        label=label,
        object_count=count,
        standard_avg_ms=std_avg,
        accelerated_avg_ms=acc_avg,
        standard_fps=std_fps,
        accelerated_fps=acc_fps,
        speedup_factor=speedup,
    )


def recommend_from_stages(
    stages: Sequence[BenchmarkStageResult],
) -> BenchmarkRecommendation:
    """Computes a recommended performance tier and settings preset from stage timings."""
    if not stages:
        return BenchmarkRecommendation(
            tier="Balanced",
            summary="No benchmark data collected; using safe balanced defaults.",
            max_entities=20,
            max_structures=12,
            max_items=25,
            preload_menus_on_startup=True,
            enable_ui_animations=True,
        )

    by_count: dict[int, float] = {s.entity_count: s.avg_tick_ms for s in stages}
    t50: Optional[float] = by_count.get(50)
    t35: Optional[float] = by_count.get(35)
    t20: Optional[float] = by_count.get(20)

    if t50 is not None and t50 <= 14.0:
        return BenchmarkRecommendation(
            tier="Ultra",
            summary=(
                "Your system handled 50 entities smoothly within the 60 Hz budget. "
                "Unlimited spawn limits and full visual effects are recommended."
            ),
            max_entities=0,
            max_structures=0,
            max_items=0,
            preload_menus_on_startup=True,
            enable_ui_animations=True,
        )
    if (t35 is not None and t35 <= 14.0) or (t50 is not None and t50 <= 22.0):
        return BenchmarkRecommendation(
            tier="High",
            summary=(
                "Strong desktop performance. Capping at 35 entities keeps frame pacing "
                "rock-solid even during busy combat and window physics."
            ),
            max_entities=35,
            max_structures=20,
            max_items=40,
            preload_menus_on_startup=True,
            enable_ui_animations=True,
        )
    if t20 is not None and t20 <= 16.6:
        return BenchmarkRecommendation(
            tier="Balanced",
            summary=(
                "Smooth performance at moderate entity counts. A 20-entity cap with "
                "menu preloading offers the best responsiveness."
            ),
            max_entities=20,
            max_structures=12,
            max_items=25,
            preload_menus_on_startup=True,
            enable_ui_animations=True,
        )

    return BenchmarkRecommendation(
        tier="Lite",
        summary=(
            "Higher tick cost detected. Lower spawn caps and disabling UI animations "
            "are recommended for the smoothest experience."
        ),
        max_entities=10,
        max_structures=8,
        max_items=15,
        preload_menus_on_startup=False,
        enable_ui_animations=False,
    )


def run_system_benchmark(
    *,
    counts: tuple[int, ...] = DEFAULT_BENCHMARK_COUNTS,
    ticks_per_stage: int = DEFAULT_TICKS_PER_STAGE,
    include_accel_comparisons: bool = True,
    on_progress: Optional[BenchmarkProgressCallback] = None,
) -> BenchmarkReport:
    """
    Runs all benchmark stages sequentially and returns a full recommendation report.
    """
    started: float = time.perf_counter()
    results: list[BenchmarkStageResult] = []
    comparisons: list[AccelComparisonResult] = []
    total_steps: int = len(counts) + (3 if include_accel_comparisons else 0)
    step: int = 0
    for count in counts:
        step += 1
        if on_progress is not None:
            on_progress(step, total_steps, f"Testing {count} active entities...")
        stage_ticks: int = min(ticks_per_stage, 12 if count >= 500 else ticks_per_stage)
        results.append(
            run_benchmark_stage(
                count,
                ticks=stage_ticks,
                use_spatial_hash=(count >= 200),
            )
        )

    if include_accel_comparisons:
        step += 1
        if on_progress is not None:
            on_progress(
                step, total_steps, "Comparing entity spatial-hash acceleration..."
            )
        comparisons.append(run_entity_accel_comparison())
        step += 1
        if on_progress is not None:
            on_progress(step, total_steps, "Comparing batched particle acceleration...")
        comparisons.append(run_particle_accel_comparison())
        step += 1
        if on_progress is not None:
            on_progress(step, total_steps, "Comparing sandbox GPU compute acceleration...")
        comparisons.append(run_sandbox_accel_comparison())

    rec: BenchmarkRecommendation = recommend_from_stages(results)
    elapsed_s: float = round(time.perf_counter() - started, 3)
    return BenchmarkReport(
        cpu_count=os.cpu_count() or 1,
        stages=tuple(results),
        recommendation=rec,
        total_elapsed_s=elapsed_s,
        comparisons=tuple(comparisons),
    )
