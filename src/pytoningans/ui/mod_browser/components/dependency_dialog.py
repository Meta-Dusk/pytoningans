"""
PyToNingans Mod Browser - Dependency Installation Dialog
========================================================
Resolves transitive required and optional dependencies from the catalog and lets
users choose which interconnected mods to download alongside a target mod.
"""
from __future__ import annotations

import html
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum, unique
from typing import TYPE_CHECKING, Literal, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pytoningans.core.mod_manager.dependencies import (
    InstalledModVersion,
    parse_dependency_spec,
)
from pytoningans.utils import get_main_icon

from ...mod_editor.components import CustomSizeGrip
from ...theme import IconLabel, UiIcon, get_active_palette
from ...title_bar import CustomTitleBar

if TYPE_CHECKING:
    from PySide6.QtGui import QResizeEvent
    from ...theme import ThemePalette
    from ..models import CommunityModItem

type InstallAction = Literal["install", "update"]


@unique
class DependencyInstallMode(StrEnum):
    """Download mode choices for interconnected mod dependencies."""

    ALL = "all"
    REQUIRED_ONLY = "required_only"
    OPTIONAL_ONLY = "optional_only"
    NONE = "none"


MODE_LABELS: tuple[tuple[DependencyInstallMode, str], ...] = (
    (
        DependencyInstallMode.ALL,
        "Download all related dependencies (optional + required)",
    ),
    (
        DependencyInstallMode.REQUIRED_ONLY,
        "Download all required dependencies",
    ),
    (
        DependencyInstallMode.OPTIONAL_ONLY,
        "Download all optional only",
    ),
    (
        DependencyInstallMode.NONE,
        "Download without any dependencies",
    ),
)


@dataclass(frozen=True, slots=True, kw_only=True)
class PlannedDependencyEntry:
    """Single row displayed in the DependencyInstallDialog preview list."""

    mod_id: str
    display_name: str
    spec_text: str
    is_optional: bool
    status_label: str
    detail: str
    color_hex: str


@dataclass(frozen=True, slots=True, kw_only=True)
class DependencyInstallPlan:
    """Resolved installation plan ordered dependencies-first, root-last."""

    queue: tuple[tuple[CommunityModItem, InstallAction], ...]
    entries: tuple[PlannedDependencyEntry, ...]
    warning_text: str = ""


def _build_unavailable_entry(
    spec_raw: str, mod_id: str, *, is_optional: bool, reason: str
) -> PlannedDependencyEntry:
    return PlannedDependencyEntry(
        mod_id=mod_id or spec_raw,
        display_name=mod_id or spec_raw,
        spec_text=spec_raw,
        is_optional=is_optional,
        status_label="Unavailable",
        detail=reason,
        color_hex="#f87171" if not is_optional else "#fbbf24",
    )


def resolve_install_plan(
    root_item: CommunityModItem,
    catalog_by_id: Mapping[str, CommunityModItem],
    installed_versions: Mapping[str, InstalledModVersion],
    mode: DependencyInstallMode,
    *,
    root_action: InstallAction = "install",
) -> DependencyInstallPlan:
    """
    Traverses interconnected dependencies according to `mode` using BFS with cycle
    protection, returning a deduplicated queue ordered dependencies-first.
    """
    visited: set[str] = {root_item.id}
    dep_queue: list[tuple[CommunityModItem, InstallAction]] = []
    entries: list[PlannedDependencyEntry] = []
    missing_req_names: list[str] = []
    excluded_req_names: list[str] = []

    root_status: str = "Update Main" if root_action == "update" else "Install Main"
    entries.append(
        PlannedDependencyEntry(
            mod_id=root_item.id,
            display_name=root_item.name,
            spec_text=f"{root_item.id} (v{root_item.version})",
            is_optional=False,
            status_label=root_status,
            detail=root_item.formatted_size,
            color_hex="#89b4fa",
        )
    )

    if mode in (DependencyInstallMode.NONE, DependencyInstallMode.OPTIONAL_ONLY):
        for raw_req in root_item.dependencies:
            spec = parse_dependency_spec(raw_req, is_optional=False)
            inst = installed_versions.get(spec.mod_id)
            if inst is None or not spec.matches_version(inst.version) or not inst.is_enabled:
                excluded_req_names.append(spec.formatted)

    work: deque[tuple[CommunityModItem, bool]] = deque()
    if mode != DependencyInstallMode.NONE:
        work.append((root_item, True))

    while work:
        current, is_root = work.popleft()
        candidates: list[tuple[str, bool]] = []
        if mode in (DependencyInstallMode.ALL, DependencyInstallMode.REQUIRED_ONLY):
            for raw in current.dependencies:
                candidates.append((raw, False))
        if mode == DependencyInstallMode.ALL or (
            mode == DependencyInstallMode.OPTIONAL_ONLY
        ):
            for raw in current.optional_dependencies:
                candidates.append((raw, True))

        if not is_root and mode == DependencyInstallMode.REQUIRED_ONLY:
            pass

        for raw_spec, is_opt in candidates:
            spec = parse_dependency_spec(raw_spec, is_optional=is_opt)
            if not spec.is_valid:
                entries.append(
                    _build_unavailable_entry(
                        raw_spec, spec.mod_id, is_optional=is_opt, reason=spec.error
                    )
                )
                if not is_opt:
                    missing_req_names.append(raw_spec)
                continue

            if spec.mod_id in visited:
                continue
            visited.add(spec.mod_id)

            inst: Optional[InstalledModVersion] = installed_versions.get(spec.mod_id)
            kind_label: str = "Optional" if is_opt else "Required"
            if inst is not None and spec.matches_version(inst.version):
                if inst.is_enabled:
                    entries.append(
                        PlannedDependencyEntry(
                            mod_id=spec.mod_id,
                            display_name=inst.display_name or spec.mod_id,
                            spec_text=spec.formatted,
                            is_optional=is_opt,
                            status_label="Satisfied",
                            detail=f"{kind_label} • Already installed (v{inst.version})",
                            color_hex="#10b981",
                        )
                    )
                else:
                    entries.append(
                        PlannedDependencyEntry(
                            mod_id=spec.mod_id,
                            display_name=inst.display_name or spec.mod_id,
                            spec_text=spec.formatted,
                            is_optional=is_opt,
                            status_label="Disabled",
                            detail=(
                                f"{kind_label} • Installed (v{inst.version}) "
                                "but currently disabled"
                            ),
                            color_hex="#fbbf24",
                        )
                    )
                    if not is_opt:
                        missing_req_names.append(spec.formatted)
                continue

            cat_item: Optional[CommunityModItem] = catalog_by_id.get(spec.mod_id)
            if cat_item is None:
                entries.append(
                    _build_unavailable_entry(
                        raw_spec,
                        spec.mod_id,
                        is_optional=is_opt,
                        reason=f"{kind_label} • Not found in catalog",
                    )
                )
                if not is_opt:
                    missing_req_names.append(spec.formatted)
                continue

            if not spec.matches_version(cat_item.version):
                entries.append(
                    _build_unavailable_entry(
                        raw_spec,
                        spec.mod_id,
                        is_optional=is_opt,
                        reason=(
                            f"{kind_label} • Catalog has v{cat_item.version}, "
                            f"requires '{spec.formatted}'"
                        ),
                    )
                )
                if not is_opt:
                    missing_req_names.append(spec.formatted)
                continue

            action: InstallAction = "update" if inst is not None else "install"
            verb: str = "Update" if action == "update" else "Install"
            dep_queue.append((cat_item, action))
            entries.append(
                PlannedDependencyEntry(
                    mod_id=cat_item.id,
                    display_name=cat_item.name,
                    spec_text=spec.formatted,
                    is_optional=is_opt,
                    status_label=f"{kind_label} -> {verb}",
                    detail=f"v{cat_item.version} • {cat_item.formatted_size}",
                    color_hex="#38bdf8" if not is_opt else "#cba6f7",
                )
            )
            work.append((cat_item, False))

    # Dependencies first, root mod last
    final_queue: list[tuple[CommunityModItem, InstallAction]] = dep_queue + [
        (root_item, root_action)
    ]

    warnings: list[str] = []
    if missing_req_names:
        warnings.append(
            "Unavailable or disabled required dependencies: "
            + ", ".join(missing_req_names)
            + ". This mod will remain disabled until all required dependencies are detected and enabled."
        )
    if excluded_req_names:
        warnings.append(
            "Excluded required dependencies: "
            + ", ".join(excluded_req_names)
            + ". This mod will remain disabled until they are installed."
        )

    return DependencyInstallPlan(
        queue=tuple(final_queue),
        entries=tuple(entries),
        warning_text="\n".join(warnings),
    )


class DependencyInstallDialog(QDialog):
    """Modal dialog letting users select how interconnected dependencies are installed."""

    def __init__(
        self,
        root_item: CommunityModItem,
        catalog_by_id: Mapping[str, CommunityModItem],
        installed_versions: Mapping[str, InstalledModVersion],
        *,
        root_action: InstallAction = "install",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.root_item: CommunityModItem = root_item
        self.catalog_by_id: Mapping[str, CommunityModItem] = catalog_by_id
        self.installed_versions: Mapping[str, InstalledModVersion] = installed_versions
        self.root_action: InstallAction = root_action
        self.selected_plan: DependencyInstallPlan = resolve_install_plan(
            root_item,
            catalog_by_id,
            installed_versions,
            self._default_mode(),
            root_action=root_action,
        )

        self.setWindowTitle("Install Dependencies")
        self.setWindowIcon(get_main_icon())
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.resize(580, 460)
        self.setMinimumSize(520, 400)

        self._setup_ui()
        self._refresh_plan()

    def _default_mode(self) -> DependencyInstallMode:
        if self.root_item.dependencies and not self.root_item.optional_dependencies:
            return DependencyInstallMode.REQUIRED_ONLY
        return DependencyInstallMode.ALL

    def _setup_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        action_title: str = "Update" if self.root_action == "update" else "Install"
        self.title_bar = CustomTitleBar(
            self, f"{action_title} '{self.root_item.name}' — Dependencies"
        )
        root_layout.addWidget(self.title_bar)

        content = QWidget(self)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        p: ThemePalette = get_active_palette()
        intro = QLabel(
            f"<b>{html.escape(self.root_item.name, quote=True)}</b> declares interconnected mod dependencies. "
            "Choose what to download:"
        )
        intro.setWordWrap(True)
        intro.setStyleSheet(f"color: {p.text_base}; font-size: 12px;")
        layout.addWidget(intro)

        self.mode_combo = QComboBox(content)
        for mode, label in MODE_LABELS:
            self.mode_combo.addItem(label, userData=mode)
        default_idx: int = self.mode_combo.findData(self._default_mode())
        if default_idx >= 0:
            self.mode_combo.setCurrentIndex(default_idx)
        self.mode_combo.currentIndexChanged.connect(self._refresh_plan)
        layout.addWidget(self.mode_combo)

        self.plan_list = QListWidget(content)
        self.plan_list.setStyleSheet(
            f"QListWidget {{ background-color: {p.input_bg}; "
            f"border: 1px solid {p.input_border}; border-radius: 6px; padding: 4px; }}"
        )
        layout.addWidget(self.plan_list, stretch=1)

        self.warning_frame = QFrame(content)
        self.warning_frame.setObjectName("SecurityWarning")
        warn_layout = QHBoxLayout(self.warning_frame)
        warn_layout.setContentsMargins(10, 8, 10, 8)
        self.warning_label = IconLabel(
            "",
            icon_name=UiIcon.WARNING,
            icon_size=14,
            icon_color="#fbbf24",
            spacing=6,
        )
        self.warning_label.setWordWrap(True)
        self.warning_label.set_text_style("color: #fbbf24; font-size: 11px;")
        warn_layout.addWidget(self.warning_label)
        self.warning_frame.hide()
        layout.addWidget(self.warning_frame)

        footer = QHBoxLayout()
        footer.addStretch()

        self.cancel_btn = QPushButton("Cancel", content)
        self.cancel_btn.clicked.connect(self.reject)
        footer.addWidget(self.cancel_btn)

        self.confirm_btn = QPushButton("Download and Install", content)
        self.confirm_btn.setObjectName("SuccessBtn")
        self.confirm_btn.clicked.connect(self.accept)
        footer.addWidget(self.confirm_btn)

        layout.addLayout(footer)
        root_layout.addWidget(content, stretch=1)

        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )

    def _refresh_plan(self) -> None:
        mode: DependencyInstallMode = (
            self.mode_combo.currentData() or DependencyInstallMode.ALL
        )
        plan = resolve_install_plan(
            self.root_item,
            self.catalog_by_id,
            self.installed_versions,
            mode,
            root_action=self.root_action,
        )
        self.selected_plan = plan

        self.plan_list.clear()
        for entry in plan.entries:
            text: str = (
                f"[{entry.status_label}]  {entry.display_name}  ({entry.spec_text})"
            )
            if entry.detail:
                text = f"{text}\n    {entry.detail}"
            item = QListWidgetItem(text)
            item.setForeground(QColor(entry.color_hex))
            self.plan_list.addItem(item)

        if plan.warning_text:
            self.warning_label.setText(plan.warning_text)
            self.warning_frame.show()
        else:
            self.warning_frame.hide()

        count: int = len(plan.queue)
        verb: str = "Update" if self.root_action == "update" else "Install"
        self.confirm_btn.setText(f"Download and {verb} ({count})")
