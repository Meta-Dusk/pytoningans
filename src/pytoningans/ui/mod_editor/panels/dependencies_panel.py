"""Mod Editor panel for managing required and optional PEP 440-style dependencies."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pytoningans.core.audio import AudioManager, SystemSound
from pytoningans.core.mod_manager.dependencies import (
    DependencyStatus,
    InstalledModVersion,
    evaluate_dependencies,
    parse_dependency_spec,
    resolve_dependency_states,
)

from ...theme import UiIcon, apply_button_icon
from ..components import CollapsibleSection, create_info_label
from .base_panel import BasePanel

if TYPE_CHECKING:
    from ..controller import ModEditorController


_STATUS_COLORS: dict[DependencyStatus, str] = {
    DependencyStatus.SATISFIED: "#10b981",
    DependencyStatus.MISSING: "#f87171",
    DependencyStatus.VERSION_MISMATCH: "#fb923c",
    DependencyStatus.DISABLED: "#fbbf24",
    DependencyStatus.INVALID: "#f87171",
}


def _status_suffix(status: DependencyStatus, installed_version: Optional[str]) -> str:
    match status:
        case DependencyStatus.SATISFIED:
            return f"[Satisfied: v{installed_version}]"
        case DependencyStatus.MISSING:
            return "[Not Installed]"
        case DependencyStatus.VERSION_MISMATCH:
            return f"[Version Mismatch: v{installed_version}]"
        case DependencyStatus.DISABLED:
            return f"[Disabled: v{installed_version}]"
        case DependencyStatus.INVALID:
            return "[Invalid]"


class _AddDependencyDialog(QDialog):
    """Modal dialog for adding or editing a single dependency specifier."""

    def __init__(
        self,
        installed: dict[str, InstalledModVersion],
        *,
        exclude_ids: set[str],
        initial_value: str = "",
        is_optional: bool = False,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._installed: dict[str, InstalledModVersion] = installed
        self._exclude_ids: set[str] = exclude_ids
        self.result_spec: str = ""

        kind: str = "Optional" if is_optional else "Required"
        action: str = "Edit" if initial_value else "Add"
        self.setWindowTitle(f"{action} {kind} Dependency")
        self.resize(460, 380)
        self._build_ui(initial_value)
        self._populate_list("")
        self._validate_input(initial_value)

    def _build_ui(self, initial_value: str) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        layout.addWidget(
            QLabel(
                "Enter a mod/pack ID with optional PEP 440 version constraints "
                "(e.g. basketball_stuff>=1.0.0, <2.0.0):"
            )
        )
        self.spec_input = QLineEdit(initial_value)
        self.spec_input.setPlaceholderText("mod_id>=1.0.0")
        self.spec_input.setClearButtonEnabled(True)
        self.spec_input.textChanged.connect(self._on_input_changed)
        layout.addWidget(self.spec_input)

        self.validation_lbl = QLabel("")
        self.validation_lbl.setWordWrap(True)
        self.validation_lbl.setStyleSheet("font-size: 11px;")
        layout.addWidget(self.validation_lbl)

        layout.addWidget(QLabel("Installed mods and modpacks (double-click to pick):"))
        self.mod_list = QListWidget()
        self.mod_list.itemDoubleClicked.connect(self._on_item_double_clicked)
        layout.addWidget(self.mod_list, stretch=1)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        self.confirm_btn = QPushButton("Save Dependency")
        self.confirm_btn.setObjectName("PrimaryBtn")
        self.confirm_btn.clicked.connect(self._on_accept)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(self.confirm_btn)
        layout.addLayout(btn_row)

    def _populate_list(self, query: str) -> None:
        self.mod_list.clear()
        q: str = query.strip().lower()
        for mod_id, info in sorted(
            self._installed.items(), key=lambda kv: (0 if kv[1].is_pack else 1, kv[0].lower())
        ):
            if mod_id in self._exclude_ids:
                continue
            label_name: str = info.display_name or mod_id
            if q and q not in mod_id.lower() and q not in label_name.lower():
                continue
            kind: str = "PACK" if info.is_pack else "MOD"
            item = QListWidgetItem(f"[{kind}] {label_name}  ({mod_id} v{info.version})")
            item.setData(Qt.ItemDataRole.UserRole, f"{mod_id}>={info.version}")
            self.mod_list.addItem(item)

    def _validate_input(self, text: str) -> bool:
        cleaned: str = text.strip()
        if not cleaned:
            self.validation_lbl.setStyleSheet("color: #888888; font-size: 11px;")
            self.validation_lbl.setText(
                "Supported operators: ==, !=, >=, <=, >, <, ~=, and wildcard ==X.Y.*"
            )
            self.confirm_btn.setEnabled(False)
            return False

        parsed = parse_dependency_spec(cleaned)
        if not parsed.is_valid:
            self.validation_lbl.setStyleSheet("color: #f87171; font-size: 11px;")
            self.validation_lbl.setText(parsed.error)
            self.confirm_btn.setEnabled(False)
            return False

        self.validation_lbl.setStyleSheet("color: #10b981; font-size: 11px;")
        self.validation_lbl.setText(f"Valid specifier: {parsed.formatted}")
        self.confirm_btn.setEnabled(True)
        return True

    def _on_input_changed(self, text: str) -> None:
        self._validate_input(text)
        token: str = (
            text.split(">")[0].split("<")[0].split("=")[0].split("!")[0].split("~")[0]
        )
        self._populate_list(token)

    def _on_item_double_clicked(self, item: QListWidgetItem) -> None:
        val: str = str(item.data(Qt.ItemDataRole.UserRole) or "")
        if val:
            self.spec_input.setText(val)

    def _on_accept(self) -> None:
        cleaned: str = self.spec_input.text().strip()
        if not self._validate_input(cleaned):
            return
        self.result_spec = cleaned
        self.accept()


class DependenciesPanel(BasePanel):
    """Collapsible panel for configuring required and optional mod/pack dependencies."""

    def __init__(self, controller: ModEditorController) -> None:
        super().__init__(controller)
        self._is_updating_ui: bool = False
        self._installed: dict[str, InstalledModVersion] = {}
        self._build_ui()
        self._connect_signals()

    def _build_list_group(
        self, title: str, tooltip: str
    ) -> tuple[QWidget, QListWidget, QPushButton, QPushButton, QPushButton]:
        wrapper = QWidget()
        vbox = QVBoxLayout(wrapper)
        vbox.setContentsMargins(0, 4, 0, 4)
        vbox.setSpacing(4)
        vbox.addWidget(create_info_label(title, tooltip))

        lst = QListWidget()
        lst.setMinimumHeight(74)
        lst.setMaximumHeight(140)
        vbox.addWidget(lst)

        btns = QHBoxLayout()
        add_btn = QPushButton("Add")
        edit_btn = QPushButton("Edit")
        rem_btn = QPushButton("Remove")
        apply_button_icon(rem_btn, UiIcon.CROSS, size=11)
        edit_btn.setEnabled(False)
        rem_btn.setEnabled(False)
        btns.addWidget(add_btn)
        btns.addWidget(edit_btn)
        btns.addWidget(rem_btn)
        btns.addStretch()
        vbox.addLayout(btns)
        return wrapper, lst, add_btn, edit_btn, rem_btn

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.section = CollapsibleSection("Dependencies", checked=False)
        sec_layout = QVBoxLayout()
        sec_layout.setSpacing(6)

        self.scope_row = QWidget()
        scope_layout = QHBoxLayout(self.scope_row)
        scope_layout.setContentsMargins(0, 0, 0, 0)
        scope_layout.addWidget(QLabel("Edit Target:"))
        self.scope_combo = QComboBox()
        self.scope_combo.addItem("Modpack (pack.json)", userData="pack")
        self.scope_combo.addItem("This Sub-Mod (config.json)", userData="mod")
        scope_layout.addWidget(self.scope_combo, stretch=1)
        self.scope_row.hide()
        sec_layout.addWidget(self.scope_row)

        req_group, self.req_list, self.req_add_btn, self.req_edit_btn, self.req_rem_btn = (
            self._build_list_group(
                "Required Dependencies:",
                "Mods or modpacks that must be installed and enabled for this mod/pack "
                "to run. Supports PEP 440 version constraints (e.g. >=1.0.0, ~=1.2).",
            )
        )
        opt_group, self.opt_list, self.opt_edit_add_btn, self.opt_edit_btn, self.opt_rem_btn = (
            self._build_list_group(
                "Optional Dependencies:",
                "Mods or modpacks that unlock extra integrations when installed, "
                "but are not required.",
            )
        )
        self.opt_add_btn = self.opt_edit_add_btn

        sec_layout.addWidget(req_group)
        sec_layout.addWidget(opt_group)
        self.section.content_layout.addLayout(sec_layout)
        layout.addWidget(self.section)

    def _connect_signals(self) -> None:
        self.scope_combo.currentIndexChanged.connect(self._refresh_lists)
        self.req_list.itemSelectionChanged.connect(self._update_button_states)
        self.opt_list.itemSelectionChanged.connect(self._update_button_states)
        self.req_list.itemDoubleClicked.connect(
            lambda _: self._on_edit(is_optional=False)
        )
        self.opt_list.itemDoubleClicked.connect(
            lambda _: self._on_edit(is_optional=True)
        )
        self.req_add_btn.clicked.connect(lambda: self._on_add(is_optional=False))
        self.req_edit_btn.clicked.connect(lambda: self._on_edit(is_optional=False))
        self.req_rem_btn.clicked.connect(lambda: self._on_remove(is_optional=False))
        self.opt_add_btn.clicked.connect(lambda: self._on_add(is_optional=True))
        self.opt_edit_btn.clicked.connect(lambda: self._on_edit(is_optional=True))
        self.opt_rem_btn.clicked.connect(lambda: self._on_remove(is_optional=True))

    def _editing_pack(self) -> bool:
        return (
            self.controller.has_parent_pack()
            and self.scope_combo.currentData() == "pack"
        )

    def _get_current_deps(self, *, is_optional: bool) -> list[str]:
        if self._editing_pack():
            return (
                self.controller.get_pack_optional_dependencies()
                if is_optional
                else self.controller.get_pack_dependencies()
            )
        return (
            self.controller.get_optional_dependencies()
            if is_optional
            else self.controller.get_dependencies()
        )

    def _set_current_deps(self, deps: list[str], *, is_optional: bool) -> None:
        if self._editing_pack():
            if is_optional:
                self.controller.set_pack_optional_dependencies(deps)
            else:
                self.controller.set_pack_dependencies(deps)
            return
        if is_optional:
            self.controller.set_optional_dependencies(deps)
        else:
            self.controller.set_dependencies(deps)

    def _exclude_ids(self) -> set[str]:
        ids: set[str] = set()
        mm = self.controller.manager
        if mm.current_mod_folder:
            ids.add(mm.current_mod_folder)
        if self._editing_pack() and mm.pack_id:
            ids.add(mm.pack_id)
        return ids

    def _update_button_states(self) -> None:
        req_sel: bool = len(self.req_list.selectedItems()) > 0
        opt_sel: bool = len(self.opt_list.selectedItems()) > 0
        self.req_edit_btn.setEnabled(req_sel)
        self.req_rem_btn.setEnabled(req_sel)
        self.opt_edit_btn.setEnabled(opt_sel)
        self.opt_rem_btn.setEnabled(opt_sel)

    def _update_section_title(self) -> None:
        r_count: int = self.req_list.count()
        o_count: int = self.opt_list.count()
        total: int = r_count + o_count
        if total == 0:
            self.section.set_title("Dependencies (0)")
        else:
            self.section.set_title(f"Dependencies ({r_count} req, {o_count} opt)")

    def _refresh_lists(self) -> None:
        self._installed = resolve_dependency_states(
            self.controller.manager.mods_dir
        ).installed
        req_specs: list[str] = self._get_current_deps(is_optional=False)
        opt_specs: list[str] = self._get_current_deps(is_optional=True)
        report = evaluate_dependencies(
            req_specs, opt_specs, self._installed, check_enabled=True
        )

        self.req_list.clear()
        for check in report.required:
            suffix = _status_suffix(check.status, check.installed_version)
            item = QListWidgetItem(f"{check.spec.raw}  {suffix}")
            item.setData(Qt.ItemDataRole.UserRole, check.spec.raw)
            item.setForeground(QColor(_STATUS_COLORS[check.status]))
            item.setToolTip(check.reason)
            self.req_list.addItem(item)

        self.opt_list.clear()
        for check in report.optional:
            suffix = _status_suffix(check.status, check.installed_version)
            item = QListWidgetItem(f"{check.spec.raw}  {suffix}")
            item.setData(Qt.ItemDataRole.UserRole, check.spec.raw)
            color: str = (
                "#10b981"
                if check.status == DependencyStatus.SATISFIED
                else ("#89b4fa" if check.status == DependencyStatus.MISSING else "#fbbf24")
            )
            item.setForeground(QColor(color))
            item.setToolTip(check.reason)
            self.opt_list.addItem(item)

        self._update_button_states()
        self._update_section_title()

    def load_data(self) -> None:
        self._is_updating_ui = True
        has_pack: bool = self.controller.has_parent_pack()
        self.scope_row.setVisible(has_pack)
        self.scope_combo.blockSignals(True)
        self.scope_combo.setCurrentIndex(0 if has_pack else 1)
        self.scope_combo.blockSignals(False)
        self._refresh_lists()
        self._is_updating_ui = False

    def _on_add(self, *, is_optional: bool) -> None:
        self._installed = resolve_dependency_states(
            self.controller.manager.mods_dir
        ).installed
        dlg = _AddDependencyDialog(
            self._installed,
            exclude_ids=self._exclude_ids(),
            is_optional=is_optional,
            parent=self,
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        deps: list[str] = self._get_current_deps(is_optional=is_optional)
        if dlg.result_spec in deps:
            QMessageBox.information(
                self,
                "Already Listed",
                f"'{dlg.result_spec}' is already in this dependency list.",
            )
            return
        deps.append(dlg.result_spec)
        self._set_current_deps(deps, is_optional=is_optional)
        self._refresh_lists()
        AudioManager.get().play_ui_action(SystemSound.ACTION_CREATE)

    def _on_edit(self, *, is_optional: bool) -> None:
        target_list: QListWidget = self.opt_list if is_optional else self.req_list
        current: Optional[QListWidgetItem] = target_list.currentItem()
        if current is None:
            return
        old_raw: str = str(current.data(Qt.ItemDataRole.UserRole) or "")
        self._installed = resolve_dependency_states(
            self.controller.manager.mods_dir
        ).installed
        dlg = _AddDependencyDialog(
            self._installed,
            exclude_ids=self._exclude_ids(),
            initial_value=old_raw,
            is_optional=is_optional,
            parent=self,
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        deps: list[str] = self._get_current_deps(is_optional=is_optional)
        idx: int = target_list.row(current)
        if 0 <= idx < len(deps):
            deps[idx] = dlg.result_spec
            self._set_current_deps(deps, is_optional=is_optional)
            self._refresh_lists()
            AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)

    def _on_remove(self, *, is_optional: bool) -> None:
        target_list: QListWidget = self.opt_list if is_optional else self.req_list
        row: int = target_list.currentRow()
        if row < 0:
            return
        deps: list[str] = self._get_current_deps(is_optional=is_optional)
        if 0 <= row < len(deps):
            deps.pop(row)
            self._set_current_deps(deps, is_optional=is_optional)
            self._refresh_lists()
            AudioManager.get().play_ui_action(SystemSound.ACTION_DELETE)
