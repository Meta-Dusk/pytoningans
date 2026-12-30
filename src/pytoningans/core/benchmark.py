"""Isolated synthetic simulation benchmark for recommending performance limits."""
from __future__ import annotations

import math, os, time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Callable, Optional

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import QGraphicsPixmapItem, QGraphicsScene

DEFAULT_BENCHMARK_COUNTS: tuple[int, ...] = (5, 10, 20, 35, 50)
DEFAULT_TICKS_PER_STAGE: int = 30

type BenchmarkProgressCallback = Callable[[int, int, str], None]


@dataclass(frozen=True, slots=True, kw_only=True)
class BenchmarkStageResult:
    """Timing summary for a single synthetic entity-count benchmark stage."""

    entity_count: int
    ticks_run: int
    avg_tick_ms: float
    p95_tick_ms: float
    estimated_fps: float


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
) -> BenchmarkStageResult:
    """Runs an isolated off-screen simulation loop measuring per-tick cost."""
    count: int = max(1, int(entity_count))
    tick_total: int = max(1, int(ticks))
    scene = QGraphicsScene(0, 0, 1920, 1080)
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

    try:
        for _ in range(tick_total):
            t0: float = time.perf_counter()

            # 1. Velocity integration + boundary bounce
            aabbs: list[QRectF] = []
            centers: list[tuple[float, float]] = []
            for a in actors:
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
                aabbs.append(QRectF(a.x, a.y, a.w, a.h))
                centers.append((a.x + a.w * 0.5, a.y + a.h * 0.5))

            # 2. AABB broad-phase overlap + squared-distance repulsion & proximity scan
            n: int = len(actors)
            for i in range(n):
                ai = actors[i]
                ri = aabbs[i]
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
    on_progress: Optional[BenchmarkProgressCallback] = None,
) -> BenchmarkReport:
    """Runs all benchmark stages sequentially and returns a full recommendation report."""
    started: float = time.perf_counter()
    results: list[BenchmarkStageResult] = []
    total: int = len(counts)
    for idx, count in enumerate(counts, start=1):
        if on_progress is not None:
            on_progress(idx, total, f"Testing {count} active entities...")
        results.append(run_benchmark_stage(count, ticks=ticks_per_stage))

    rec: BenchmarkRecommendation = recommend_from_stages(results)
    elapsed_s: float = round(time.perf_counter() - started, 3)
    return BenchmarkReport(
        cpu_count=os.cpu_count() or 1,
        stages=tuple(results),
        recommendation=rec,
        total_elapsed_s=elapsed_s,
    )
