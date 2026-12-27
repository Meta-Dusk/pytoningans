"""Community Collections browser tab for ModCollectionsDialog."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from ...core.mod_manager import (
    IGNORED_MOD_FOLDERS,
    ModCollectionManager,
    get_available_packs,
    get_detailed_mod_list,
)
from ...utils import track_worker
from ..mod_browser.async_workers import CollectionPublishWorker, CollectionsSyncWorker
from ..mod_browser.auth import AuthManager
from ..theme import IconLabel, UiIcon, apply_button_icon, get_themed_icon, repolish

if TYPE_CHECKING:
    from ...core.mod_manager import ModManager, ModEntryInfo, ModPack, ModCollection
    from ..mod_browser.auth import UserProfile
    from ..mod_browser.client import ModBrowserClient
    from ..mod_browser.models import CommunityCollectionItem

_ROLE_COL_ID: int = int(Qt.ItemDataRole.UserRole)


class CommunityCollectionsTab(QWidget):
    """Browse, filter, save, install missing items, and unpublish community collections."""

    collection_saved = Signal(str, bool)
    """Emits `(local_collection_id, install_missing_after)`."""

    def __init__(
        self,
        mod_manager: ModManager,
        collection_manager: ModCollectionManager,
        browser_client: ModBrowserClient,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.mod_manager: ModManager = mod_manager
        self.collection_manager: ModCollectionManager = collection_manager
        self.browser_client: ModBrowserClient = browser_client
        self._items_by_id: dict[str, CommunityCollectionItem] = {}
        self._active_worker: Optional[CollectionsSyncWorker | CollectionPublishWorker] = None
        self._has_synced_once: bool = False
        self._setup_ui()
        self._render_list()

    def _setup_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        # Top search / sync bar
        top_bar = QHBoxLayout()
        top_bar.setSpacing(8)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search community collections...")
        self.search_edit.textChanged.connect(lambda _t: self._render_list())
        top_bar.addWidget(self.search_edit, stretch=1)

        self.refresh_btn = QPushButton("Refresh")
        apply_button_icon(self.refresh_btn, UiIcon.REFRESH, size=13)
        self.refresh_btn.clicked.connect(self.sync_from_cloud)
        top_bar.addWidget(self.refresh_btn)
        root.addLayout(top_bar)

        self.status_lbl = QLabel("")
        self.status_lbl.setObjectName("HelperText")
        self.status_lbl.setWordWrap(True)
        self.status_lbl.hide()
        root.addWidget(self.status_lbl)

        # Main split view
        body = QHBoxLayout()
        body.setSpacing(14)

        self.collections_list = QListWidget()
        self.collections_list.setFixedWidth(265)
        self.collections_list.currentItemChanged.connect(
            lambda _cur, _prev: self._update_detail_panel()
        )
        body.addWidget(self.collections_list)

        self.right_stack = QStackedWidget()

        empty_page = QWidget()
        empty_layout = QVBoxLayout(empty_page)
        empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_title = QLabel("No Community Collections")
        empty_title.setObjectName("SectionHeader")
        empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_hint = QLabel(
            "Connect to Supabase Cloud and click Refresh to browse shared collections, "
            "or publish one of your own from the 'My Collections' tab."
        )
        empty_hint.setObjectName("HelperText")
        empty_hint.setWordWrap(True)
        empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_hint.setMaximumWidth(380)
        empty_layout.addWidget(empty_title)
        empty_layout.addWidget(empty_hint)
        self.right_stack.addWidget(empty_page)

        self.right_stack.addWidget(self._build_detail_page())
        body.addWidget(self.right_stack, stretch=1)
        root.addLayout(body, stretch=1)

    def _build_detail_page(self) -> QWidget:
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
        self.detail_name_lbl.setStyleSheet("font-size: 15px; font-weight: bold;")
        self.detail_name_lbl.setWordWrap(True)
        title_row.addWidget(self.detail_name_lbl, stretch=1)

        self.status_pill = QLabel("")
        self.status_pill.setObjectName("PillVersion")
        title_row.addWidget(self.status_pill)
        card_layout.addLayout(title_row)

        author_row = QHBoxLayout()
        author_row.setSpacing(6)
        self.detail_meta_lbl = QLabel("")
        self.detail_meta_lbl.setObjectName("HelperText")
        self.detail_meta_lbl.setWordWrap(True)
        author_row.addWidget(self.detail_meta_lbl)

        self.dev_badge = IconLabel(
            "Developer",
            icon_name=UiIcon.STAR,
            icon_size=10,
            icon_color="#cba6f7",
            spacing=4,
        )
        self.dev_badge.setStyleSheet(
            "IconLabel { background-color: rgba(203, 166, 247, 0.25); "
            "border: 1px solid #cba6f7; border-radius: 3px; padding: 1px 5px; }"
        )
        self.dev_badge.set_text_style(
            "color: #cba6f7; font-size: 10px; font-weight: bold;"
        )
        self.dev_badge.hide()
        author_row.addWidget(self.dev_badge)
        author_row.addStretch()
        card_layout.addLayout(author_row)

        self.detail_desc_lbl = QLabel("")
        self.detail_desc_lbl.setWordWrap(True)
        card_layout.addWidget(self.detail_desc_lbl)
        layout.addWidget(card)

        items_header = QLabel("Included Modpacks and Mods:")
        items_header.setObjectName("SectionHeader")
        layout.addWidget(items_header)

        self.detail_items_list = QListWidget()
        self.detail_items_list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        layout.addWidget(self.detail_items_list, stretch=1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.save_btn = QPushButton("Save to My Collections")
        apply_button_icon(self.save_btn, UiIcon.DOWNLOAD, size=13)
        self.save_btn.clicked.connect(lambda: self._save_selected(install_missing=False))
        btn_row.addWidget(self.save_btn)

        self.save_install_btn = QPushButton("Save and Install Missing")
        self.save_install_btn.setObjectName("PrimaryBtn")
        apply_button_icon(self.save_install_btn, UiIcon.CLOUD, size=13)
        self.save_install_btn.clicked.connect(
            lambda: self._save_selected(install_missing=True)
        )
        btn_row.addWidget(self.save_install_btn)

        btn_row.addStretch()
        self.unpub_btn = QPushButton("Unpublish")
        self.unpub_btn.setObjectName("DangerBtn")
        apply_button_icon(self.unpub_btn, UiIcon.TRASH, size=13, color="#f87171")
        self.unpub_btn.clicked.connect(self._on_unpublish_clicked)
        self.unpub_btn.hide()
        btn_row.addWidget(self.unpub_btn)
        layout.addLayout(btn_row)

        return page

    def maybe_initial_sync(self) -> None:
        """Runs an initial background sync the first time this tab is viewed."""
        if self._has_synced_once:
            return
        self._has_synced_once = True
        if self.browser_client.cloud.is_configured:
            self.sync_from_cloud()
        else:
            self._set_status("Cloud sync is not configured (showing cached collections).")

    def _set_status(self, text: str) -> None:
        if not text:
            self.status_lbl.hide()
            return
        self.status_lbl.setText(text)
        self.status_lbl.show()

    def sync_from_cloud(self) -> None:
        """Fetches the latest community collections list on a background worker."""
        if not self.browser_client.cloud.is_configured:
            self._set_status("Cloud sync is not configured (Running in Offline Mode).")
            return
        if self._active_worker is not None:
            return
        self.refresh_btn.setEnabled(False)
        self._set_status("Syncing community collections...")
        worker = CollectionsSyncWorker(self.browser_client)
        worker.sync_completed.connect(self._on_sync_completed)
        worker.finished.connect(self._on_worker_finished)
        self._active_worker = worker
        track_worker(worker)
        worker.start()

    def _on_sync_completed(self, ok: bool, msg: str, _count: int) -> None:
        if not isValid(self):
            return
        self.refresh_btn.setEnabled(True)
        self._set_status(msg if ok else f"Sync failed: {msg}")
        self._render_list()

    def _on_worker_finished(self) -> None:
        if isValid(self):
            self._active_worker = None
            self.refresh_btn.setEnabled(True)

    def refresh_from_cache(self, *, select_id: Optional[str] = None) -> None:
        """Re-renders the list directly from the client's in-memory cache."""
        self._render_list(select_id=select_id)

    def _current_item_id(self) -> Optional[str]:
        item: QListWidgetItem = self.collections_list.currentItem()
        if item is None:
            return None
        val = item.data(_ROLE_COL_ID)
        return str(val) if val else None

    def _render_list(self, *, select_id: Optional[str] = None) -> None:
        target_id: Optional[str] = select_id or self._current_item_id()
        query: str = self.search_edit.text().strip()
        items: list[CommunityCollectionItem] = (
            self.browser_client.get_community_collections(query)
        )
        self._items_by_id = {c.id: c for c in items}

        self.collections_list.blockSignals(True)
        self.collections_list.clear()
        sel_row: int = -1
        for idx, col in enumerate(items):
            sub: str = f"by {col.author} • {col.total_items} item(s) • {col.downloads} dl"
            lw_item = QListWidgetItem(f"{col.name}\n  {sub}")
            lw_item.setData(_ROLE_COL_ID, col.id)
            lw_item.setIcon(get_themed_icon(UiIcon.FLAT_LIST, size=14))
            self.collections_list.addItem(lw_item)
            if target_id and col.id == target_id:
                sel_row = idx

        if sel_row >= 0:
            self.collections_list.setCurrentRow(sel_row)
        elif self.collections_list.count() > 0:
            self.collections_list.setCurrentRow(0)
        self.collections_list.blockSignals(False)
        self._update_detail_panel()

    def _can_unpublish(self, col: CommunityCollectionItem) -> bool:
        user: Optional[UserProfile] = AuthManager.get().current_user
        if user is None or not user.id or user.id.startswith("local_"):
            return False
        return col.author_id == user.id or user.is_developer

    def _update_detail_panel(self) -> None:
        col_id: Optional[str] = self._current_item_id()
        if not col_id or col_id not in self._items_by_id:
            self.right_stack.setCurrentIndex(0)
            return

        col: CommunityCollectionItem = self._items_by_id[col_id]
        self.right_stack.setCurrentIndex(1)

        installed_packs: dict[str, ModPack] = get_available_packs(
            self.mod_manager.mods_dir, IGNORED_MOD_FOLDERS, include_disabled=True
        )
        installed_entries: dict[str, ModEntryInfo] = {
            e.mod_id: e
            for e in get_detailed_mod_list(
                self.mod_manager.mods_dir, IGNORED_MOD_FOLDERS, include_disabled=True
            )
        }

        self.detail_name_lbl.setText(col.name)
        meta_parts: list[str] = [
            f"by {col.author}",
            f"{len(col.packs)} pack(s)",
            f"{len(col.mods)} mod(s)",
            f"{col.downloads} download(s)",
        ]
        if col.tags:
            meta_parts.append("Tags: " + ", ".join(col.tags[:6]))
        self.detail_meta_lbl.setText(" • ".join(meta_parts))
        self.dev_badge.setVisible(col.is_developer)

        if col.description:
            self.detail_desc_lbl.setText(col.description)
            self.detail_desc_lbl.show()
        else:
            self.detail_desc_lbl.hide()

        self.detail_items_list.clear()
        missing_count: int = 0
        installed_count: int = 0

        for pid in col.packs:
            pack: Optional[ModPack] = installed_packs.get(pid)
            if pack is not None:
                installed_count += 1
                row = QListWidgetItem(f"[Pack] {pack.name}  —  Installed")
                row.setIcon(get_themed_icon(UiIcon.CHECK, size=14, color="#22c55e"))
            else:
                missing_count += 1
                row = QListWidgetItem(f"[Pack] {pid}  —  Missing")
                row.setIcon(get_themed_icon(UiIcon.WARNING, size=14, color="#fbbf24"))
                row.setForeground(QColor("#fbbf24"))
            self.detail_items_list.addItem(row)

        for mid in col.mods:
            entry: Optional[ModEntryInfo] = installed_entries.get(mid)
            if entry is not None:
                installed_count += 1
                row = QListWidgetItem(f"[Mod] {entry.display_name}  —  Installed")
                row.setIcon(get_themed_icon(UiIcon.CHECK, size=14, color="#22c55e"))
            else:
                missing_count += 1
                row = QListWidgetItem(f"[Mod] {mid}  —  Missing")
                row.setIcon(get_themed_icon(UiIcon.WARNING, size=14, color="#fbbf24"))
                row.setForeground(QColor("#fbbf24"))
            self.detail_items_list.addItem(row)

        if missing_count == 0 and installed_count > 0:
            self.status_pill.setText("All Installed")
            self.status_pill.setObjectName("PillVersion")
        elif missing_count > 0:
            self.status_pill.setText(f"{installed_count} Installed, {missing_count} Missing")
            self.status_pill.setObjectName("PillVersionLegacy")
        else:
            self.status_pill.setText("Empty")
            self.status_pill.setObjectName("PillVersion")
        repolish(self.status_pill)

        self.save_install_btn.setVisible(missing_count > 0)
        self.unpub_btn.setVisible(self._can_unpublish(col))

    def _save_selected(self, *, install_missing: bool) -> None:
        col_id: Optional[str] = self._current_item_id()
        if not col_id or col_id not in self._items_by_id:
            return
        col: CommunityCollectionItem = self._items_by_id[col_id]
        local: ModCollection = col.to_local_collection()
        existing: Optional[ModCollection] = (
            self.collection_manager.get_collection(local.id)
        )
        if existing is not None:
            local.id = self.collection_manager.make_unique_id(local.name)
        saved: ModCollection = self.collection_manager.save_collection(local)

        # Best-effort download counter bump
        col.downloads += 1
        self.browser_client.cloud.increment_collection_downloads(col.id, col.downloads)
        self.browser_client._save_collections_cache()
        self._render_list(select_id=col.id)
        self.collection_saved.emit(saved.id, install_missing)

    def _on_unpublish_clicked(self) -> None:
        col_id: Optional[str] = self._current_item_id()
        if not col_id or col_id not in self._items_by_id:
            return
        col = self._items_by_id[col_id]
        reply: QMessageBox.StandardButton = QMessageBox.question(
            self,
            "Unpublish Collection",
            f"Remove '{col.name}' from the Community Collections catalog?\n\n"
            "Local saved copies are not affected.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        self.unpub_btn.setEnabled(False)
        worker = CollectionPublishWorker(
            self.browser_client, "unpublish", collection_id=col.id
        )
        worker.completed.connect(self._on_unpublish_completed)
        worker.finished.connect(self._on_worker_finished)
        self._active_worker = worker
        track_worker(worker)
        worker.start()

    def _on_unpublish_completed(
        self, ok: bool, msg: str, _item: object
    ) -> None:
        if not isValid(self):
            return
        self.unpub_btn.setEnabled(True)
        if ok:
            self._render_list()
            QMessageBox.information(self, "Unpublished", msg)
        else:
            QMessageBox.warning(self, "Unpublish Failed", msg)
