"""Local 'My Collections' tab UI and CRUD/activation handlers."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ....core.audio import AudioManager, SystemSound
from ....core.mod_manager import (
    CollectionApplyMode,
    CollectionStatusReport,
    ModCollection,
)
from ....core.roles import get_github_for_creator
from ....utils import AvatarLabel, restart_application
from ...mod_browser.auth import AuthManager
from ...mod_browser.components.creator_profile_dialog import (
    CreatorProfileDialog,
    CreatorProfileInfo,
)
from ...mod_browser.models import resolve_author_avatar_source
from ...theme import (
    IconLabel,
    UiIcon,
    apply_button_icon,
    get_active_palette,
    get_themed_icon,
    repolish,
)
from ..editor_dialog import CollectionEditorDialog
from .base import ROLE_COL_ID, ModCollectionsDialogBase

if TYPE_CHECKING:
    from ...mod_browser import CommunityModItem
    from ...mod_browser.auth import UserProfile
    from ...theme import ThemePalette
    from ....core.entity_manager import EntityManager
    from ....core.mod_manager import ModManager


class LocalCollectionsTabMixin(ModCollectionsDialogBase):
    """Builds and manages the local 'My Collections' tab."""

    def _build_local_tab(self) -> QWidget:
        local_page = QWidget(self)
        content_layout = QHBoxLayout(local_page)
        content_layout.setContentsMargins(12, 12, 12, 12)
        content_layout.setSpacing(14)

        left_col = QWidget(local_page)
        left_col.setFixedWidth(265)
        left_layout = QVBoxLayout(left_col)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(8)

        left_header = QLabel("Saved Collections:")
        left_header.setObjectName("SectionHeader")
        left_layout.addWidget(left_header)

        self.collections_list = QListWidget()
        self.collections_list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.collections_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.collections_list.setWordWrap(False)
        self.collections_list.currentItemChanged.connect(
            lambda _cur, _prev: self._update_detail_panel()
        )
        left_layout.addWidget(self.collections_list, stretch=1)

        self.new_btn = QPushButton("New Collection")
        self.new_btn.setObjectName("PrimaryBtn")
        self.new_btn.clicked.connect(self._on_new_clicked)
        left_layout.addWidget(self.new_btn)

        self.snapshot_btn = QPushButton("Snapshot Current Setup")
        self.snapshot_btn.setToolTip(
            "Save all currently enabled modpacks and standalone mods as a collection"
        )
        self.snapshot_btn.clicked.connect(self._on_snapshot_clicked)
        left_layout.addWidget(self.snapshot_btn)

        self.import_btn = QPushButton("Import (.json)")
        self.import_btn.clicked.connect(self._on_import_clicked)
        left_layout.addWidget(self.import_btn)

        content_layout.addWidget(left_col)

        self.right_stack = QStackedWidget(local_page)

        empty_page = QWidget()
        empty_layout = QVBoxLayout(empty_page)
        empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_title = QLabel("No Collection Selected")
        empty_title.setObjectName("SectionHeader")
        empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_hint = QLabel(
            "Mod Collections bundle multiple modpacks and standalone mods into "
            "a switchable desktop experience.\n\n"
            "Click 'New Collection' or 'Snapshot Current Setup' to get started."
        )
        empty_hint.setObjectName("HelperText")
        empty_hint.setWordWrap(True)
        empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_hint.setMaximumWidth(400)
        empty_layout.addWidget(empty_title)
        empty_layout.addWidget(empty_hint)
        self.right_stack.addWidget(empty_page)

        self.right_stack.addWidget(self._build_detail_page())
        content_layout.addWidget(self.right_stack, stretch=1)
        return local_page

    def _build_detail_page(self) -> QWidget:
        dlg = self._dlg()
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        card = QFrame(page)
        card.setObjectName("ActionRow")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(12, 10, 12, 10)
        card_layout.setSpacing(5)

        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        self.detail_name_lbl = QLabel("")
        self.detail_name_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.detail_name_lbl.setStyleSheet("font-size: 15px; font-weight: bold;")
        self.detail_name_lbl.setWordWrap(True)
        title_row.addWidget(self.detail_name_lbl, stretch=1)

        self.status_pill = QLabel("")
        self.status_pill.setObjectName("PillVersion")
        title_row.addWidget(self.status_pill)
        card_layout.addLayout(title_row)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(6)
        meta_row.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self.detail_meta_lbl = QLabel("")
        self.detail_meta_lbl.setObjectName("HelperText")
        meta_row.addWidget(self.detail_meta_lbl)
        self.detail_by_lbl = QLabel("• by", card)
        self.detail_by_lbl.setObjectName("HelperText")
        self.detail_by_lbl.hide()
        meta_row.addWidget(self.detail_by_lbl)
        self.detail_avatar = AvatarLabel(
            size=22, parent=card, border_width=1, clickable=True
        )
        self.detail_avatar.setToolTip("View creator profile")
        self.detail_avatar.clicked.connect(self._on_author_profile_clicked)
        self.detail_avatar.hide()
        meta_row.addWidget(self.detail_avatar)
        self.detail_author_lbl = QPushButton("", card)
        self.detail_author_lbl.setCursor(Qt.CursorShape.PointingHandCursor)
        self.detail_author_lbl.setToolTip("View creator profile")
        self.detail_author_lbl.clicked.connect(self._on_author_profile_clicked)
        self.detail_author_lbl.hide()
        meta_row.addWidget(self.detail_author_lbl)
        meta_row.addStretch()
        card_layout.addLayout(meta_row)

        self.detail_desc_lbl = QLabel("")
        self.detail_desc_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.detail_desc_lbl.setWordWrap(True)
        card_layout.addWidget(self.detail_desc_lbl)
        layout.addWidget(card)

        self.missing_frame = QFrame(page)
        self.missing_frame.setObjectName("ActionRow")
        missing_layout = QVBoxLayout(self.missing_frame)
        missing_layout.setContentsMargins(10, 8, 10, 8)
        missing_layout.setSpacing(6)

        missing_top = QHBoxLayout()
        missing_top.setSpacing(8)
        self.missing_lbl = IconLabel(
            "",
            icon_name=UiIcon.WARNING,
            icon_size=14,
            icon_color_token="warning_icon",
        )
        self.missing_lbl.setWordWrap(True)
        self.missing_lbl.set_text_style(
            f"color: {get_active_palette().badge_warning_text};"
        )
        missing_top.addWidget(self.missing_lbl, stretch=1)

        self.install_missing_btn = QPushButton("Install Missing from Browser")
        apply_button_icon(self.install_missing_btn, UiIcon.DOWNLOAD, size=13)
        self.install_missing_btn.clicked.connect(dlg._on_install_missing_clicked)
        missing_top.addWidget(self.install_missing_btn)
        missing_layout.addLayout(missing_top)

        self.install_status_lbl = QLabel("")
        self.install_status_lbl.setObjectName("HelperText")
        self.install_status_lbl.setWordWrap(True)
        self.install_status_lbl.hide()
        missing_layout.addWidget(self.install_status_lbl)

        self.missing_frame.hide()
        layout.addWidget(self.missing_frame)

        items_header = QLabel("Included Modpacks and Mods:")
        items_header.setObjectName("SectionHeader")
        layout.addWidget(items_header)

        self.detail_items_list = QListWidget()
        self.detail_items_list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.detail_items_list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.detail_items_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        layout.addWidget(self.detail_items_list, stretch=1)

        activate_row = QHBoxLayout()
        activate_row.setSpacing(8)
        self.mode_combo = QComboBox()
        self.mode_combo.addItem(
            "Switch to Collection (disable other mods)", CollectionApplyMode.SWITCH.value
        )
        self.mode_combo.addItem(
            "Enable Collection Only (keep others)", CollectionApplyMode.ADDITIVE.value
        )
        activate_row.addWidget(self.mode_combo, stretch=1)

        self.activate_btn = QPushButton("Activate Collection")
        self.activate_btn.setObjectName("PrimaryBtn")
        self.activate_btn.clicked.connect(self._on_activate_clicked)
        activate_row.addWidget(self.activate_btn)
        layout.addLayout(activate_row)

        mgmt_row = QHBoxLayout()
        mgmt_row.setSpacing(8)
        self.edit_btn = QPushButton("Edit")
        self.edit_btn.clicked.connect(self._on_edit_clicked)
        self.export_btn = QPushButton("Export (.json)")
        self.export_btn.clicked.connect(self._on_export_clicked)
        self.dup_btn = QPushButton("Duplicate")
        self.dup_btn.clicked.connect(self._on_duplicate_clicked)
        self.publish_btn = QPushButton("Publish")
        self.publish_btn.setToolTip(
            "Publish or update this collection in Community Collections"
        )
        apply_button_icon(self.publish_btn, UiIcon.CLOUD, size=13)
        self.publish_btn.clicked.connect(dlg._on_publish_clicked)
        self.del_btn = QPushButton("Delete")
        self.del_btn.setObjectName("DangerBtn")
        self.del_btn.clicked.connect(self._on_delete_clicked)
        mgmt_row.addWidget(self.edit_btn)
        mgmt_row.addWidget(self.export_btn)
        mgmt_row.addWidget(self.dup_btn)
        mgmt_row.addWidget(self.publish_btn)
        mgmt_row.addStretch()
        mgmt_row.addWidget(self.del_btn)
        layout.addLayout(mgmt_row)

        return page

    def _on_author_profile_clicked(self) -> None:
        col_id: Optional[str] = self._current_collection_id()
        if not col_id or col_id not in self._collections_by_id:
            return
        col: ModCollection = self._collections_by_id[col_id]
        if not col.author:
            return
        current_user: Optional[UserProfile] = AuthManager.get().current_user
        is_self: bool = (
            current_user is not None and current_user.username == col.author
        )
        local_avatar: Optional[str] = (
            (current_user.custom_avatar_path or current_user.avatar_url)
            if is_self and current_user is not None
            else None
        )
        author_gh: Optional[str] = get_github_for_creator(handle=col.author)
        avatar_source: Optional[str] = resolve_author_avatar_source(
            author_avatar_url=local_avatar,
            author_github=author_gh,
        )
        info = CreatorProfileInfo(
            username=col.author,
            user_id=current_user.id if (is_self and current_user is not None) else None,
            avatar_url=avatar_source,
            github_username=author_gh,
            badges=tuple(current_user.badges) if (is_self and current_user is not None) else (),
            is_developer=bool(current_user.is_developer) if (is_self and current_user is not None) else False,
            bio=current_user.bio if (is_self and current_user is not None) else "",
        )
        dlg = CreatorProfileDialog(
            info,
            catalog_items=self._browser_client._catalog_items,
            show_filter_actions=False,
            parent=self,
        )
        dlg.exec()

    def refresh_theme(self) -> None:
        """Re-applies warning label styling and re-tints collection list icons."""
        p: ThemePalette = get_active_palette()
        self.missing_lbl.set_text_style(f"color: {p.badge_warning_text};")
        self.detail_author_lbl.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none; padding: 0px; "
            f"color: {p.text_base}; font-size: 12px; font-weight: bold; }}"
            f"QPushButton:hover {{ color: {p.link_btn_text}; text-decoration: underline; }}"
        )
        self._refresh_collections()

    def _refresh_collections(self, *, select_id: Optional[str] = None) -> None:
        target_id: Optional[str] = select_id or self._current_collection_id()
        collections: list[ModCollection] = self.collection_manager.list_collections()
        self._collections_by_id = {c.id: c for c in collections}
        self._reports_by_id = {
            c.id: self.collection_manager.evaluate_collection(
                c, self.mod_manager.mods_dir
            )
            for c in collections
        }

        self.collections_list.blockSignals(True)
        self.collections_list.clear()
        selected_row: int = -1
        for idx, col in enumerate(collections):
            report = self._reports_by_id[col.id]
            total: int = len(col.packs) + len(col.mods)
            badges: list[str] = [f"{total} item(s)"]
            if report.is_exact_active:
                badges.append("Active")
            elif report.missing_ids:
                badges.append(f"{len(report.missing_ids)} missing")
            item = QListWidgetItem(f"{col.name}\n  {' • '.join(badges)}")
            item.setToolTip(
                f"{col.name}\n"
                f"{len(col.packs)} pack(s) • {len(col.mods)} mod(s) • "
                f"{' • '.join(badges)}"
            )
            item.setData(ROLE_COL_ID, col.id)
            if report.is_exact_active:
                item.setIcon(get_themed_icon(UiIcon.CHECK, size=14, color="#22c55e"))
            elif report.missing_ids:
                item.setIcon(get_themed_icon(UiIcon.WARNING, size=14, color="#fbbf24"))
            else:
                item.setIcon(get_themed_icon(UiIcon.PACK, size=14))
            self.collections_list.addItem(item)
            if target_id and col.id == target_id:
                selected_row = idx

        if selected_row >= 0:
            self.collections_list.setCurrentRow(selected_row)
        elif self.collections_list.count() > 0:
            self.collections_list.setCurrentRow(0)
        self.collections_list.blockSignals(False)
        self._update_detail_panel()

    def _update_detail_panel(self) -> None:
        col_id: Optional[str] = self._current_collection_id()
        if not col_id or col_id not in self._collections_by_id:
            self.right_stack.setCurrentIndex(0)
            return

        col: ModCollection = self._collections_by_id[col_id]
        report: CollectionStatusReport = self._reports_by_id[col_id]
        self.right_stack.setCurrentIndex(1)

        self.detail_name_lbl.setText(col.name)
        meta_parts: list[str] = [
            f"{len(col.packs)} pack(s)",
            f"{len(col.mods)} mod(s)",
        ]
        if col.tags:
            meta_parts.append("Tags: " + ", ".join(col.tags[:6]))
        self.detail_meta_lbl.setText(" • ".join(meta_parts))
        if col.author:
            current_user: Optional[UserProfile] = AuthManager.get().current_user
            local_avatar: Optional[str] = (
                (current_user.custom_avatar_path or current_user.avatar_url)
                if current_user is not None and current_user.username == col.author
                else None
            )
            author_gh: Optional[str] = get_github_for_creator(handle=col.author)
            avatar_source: Optional[str] = resolve_author_avatar_source(
                author_avatar_url=local_avatar,
                author_github=author_gh,
            )
            p: ThemePalette = get_active_palette()
            self.detail_avatar.set_border_color(p.accent)
            self.detail_avatar.set_avatar(avatar_source, initial=col.author[:1])
            self.detail_avatar.setToolTip(f"View creator profile for '{col.author}'")
            self.detail_author_lbl.setText(col.author.replace("&", "&&"))
            self.detail_author_lbl.setToolTip(f"View creator profile for '{col.author}'")
            self.detail_author_lbl.setStyleSheet(
                f"QPushButton {{ background: transparent; border: none; padding: 0px; "
                f"color: {p.text_base}; font-size: 12px; font-weight: bold; }}"
                f"QPushButton:hover {{ color: {p.link_btn_text}; text-decoration: underline; }}"
            )
            self.detail_by_lbl.show()
            self.detail_avatar.show()
            self.detail_author_lbl.show()
        else:
            self.detail_by_lbl.hide()
            self.detail_avatar.hide()
            self.detail_author_lbl.hide()

        if col.description:
            self.detail_desc_lbl.setText(col.description)
            self.detail_desc_lbl.show()
        else:
            self.detail_desc_lbl.hide()

        if report.is_exact_active:
            self.status_pill.setText("Active Profile")
            self.status_pill.setObjectName("PillVersion")
        elif report.is_all_enabled and not report.missing_ids:
            self.status_pill.setText("All Enabled")
            self.status_pill.setObjectName("PillVersion")
        elif report.missing_ids:
            self.status_pill.setText(
                f"{report.installed_count} Installed, {len(report.missing_ids)} Missing"
            )
            self.status_pill.setObjectName("PillVersionLegacy")
        else:
            self.status_pill.setText(f"{report.installed_count} Installed")
            self.status_pill.setObjectName("PillVersion")
        repolish(self.status_pill)

        if report.missing_ids:
            self.missing_lbl.setText(
                f"{len(report.missing_ids)} item(s) in this collection are not "
                "installed locally."
            )
            self.missing_frame.show()
        else:
            self.missing_frame.hide()
            self.install_status_lbl.hide()

        catalog_by_id: dict[str, CommunityModItem] = {
            item.id: item for item in self._browser_client._catalog_items
        }
        has_catalog: bool = bool(catalog_by_id)

        p: ThemePalette = get_active_palette()
        self.detail_items_list.clear()
        for entry in report.items:
            kind_lbl: str = "[Pack]" if entry.is_pack else "[Mod]"
            if not entry.installed:
                if entry.item_id in catalog_by_id:
                    cat_item = catalog_by_id[entry.item_id]
                    text: str = (
                        f"{kind_lbl} {cat_item.name}  —  "
                        f"Downloadable (v{cat_item.version})"
                    )
                    item = QListWidgetItem(text)
                    item.setIcon(
                        get_themed_icon(UiIcon.DOWNLOAD, size=14, color=p.link_btn_text)
                    )
                    item.setForeground(QColor(p.link_btn_text))
                elif has_catalog:
                    text = (
                        f"{kind_lbl} {entry.item_id}  —  "
                        "Unavailable Online (Local-Only)"
                    )
                    item = QListWidgetItem(text)
                    item.setIcon(
                        get_themed_icon(UiIcon.WARNING, size=14, color=p.danger_icon)
                    )
                    item.setForeground(QColor(p.danger_icon))
                else:
                    text = f"{kind_lbl} {entry.item_id}  —  Missing"
                    item = QListWidgetItem(text)
                    item.setIcon(
                        get_themed_icon(UiIcon.WARNING, size=14, color=p.warning_icon)
                    )
                    item.setForeground(QColor(p.warning_icon))
            elif entry.missing_dependency_error:
                text = f"{kind_lbl} {entry.display_name}  —  Missing Dep"
                item = QListWidgetItem(text)
                item.setIcon(
                    get_themed_icon(UiIcon.WARNING, size=14, color=p.danger_icon)
                )
                item.setToolTip(entry.missing_dependency_error)
            elif entry.enabled:
                text = f"{kind_lbl} {entry.display_name}  —  Enabled"
                item = QListWidgetItem(text)
                item.setIcon(
                    get_themed_icon(UiIcon.CHECK, size=14, color=p.success_icon)
                )
            else:
                text = f"{kind_lbl} {entry.display_name}  —  Disabled"
                item = QListWidgetItem(text)
                item.setIcon(
                    get_themed_icon(UiIcon.PENDING, size=14, color=p.helper_text)
                )
            self.detail_items_list.addItem(item)

        self.activate_btn.setEnabled(report.installed_count > 0)

    def _on_new_clicked(self) -> None:
        dlg = CollectionEditorDialog(
            self.mod_manager.mods_dir, self.collection_manager, parent=self
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            saved = self.collection_manager.save_collection(dlg.build_collection())
            self._refresh_collections(select_id=saved.id)
            AudioManager.get().play_ui_action(SystemSound.ACTION_CREATE)

    def _on_edit_clicked(self) -> None:
        col_id: Optional[str] = self._current_collection_id()
        if col_id is None or col_id not in self._collections_by_id:
            return
        dlg = CollectionEditorDialog(
            self.mod_manager.mods_dir,
            self.collection_manager,
            existing=self._collections_by_id[col_id],
            parent=self,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            saved = self.collection_manager.save_collection(dlg.build_collection())
            self._refresh_collections(select_id=saved.id)
            AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)

    def _on_snapshot_clicked(self) -> None:
        name, ok = QInputDialog.getText(
            self,
            "Snapshot Current Setup",
            "Collection name for your currently enabled mods and modpacks:",
            text="Current Setup",
        )
        cleaned: str = name.strip()
        if not ok or not cleaned:
            return
        col: ModCollection = self.collection_manager.create_from_current_enabled(
            self.mod_manager.mods_dir, cleaned
        )
        self._refresh_collections(select_id=col.id)
        AudioManager.get().play_ui_action(SystemSound.ACTION_CREATE)
        QMessageBox.information(
            self,
            "Collection Created",
            f"Saved '{col.name}' with {len(col.packs)} pack(s) and {len(col.mods)} mod(s).",
        )

    def _on_import_clicked(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Import Mod Collection",
            dir="",
            filter="JSON Files (*.json);;All Files (*.*)",
        )
        if not path:
            return
        ok, msg, imported = self.collection_manager.import_collection(Path(path))
        if not ok or imported is None:
            QMessageBox.critical(self, "Import Failed", msg)
            return
        self._refresh_collections(select_id=imported.id)
        AudioManager.get().play_ui_action(SystemSound.ACTION_CREATE)
        QMessageBox.information(self, "Import Successful", msg)

    def _on_export_clicked(self) -> None:
        col_id: Optional[str] = self._current_collection_id()
        if col_id is None or col_id not in self._collections_by_id:
            return
        col: ModCollection = self._collections_by_id[col_id]
        save_path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Mod Collection",
            dir=f"{col.id}.collection.json",
            filter="JSON Files (*.json);;All Files (*.*)",
        )
        if not save_path:
            return
        ok, msg = self.collection_manager.export_collection(col.id, Path(save_path))
        if ok:
            QMessageBox.information(self, "Export Successful", msg)
        else:
            QMessageBox.critical(self, "Export Failed", msg)

    def _on_duplicate_clicked(self) -> None:
        col_id: Optional[str] = self._current_collection_id()
        if col_id is None or col_id not in self._collections_by_id:
            return
        src: ModCollection = self._collections_by_id[col_id]
        new_name, ok = QInputDialog.getText(
            self,
            "Duplicate Collection",
            "Name for the duplicated collection:",
            text=f"{src.name} (Copy)",
        )
        if not ok or not new_name.strip():
            return
        cloned: Optional[ModCollection] = self.collection_manager.duplicate_collection(
            col_id, new_name.strip()
        )
        if cloned is not None:
            self._refresh_collections(select_id=cloned.id)
            AudioManager.get().play_ui_action(SystemSound.ACTION_CREATE)

    def _on_delete_clicked(self) -> None:
        col_id: Optional[str] = self._current_collection_id()
        if col_id is None or col_id not in self._collections_by_id:
            return
        col: ModCollection = self._collections_by_id[col_id]
        reply = QMessageBox.question(
            self,
            "Delete Collection",
            f"Delete collection '{col.name}'?\n\n"
            "This only removes the collection preset; "
            "your installed mods are not deleted.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        self.collection_manager.delete_collection(col_id)
        AudioManager.get().play_ui_action(SystemSound.ACTION_DELETE)
        self._refresh_collections()

    def _has_active_instances_for(
        self, pack_ids: tuple[str, ...], mod_ids: tuple[str, ...]
    ) -> bool:
        if self.main_menu is None:
            return False
        em: EntityManager = self.main_menu.manager
        pack_set: set[str] = set(pack_ids)
        mod_set: set[str] = set(mod_ids)
        for group in (em.active_entities, em.active_items, em.active_structures):
            for obj in group:
                mm: Optional[ModManager] = obj.mod_manager
                if mm is None:
                    continue
                cur_id: str = mm.current_mod_folder or ""
                if cur_id in mod_set:
                    return True
                if any(cur_id.startswith(f"{pid}:") for pid in pack_set):
                    return True
        return False

    def _on_activate_clicked(self) -> None:
        col_id: Optional[str] = self._current_collection_id()
        if col_id is None or col_id not in self._collections_by_id:
            return
        col: ModCollection = self._collections_by_id[col_id]
        raw_mode: str = str(
            self.mode_combo.currentData() or
            CollectionApplyMode.SWITCH.value
        )
        mode = CollectionApplyMode(raw_mode)

        result = self.collection_manager.apply_collection(
            col, self.mod_manager.mods_dir, mode=mode
        )
        self._refresh_collections(select_id=col.id)
        self.collections_applied.emit()

        prompt_restart: bool = result.needs_restart or self._has_active_instances_for(
            result.disabled_packs, result.disabled_mods
        )
        if not prompt_restart:
            QMessageBox.information(self, "Collection Activated", result.message)
            return

        msg_box = QMessageBox(self)
        msg_box.setWindowTitle("Restart Required")
        msg_box.setIcon(QMessageBox.Icon.Information)
        msg_box.setText(
            f"{result.message}\n\n"
            "Restart PyToNingans now to cleanly load or unload scripts and active instances?"
        )
        restart_btn = msg_box.addButton(
            "Restart Now", QMessageBox.ButtonRole.AcceptRole
        )
        msg_box.addButton("Later", QMessageBox.ButtonRole.RejectRole)
        msg_box.exec()
        if msg_box.clickedButton() == restart_btn:
            self.accept()
            restart_application()
