"""Interactive System Performance Benchmark dialog for Settings -> Graphics."""
from __future__ import annotations

import os, time
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QColor, QGuiApplication, QResizeEvent
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from ...core.benchmark import (
    DEFAULT_ACCEL_ENTITY_COUNT,
    DEFAULT_ACCEL_SANDBOX_COUNT,
    DEFAULT_ACCEL_PARTICLE_COUNT,
    DEFAULT_BENCHMARK_COUNTS,
    DEFAULT_TICKS_PER_STAGE,
    AccelComparisonResult,
    BenchmarkRecommendation,
    BenchmarkReport,
    BenchmarkStageResult,
    recommend_from_stages,
    run_benchmark_stage,
    run_entity_accel_comparison,
    run_sandbox_accel_comparison,
    run_particle_accel_comparison,
)
from ...core.settings import SettingsManager
from ..mod_editor.components import CustomSizeGrip
from ..theme import PillGroupWidget, PillTone, get_active_palette
from ..title_bar import CustomTitleBar

if TYPE_CHECKING:
    from PySide6.QtGui import QScreen
    from ..theme import ThemePalette


def _rating_for_ms(avg_ms: float) -> tuple[str, str]:
    pal = get_active_palette()
    if avg_ms <= 8.0:
        return "Excellent", pal.badge_success_text
    if avg_ms <= 14.0:
        return "Smooth", pal.badge_info_text
    if avg_ms <= 22.0:
        return "Moderate", pal.badge_warning_text
    return "Heavy", pal.badge_danger_text


class SystemBenchmarkDialog(QDialog):
    """Runs an isolated synthetic simulation stress-test and acceleration comparison."""

    recommendations_applied = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._running: bool = False
        self._cancelled: bool = False
        self._stage_idx: int = 0
        self._stages: list[BenchmarkStageResult] = []
        self._comparisons: list[AccelComparisonResult] = []
        self._started_at: float = 0.0
        self._report: Optional[BenchmarkReport] = None
        self._total_steps: int = len(DEFAULT_BENCHMARK_COUNTS) + 3
        self._setup_ui()

    def _setup_ui(self) -> None:
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setMinimumSize(620, 620)
        self.resize(720, 720)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.title_bar = CustomTitleBar(
            self, "System Performance Benchmark", can_minimize=False, can_maximize=True
        )
        root.addWidget(self.title_bar)

        body = QWidget(self)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        intro = QLabel(
            f"Stress-tests {DEFAULT_BENCHMARK_COUNTS[0]}-{DEFAULT_BENCHMARK_COUNTS[-1]} "
            f"synthetic entities off-screen and compares standard vs accelerated "
            f"pipelines ({DEFAULT_ACCEL_ENTITY_COUNT} entities, "
            f"{DEFAULT_ACCEL_PARTICLE_COUNT} particles, "
            f"{DEFAULT_ACCEL_SANDBOX_COUNT} sandbox particles). "
            f"Active desktop entities are not affected. "
            f"(Detected CPU threads: {os.cpu_count() or 1})"
        )
        intro.setObjectName("HelperText")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.status_lbl = QLabel("Ready to benchmark.")
        self.status_lbl.setObjectName("SectionHeader")
        layout.addWidget(self.status_lbl)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, self._total_steps)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(10)
        self.progress_bar.setTextVisible(False)
        layout.addWidget(self.progress_bar)

        self.results_table = QTableWidget(0, 5)
        self.results_table.setHorizontalHeaderLabels(
            ["Entities", "Avg Tick", "P95 Tick", "Est. FPS", "Rating"]
        )
        header = self.results_table.horizontalHeader()
        if header is not None:
            header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        v_header = self.results_table.verticalHeader()
        if v_header is not None:
            v_header.setVisible(False)
        self.results_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.results_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.results_table.setMinimumHeight(210)
        layout.addWidget(self.results_table, stretch=2)

        accel_lbl = QLabel("Acceleration Impact Comparison:")
        accel_lbl.setObjectName("SectionHeader")
        layout.addWidget(accel_lbl)

        self.accel_table = QTableWidget(0, 4)
        self.accel_table.setHorizontalHeaderLabels(
            ["Workload", "Standard", "Accelerated", "Speedup"]
        )
        a_header = self.accel_table.horizontalHeader()
        if a_header is not None:
            a_header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        a_vheader = self.accel_table.verticalHeader()
        if a_vheader is not None:
            a_vheader.setVisible(False)
        self.accel_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.accel_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.accel_table.setMinimumHeight(118)
        self.accel_table.setMaximumHeight(160)
        layout.addWidget(self.accel_table, stretch=1)

        pal = get_active_palette()
        self.rec_card = QFrame()
        self.rec_card.setObjectName("ActionRow")
        rec_layout = QVBoxLayout(self.rec_card)
        rec_layout.setContentsMargins(10, 8, 10, 8)
        rec_layout.setSpacing(4)

        rec_top = QHBoxLayout()
        rec_title = QLabel("Recommendation:")
        rec_title.setObjectName("SectionHeader")
        rec_top.addWidget(rec_title)

        self.tier_badge = QLabel("Pending")
        self.tier_badge.setStyleSheet(
            f"color: {pal.helper_text}; font-weight: bold; padding: 1px 8px;"
        )
        rec_top.addWidget(self.tier_badge)
        rec_top.addStretch()
        rec_layout.addLayout(rec_top)

        self.rec_summary_lbl = QLabel(
            "Click Run Benchmark to measure your system's simulation headroom and acceleration gains."
        )
        self.rec_summary_lbl.setObjectName("HelperText")
        self.rec_summary_lbl.setWordWrap(True)
        rec_layout.addWidget(self.rec_summary_lbl)

        self.rec_values_pills = PillGroupWidget(self.rec_card, h_spacing=5, v_spacing=4)
        rec_layout.addWidget(self.rec_values_pills)
        layout.addWidget(self.rec_card)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.run_btn = QPushButton("Run Benchmark")
        self.run_btn.clicked.connect(self.start_benchmark)
        btn_row.addWidget(self.run_btn)

        self.apply_btn = QPushButton("Apply Recommended Settings")
        self.apply_btn.setObjectName("PrimaryBtn")
        self.apply_btn.setEnabled(False)
        self.apply_btn.clicked.connect(self.apply_recommendations)
        btn_row.addWidget(self.apply_btn)

        btn_row.addStretch()
        self.close_btn = QPushButton("Close")
        self.close_btn.clicked.connect(self.close)
        btn_row.addWidget(self.close_btn)
        layout.addLayout(btn_row)

        root.addWidget(body, stretch=1)

        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)
        self._position_grip()

    def _position_grip(self) -> None:
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )

    def _expand_to_fit_results(self) -> None:
        header: QHeaderView = self.results_table.horizontalHeader()
        header_h: int = header.height() if header is not None else 28
        rows_h: int = sum(
            self.results_table.rowHeight(r)
            for r in range(self.results_table.rowCount())
        )
        table_needed: int = max(210, header_h + rows_h + 6)
        delta_h: int = max(0, table_needed - self.results_table.height())

        a_header: QHeaderView = self.accel_table.horizontalHeader()
        a_header_h: int = a_header.height() if a_header is not None else 26
        a_rows_h: int = sum(
            self.accel_table.rowHeight(r)
            for r in range(self.accel_table.rowCount())
        )
        accel_needed: int = max(96, a_header_h + a_rows_h + 6)
        delta_h += max(0, accel_needed - self.accel_table.height())

        if delta_h <= 0:
            return
        target_h: int = self.height() + delta_h
        screen: Optional[QScreen] = QGuiApplication.primaryScreen()
        if screen is not None:
            target_h = min(target_h, int(screen.availableGeometry().height() * 0.85))
        if target_h > self.height():
            self.resize(self.width(), target_h)
            self._position_grip()

    def start_benchmark(self) -> None:
        """Begins running the incremental entity and acceleration benchmark stages."""
        if self._running:
            return
        self._running = True
        self._cancelled = False
        self._stage_idx = 0
        self._stages = []
        self._comparisons = []
        self._report = None
        self._started_at = time.perf_counter()
        self.results_table.setRowCount(0)
        self.accel_table.setRowCount(0)
        self.progress_bar.setValue(0)
        self.run_btn.setEnabled(False)
        self.apply_btn.setEnabled(False)
        self.tier_badge.setText("Running...")
        self.rec_values_pills.clear()
        self.status_lbl.setText("Preparing stress-test benchmark...")
        QTimer.singleShot(20, self._run_next_stage)

    def _run_next_stage(self) -> None:
        if self._cancelled or not isValid(self):
            self._running = False
            return

        entity_stage_count: int = len(DEFAULT_BENCHMARK_COUNTS)
        if self._stage_idx < entity_stage_count:
            count: int = DEFAULT_BENCHMARK_COUNTS[self._stage_idx]
            self.status_lbl.setText(
                f"Testing {count} entities "
                f"({self._stage_idx + 1}/{self._total_steps})..."
            )
            stage_ticks: int = (
                12 if count >= 500 else DEFAULT_TICKS_PER_STAGE
            )
            result: BenchmarkStageResult = run_benchmark_stage(
                count,
                ticks=stage_ticks,
                use_spatial_hash=(count >= 200),
            )
            self._stages.append(result)
            self._append_stage_row(result)
        elif self._stage_idx == entity_stage_count:
            self.status_lbl.setText(
                f"Comparing {DEFAULT_ACCEL_ENTITY_COUNT} "
                "entities: Scalar vs Spatial Hash "
                f"({self._stage_idx + 1}/{self._total_steps})..."
            )
            comp = run_entity_accel_comparison(DEFAULT_ACCEL_ENTITY_COUNT)
            self._comparisons.append(comp)
            self._append_comparison_row(comp)
        elif self._stage_idx == entity_stage_count + 1:
            self.status_lbl.setText(
                f"Comparing {DEFAULT_ACCEL_PARTICLE_COUNT} particles: QGraphics vs Batched "
                f"({self._stage_idx + 1}/{self._total_steps})..."
            )
            comp = run_particle_accel_comparison(DEFAULT_ACCEL_PARTICLE_COUNT)
            self._comparisons.append(comp)
            self._append_comparison_row(comp)
        elif self._stage_idx == entity_stage_count + 2:
            self.status_lbl.setText(
                f"Comparing {DEFAULT_ACCEL_SANDBOX_COUNT} sandbox particles: "
                "CPU vs GL 4.3 Compute "
                f"({self._stage_idx + 1}/{self._total_steps})..."
            )
            comp = run_sandbox_accel_comparison(DEFAULT_ACCEL_SANDBOX_COUNT)
            self._comparisons.append(comp)
            self._append_comparison_row(comp)
        else:
            self._finish_benchmark()
            return

        self._stage_idx += 1
        self.progress_bar.setValue(self._stage_idx)
        QTimer.singleShot(20, self._run_next_stage)

    def _append_stage_row(self, stage: BenchmarkStageResult) -> None:
        row: int = self.results_table.rowCount()
        self.results_table.insertRow(row)
        rating, color_hex = _rating_for_ms(stage.avg_tick_ms)
        ent_label: str = (
            f"{stage.entity_count} (Hash)"
            if stage.used_spatial_hash
            else str(stage.entity_count)
        )
        values: tuple[str, ...] = (
            ent_label,
            f"{stage.avg_tick_ms:.2f} ms",
            f"{stage.p95_tick_ms:.2f} ms",
            f"{stage.estimated_fps:.1f}",
            rating,
        )
        for col, text in enumerate(values):
            item = QTableWidgetItem(text)
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if col == 4:
                item.setForeground(QColor(color_hex))
            self.results_table.setItem(row, col, item)

    def _append_comparison_row(self, comp: AccelComparisonResult) -> None:
        row: int = self.accel_table.rowCount()
        self.accel_table.insertRow(row)
        pal: ThemePalette = get_active_palette()
        speedup_color: str = (
            pal.badge_success_text
            if comp.speedup_factor >= 1.25
            else (
                pal.badge_info_text
                if comp.speedup_factor >= 1.0
                else pal.badge_warning_text
            )
        )
        values: tuple[str, ...] = (
            comp.label,
            f"{comp.standard_avg_ms:.2f} ms ({comp.standard_fps:.0f} FPS)",
            f"{comp.accelerated_avg_ms:.2f} ms ({comp.accelerated_fps:.0f} FPS)",
            f"{comp.speedup_factor:.2f}x",
        )
        for col, text in enumerate(values):
            item = QTableWidgetItem(text)
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if col == 3:
                item.setForeground(QColor(speedup_color))
            self.accel_table.setItem(row, col, item)

    def _finish_benchmark(self) -> None:
        rec: BenchmarkRecommendation = recommend_from_stages(self._stages)
        elapsed: float = round(time.perf_counter() - self._started_at, 3)
        self._report = BenchmarkReport(
            cpu_count=os.cpu_count() or 1,
            stages=tuple(self._stages),
            recommendation=rec,
            total_elapsed_s=elapsed,
            comparisons=tuple(self._comparisons),
        )
        self._display_report(self._report)
        self._running = False
        self.run_btn.setText("Re-run Benchmark")
        self.run_btn.setEnabled(True)
        self.apply_btn.setEnabled(True)

    def _display_report(self, report: BenchmarkReport) -> None:
        rec = report.recommendation
        pal: ThemePalette = get_active_palette()
        tier_colors: dict[str, str] = {
            "Ultra": pal.badge_success_text,
            "High": pal.badge_info_text,
            "Balanced": pal.badge_warning_text,
            "Lite": pal.badge_danger_text,
        }
        badge_color: str = tier_colors.get(rec.tier, pal.text_base)
        self.status_lbl.setText(f"Benchmark completed in {report.total_elapsed_s:.2f}s.")
        self.tier_badge.setText(rec.tier)
        self.tier_badge.setStyleSheet(
            f"color: {badge_color}; font-weight: bold; padding: 1px 8px;"
        )
        self.rec_summary_lbl.setText(rec.summary)
        ent_txt: str = "Unlimited" if rec.max_entities == 0 else str(rec.max_entities)
        str_txt: str = (
            "Unlimited" if rec.max_structures == 0 else str(rec.max_structures)
        )
        itm_txt: str = "Unlimited" if rec.max_items == 0 else str(rec.max_items)
        preload_txt: str = "On" if rec.preload_menus_on_startup else "Off"
        anim_txt: str = "On" if rec.enable_ui_animations else "Off"
        self.rec_values_pills.set_pills([
            (f"Entities: {ent_txt}", PillTone.ENTITY),
            (f"Structures: {str_txt}", PillTone.STRUCTURE),
            (f"Items: {itm_txt}", PillTone.ITEM),
            (
                f"Preload: {preload_txt}",
                PillTone.SUCCESS if rec.preload_menus_on_startup else PillTone.MUTED,
            ),
            (
                f"Animations: {anim_txt}",
                PillTone.INFO if rec.enable_ui_animations else PillTone.MUTED,
            ),
        ])
        self._expand_to_fit_results()

    def set_report(self, report: BenchmarkReport) -> None:
        """Populates the dialog directly from a precomputed report (useful for tests)."""
        self._report = report
        self.results_table.setRowCount(0)
        for stage in report.stages:
            self._append_stage_row(stage)
        self.accel_table.setRowCount(0)
        for comp in report.comparisons:
            self._append_comparison_row(comp)
        self.progress_bar.setValue(self._total_steps)
        self._display_report(report)
        self.apply_btn.setEnabled(True)

    def apply_recommendations(self) -> bool:
        """Applies the recommended limits and visual toggles to SettingsManager."""
        if self._report is None:
            return False
        rec = self._report.recommendation
        SettingsManager.get().update_settings(
            max_entities=rec.max_entities,
            max_structures=rec.max_structures,
            max_items=rec.max_items,
            preload_menus_on_startup=rec.preload_menus_on_startup,
            enable_ui_animations=rec.enable_ui_animations,
        )
        self.recommendations_applied.emit()
        self.status_lbl.setText(f"Applied '{rec.tier}' recommendations to Settings.")
        return True

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._position_grip()

    def closeEvent(self, event: QCloseEvent) -> None:
        self._cancelled = True
        self._running = False
        super().closeEvent(event)
