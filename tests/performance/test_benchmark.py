"""Tests for the isolated System Performance Benchmark engine and dialog."""
from __future__ import annotations

from typing import TYPE_CHECKING

from pytoningans.core.benchmark import (
    BenchmarkStageResult,
    recommend_from_stages,
    run_benchmark_stage,
    run_entity_accel_comparison,
    run_sandbox_accel_comparison,
    run_particle_accel_comparison,
    run_system_benchmark,
)
from pytoningans.ui.settings_dialog.benchmark_dialog import SystemBenchmarkDialog

if TYPE_CHECKING:
    from PySide6.QtWidgets import QApplication
    from pytoningans.core.settings import SettingsManager


def _stage(count: int, avg_ms: float) -> BenchmarkStageResult:
    return BenchmarkStageResult(
        entity_count=count,
        ticks_run=10,
        avg_tick_ms=avg_ms,
        p95_tick_ms=avg_ms * 1.2,
        estimated_fps=min(60.0, 1000.0 / max(avg_ms, 0.001)),
    )


def test_recommend_tiers() -> None:
    ultra = recommend_from_stages([_stage(5, 0.5), _stage(20, 2.0), _stage(50, 8.0)])
    assert ultra.tier == "Ultra"
    assert ultra.max_entities == 0
    assert ultra.preload_menus_on_startup is True
    assert ultra.enable_ui_animations is True

    high = recommend_from_stages([_stage(5, 0.5), _stage(35, 11.0), _stage(50, 24.0)])
    assert high.tier == "High"
    assert high.max_entities == 35

    balanced = recommend_from_stages([_stage(5, 1.0), _stage(20, 15.0), _stage(35, 25.0)])
    assert balanced.tier == "Balanced"
    assert balanced.max_entities == 20

    lite = recommend_from_stages([_stage(5, 12.0), _stage(20, 28.0), _stage(50, 60.0)])
    assert lite.tier == "Lite"
    assert lite.max_entities == 10
    assert lite.enable_ui_animations is False
    assert lite.preload_menus_on_startup is False


def test_run_benchmark_stage_and_report(qapp: QApplication) -> None:
    stage = run_benchmark_stage(5, ticks=5)
    assert stage.entity_count == 5
    assert stage.ticks_run == 5
    assert stage.avg_tick_ms >= 0.0
    assert stage.estimated_fps <= 60.0

    seen: list[int] = []
    report = run_system_benchmark(
        counts=(5, 10),
        ticks_per_stage=5,
        include_accel_comparisons=False,
        on_progress=lambda idx, _total, _msg: seen.append(idx),
    )
    assert seen == [1, 2]
    assert len(report.stages) == 2
    assert report.cpu_count >= 1


def test_benchmark_dialog_applies_recommendations(
    qapp: QApplication,
    isolated_settings: SettingsManager,
) -> None:
    report = run_system_benchmark(
        counts=(5, 20),
        ticks_per_stage=4,
        include_accel_comparisons=False,
    )
    dlg = SystemBenchmarkDialog()
    applied_events: list[int] = []
    dlg.recommendations_applied.connect(lambda: applied_events.append(1))
    try:
        dlg.set_report(report)
        assert dlg.results_table.rowCount() == 2
        assert dlg.accel_table.rowCount() == 0
        assert dlg.apply_btn.isEnabled() is True
        assert dlg.apply_recommendations() is True
        assert len(applied_events) == 1
        rec = report.recommendation
        assert isolated_settings.settings.max_entities == rec.max_entities
        assert isolated_settings.settings.max_structures == rec.max_structures
        assert isolated_settings.settings.max_items == rec.max_items
        assert (
            isolated_settings.settings.enable_ui_animations == rec.enable_ui_animations
        )
    finally:
        dlg.close()
        dlg.deleteLater()
        qapp.processEvents()


def test_accel_comparisons_and_dialog_table(qapp: QApplication) -> None:
    ent_cmp = run_entity_accel_comparison(entity_count=120, ticks=4)
    assert ent_cmp.object_count == 120
    assert ent_cmp.standard_avg_ms >= 0.0
    assert ent_cmp.accelerated_avg_ms >= 0.0
    assert ent_cmp.speedup_factor > 0.0

    part_cmp = run_particle_accel_comparison(particle_count=200, ticks=4)
    assert part_cmp.object_count == 200
    assert part_cmp.standard_avg_ms >= 0.0
    assert part_cmp.accelerated_avg_ms >= 0.0
    assert part_cmp.speedup_factor > 0.0

    sandbox_cmp = run_sandbox_accel_comparison(particle_count=150, ticks=4)
    assert sandbox_cmp.object_count == 150
    assert sandbox_cmp.standard_avg_ms >= 0.0
    assert sandbox_cmp.accelerated_avg_ms >= 0.0
    assert sandbox_cmp.speedup_factor > 0.0

    report = run_system_benchmark(
        counts=(5, 20),
        ticks_per_stage=3,
        include_accel_comparisons=False,
    )
    from dataclasses import replace

    full_report = replace(report, comparisons=(ent_cmp, part_cmp, sandbox_cmp))
    dlg = SystemBenchmarkDialog()
    try:
        dlg.set_report(full_report)
        assert dlg.results_table.rowCount() == 2
        assert dlg.accel_table.rowCount() == 3
    finally:
        dlg.close()
        dlg.deleteLater()
        qapp.processEvents()
