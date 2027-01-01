"""VS Code-style minimal Mod and Modpack Inspector dialog."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSplitter,
    QTabBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from pytoningans.core.mod_manager.security import (
    SecurityReport,
    SecurityRiskLevel,
    scan_mod_or_pack,
)
from pytoningans.utils import formatted_size, get_main_icon, run_async_task
from ..mod_editor.components import CustomSizeGrip
from ..theme import PillGroupWidget, PillTone, UiIcon, apply_button_icon, get_themed_icon
from ..title_bar import CustomTitleBar
from .code_viewer import CodeViewerWidget
from .explorer import InspectorExplorerWidget
from .image_preview import ImagePreviewWidget
from .security_panel import (
    ProblemsDrawerWidget,
    SecurityOverviewWidget,
    risk_banner_style,
)

if TYPE_CHECKING:
    from PySide6.QtGui import QResizeEvent
    from pytoningans.core.mod_manager.security import SecurityIssue, SecurityReport


_IMAGE_SUFFIXES: frozenset[str] = frozenset(
    {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"}
)


class ModInspectorDialog(QDialog):
    """Read-only VS Code-style inspector for mods and multi-folder modpacks."""

    def __init__(
        self, target_dir: Path, parent: Optional[QWidget] = None
    ) -> None:
        super().__init__(parent)
        self.target_dir: Path = target_dir.resolve()
        self.report: SecurityReport = SecurityReport(
            target_name=self.target_dir.name,
            target_path=self.target_dir,
            risk_level=SecurityRiskLevel.SAFE,
            is_safe=True,
            issues=[],
            scanned_files=[],
            summary="Scanning mod scripts...",
        )
        self._scan_generation: int = 0
        self._open_tabs: dict[Path, QWidget] = {}

        self.setWindowTitle(f"Inspect Mod - {self.report.target_name}")
        self.setWindowIcon(get_main_icon())
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog
        )
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(1040, 680)
        self.setMinimumSize(780, 500)

        self._setup_ui()
        self._start_async_scan(refresh_open_tabs=False)

    def _setup_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.title_bar = CustomTitleBar(
            self, f"Mod Inspector: {self.report.target_name}"
        )
        main_layout.addWidget(self.title_bar)

        # Minimal top breadcrumb + quick actions bar
        top_bar = QFrame()
        top_bar.setObjectName("ActionRow")
        tb_layout = QHBoxLayout(top_bar)
        tb_layout.setContentsMargins(10, 5, 10, 5)
        tb_layout.setSpacing(8)

        self.breadcrumb_lbl = QLabel(self.target_dir.name)
        self.breadcrumb_lbl.setObjectName("HelperText")
        tb_layout.addWidget(self.breadcrumb_lbl, stretch=1)

        self.rescan_btn = QPushButton(" Re-scan")
        apply_button_icon(self.rescan_btn, UiIcon.REFRESH, size=12)
        self.rescan_btn.setToolTip("Re-run AST security scan and reload open tabs")
        self.rescan_btn.clicked.connect(self.rescan)
        tb_layout.addWidget(self.rescan_btn)

        self.open_folder_btn = QPushButton(" Open Folder")
        apply_button_icon(self.open_folder_btn, UiIcon.FOLDER, size=12)
        self.open_folder_btn.setToolTip("Open this mod or modpack in File Explorer")
        self.open_folder_btn.clicked.connect(self._open_target_folder)
        tb_layout.addWidget(self.open_folder_btn)

        main_layout.addWidget(top_bar)

        # Main workspace split: Explorer | (Tabs / Problems)
        h_splitter = QSplitter(Qt.Orientation.Horizontal)
        h_splitter.setChildrenCollapsible(False)

        self.explorer = InspectorExplorerWidget(self)
        self.explorer.setMinimumWidth(190)
        self.explorer.file_activated.connect(self.open_file)
        explorer_wrap = QWidget()
        exp_layout = QVBoxLayout(explorer_wrap)
        exp_layout.setContentsMargins(8, 8, 4, 6)
        exp_layout.addWidget(self.explorer)
        h_splitter.addWidget(explorer_wrap)

        v_splitter = QSplitter(Qt.Orientation.Vertical)
        v_splitter.setChildrenCollapsible(False)

        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self._on_tab_close_requested)

        self.overview_tab = SecurityOverviewWidget(self)
        self.tabs.addTab(
            self.overview_tab,
            get_themed_icon(UiIcon.SHIELD, size=13),
            "Overview (0)",
        )
        tab_bar = self.tabs.tabBar()
        tab_bar.setTabButton(0, QTabBar.ButtonPosition.RightSide, None)
        tab_bar.setTabButton(0, QTabBar.ButtonPosition.LeftSide, None)

        v_splitter.addWidget(self.tabs)

        self.problems_drawer = ProblemsDrawerWidget(self)
        self.problems_drawer.issue_selected.connect(self._on_issue_selected)
        self.problems_drawer.toggled.connect(
            lambda _exp: self._sync_status_bar()
        )
        v_splitter.addWidget(self.problems_drawer)
        v_splitter.setStretchFactor(0, 3)
        v_splitter.setStretchFactor(1, 1)

        h_splitter.addWidget(v_splitter)
        h_splitter.setStretchFactor(0, 0)
        h_splitter.setStretchFactor(1, 1)
        h_splitter.setSizes([250, 790])

        main_layout.addWidget(h_splitter, stretch=1)

        # Thin VS Code-style bottom status bar
        status_bar = QFrame()
        status_bar.setFixedHeight(30)
        status_bar.setObjectName("ActionRow")
        sb_layout = QHBoxLayout(status_bar)
        sb_layout.setContentsMargins(10, 0, 10, 0)
        sb_layout.setSpacing(10)

        self.status_risk_lbl = QLabel("SAFE")
        self.status_risk_lbl.setStyleSheet("font-size: 11px; font-weight: bold;")
        sb_layout.addWidget(self.status_risk_lbl)

        self.status_problems_btn = QPushButton("Problems: 0")
        self.status_problems_btn.setFlat(True)
        self.status_problems_btn.setStyleSheet(
            "padding: 1px 6px; font-size: 11px; "
            "border: none; background: transparent;"
        )
        self.status_problems_btn.clicked.connect(
            lambda: self.problems_drawer.set_expanded(
                not self.problems_drawer.is_expanded()
            )
        )
        sb_layout.addWidget(self.status_problems_btn)

        self.status_scanned_lbl = QLabel("0 Python files")
        self.status_scanned_lbl.setObjectName("HelperText")
        self.status_scanned_lbl.setStyleSheet("font-size: 11px;")
        sb_layout.addWidget(self.status_scanned_lbl)

        sb_layout.addStretch()

        self.status_file_pills = PillGroupWidget(
            status_bar, h_spacing=4, v_spacing=2, hide_when_empty=False
        )
        self.status_file_pills.set_pills([("Read-only", PillTone.MUTED)])
        sb_layout.addWidget(self.status_file_pills)

        main_layout.addWidget(status_bar)

        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)
        self._position_grip()
        self.tabs.currentChanged.connect(self._on_tab_changed)

    def _position_grip(self) -> None:
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._position_grip()

    def _open_target_folder(self) -> None:
        if self.target_dir.exists():
            QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(self.target_dir.resolve()))
            )

    def _issues_for_file(self, file_path: Path) -> list[SecurityIssue]:
        try:
            rel = str(file_path.resolve().relative_to(self.target_dir)).replace(
                "\\", "/"
            )
        except ValueError:
            return []
        return [i for i in self.report.issues if i.file == rel]

    def _apply_report(self, *, auto_expand_problems: bool) -> None:
        self.explorer.populate(self.target_dir, self.report)
        self.overview_tab.set_report(self.report)
        self.problems_drawer.set_report(
            self.report, auto_expand=auto_expand_problems
        )

        issue_count: int = len(self.report.issues)
        overview_idx: int = self.tabs.indexOf(self.overview_tab)
        if overview_idx >= 0:
            label: str = (
                "Overview (0)"
                if issue_count == 0
                else f"Overview ({issue_count})"
            )
            self.tabs.setTabText(overview_idx, label)
            _, _, title_color, _, icon = risk_banner_style(
                self.report.risk_level
            )
            self.tabs.setTabIcon(
                overview_idx,
                get_themed_icon(icon, size=13, color=title_color),
            )
        self._sync_status_bar()

    def _sync_status_bar(self) -> None:
        _, _, title_color, title_text, _ = risk_banner_style(
            self.report.risk_level
        )
        self.status_risk_lbl.setText(title_text)
        self.status_risk_lbl.setStyleSheet(
            f"font-size: 11px; font-weight: bold; color: {title_color};"
        )
        issue_count: int = len(self.report.issues)
        self.status_problems_btn.setText(f"Problems: {issue_count}")
        py_count: int = len(self.report.scanned_files)
        self.status_scanned_lbl.setText(
            f"{py_count} Python {'file' if py_count == 1 else 'files'}"
        )
        self._update_active_file_meta()

    def _update_active_file_meta(self) -> None:
        widget: QWidget = self.tabs.currentWidget()
        if isinstance(widget, CodeViewerWidget) and widget.file_path is not None:
            size_str: str = (
                formatted_size(widget.file_path.stat().st_size)
                if widget.file_path.is_file()
                else ""
            )
            file_pills: list[tuple[str, PillTone]] = [
                (widget.language_label(), PillTone.INFO),
                (f"{widget.line_count()} lines", PillTone.NEUTRAL),
            ]
            if size_str:
                file_pills.append((size_str, PillTone.MUTED))
            file_pills.append(("Read-only", PillTone.MUTED))
            self.status_file_pills.set_pills(file_pills)
            self._set_breadcrumb(widget.file_path)
            return
        if isinstance(widget, ImagePreviewWidget) and widget.file_path is not None:
            w, h = widget.dimensions
            self.status_file_pills.set_pills([
                ("Image", PillTone.INFO),
                (f"{w} x {h} px", PillTone.NEUTRAL),
                ("Read-only", PillTone.MUTED),
            ])
            self._set_breadcrumb(widget.file_path)
            return
        self.breadcrumb_lbl.setText(f"{self.target_dir.name} > Overview")
        self.status_file_pills.set_pills([("Read-only", PillTone.MUTED)])

    def _set_breadcrumb(self, file_path: Path) -> None:
        try:
            rel: Path = file_path.resolve().relative_to(self.target_dir)
            parts: list[str] = [self.target_dir.name, *rel.parts]
        except ValueError:
            parts = [self.target_dir.name, file_path.name]
        self.breadcrumb_lbl.setText(" > ".join(parts))

    @staticmethod
    def _read_text_file(file_path: Path) -> str:
        try:
            return file_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            try:
                return file_path.read_text(encoding="latin-1")
            except Exception as e:
                return f"[Could not read file contents: {e}]"
        except OSError as e:
            return f"[Could not read file contents: {e}]"

    def open_file(self, file_path: Path) -> Optional[QWidget]:
        resolved: Path = file_path.resolve()
        if not resolved.is_file():
            return None

        existing: Optional[QWidget] = self._open_tabs.get(resolved)
        if existing is not None:
            self.tabs.setCurrentWidget(existing)
            return existing

        suffix: str = resolved.suffix.lower()
        widget: QWidget
        icon_name = UiIcon.FILE_TEXT
        if suffix in _IMAGE_SUFFIXES:
            preview = ImagePreviewWidget(self)
            if preview.set_image(resolved):
                widget = preview
                icon_name = UiIcon.FILE_IMAGE
            else:
                viewer = CodeViewerWidget(self)
                viewer.set_file(
                    resolved,
                    "[Could not decode image file.]",
                    self._issues_for_file(resolved),
                )
                widget = viewer
        else:
            viewer = CodeViewerWidget(self)
            content = self._read_text_file(resolved)
            issues = self._issues_for_file(resolved)
            viewer.set_file(resolved, content, issues)
            widget = viewer
            if suffix == ".py":
                icon_name = UiIcon.FILE_CODE
            elif suffix == ".json":
                icon_name = UiIcon.FILE_JSON

        idx: int = self.tabs.addTab(
            widget, get_themed_icon(icon_name, size=13), resolved.name
        )
        try:
            rel_str: str = str(resolved.relative_to(self.target_dir)).replace("\\", "/")
        except ValueError:
            rel_str = str(resolved)
        self.tabs.setTabToolTip(idx, rel_str)
        self._open_tabs[resolved] = widget
        self.tabs.setCurrentIndex(idx)
        return widget

    def _on_tab_close_requested(self, index: int) -> None:
        widget: Optional[QWidget] = self.tabs.widget(index)
        if widget is None or widget is self.overview_tab:
            return
        for path, w in list(self._open_tabs.items()):
            if w is widget:
                self._open_tabs.pop(path, None)
                break
        self.tabs.removeTab(index)
        widget.deleteLater()

    def _on_tab_changed(self, _index: int) -> None:
        self._update_active_file_meta()

    def _on_issue_selected(self, rel_path: str, line: int) -> None:
        target: Path = (self.target_dir / rel_path).resolve()
        if not target.is_file():
            return
        self.explorer.select_relative_path(rel_path)
        widget: Optional[QWidget] = self.open_file(target)
        if isinstance(widget, CodeViewerWidget):
            widget.goto_line(line)

    def _start_async_scan(self, *, refresh_open_tabs: bool) -> None:
        self._scan_generation += 1
        gen: int = self._scan_generation
        self.rescan_btn.setEnabled(False)
        self.rescan_btn.setText(" Scanning...")
        self.status_risk_lbl.setText("SCANNING...")
        self.status_scanned_lbl.setText("Scanning Python files...")

        target_dir: Path = self.target_dir

        def _on_success(report: SecurityReport) -> None:
            if gen != self._scan_generation:
                return
            self.report = report
            self.title_bar.title_label.setText(
                f"Mod Inspector: {self.report.target_name}"
            )
            self._apply_report(auto_expand_problems=True)

            if refresh_open_tabs:
                for path, widget in list(self._open_tabs.items()):
                    if not path.is_file():
                        continue
                    if isinstance(widget, CodeViewerWidget):
                        widget.set_file(
                            path,
                            self._read_text_file(path),
                            self._issues_for_file(path),
                        )
                    elif isinstance(widget, ImagePreviewWidget):
                        widget.set_image(path)
                self._update_active_file_meta()

        def _on_error(exc: Exception) -> None:
            if gen != self._scan_generation:
                return
            self.status_risk_lbl.setText("SCAN FAILED")
            self.status_scanned_lbl.setText(f"Error: {exc}")

        def _on_finished() -> None:
            if gen == self._scan_generation:
                self.rescan_btn.setText(" Re-scan")
                self.rescan_btn.setEnabled(True)

        run_async_task(
            lambda: scan_mod_or_pack(target_dir),
            on_success=_on_success,
            on_error=_on_error,
            on_finished=_on_finished,
            guard=self,
        )

    def rescan(self) -> None:
        """Re-scans the mod/pack directory asynchronously and refreshes open tabs."""
        self._start_async_scan(refresh_open_tabs=True)
