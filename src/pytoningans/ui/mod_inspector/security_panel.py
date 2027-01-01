"""Security Overview tab and collapsible VS Code-style Problems drawer."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...core.mod_manager.security import SecurityRiskLevel, SecuritySeverity
from ..theme import (
    IconLabel,
    PillGroupWidget,
    PillTone,
    UiIcon,
    apply_button_icon,
    get_active_palette,
)

if TYPE_CHECKING:
    from ...core.mod_manager.security import SecurityIssue, SecurityReport
    from ..theme import ThemePalette


def risk_banner_style(
    risk: SecurityRiskLevel,
) -> tuple[str, str, str, str, UiIcon]:
    """Returns `(bg, border, title_color, title_text, icon)` for a risk level."""
    match risk:
        case SecurityRiskLevel.SAFE:
            return (
                "rgba(16, 185, 129, 0.14)",
                "#10b981",
                "#34d399",
                "VERIFIED SAFE",
                UiIcon.CHECK,
            )
        case SecurityRiskLevel.LOW:
            return (
                "rgba(59, 130, 246, 0.14)",
                "#3b82f6",
                "#60a5fa",
                "LOW RISK",
                UiIcon.SHIELD,
            )
        case SecurityRiskLevel.MEDIUM:
            return (
                "rgba(245, 158, 11, 0.14)",
                "#f59e0b",
                "#fbbf24",
                "WARNING",
                UiIcon.WARNING,
            )
        case _:
            return (
                "rgba(239, 68, 68, 0.18)",
                "#ef4444",
                "#f87171",
                "DANGER",
                UiIcon.WARNING,
            )


class SecurityOverviewWidget(QWidget):
    """Minimal summary tab showing audit risk banner, stats, and capabilities."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._setup_ui()

    def _setup_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)

        # Risk Banner
        self.banner = QFrame()
        banner_layout = QVBoxLayout(self.banner)
        banner_layout.setContentsMargins(14, 12, 14, 12)
        banner_layout.setSpacing(6)

        self.risk_title = IconLabel(
            "AST SAFETY AUDIT",
            icon_name=UiIcon.SHIELD,
            icon_size=15,
            spacing=8,
        )
        banner_layout.addWidget(self.risk_title)

        self.risk_summary = QLabel("")
        self.risk_summary.setWordWrap(True)
        banner_layout.addWidget(self.risk_summary)
        layout.addWidget(self.banner)

        # Compact Stats Row
        self.stats_row = QHBoxLayout()
        self.stats_row.setSpacing(8)
        self.stat_scripts = self._make_stat_card("Python Files", "0")
        self.stat_danger = self._make_stat_card("Danger", "0")
        self.stat_warning = self._make_stat_card("Warnings", "0")
        self.stat_info = self._make_stat_card("Notes", "0")
        for card, _ in (
            self.stat_scripts,
            self.stat_danger,
            self.stat_warning,
            self.stat_info,
        ):
            self.stats_row.addWidget(card, stretch=1)
        layout.addLayout(self.stats_row)

        # Capabilities Section
        caps_hdr = QLabel("Detected Capabilities")
        caps_hdr.setObjectName("SectionHeader")
        layout.addWidget(caps_hdr)

        self.caps_pills = PillGroupWidget(body)
        layout.addWidget(self.caps_pills)
        self.caps_empty_lbl = QLabel("None detected (standard entity assets).")
        self.caps_empty_lbl.setObjectName("HelperText")
        self.caps_empty_lbl.setWordWrap(True)
        layout.addWidget(self.caps_empty_lbl)

        layout.addStretch()
        scroll.setWidget(body)
        outer.addWidget(scroll)

    @staticmethod
    def _make_stat_card(label: str, value: str) -> tuple[QFrame, QLabel]:
        frame = QFrame()
        frame.setObjectName("ActionRow")
        col = QVBoxLayout(frame)
        col.setContentsMargins(10, 8, 10, 8)
        col.setSpacing(2)

        val_lbl = QLabel(value)
        val_lbl.setStyleSheet("font-size: 16px; font-weight: bold;")
        col.addWidget(val_lbl)

        name_lbl = QLabel(label)
        name_lbl.setObjectName("HelperText")
        name_lbl.setStyleSheet("font-size: 11px;")
        col.addWidget(name_lbl)
        return frame, val_lbl

    def set_report(self, report: SecurityReport) -> None:
        bg, border, title_color, title_text, icon = risk_banner_style(
            report.risk_level
        )
        self.banner.setStyleSheet(
            f"background-color: {bg}; border: 1px solid {border}; border-radius: 6px;"
        )
        self.risk_title.setText(f"AST SAFETY AUDIT: {title_text}")
        self.risk_title.set_icon(icon, size=15, color=title_color)
        self.risk_title.set_text_style(
            f"font-size: 14px; font-weight: bold; color: {title_color};"
        )
        self.risk_summary.setText(
            f"{report.summary}\n{report.detailed_explanation}"
        )

        danger_cnt = sum(
            1 for i in report.issues if i.severity == SecuritySeverity.DANGER
        )
        warn_cnt = sum(
            1 for i in report.issues if i.severity == SecuritySeverity.WARNING
        )
        info_cnt = sum(
            1 for i in report.issues if i.severity == SecuritySeverity.INFO
        )
        self.stat_scripts[1].setText(str(len(report.scanned_files)))
        self.stat_danger[1].setText(str(danger_cnt))
        self.stat_danger[1].setStyleSheet(
            f"font-size: 16px; font-weight: bold; "
            f"color: {'#f87171' if danger_cnt else ''};"
        )
        self.stat_warning[1].setText(str(warn_cnt))
        self.stat_warning[1].setStyleSheet(
            f"font-size: 16px; font-weight: bold; "
            f"color: {'#fbbf24' if warn_cnt else ''};"
        )
        self.stat_info[1].setText(str(info_cnt))

        if report.capabilities:
            self.caps_empty_lbl.hide()
            self.caps_pills.set_pills(
                [(cap, PillTone.INFO) for cap in report.capabilities]
            )
        else:
            self.caps_pills.clear()
            self.caps_empty_lbl.show()


class ProblemsDrawerWidget(QWidget):
    """Collapsible bottom Problems panel listing AST security flags."""

    issue_selected = Signal(str, int)
    toggled = Signal(bool)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._expanded: bool = False
        self._issues: list[SecurityIssue] = []
        self._setup_ui()

    def is_expanded(self) -> bool:
        return self._expanded

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._header = QFrame()
        self._header.setObjectName("ActionRow")
        h_layout = QHBoxLayout(self._header)
        h_layout.setContentsMargins(6, 4, 8, 4)
        h_layout.setSpacing(6)

        self.toggle_btn = QPushButton("Problems")
        self.toggle_btn.setFlat(True)
        self.toggle_btn.setStyleSheet(
            "padding: 2px 6px; font-size: 11px; font-weight: bold; "
            "border: none; background: transparent;"
        )
        self.toggle_btn.clicked.connect(
            lambda: self.set_expanded(not self._expanded)
        )
        h_layout.addWidget(self.toggle_btn)

        self.count_badge = QLabel("0")
        self.count_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.count_badge.setStyleSheet(
            "padding: 1px 6px; border-radius: 8px; font-size: 10px; "
            "font-weight: bold; background-color: #475569; color: #ffffff;"
        )
        h_layout.addWidget(self.count_badge)
        h_layout.addStretch()

        hint = QLabel("Click a row to jump to line")
        hint.setObjectName("HelperText")
        hint.setStyleSheet("font-size: 10px;")
        h_layout.addWidget(hint)
        layout.addWidget(self._header)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            ["Severity", "Category", "Location", "Description"]
        )
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        hh = self.table.horizontalHeader()
        for col in range(3):
            hh.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.cellClicked.connect(self._on_row_clicked)
        self.table.cellDoubleClicked.connect(self._on_row_clicked)
        layout.addWidget(self.table, stretch=1)

        self._sync_expand_ui()

    def _sync_expand_ui(self) -> None:
        self.table.setVisible(self._expanded)
        icon = UiIcon.CHEVRON_DOWN if self._expanded else UiIcon.CHEVRON_RIGHT
        apply_button_icon(self.toggle_btn, icon, size=11)
        if self._expanded:
            self.setMinimumHeight(140)
            self.setMaximumHeight(16777215)
        else:
            collapsed_h = max(34, self._header.sizeHint().height() + 2)
            self.setMinimumHeight(collapsed_h)
            self.setMaximumHeight(collapsed_h)

    def set_expanded(self, expanded: bool) -> None:
        if self._expanded == expanded:
            return
        self._expanded = expanded
        self._sync_expand_ui()
        self.toggled.emit(expanded)

    def set_report(
        self, report: SecurityReport, *, auto_expand: bool = True
    ) -> None:
        self._issues = list(report.issues)
        count: int = len(self._issues)
        self.count_badge.setText(str(count))

        has_danger: bool = any(
            i.severity == SecuritySeverity.DANGER for i in self._issues
        )
        has_warn: bool = any(
            i.severity == SecuritySeverity.WARNING for i in self._issues
        )
        badge_bg: str = (
            "#dc2626" if has_danger else ("#d97706" if has_warn else "#059669")
        )
        self.count_badge.setStyleSheet(
            f"padding: 1px 6px; border-radius: 8px; font-size: 10px; "
            f"font-weight: bold; background-color: {badge_bg}; color: #ffffff;"
        )

        pal: ThemePalette = get_active_palette()
        is_dark: bool = QColor(pal.bg_base).lightness() < 128

        self.table.setRowCount(count)
        for row, issue in enumerate(self._issues):
            sev_item = QTableWidgetItem(issue.severity.upper())
            if issue.severity == SecuritySeverity.DANGER:
                sev_item.setForeground(QColor("#f87171" if is_dark else "#dc2626"))
            elif issue.severity == SecuritySeverity.WARNING:
                sev_item.setForeground(QColor("#fbbf24" if is_dark else "#d97706"))
            else:
                sev_item.setForeground(QColor("#38bdf8" if is_dark else "#0284c7"))

            cat_item = QTableWidgetItem(issue.category.replace("_", " ").title())
            loc_item = QTableWidgetItem(f"{issue.file}:{issue.line}")
            desc: str = issue.description
            if issue.code_snippet:
                desc += f" | {issue.code_snippet}"
            desc_item = QTableWidgetItem(desc)

            self.table.setItem(row, 0, sev_item)
            self.table.setItem(row, 1, cat_item)
            self.table.setItem(row, 2, loc_item)
            self.table.setItem(row, 3, desc_item)

        if auto_expand:
            self.set_expanded(count > 0)

    def _on_row_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._issues):
            issue: SecurityIssue = self._issues[row]
            self.issue_selected.emit(issue.file, issue.line)
