"""Community Collections browser tab for ModCollectionsDialog."""
from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Optional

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
    QSizePolicy,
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
from ...utils import AvatarLabel, run_fire_and_forget, track_worker
from ..mod_browser.async_workers import CollectionPublishWorker, CollectionsSyncWorker
from ..mod_browser.auth import AuthManager
from ..mod_browser.components.creator_profile_dialog import (
    CreatorProfileDialog,
    build_creator_info_from_collection,
)
from ..theme import (
    IconLabel,
    UiIcon,
    apply_button_icon,
    get_active_palette,
    get_themed_icon,
    repolish,
)

if TYPE_CHECKING:
    from ...core.mod_manager import ModManager, ModEntryInfo, ModPack, ModCollection
    from ..mod_browser.auth import UserProfile
    from ..mod_browser.client import ModBrowserClient
    from ..mod_browser.models import CommunityCollectionItem, CommunityModItem
    from ..theme.tokens import ThemePalette

_ROLE_COL_ID: int = int(Qt.ItemDataRole.UserRole)
type _LocalSyncState = Literal["not_saved", "up_to_date", "outdated"]


class CommunityCollectionsTab(QWidget):
    """Browse, filter, save, install missing items, and unpublish community collections."""

    collection_saved = Signal(str, bool, bool)
    """Emits `(local_collection_id, install_missing_after, was_already_saved)`."""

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
        self.collections_list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.collections_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.collections_list.setWordWrap(False)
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
        self.detail_name_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.detail_name_lbl.setStyleSheet("font-size: 15px; font-weight: bold;")
        self.detail_name_lbl.setWordWrap(True)
        title_row.addWidget(self.detail_name_lbl, stretch=1)

        self.status_pill = QLabel("")
        self.status_pill.setObjectName("PillVersion")
        title_row.addWidget(self.status_pill)
        card_layout.addLayout(title_row)

        author_row = QHBoxLayout()
        author_row.setSpacing(6)
        author_row.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        by_lbl = QLabel("by", card)
        by_lbl.setObjectName("HelperText")
        by_lbl.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        author_row.addWidget(by_lbl)

        self.detail_avatar = AvatarLabel(
            size=26, parent=card, border_width=1, clickable=True
        )
        self.detail_avatar.setToolTip("View creator profile")
        self.detail_avatar.clicked.connect(self._on_author_profile_clicked)
        author_row.addWidget(self.detail_avatar)

        self.detail_author_lbl = QPushButton("", card)
        self.detail_author_lbl.setCursor(Qt.CursorShape.PointingHandCursor)
        self.detail_author_lbl.setToolTip("View creator profile")
        self.detail_author_lbl.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        self.detail_author_lbl.clicked.connect(self._on_author_profile_clicked)
        author_row.addWidget(self.detail_author_lbl)

        self.dev_badge = IconLabel(
            "Developer",
            icon_name=UiIcon.STAR,
            icon_size=10,
            icon_color_token="dev_accent",
            spacing=4,
        )
        self.dev_badge.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        self.dev_badge.hide()
        author_row.addWidget(self.dev_badge)

        self.verified_badge = IconLabel(
            "Verified",
            icon_name=UiIcon.CHECK,
            icon_size=10,
            icon_color_token="verified_accent",
            spacing=4,
        )
        self.verified_badge.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        self.verified_badge.hide()
        author_row.addWidget(self.verified_badge)

        author_row.addStretch()
        card_layout.addLayout(author_row)

        self.detail_stats_lbl = QLabel("", card)
        self.detail_stats_lbl.setObjectName("HelperText")
        self.detail_stats_lbl.setStyleSheet("font-size: 11px;")
        card_layout.addWidget(self.detail_stats_lbl)

        self.detail_tags_widget = QWidget(card)
        self.detail_tags_widget.setStyleSheet("background: transparent; border: none;")
        self.detail_tags_layout = QHBoxLayout(self.detail_tags_widget)
        self.detail_tags_layout.setContentsMargins(0, 0, 0, 0)
        self.detail_tags_layout.setSpacing(5)
        self.detail_tags_widget.hide()
        card_layout.addWidget(self.detail_tags_widget)

        self.detail_desc_lbl = QLabel("")
        self.detail_desc_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.detail_desc_lbl.setWordWrap(True)
        card_layout.addWidget(self.detail_desc_lbl)
        layout.addWidget(card)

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
        apply_button_icon(
            self.unpub_btn, UiIcon.TRASH, size=13, color_token="danger_icon"
        )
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

    def _apply_badge_styles(self) -> None:
        p: ThemePalette = get_active_palette()
        self.dev_badge.setStyleSheet(
            f"IconLabel {{ background-color: {p.dev_bg}; "
            f"border: 1px solid {p.dev_accent}; border-radius: 3px; padding: 1px 5px; }}"
        )
        self.dev_badge.set_text_style(
            f"color: {p.dev_accent}; font-size: 10px; font-weight: bold;"
        )
        self.verified_badge.setStyleSheet(
            f"IconLabel {{ background-color: {p.verified_bg}; "
            f"border: 1px solid {p.verified_accent}; border-radius: 3px; padding: 1px 5px; }}"
        )
        self.verified_badge.set_text_style(
            f"color: {p.verified_accent}; font-size: 10px; font-weight: bold;"
        )
        self.detail_author_lbl.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none; padding: 0px; "
            f"color: {p.text_base}; font-size: 12px; font-weight: bold; }}"
            f"QPushButton:hover {{ color: {p.link_btn_text}; text-decoration: underline; }}"
        )

    def refresh_theme(self) -> None:
        """Re-applies themed badge styles and refreshes list icon tints."""
        self._apply_badge_styles()
        self._render_list()

    def refresh_from_cache(self, *, select_id: Optional[str] = None) -> None:
        """Re-renders the list directly from the client's in-memory cache."""
        self._render_list(select_id=select_id)

    def _current_item_id(self) -> Optional[str]:
        item: QListWidgetItem = self.collections_list.currentItem()
        if item is None:
            return None
        val = item.data(_ROLE_COL_ID)
        return str(val) if val else None

    def _get_local_sync_state(self, col: CommunityCollectionItem) -> _LocalSyncState:
        """Checks whether `col` is already saved locally and matches the cloud copy."""
        local: Optional[ModCollection] = self.collection_manager.get_collection(col.id)
        if local is None:
            return "not_saved"
        local_key = (
            local.name,
            local.description,
            sorted(local.packs),
            sorted(local.mods),
            sorted(local.tags),
        )
        cloud_key = (
            col.name,
            col.description,
            sorted(col.packs),
            sorted(col.mods),
            sorted(col.tags),
        )
        return "up_to_date" if local_key == cloud_key else "outdated"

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
            sync_state: _LocalSyncState = self._get_local_sync_state(col)
            parts: list[str] = [
                f"by {col.author}",
                f"{col.total_items} items",
            ]
            if sync_state == "up_to_date":
                parts.append("Saved")
            elif sync_state == "outdated":
                parts.append("Update")
            lw_item = QListWidgetItem(f"{col.name}\n  {' • '.join(parts)}")
            lw_item.setToolTip(
                f"{col.name}\n"
                f"by {col.author} • {col.total_items} item(s) • "
                f"{col.downloads} download(s)"
            )
            lw_item.setData(_ROLE_COL_ID, col.id)
            if sync_state == "up_to_date":
                lw_item.setIcon(get_themed_icon(UiIcon.CHECK, size=14, color="#22c55e"))
            elif sync_state == "outdated":
                lw_item.setIcon(get_themed_icon(UiIcon.UPDATE, size=14, color="#38bdf8"))
            else:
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

    def _on_author_profile_clicked(self) -> None:
        col_id: Optional[str] = self._current_item_id()
        if not col_id or col_id not in self._items_by_id:
            return
        col: CommunityCollectionItem = self._items_by_id[col_id]
        dlg = CreatorProfileDialog(
            build_creator_info_from_collection(col),
            catalog_items=self.browser_client._catalog_items,
            show_filter_actions=False,
            parent=self,
        )
        dlg.exec()

    def _clear_tag_chips(self) -> None:
        while self.detail_tags_layout.count():
            child = self.detail_tags_layout.takeAt(0)
            if child is None:
                continue
            widget = child.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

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

        p = get_active_palette()
        self._apply_badge_styles()
        self.detail_name_lbl.setText(col.name)
        self.detail_avatar.set_border_color(
            p.dev_accent if col.is_developer else p.accent
        )
        self.detail_avatar.set_avatar(
            col.resolved_avatar_url, initial=col.author[:1]
        )
        self.detail_author_lbl.setText(col.author.replace("&", "&&"))
        self.detail_author_lbl.setToolTip(f"View creator profile for '{col.author}'")
        self.detail_avatar.setToolTip(f"View creator profile for '{col.author}'")
        self.dev_badge.setVisible(col.is_developer)
        self.verified_badge.setVisible(
            not col.is_developer and "Verified Creator" in col.author_badges
        )

        stats_parts: list[str] = [
            f"{len(col.packs)} pack(s)",
            f"{len(col.mods)} mod(s)",
            f"{col.downloads} download(s)",
        ]
        self.detail_stats_lbl.setText(" • ".join(stats_parts))

        self._clear_tag_chips()
        if col.tags:
            for tag in col.tags[:6]:
                chip = QLabel(f"#{tag}", self.detail_tags_widget)
                chip.setStyleSheet(
                    f"background-color: {p.action_row_bg}; color: {p.helper_text}; "
                    f"border: 1px solid {p.action_row_border}; border-radius: 4px; "
                    "padding: 1px 6px; font-size: 10px;"
                )
                chip.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
                self.detail_tags_layout.addWidget(chip)
            self.detail_tags_layout.addStretch()
            self.detail_tags_widget.show()
        else:
            self.detail_tags_widget.hide()

        if col.description:
            self.detail_desc_lbl.setText(col.description)
            self.detail_desc_lbl.show()
        else:
            self.detail_desc_lbl.hide()

        catalog_by_id: dict[str, CommunityModItem] = {
            item.id: item for item in self.browser_client._catalog_items
        }
        has_catalog: bool = bool(catalog_by_id)
        sync_state: _LocalSyncState = self._get_local_sync_state(col)

        self.detail_items_list.clear()
        installed_count: int = 0
        downloadable_count: int = 0
        unavailable_count: int = 0

        for pid in col.packs:
            pack: Optional[ModPack] = installed_packs.get(pid)
            if pack is not None:
                installed_count += 1
                row = QListWidgetItem(f"[Pack] {pack.name}  —  Installed")
                row.setIcon(get_themed_icon(UiIcon.CHECK, size=14, color="#22c55e"))
            elif pid in catalog_by_id:
                downloadable_count += 1
                cat_item = catalog_by_id[pid]
                row = QListWidgetItem(
                    f"[Pack] {cat_item.name}  —  Downloadable (v{cat_item.version})"
                )
                row.setIcon(get_themed_icon(UiIcon.DOWNLOAD, size=14, color="#89b4fa"))
                row.setForeground(QColor("#89b4fa"))
            elif has_catalog:
                unavailable_count += 1
                row = QListWidgetItem(
                    f"[Pack] {pid}  —  Unavailable Online (Local-Only)"
                )
                row.setIcon(get_themed_icon(UiIcon.WARNING, size=14, color="#f87171"))
                row.setForeground(QColor("#f87171"))
            else:
                unavailable_count += 1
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
            elif mid in catalog_by_id:
                downloadable_count += 1
                cat_item = catalog_by_id[mid]
                row = QListWidgetItem(
                    f"[Mod] {cat_item.name}  —  Downloadable (v{cat_item.version})"
                )
                row.setIcon(get_themed_icon(UiIcon.DOWNLOAD, size=14, color="#89b4fa"))
                row.setForeground(QColor("#89b4fa"))
            elif has_catalog:
                unavailable_count += 1
                row = QListWidgetItem(
                    f"[Mod] {mid}  —  Unavailable Online (Local-Only)"
                )
                row.setIcon(get_themed_icon(UiIcon.WARNING, size=14, color="#f87171"))
                row.setForeground(QColor("#f87171"))
            else:
                unavailable_count += 1
                row = QListWidgetItem(f"[Mod] {mid}  —  Missing")
                row.setIcon(get_themed_icon(UiIcon.WARNING, size=14, color="#fbbf24"))
                row.setForeground(QColor("#fbbf24"))
            self.detail_items_list.addItem(row)

        pill_parts: list[str] = []
        if sync_state == "up_to_date":
            pill_parts.append("Saved")
        elif sync_state == "outdated":
            pill_parts.append("Update Available")
        if downloadable_count == 0 and unavailable_count == 0 and installed_count > 0:
            pill_parts.append("All Installed")
        else:
            if installed_count > 0:
                pill_parts.append(f"{installed_count} Installed")
            if downloadable_count > 0:
                pill_parts.append(f"{downloadable_count} Downloadable")
            if unavailable_count > 0:
                pill_parts.append(
                    f"{unavailable_count} Unavailable Online"
                    if has_catalog
                    else f"{unavailable_count} Missing"
                )
        self.status_pill.setText(" • ".join(pill_parts) or "Empty")
        self.status_pill.setObjectName(
            "PillVersionLegacy" if (unavailable_count > 0 or sync_state == "outdated") else "PillVersion"
        )
        repolish(self.status_pill)

        if sync_state == "up_to_date":
            self.save_btn.setText("Open in My Collections")
            apply_button_icon(self.save_btn, UiIcon.CHECK, size=13, color="#22c55e")
        elif sync_state == "outdated":
            self.save_btn.setText("Update Local Copy")
            apply_button_icon(self.save_btn, UiIcon.UPDATE, size=13, color="#38bdf8")
        else:
            self.save_btn.setText("Save to My Collections")
            apply_button_icon(self.save_btn, UiIcon.DOWNLOAD, size=13)

        if downloadable_count > 0:
            if sync_state == "up_to_date":
                self.save_install_btn.setText(f"Install Missing ({downloadable_count})")
            elif sync_state == "outdated":
                self.save_install_btn.setText(
                    f"Update and Install Missing ({downloadable_count})"
                )
            else:
                self.save_install_btn.setText(
                    f"Save and Install Missing ({downloadable_count})"
                )
            self.save_install_btn.show()
        else:
            self.save_install_btn.hide()

        self.unpub_btn.setVisible(self._can_unpublish(col))

    def _save_selected(self, *, install_missing: bool) -> None:
        col_id: Optional[str] = self._current_item_id()
        if not col_id or col_id not in self._items_by_id:
            return
        col: CommunityCollectionItem = self._items_by_id[col_id]
        sync_state: _LocalSyncState = self._get_local_sync_state(col)

        if sync_state == "up_to_date":
            self.collection_saved.emit(col.id, install_missing, True)
            return

        local: ModCollection = col.to_local_collection()
        if sync_state == "outdated":
            msg_box = QMessageBox(self)
            msg_box.setWindowTitle("Update Saved Collection")
            msg_box.setIcon(QMessageBox.Icon.Question)
            msg_box.setText(
                f"You already have '{col.name}' saved locally, and the cloud version differs.\n\n"
                "Do you want to update your existing local copy or save as a new copy?"
            )
            update_btn = msg_box.addButton(
                "Update Existing Local Copy", QMessageBox.ButtonRole.AcceptRole
            )
            copy_btn = msg_box.addButton(
                "Save as New Copy", QMessageBox.ButtonRole.ActionRole
            )
            msg_box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
            msg_box.exec()
            clicked = msg_box.clickedButton()
            if clicked == update_btn:
                local.id = col.id
            elif clicked == copy_btn:
                local.id = self.collection_manager.make_unique_id(local.name)
            else:
                return
        else:
            local.id = col.id

        saved: ModCollection = self.collection_manager.save_collection(local)

        if sync_state == "not_saved":
            col.downloads += 1
            run_fire_and_forget(
                lambda cid=col.id, dl=col.downloads: (
                    self.browser_client.cloud.increment_collection_downloads(cid, dl)
                )
            )
            self.browser_client._save_collections_cache()
        self._render_list(select_id=col.id)
        self.collection_saved.emit(saved.id, install_missing, False)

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
