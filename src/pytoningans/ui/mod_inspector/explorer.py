"""VS Code-style file explorer sidebar for multi-folder mods and modpacks."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QPoint, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)


from ...core.mod_manager.security import SecuritySeverity
from ..theme import UiIcon, apply_button_icon, get_active_palette, get_themed_icon

if TYPE_CHECKING:
    from PySide6.QtGui import QAction
    from ...core.mod_manager.security import SecurityReport
    from ..theme import ThemePalette


_IGNORED_NAMES: frozenset[str] = frozenset(
    {"__pycache__", ".git", ".venv", "venv", ".DS_Store", "Thumbs.db"}
)
_CATEGORY_FOLDERS: frozenset[str] = frozenset({"entities", "items", "structures"})
_SCRIPT_FOLDERS: frozenset[str] = frozenset(
    {"scripts", "helpers", "utils", "lib", "src"}
)
_IMAGE_SUFFIXES: frozenset[str] = frozenset(
    {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"}
)
_SEVERITY_RANK: dict[SecuritySeverity, int] = {
    SecuritySeverity.INFO: 1,
    SecuritySeverity.WARNING: 2,
    SecuritySeverity.DANGER: 3,
}

ROLE_PATH = Qt.ItemDataRole.UserRole
ROLE_REL_PATH = Qt.ItemDataRole.UserRole + 1


class InspectorExplorerWidget(QWidget):
    """Searchable file tree aware of multi-folder packs and rolled-up audit flags."""

    file_activated = Signal(object)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._target_dir: Optional[Path] = None
        self._issue_counts: dict[str, int] = {}
        self._issue_severity: dict[str, SecuritySeverity] = {}
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        header = QHBoxLayout()
        header.setContentsMargins(4, 2, 2, 0)
        header.setSpacing(4)

        title = QLabel("EXPLORER")
        title.setStyleSheet("font-size: 11px; font-weight: bold; letter-spacing: 1px;")
        header.addWidget(title, stretch=1)

        expand_btn = QPushButton("")
        expand_btn.setFixedSize(24, 24)
        expand_btn.setStyleSheet("padding: 0px;")
        apply_button_icon(expand_btn, UiIcon.CHEVRON_DOWN, size=11)
        expand_btn.setToolTip("Expand all folders")
        expand_btn.clicked.connect(lambda: self.tree.expandAll())
        header.addWidget(expand_btn)

        collapse_btn = QPushButton("")
        collapse_btn.setFixedSize(24, 24)
        collapse_btn.setStyleSheet("padding: 0px;")
        apply_button_icon(collapse_btn, UiIcon.CHEVRON_RIGHT, size=11)
        collapse_btn.setToolTip("Collapse all folders")
        collapse_btn.clicked.connect(self._collapse_to_root)
        header.addWidget(collapse_btn)
        layout.addLayout(header)

        self.filter_input = QLineEdit()
        self.filter_input.setPlaceholderText("Filter files...")
        self.filter_input.setClearButtonEnabled(True)
        self.filter_input.textChanged.connect(self._apply_filter)
        layout.addWidget(self.filter_input)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.itemClicked.connect(self._on_item_clicked)
        self.tree.customContextMenuRequested.connect(self._on_context_menu)
        layout.addWidget(self.tree, stretch=1)

    def _collapse_to_root(self) -> None:
        self.tree.collapseAll()
        if self.tree.topLevelItemCount() > 0:
            root: Optional[QTreeWidgetItem] = self.tree.topLevelItem(0)
            if root is not None:
                root.setExpanded(True)

    def _index_issues(self, report: SecurityReport) -> None:
        self._issue_counts.clear()
        self._issue_severity.clear()
        for issue in report.issues:
            parts: list[str] = issue.file.replace("\\", "/").split("/")
            for i in range(1, len(parts) + 1):
                key: str = "/".join(parts[:i])
                self._issue_counts[key] = self._issue_counts.get(key, 0) + 1
                prev: Optional[SecuritySeverity] = self._issue_severity.get(key)
                if prev is None or (
                    _SEVERITY_RANK[issue.severity] > _SEVERITY_RANK[prev]
                ):
                    self._issue_severity[key] = issue.severity

    def populate(self, target_dir: Path, report: SecurityReport) -> None:
        self._target_dir = target_dir.resolve()
        self._index_issues(report)
        self.tree.clear()

        is_pack: bool = (self._target_dir / "pack.json").is_file()
        root_label: str = self._target_dir.name
        root_item = QTreeWidgetItem(self.tree, [root_label])
        root_item.setData(0, ROLE_PATH, str(self._target_dir))
        root_item.setData(0, ROLE_REL_PATH, "")
        root_item.setIcon(
            0, get_themed_icon(UiIcon.PACK if is_pack else UiIcon.FOLDER, size=14)
        )
        root_item.setToolTip(0, "Modpack root" if is_pack else "Mod root")
        root_item.setExpanded(True)

        self._add_dir(self._target_dir, root_item, depth=0)
        self._apply_filter(self.filter_input.text())

    def _add_dir(
        self, dir_path: Path, parent_item: QTreeWidgetItem, *, depth: int
    ) -> None:
        if self._target_dir is None:
            return
        try:
            children: list[Path] = sorted(
                dir_path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())
            )
        except OSError:
            return

        for child in children:
            if child.name in _IGNORED_NAMES or child.name.startswith("."):
                continue
            rel: str = str(child.relative_to(self._target_dir)).replace("\\", "/")
            count: int = self._issue_counts.get(rel, 0)
            label: str = f"{child.name}  [{count}]" if count > 0 else child.name
            item = QTreeWidgetItem(parent_item, [label])
            item.setData(0, ROLE_PATH, str(child))
            item.setData(0, ROLE_REL_PATH, rel)
            self._style_item(item, child, rel, count)
            if child.is_dir():
                item.setExpanded(depth < 2 or count > 0)
                self._add_dir(child, item, depth=depth + 1)

    def _style_item(
        self,
        item: QTreeWidgetItem,
        path: Path,
        rel_path: str,
        issue_count: int,
    ) -> None:
        pal: ThemePalette = get_active_palette()
        is_dark: bool = QColor(pal.bg_base).lightness() < 128

        icon_name = UiIcon.FILE_TEXT
        tooltip: str = rel_path
        if path.is_dir():
            if path.name.lower() in _CATEGORY_FOLDERS:
                icon_name = UiIcon.PACK
                tooltip = f"{rel_path} (Category folder)"
            elif (
                path.name.lower() in _SCRIPT_FOLDERS or
                (path / "__init__.py").is_file()
            ):
                icon_name = UiIcon.FOLDER
                tooltip = f"{rel_path} (Script package/folder)"
            elif (path / "config.json").is_file():
                icon_name = UiIcon.PACK
                tooltip = f"{rel_path} (Sub-mod)"
            else:
                icon_name = UiIcon.FOLDER
        else:
            suffix = path.suffix.lower()
            if suffix == ".py":
                icon_name = UiIcon.FILE_CODE
            elif suffix == ".json":
                icon_name = UiIcon.FILE_JSON
            elif suffix in _IMAGE_SUFFIXES:
                icon_name = UiIcon.FILE_IMAGE

        sev: Optional[SecuritySeverity] = self._issue_severity.get(rel_path)
        if sev == SecuritySeverity.DANGER:
            color = QColor("#f87171" if is_dark else "#dc2626")
            tooltip += f" — {issue_count} issue(s) (danger)"
        elif sev == SecuritySeverity.WARNING:
            color = QColor("#fbbf24" if is_dark else "#d97706")
            tooltip += f" — {issue_count} issue(s) (warning)"
        elif sev == SecuritySeverity.INFO:
            color = QColor("#38bdf8" if is_dark else "#0284c7")
            tooltip += f" — {issue_count} note(s)"
        else:
            color = QColor(pal.text_base)

        item.setForeground(0, color)
        item.setIcon(0, get_themed_icon(icon_name, size=14, color=color.name()))
        item.setToolTip(0, tooltip)

    def _apply_filter(self, text: str) -> None:
        query: str = text.strip().lower()
        root: Optional[QTreeWidgetItem] = self.tree.topLevelItem(0)
        if root is None:
            return
        self._filter_node(root, query)

    def _filter_node(self, item: QTreeWidgetItem, query: str) -> bool:
        if not query:
            item.setHidden(False)
            for i in range(item.childCount()):
                child = item.child(i)
                if child is not None:
                    self._filter_node(child, query)
            return True

        rel: str = str(item.data(0, ROLE_REL_PATH) or "").lower()
        self_match: bool = query in rel or query in item.text(0).lower()
        any_child_match: bool = False
        for i in range(item.childCount()):
            child = item.child(i)
            if child is not None and self._filter_node(child, query):
                any_child_match = True
        visible: bool = self_match or any_child_match
        item.setHidden(not visible)
        if any_child_match:
            item.setExpanded(True)
        return visible

    def select_relative_path(self, rel_path: str) -> None:
        normalized: str = rel_path.replace("\\", "/")
        root: Optional[QTreeWidgetItem] = self.tree.topLevelItem(0)
        if root is None:
            return
        stack: list[QTreeWidgetItem] = [root]
        while stack:
            node: QTreeWidgetItem = stack.pop()
            if node.data(0, ROLE_REL_PATH) == normalized:
                self.tree.setCurrentItem(node)
                self.tree.scrollToItem(node)
                return
            for i in range(node.childCount()):
                child: Optional[QTreeWidgetItem] = node.child(i)
                if child is not None:
                    stack.append(child)

    def _on_item_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        raw_path = item.data(0, ROLE_PATH)
        if not raw_path:
            return
        path = Path(raw_path)
        if path.is_file():
            self.file_activated.emit(path)

    def _on_context_menu(self, pos: QPoint) -> None:
        item: Optional[QTreeWidgetItem] = self.tree.itemAt(pos)
        menu = QMenu(self)
        if item is not None:
            raw_path = str(item.data(0, ROLE_PATH) or "")
            rel_path = str(item.data(0, ROLE_REL_PATH) or "")
            target: Optional[Path] = Path(raw_path) if raw_path else None
            if target is not None and target.exists():
                folder_target: Path = target if target.is_dir() else target.parent
                open_act: QAction = menu.addAction("Open in File Explorer")
                open_act.triggered.connect(
                    lambda: QDesktopServices.openUrl(
                        QUrl.fromLocalFile(str(folder_target.resolve()))
                    )
                )
            if rel_path:
                copy_act: QAction = menu.addAction("Copy Relative Path")
                copy_act.triggered.connect(
                    lambda: QApplication.clipboard().setText(rel_path)
                )
            menu.addSeparator()

        expand_act: QAction = menu.addAction("Expand All")
        expand_act.triggered.connect(self.tree.expandAll)
        collapse_act: QAction = menu.addAction("Collapse All")
        collapse_act.triggered.connect(self._collapse_to_root)
        menu.exec(self.tree.viewport().mapToGlobal(pos))
