"""Dialog for managing, switching, sharing, and installing Mod Collections."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Literal, Optional

from PySide6.QtCore import Qt, Signal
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
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from ...core.mod_manager import (
    CollectionApplyMode,
    CollectionStatusReport,
    ModCollection,
    ModCollectionManager,
    invalidate_mod_list_cache,
    parse_dependency_spec,
)
from ...core.roles import get_github_for_creator
from ...utils import AvatarLabel, get_main_icon, restart_application, track_worker
from ..mod_browser.async_workers import (
    BatchModInstallWorker,
    CatalogSyncWorker,
    CollectionPublishWorker,
)
from ..mod_browser.auth import AuthManager
from ..mod_browser.client import ModBrowserClient
from ..mod_browser.components.auth_dialog import AuthDialog
from ..mod_browser.models import resolve_author_avatar_source
from ..mod_editor.components import CustomSizeGrip
from ..theme import (
    IconLabel,
    UiIcon,
    apply_button_icon,
    get_active_palette,
    get_themed_icon,
    repolish,
)
from ..title_bar import CustomTitleBar
from .community_tab import CommunityCollectionsTab
from .editor_dialog import CollectionEditorDialog

if TYPE_CHECKING:
    from PySide6.QtGui import QResizeEvent
    from PySide6.QtWidgets import QAbstractButton
    from ...core.mod_manager import ModManager
    from ..main_menu import MainMenu
    from ..mod_browser import CommunityModItem
    from ..mod_browser.auth import UserProfile
    from ..theme import ThemePalette

_ROLE_COL_ID: int = int(Qt.ItemDataRole.UserRole)

# TODO: Refactor ModCollectionsDialog to be more modular!
class ModCollectionsDialog(QDialog):
    """Curated mod & modpack collections manager with Switch/Additive activation."""

    collections_applied = Signal()

    def __init__(
        self,
        mod_manager: ModManager,
        *,
        main_menu: Optional[MainMenu] = None,
        collection_manager: Optional[ModCollectionManager] = None,
        initial_tab: int = 0,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Mod Collections")
        self.setWindowIcon(get_main_icon())
        self.mod_manager: ModManager = mod_manager
        self.main_menu: Optional[MainMenu] = main_menu
        self.collection_manager: ModCollectionManager = (
            collection_manager or ModCollectionManager()
        )
        self._browser_client: ModBrowserClient = ModBrowserClient(
            self.mod_manager.mods_dir
        )
        self._active_worker: Optional[
            CatalogSyncWorker | BatchModInstallWorker | CollectionPublishWorker
        ] = None
        self._collections_by_id: dict[str, ModCollection] = {}
        self._reports_by_id: dict[str, CollectionStatusReport] = {}

        self._setup_ui()
        self._refresh_collections()
        if initial_tab == 1:
            self.tabs.setCurrentIndex(1)
            self.community_tab.maybe_initial_sync()

    def _setup_ui(self) -> None:
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setMinimumSize(860, 540)
        self.resize(940, 610)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.title_bar = CustomTitleBar(self, "Mod Collections")
        root.addWidget(self.title_bar)

        self.tabs = QTabWidget(self)
        self.tabs.currentChanged.connect(self._on_tab_changed)

        local_page = QWidget(self)
        content_layout = QHBoxLayout(local_page)
        content_layout.setContentsMargins(12, 12, 12, 12)
        content_layout.setSpacing(14)

        # Left column: Saved collections + create/snapshot/import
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

        # Right column: stacked empty state vs detail view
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

        detail_page = self._build_detail_page()
        self.right_stack.addWidget(detail_page)
        content_layout.addWidget(self.right_stack, stretch=1)

        self.tabs.addTab(local_page, "My Collections")
        self.community_tab = CommunityCollectionsTab(
            self.mod_manager,
            self.collection_manager,
            self._browser_client,
            parent=self,
        )
        self.community_tab.collection_saved.connect(self._on_community_collection_saved)
        self.tabs.addTab(self.community_tab, "Community Collections")

        root.addWidget(self.tabs, stretch=1)

        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)

    def _on_tab_changed(self, index: int) -> None:
        if index == 1:
            self.community_tab.refresh_from_cache()
            self.community_tab.maybe_initial_sync()

    def _on_community_collection_saved(
        self, local_col_id: str, install_missing: bool, was_already_saved: bool
    ) -> None:
        self.tabs.setCurrentIndex(0)
        self._refresh_collections(select_id=local_col_id)
        if install_missing:
            self._on_install_missing_clicked()
        elif not was_already_saved:
            QMessageBox.information(
                self,
                "Collection Saved",
                "Saved the community collection to 'My Collections'.",
            )

    def _build_detail_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        # Header summary card
        card = QFrame(page)
        card.setObjectName("ActionRow")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(12, 10, 12, 10)
        card_layout.setSpacing(5)

        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        self.detail_name_lbl = QLabel("")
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
        self.detail_avatar = AvatarLabel(size=22, parent=card, border_width=1)
        self.detail_avatar.hide()
        meta_row.addWidget(self.detail_avatar)
        self.detail_author_lbl = QLabel("", card)
        self.detail_author_lbl.setStyleSheet("font-size: 12px; font-weight: bold;")
        self.detail_author_lbl.hide()
        meta_row.addWidget(self.detail_author_lbl)
        meta_row.addStretch()
        card_layout.addLayout(meta_row)

        self.detail_desc_lbl = QLabel("")
        self.detail_desc_lbl.setWordWrap(True)
        card_layout.addWidget(self.detail_desc_lbl)
        layout.addWidget(card)

        # Missing mods alert banner
        self.missing_frame = QFrame(page)
        self.missing_frame.setObjectName("ActionRow")
        missing_layout = QVBoxLayout(self.missing_frame)
        missing_layout.setContentsMargins(10, 8, 10, 8)
        missing_layout.setSpacing(6)

        missing_top = QHBoxLayout()
        missing_top.setSpacing(8)
        self.missing_lbl = IconLabel(
            "", icon_name=UiIcon.WARNING, icon_size=14, icon_color="#fbbf24"
        )
        self.missing_lbl.setWordWrap(True)
        self.missing_lbl.set_text_style("color: #fbbf24;")
        missing_top.addWidget(self.missing_lbl, stretch=1)

        self.install_missing_btn = QPushButton("Install Missing from Browser")
        apply_button_icon(self.install_missing_btn, UiIcon.DOWNLOAD, size=13)
        self.install_missing_btn.clicked.connect(self._on_install_missing_clicked)
        missing_top.addWidget(self.install_missing_btn)
        missing_layout.addLayout(missing_top)

        self.install_status_lbl = QLabel("")
        self.install_status_lbl.setObjectName("HelperText")
        self.install_status_lbl.setWordWrap(True)
        self.install_status_lbl.hide()
        missing_layout.addWidget(self.install_status_lbl)

        self.missing_frame.hide()
        layout.addWidget(self.missing_frame)

        # Included items list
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

        # Activation controls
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

        # Management buttons
        mgmt_row = QHBoxLayout()
        mgmt_row.setSpacing(8)
        self.edit_btn = QPushButton("Edit")
        self.edit_btn.clicked.connect(self._on_edit_clicked)
        self.export_btn = QPushButton("Export (.json)")
        self.export_btn.clicked.connect(self._on_export_clicked)
        self.dup_btn = QPushButton("Duplicate")
        self.dup_btn.clicked.connect(self._on_duplicate_clicked)
        self.publish_btn = QPushButton("Publish")
        self.publish_btn.setToolTip("Publish or update this collection in Community Collections")
        apply_button_icon(self.publish_btn, UiIcon.CLOUD, size=13)
        self.publish_btn.clicked.connect(self._on_publish_clicked)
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

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )

    def _current_collection_id(self) -> Optional[str]:
        item: QListWidgetItem = self.collections_list.currentItem()
        if item is None:
            return None
        val = item.data(_ROLE_COL_ID)
        return str(val) if val else None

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
            item.setData(_ROLE_COL_ID, col.id)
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
            self.detail_author_lbl.setText(col.author)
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
                        get_themed_icon(UiIcon.DOWNLOAD, size=14, color="#89b4fa")
                    )
                    item.setForeground(QColor("#89b4fa"))
                elif has_catalog:
                    text = (
                        f"{kind_lbl} {entry.item_id}  —  "
                        "Unavailable Online (Local-Only)"
                    )
                    item = QListWidgetItem(text)
                    item.setIcon(
                        get_themed_icon(UiIcon.WARNING, size=14, color="#f87171")
                    )
                    item.setForeground(QColor("#f87171"))
                else:
                    text = f"{kind_lbl} {entry.item_id}  —  Missing"
                    item = QListWidgetItem(text)
                    item.setIcon(
                        get_themed_icon(UiIcon.WARNING, size=14, color="#fbbf24")
                    )
                    item.setForeground(QColor("#fbbf24"))
            elif entry.missing_dependency_error:
                text = f"{kind_lbl} {entry.display_name}  —  Missing Dep"
                item = QListWidgetItem(text)
                item.setIcon(get_themed_icon(UiIcon.WARNING, size=14, color="#f87171"))
                item.setToolTip(entry.missing_dependency_error)
            elif entry.enabled:
                text = f"{kind_lbl} {entry.display_name}  —  Enabled"
                item = QListWidgetItem(text)
                item.setIcon(get_themed_icon(UiIcon.CHECK, size=14, color="#22c55e"))
            else:
                text = f"{kind_lbl} {entry.display_name}  —  Disabled"
                item = QListWidgetItem(text)
                item.setIcon(get_themed_icon(UiIcon.PENDING, size=14, color="#9ca3af"))
            self.detail_items_list.addItem(item)

        self.activate_btn.setEnabled(report.installed_count > 0)

    def _on_new_clicked(self) -> None:
        dlg = CollectionEditorDialog(
            self.mod_manager.mods_dir, self.collection_manager, parent=self
        )
        if dlg.exec() == QDialog.DialogCode.Accepted:
            saved = self.collection_manager.save_collection(dlg.build_collection())
            self._refresh_collections(select_id=saved.id)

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

    def _on_delete_clicked(self) -> None:
        col_id: Optional[str] = self._current_collection_id()
        if col_id is None or col_id not in self._collections_by_id:
            return
        col: ModCollection = self._collections_by_id[col_id]
        reply = QMessageBox.question(
            self,
            "Delete Collection",
            f"Delete collection '{col.name}'?\n\n"
            "This only removes the collection preset; your installed mods are not deleted.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        self.collection_manager.delete_collection(col_id)
        self._refresh_collections()

    def _has_active_instances_for(
        self, pack_ids: tuple[str, ...], mod_ids: tuple[str, ...]
    ) -> bool:
        if self.main_menu is None:
            return False
        em = self.main_menu.manager
        pack_set: set[str] = set(pack_ids)
        mod_set: set[str] = set(mod_ids)
        for group in (em.active_entities, em.active_items, em.active_structures):
            for obj in group:
                mm = obj.mod_manager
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

    def _set_install_busy(self, busy: bool, status_text: str = "") -> None:
        self.install_missing_btn.setEnabled(not busy)
        self.activate_btn.setEnabled(not busy)
        if status_text:
            self.install_status_lbl.setText(status_text)
            self.install_status_lbl.show()
        elif not busy:
            self.install_status_lbl.hide()

    def _on_publish_clicked(self) -> None:
        col_id = self._current_collection_id()
        if not col_id or col_id not in self._collections_by_id:
            return
        col = self._collections_by_id[col_id]
        if not col.packs and not col.mods:
            QMessageBox.warning(
                self,
                "Empty Collection",
                "Add at least one modpack or mod before publishing a collection.",
            )
            return

        if not self._browser_client.cloud.is_configured:
            QMessageBox.warning(
                self,
                "Cloud Not Configured",
                "Supabase Cloud is not configured. Connect to cloud in Mod Browser first.",
            )
            return

        auth = AuthManager.get()
        user: Optional[UserProfile] = auth.current_user
        if user is None or not user.id or user.id.startswith("local_"):
            auth_dlg = AuthDialog(self)
            if auth_dlg.exec() != QDialog.DialogCode.Accepted:
                return
            user = auth.current_user
            if user is None or not user.id or user.id.startswith("local_"):
                return

        if not self._browser_client._catalog_items and self._browser_client.cloud.is_configured:
            self.publish_btn.setEnabled(False)
            worker = CatalogSyncWorker(self._browser_client)
            worker.sync_completed.connect(
                lambda _ok, _msg, _cnt, target_col=col: self._on_catalog_synced_for_publish(
                    target_col
                )
            )
            self._active_worker = worker
            track_worker(worker)
            worker.start()
            return

        self._continue_publish_after_catalog_check(col)

    def _on_catalog_synced_for_publish(self, col: ModCollection) -> None:
        if not isValid(self):
            return
        self.publish_btn.setEnabled(True)
        self._active_worker = None
        self._continue_publish_after_catalog_check(col)

    def _continue_publish_after_catalog_check(self, col: ModCollection) -> None:
        catalog_ids: set[str] = {item.id for item in self._browser_client._catalog_items}
        target_col: ModCollection = col

        if catalog_ids:
            published_packs: list[str] = [p for p in col.packs if p in catalog_ids]
            published_mods: list[str] = [m for m in col.mods if m in catalog_ids]
            local_only: list[str] = [
                item_id for item_id in (col.packs + col.mods)
                if item_id not in catalog_ids
            ]

            if not published_packs and not published_mods:
                QMessageBox.warning(
                    self,
                    "No Published Items in Collection",
                    f"None of the mods or modpacks in '{col.name}' are published in the "
                    "Community Mod Browser yet, so other users would not be able to "
                    "download them.\n\nPublish at least one mod or modpack first.",
                )
                return

            if local_only:
                msg_box = QMessageBox(self)
                msg_box.setWindowTitle("Local-Only Items Detected")
                msg_box.setIcon(QMessageBox.Icon.Warning)
                preview = "\n• ".join(local_only[:8])
                if len(local_only) > 8:
                    preview += "\n• ..."
                msg_box.setText(
                    f"{len(local_only)} item(s) in '{col.name}' are not published in the "
                    f"Community Mod Browser:\n• {preview}\n\n"
                    "Other users can only auto-download published items."
                )
                pub_only_btn = msg_box.addButton(
                    "Publish Published Items Only", QMessageBox.ButtonRole.AcceptRole
                )
                all_btn = msg_box.addButton(
                    "Publish All Anyway", QMessageBox.ButtonRole.ActionRole
                )
                msg_box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
                msg_box.exec()
                clicked: QAbstractButton = msg_box.clickedButton()
                if clicked == pub_only_btn:
                    target_col = ModCollection(
                        id=col.id,
                        name=col.name,
                        description=col.description,
                        author=col.author,
                        tags=list(col.tags),
                        packs=published_packs,
                        mods=published_mods,
                        created_at=col.created_at,
                    )
                elif clicked != all_btn:
                    return

        self.publish_btn.setEnabled(False)
        worker = CollectionPublishWorker(
            self._browser_client, "publish", collection=target_col
        )
        worker.completed.connect(self._on_publish_completed)
        self._active_worker = worker
        track_worker(worker)
        worker.start()

    def _on_publish_completed(
        self, ok: bool, msg: str, _item: object
    ) -> None:
        if not isValid(self):
            return
        self.publish_btn.setEnabled(True)
        self._active_worker = None
        if ok:
            self.community_tab.refresh_from_cache()
            QMessageBox.information(self, "Collection Published", msg)
        else:
            QMessageBox.warning(self, "Publish Failed", msg)

    def _on_install_missing_clicked(self) -> None:
        col_id: Optional[str] = self._current_collection_id()
        if col_id is None or col_id not in self._reports_by_id:
            return
        missing_ids: tuple[str, ...] = self._reports_by_id[col_id].missing_ids
        if not missing_ids:
            return

        client: ModBrowserClient = self._browser_client

        catalog_ids: set[str] = {item.id for item in client._catalog_items}
        needs_sync: bool = (
            any(mid not in catalog_ids for mid in missing_ids)
            and client.cloud.is_configured
        )
        if needs_sync:
            self._set_install_busy(True, "Syncing community catalog...")
            worker = CatalogSyncWorker(client)
            worker.sync_completed.connect(
                lambda ok, msg, _cnt, mids=missing_ids: self._on_catalog_synced_for_install(
                    ok, msg, mids
                )
            )
            self._active_worker = worker
            track_worker(worker)
            worker.start()
            return

        self._launch_missing_installs(missing_ids)

    def _on_catalog_synced_for_install(
        self, ok: bool, msg: str, missing_ids: tuple[str, ...]
    ) -> None:
        if not isValid(self):
            return
        if not ok:
            self._set_install_busy(False, f"Catalog sync failed: {msg}")
        self._launch_missing_installs(missing_ids)

    def _launch_missing_installs(self, missing_ids: tuple[str, ...]) -> None:
        client: ModBrowserClient = self._browser_client
        catalog_by_id: dict[str, CommunityModItem] = {
            item.id: item for item in client._catalog_items
        }
        client.sync_installed_status(list(catalog_by_id.values()))

        # Resolve missing IDs + their required dependencies from catalog (deps first)
        ordered_items: list[CommunityModItem] = []
        visited: set[str] = set()
        not_found: list[str] = []
        missing_set: set[str] = set(missing_ids)

        def _collect(mid: str) -> None:
            if mid in visited:
                return
            visited.add(mid)
            item: Optional[CommunityModItem] = catalog_by_id.get(mid)
            if item is None:
                if mid in missing_set:
                    not_found.append(mid)
                return
            if item.is_installed:
                return
            for raw_req in item.dependencies:
                spec = parse_dependency_spec(raw_req, is_optional=False)
                if spec.is_valid and spec.mod_id:
                    _collect(spec.mod_id)
            ordered_items.append(item)

        for req_id in missing_ids:
            _collect(req_id)

        if not ordered_items:
            self._set_install_busy(False)
            missing_txt: str = ", ".join(not_found or missing_ids)
            QMessageBox.information(
                self,
                "Not Found in Browser",
                f"None of the missing items could be found in the community catalog:\n\n"
                f"{missing_txt}",
            )
            return

        if not_found:
            reply: QMessageBox.StandardButton = QMessageBox.question(
                self,
                "Install Available Missing Items",
                f"Found {len(ordered_items)} downloadable item(s) in the catalog.\n"
                f"Not found in catalog ({len(not_found)}): {', '.join(not_found)}\n\n"
                "Install the available items now?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                self._set_install_busy(False)
                return

        queue: list[tuple[CommunityModItem, Literal["install", "update", "uninstall"]]]
        queue = [
            (item, "install") for item in ordered_items
        ]
        self._set_install_busy(True, f"Downloading {len(queue)} item(s)...")
        batch_worker = BatchModInstallWorker(client, queue)
        batch_worker.progress_changed.connect(self._on_batch_progress)
        batch_worker.batch_completed.connect(self._on_batch_completed)
        self._active_worker = batch_worker
        track_worker(batch_worker)
        batch_worker.start()

    def _on_batch_progress(self, _cur: int, _total: int, text: str) -> None:
        if not isValid(self):
            return
        self.install_status_lbl.setText(text)
        self.install_status_lbl.show()

    def _on_batch_completed(
        self, all_ok: bool, summary: str, _results: object
    ) -> None:
        if not isValid(self):
            return
        self._set_install_busy(False)
        invalidate_mod_list_cache(self.mod_manager.mods_dir)
        self._refresh_collections()
        self.collections_applied.emit()
        if all_ok:
            QMessageBox.information(self, "Install Complete", summary)
        else:
            QMessageBox.warning(self, "Install Completed with Errors", summary)
