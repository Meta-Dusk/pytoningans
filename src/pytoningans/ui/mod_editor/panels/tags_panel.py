"""Mod Editor panel for managing entity tags with engine/modpack context."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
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
from pytoningans.core.mod_manager.tag_registry import (
    TagConflict,
    TagInfo,
    TagRegistrySnapshot,
    collect_tag_registry,
    log_tag_conflicts,
)
from ..components import CollapsibleSection, create_info_label
from ...theme import IconLabel, PillGroupWidget, PillTone, UiIcon, apply_button_icon
from .base_panel import BasePanel

if TYPE_CHECKING:
    from ..controller import ModEditorController


def _source_badge_text(info: Optional[TagInfo]) -> str:
    if info is None:
        return "Custom Tag"
    if info.is_engine_behavior:
        return "Engine Behavior"
    if info.is_preset:
        return "Preset"
    return f"Pack: {info.source}"


def _format_applies_to(applies_to: tuple[str, ...]) -> str:
    if not applies_to:
        return "All types"
    return ", ".join(t.capitalize() for t in applies_to)


class _AddTagDialog(QDialog):
    """Modal dialog for picking known tags or typing custom ones with live context."""

    def __init__(
        self,
        snapshot: TagRegistrySnapshot,
        entity_type: str,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._snapshot: TagRegistrySnapshot = snapshot
        self._entity_type: str = entity_type.lower()
        self.result_tags: list[str] = []

        self.setWindowTitle("Add Entity Tag")
        self.resize(460, 420)
        self._build_ui()
        self._populate_list("")

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        layout.addWidget(
            QLabel("Type a custom tag (comma-separated allowed) or pick one below:")
        )
        self.tag_input = QLineEdit()
        self.tag_input.setPlaceholderText("e.g. consumable, gift-able, boss")
        self.tag_input.setClearButtonEnabled(True)
        self.tag_input.textChanged.connect(self._on_input_changed)
        layout.addWidget(self.tag_input)

        self.known_list = QListWidget()
        self.known_list.currentItemChanged.connect(self._on_list_selection_changed)
        self.known_list.itemDoubleClicked.connect(self._on_item_double_clicked)
        layout.addWidget(self.known_list, stretch=1)

        # Live preview card
        self.preview_frame = QFrame()
        self.preview_frame.setObjectName("ActionRow")
        pf_layout = QVBoxLayout(self.preview_frame)
        pf_layout.setContentsMargins(8, 6, 8, 6)
        pf_layout.setSpacing(3)

        self.preview_header = QLabel("Select or type a tag to inspect its behavior.")
        self.preview_header.setStyleSheet("font-weight: bold;")
        self.preview_header.setWordWrap(True)
        pf_layout.addWidget(self.preview_header)

        self.preview_pills = PillGroupWidget(self.preview_frame, h_spacing=4, v_spacing=3)
        pf_layout.addWidget(self.preview_pills)

        self.preview_desc = QLabel("")
        self.preview_desc.setObjectName("HelperText")
        self.preview_desc.setWordWrap(True)
        pf_layout.addWidget(self.preview_desc)

        self.preview_conflict = IconLabel(
            "", icon_name=UiIcon.WARNING, icon_size=13, icon_color="#fbbf24"
        )
        self.preview_conflict.setWordWrap(True)
        self.preview_conflict.set_text_style("color: #fbbf24;")
        self.preview_conflict.hide()
        pf_layout.addWidget(self.preview_conflict)

        layout.addWidget(self.preview_frame)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self.reject)
        self.add_btn = QPushButton("Add Tag(s)")
        self.add_btn.setObjectName("PrimaryBtn")
        self.add_btn.clicked.connect(self._on_accept)
        btn_row.addWidget(self.cancel_btn)
        btn_row.addWidget(self.add_btn)
        layout.addLayout(btn_row)

    def _sorted_infos(self) -> list[TagInfo]:
        def _sort_key(info: TagInfo) -> tuple[int, int, str]:
            group = 0 if info.is_engine_behavior else (2 if info.is_preset else 1)
            mismatch = (
                0
                if (not info.applies_to or self._entity_type in info.applies_to)
                else 1
            )
            return (group, mismatch, info.tag)

        return sorted(self._snapshot.by_tag.values(), key=_sort_key)

    def _populate_list(self, query: str) -> None:
        self.known_list.clear()
        q: str = query.strip().lower()
        for info in self._sorted_infos():
            if q and q not in info.tag and q not in info.description.lower():
                continue
            badge: str = _source_badge_text(info)
            prefix: str = "[!] " if info.tag in self._snapshot.conflicts else ""
            item = QListWidgetItem(f"{prefix}{info.tag}  ({badge})")
            item.setData(Qt.ItemDataRole.UserRole, info.tag)
            item.setToolTip(info.description)
            self.known_list.addItem(item)

    def _update_preview(self, tag: str) -> None:
        clean: str = tag.strip().lower()
        if not clean:
            self.preview_header.setText("Select or type a tag to inspect its behavior.")
            self.preview_pills.clear()
            self.preview_desc.setText("")
            self.preview_conflict.hide()
            return

        info: Optional[TagInfo] = self._snapshot.by_tag.get(clean)
        badge: str = _source_badge_text(info)
        if info is not None:
            applies: str = _format_applies_to(info.applies_to)
            badge_tone: PillTone = (
                PillTone.INFO
                if (info.is_engine_behavior or info.is_preset)
                else PillTone.PACK
            )
            self.preview_header.setText(clean)
            self.preview_pills.set_pills([
                (badge, badge_tone),
                (f"Applies: {applies}", PillTone.MUTED),
            ])
            self.preview_desc.setText(info.description)
        else:
            self.preview_header.setText(clean)
            self.preview_pills.set_pills([("Custom Tag", PillTone.NEUTRAL)])
            self.preview_desc.setText("No engine or modpack description registered.")

        conflict: Optional[TagConflict] = self._snapshot.conflicts.get(clean)
        if conflict is not None:
            self.preview_conflict.setText(f"Conflict: {conflict.reason}")
            self.preview_conflict.show()
        else:
            self.preview_conflict.hide()

    def _on_input_changed(self, text: str) -> None:
        first_token: str = text.split(",")[0].strip().lower()
        self._populate_list(first_token)
        self._update_preview(first_token)

    def _on_list_selection_changed(
        self, current: Optional[QListWidgetItem], _prev: Optional[QListWidgetItem]
    ) -> None:
        if current is None:
            return
        tag = str(current.data(Qt.ItemDataRole.UserRole) or "")
        self._update_preview(tag)

    def _on_item_double_clicked(self, item: QListWidgetItem) -> None:
        tag = str(item.data(Qt.ItemDataRole.UserRole) or "")
        if tag:
            self.result_tags = [tag]
            self.accept()

    def _on_accept(self) -> None:
        raw: str = self.tag_input.text().strip()
        if raw:
            self.result_tags = [t.strip().lower() for t in raw.split(",") if t.strip()]
        else:
            current: QListWidgetItem = self.known_list.currentItem()
            if current is not None:
                tag: str = (
                    str(current.data(Qt.ItemDataRole.UserRole) or "").strip().lower()
                )
                if tag:
                    self.result_tags = [tag]
        if not self.result_tags:
            self.reject()
            return
        self.accept()


class TagsPanel(BasePanel):
    """Panel for configuring entity semantic tags with behavior context and conflicts."""

    def __init__(self, controller: ModEditorController) -> None:
        super().__init__(controller)
        self._is_updating_ui: bool = False
        self._snapshot: TagRegistrySnapshot = collect_tag_registry()

        self._build_ui()
        self._connect_signals()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.section = CollapsibleSection("Entity Tags")
        sec_layout = QVBoxLayout()

        sec_layout.addWidget(
            create_info_label(
                "Entity Tags:",
                "Semantic and behavioral tags for entities, items, and structures. "
                "Engine behavior tags (like 'consumable' and 'healing') trigger "
                "built-in logic; modpacks can also register custom tag descriptions.",
            )
        )

        self.filter_input = QLineEdit()
        self.filter_input.setPlaceholderText("Filter tags...")
        self.filter_input.setClearButtonEnabled(True)
        sec_layout.addWidget(self.filter_input)

        self.tags_list = QListWidget()
        self.tags_list.setMinimumHeight(110)
        sec_layout.addWidget(self.tags_list)

        # Compact Tag Context Card
        self.context_frame = QFrame()
        self.context_frame.setObjectName("ActionRow")
        ctx_layout = QVBoxLayout(self.context_frame)
        ctx_layout.setContentsMargins(8, 6, 8, 6)
        ctx_layout.setSpacing(3)

        self.ctx_header_lbl = QLabel("Select a tag to view its behavior context.")
        self.ctx_header_lbl.setStyleSheet("font-weight: bold;")
        self.ctx_header_lbl.setWordWrap(True)
        ctx_layout.addWidget(self.ctx_header_lbl)

        self.ctx_pills = PillGroupWidget(self.context_frame, h_spacing=4, v_spacing=3)
        ctx_layout.addWidget(self.ctx_pills)

        self.ctx_desc_lbl = QLabel("")
        self.ctx_desc_lbl.setObjectName("HelperText")
        self.ctx_desc_lbl.setWordWrap(True)
        ctx_layout.addWidget(self.ctx_desc_lbl)

        self.conflict_banner = IconLabel(
            "", icon_name=UiIcon.WARNING, icon_size=14, icon_color="#fbbf24"
        )
        self.conflict_banner.setWordWrap(True)
        self.conflict_banner.setStyleSheet(
            "IconLabel { background-color: rgba(217, 119, 6, 36); "
            "border: 1px solid #d97706; border-radius: 4px; padding: 4px 6px; }"
        )
        self.conflict_banner.set_text_style("color: #fbbf24;")
        self.conflict_banner.hide()
        ctx_layout.addWidget(self.conflict_banner)
        sec_layout.addWidget(self.context_frame)

        btns_layout = QHBoxLayout()
        self.add_btn = QPushButton("Add")
        self.edit_btn = QPushButton("Edit")
        self.del_btn = QPushButton("Remove")
        apply_button_icon(self.del_btn, UiIcon.CROSS, size=11)
        self.clear_btn = QPushButton("Clear All")

        self.edit_btn.setEnabled(False)
        self.del_btn.setEnabled(False)
        self.clear_btn.setEnabled(False)

        btns_layout.addWidget(self.add_btn)
        btns_layout.addWidget(self.edit_btn)
        btns_layout.addWidget(self.del_btn)
        btns_layout.addWidget(self.clear_btn)
        sec_layout.addLayout(btns_layout)

        self.section.content_layout.addLayout(sec_layout)
        layout.addWidget(self.section)

    def _connect_signals(self) -> None:
        self.add_btn.clicked.connect(self._on_add_tag)
        self.edit_btn.clicked.connect(self._on_edit_tag)
        self.del_btn.clicked.connect(self._on_remove_tag)
        self.clear_btn.clicked.connect(self._on_clear_all)
        self.tags_list.itemDoubleClicked.connect(lambda _: self._on_edit_tag())
        self.tags_list.itemSelectionChanged.connect(self._on_selection_changed)
        self.filter_input.textChanged.connect(self._apply_filter)

    def _item_tag(self, item: QListWidgetItem) -> str:
        raw = item.data(Qt.ItemDataRole.UserRole)
        return (
            str(raw).strip().lower() if raw is not None
            else item.text().strip().lower()
        )

    def _format_list_item(self, tag: str) -> QListWidgetItem:
        info: Optional[TagInfo] = self._snapshot.by_tag.get(tag)
        conflict: Optional[TagConflict] = self._snapshot.conflicts.get(tag)
        suffix: str = ""
        if conflict is not None:
            suffix = "  [Conflict]"
        elif info is not None and info.is_engine_behavior:
            suffix = "  [Engine]"
        elif info is not None and not info.is_preset:
            suffix = f"  [{info.source}]"

        item = QListWidgetItem(f"{tag}{suffix}")
        item.setData(Qt.ItemDataRole.UserRole, tag)
        if conflict is not None:
            item.setToolTip(f"Conflict: {conflict.reason}")
        elif info is not None:
            item.setToolTip(info.description)
        return item

    def _all_tags(self) -> list[str]:
        return [
            self._item_tag(self.tags_list.item(i))
            for i in range(self.tags_list.count())
        ]

    def _on_selection_changed(self) -> None:
        self._update_button_states()
        self._update_context_card()

    def _update_button_states(self) -> None:
        has_sel: bool = len(self.tags_list.selectedItems()) > 0
        total_items: int = self.tags_list.count()
        self.edit_btn.setEnabled(has_sel)
        self.del_btn.setEnabled(has_sel)
        self.clear_btn.setEnabled(total_items > 0)

    def _update_section_title(self) -> None:
        count: int = self.tags_list.count()
        self.section.set_title(f"Entity Tags ({count})")

    def _update_context_card(self) -> None:
        current: QListWidgetItem = self.tags_list.currentItem()
        mod_type: str = str(self.controller.manager.entity_type or "").lower()
        active_conflicts: list[TagConflict] = [
            self._snapshot.conflicts[t]
            for t in self._all_tags()
            if t in self._snapshot.conflicts
        ]

        if current is None:
            self.ctx_header_lbl.setText("Select a tag to view its behavior context.")
            self.ctx_pills.clear()
            self.ctx_desc_lbl.setText("")
        else:
            tag: str = self._item_tag(current)
            info: Optional[TagInfo] = self._snapshot.by_tag.get(tag)
            badge: str = _source_badge_text(info)
            if info is not None:
                applies: str = _format_applies_to(info.applies_to)
                type_note: str = ""
                if info.applies_to and mod_type and mod_type not in info.applies_to:
                    type_note = f"  (Note: normally for {applies}, not {mod_type})"
                badge_tone: PillTone = (
                    PillTone.INFO
                    if (info.is_engine_behavior or info.is_preset)
                    else PillTone.PACK
                )
                self.ctx_header_lbl.setText(tag)
                self.ctx_pills.set_pills([
                    (badge, badge_tone),
                    (f"Applies: {applies}", PillTone.MUTED),
                ])
                self.ctx_desc_lbl.setText(f"{info.description}{type_note}")
            else:
                self.ctx_header_lbl.setText(tag)
                self.ctx_pills.set_pills([("Custom Tag", PillTone.NEUTRAL)])
                self.ctx_desc_lbl.setText(
                    "No engine or modpack behavior description registered for this tag."
                )

            selected_conflict: Optional[TagConflict] = self._snapshot.conflicts.get(tag)
            if selected_conflict is not None:
                detail: str = "; ".join(
                    f"{e.source}: {e.description}" for e in selected_conflict.entries
                )
                self.conflict_banner.setText(
                    f"Tag conflict on '{tag}': {selected_conflict.reason}\n{detail}"
                )
                self.conflict_banner.show()
                return

        if active_conflicts:
            names: str = ", ".join(c.tag for c in active_conflicts)
            self.conflict_banner.setText(
                f"Tag conflict detected on applied tag(s): {names}. "
                "Select the tag to inspect details."
            )
            self.conflict_banner.show()
        else:
            self.conflict_banner.hide()

    def load_data(self) -> None:
        self._is_updating_ui = True
        self._snapshot = collect_tag_registry(self.controller.manager.mods_dir)
        log_tag_conflicts(self._snapshot)
        self.filter_input.clear()
        self.tags_list.clear()

        for tag in self.controller.get_tags():
            clean: str = tag.strip().lower()
            if clean:
                self.tags_list.addItem(self._format_list_item(clean))

        self._update_button_states()
        self._update_section_title()
        self._update_context_card()
        self._is_updating_ui = False

    def _sync_to_controller(self) -> None:
        if self._is_updating_ui:
            return
        self.controller.set_tags(self._all_tags())
        self._update_button_states()
        self._update_section_title()
        self._update_context_card()

    def _apply_filter(self, filter_text: str) -> None:
        query: str = filter_text.strip().lower()
        for i in range(self.tags_list.count()):
            item: QListWidgetItem = self.tags_list.item(i)
            item.setHidden(bool(query and query not in self._item_tag(item)))

    def _on_add_tag(self) -> None:
        self._snapshot = collect_tag_registry(self.controller.manager.mods_dir)
        log_tag_conflicts(self._snapshot)
        mod_type = str(self.controller.manager.entity_type or "")
        dlg = _AddTagDialog(self._snapshot, mod_type, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return

        tokens: list[str] = dlg.result_tags
        existing_tags: set[str] = set(self._all_tags())
        added_any: bool = False
        for token in tokens:
            if token not in existing_tags:
                self.tags_list.addItem(self._format_list_item(token))
                existing_tags.add(token)
                added_any = True

        if added_any:
            self._sync_to_controller()
            self._apply_filter(self.filter_input.text())
            AudioManager.get().play_ui_action(SystemSound.ACTION_CREATE)
        elif tokens:
            QMessageBox.information(
                self, "Tag Exists", f"Tag(s) already exist: {', '.join(tokens)}"
            )

    def _on_edit_tag(self) -> None:
        item: Optional[QListWidgetItem] = self.tags_list.currentItem()
        if not item:
            return
        old_tag = self._item_tag(item)
        text, ok = QInputDialog.getText(
            self,
            "Edit Entity Tag",
            "Edit entity tag:",
            text=old_tag,
        )
        if ok and text.strip():
            clean_tag: str = text.strip().lower()
            existing: set[str] = {
                self._item_tag(self.tags_list.item(i))
                for i in range(self.tags_list.count())
                if self.tags_list.item(i) is not item
            }
            if clean_tag in existing:
                QMessageBox.warning(
                    self, "Duplicate Tag", f"Tag '{clean_tag}' already exists."
                )
                return
            row: int = self.tags_list.row(item)
            self.tags_list.takeItem(row)
            new_item: QListWidgetItem = self._format_list_item(clean_tag)
            self.tags_list.insertItem(row, new_item)
            self.tags_list.setCurrentItem(new_item)
            self._sync_to_controller()
            self._apply_filter(self.filter_input.text())
            AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)

    def _on_remove_tag(self) -> None:
        row: int = self.tags_list.currentRow()
        if row >= 0:
            self.tags_list.takeItem(row)
            self._sync_to_controller()
            AudioManager.get().play_ui_action(SystemSound.ACTION_DELETE)

    def _on_clear_all(self) -> None:
        if self.tags_list.count() == 0:
            return
        reply: QMessageBox.StandardButton = QMessageBox.question(
            self,
            "Clear Entity Tags",
            "Are you sure you want to clear all tags for this mod?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.tags_list.clear()
            self._sync_to_controller()
            AudioManager.get().play_ui_action(SystemSound.ACTION_DELETE)
