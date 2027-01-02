"""Catalogue-style mod and modpack browser widget with flat and folder views."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ...core.api.modpack import ModPackType, get_pack_type_display
from ...core.constants import EntityType
from ...core.mod_manager.dependencies import resolve_dependency_states
from ...core.mod_manager.modpack import ModPackRegistry
from ...core.mod_manager.versioning import get_pack_compatibility
from ...core.settings import SettingsManager
from ..theme import UiIcon, apply_button_icon
from .delegate import ModCatalogDelegate
from .models import (
    PACK_TYPE_SORT_ORDER,
    ROLE_ENTRY,
    ROLE_FOLDER,
    ROLE_KIND,
    ROLE_MOD_ID,
    STANDALONE_FOLDER_KEY,
    CatalogFolderInfo,
)

if TYPE_CHECKING:
    from pathlib import Path
    from ...core.mod_manager.discovery import ModEntryInfo
    from ...core.mod_manager.modpack import ModPack


class ModCatalogTableWidget(QWidget):
    """
    Searchable, filterable, sortable Catalogue-style viewer for installed mods and packs.
    Supports both flat listing and root-folder/modpack directory navigation.
    """

    selection_changed = Signal()
    mod_activated = Signal(str)
    refresh_requested = Signal()
    item_context_menu_requested = Signal(QPoint)

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        show_empty_packs: bool = True,
    ) -> None:
        super().__init__(parent)
        self._show_empty_packs: bool = show_empty_packs
        settings = SettingsManager.get().settings
        self._sort_by: str = settings.mod_catalog_sort_by or "name"
        self._sort_ascending: bool = bool(settings.mod_catalog_sort_ascending)
        self._view_mode: str = (
            settings.mod_catalog_view_mode
            if settings.mod_catalog_view_mode in ("flat", "folders")
            else "folders"
        )
        self._current_folder: Optional[str] = None
        self._entries: list[ModEntryInfo] = []
        self._entries_by_id: dict[str, ModEntryInfo] = {}
        self._packs_by_id: dict[str, ModPack] = {}
        self._is_updating_controls: bool = False
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        layout.addLayout(self._build_search_row())
        layout.addLayout(self._build_filter_row())
        layout.addWidget(self._build_folder_bar())
        layout.addWidget(self._build_mod_list(), stretch=1)

        self.status_label = QLabel("0 mods installed")
        self.status_label.setObjectName("HelperText")
        layout.addWidget(self.status_label)

    def _build_search_row(self) -> QHBoxLayout:
        search_row = QHBoxLayout()
        search_row.setSpacing(6)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search mods by name, pack, tags, or ID...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(lambda _t: self._rebuild_list())

        self.view_mode_btn = QPushButton()
        self.view_mode_btn.setToolTip(
            "Switch between Flat list and Modpack/Standalone folder view"
        )
        self.view_mode_btn.clicked.connect(self._on_view_mode_toggled)
        self._update_view_mode_btn()

        self.refresh_btn = QPushButton("Refresh")
        apply_button_icon(self.refresh_btn, UiIcon.REFRESH, size=13)
        self.refresh_btn.setToolTip("Rescan mods folder from disk")
        self.refresh_btn.clicked.connect(self.refresh_requested.emit)

        search_row.addWidget(self.search_input, stretch=1)
        search_row.addWidget(self.view_mode_btn)
        search_row.addWidget(self.refresh_btn)
        return search_row

    def _build_filter_row(self) -> QHBoxLayout:
        filter_row = QHBoxLayout()
        filter_row.setSpacing(6)

        self.type_filter = QComboBox()
        self.type_filter.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.type_filter.setMinimumContentsLength(10)
        filter_items: list[tuple[str, str]] = [
            ("All Types", "all"),
            ("Entities Only", EntityType.ENTITY),
            ("Structures Only", EntityType.STRUCTURE),
            ("Items Only", EntityType.ITEM),
            ("All Packs" if self._show_empty_packs else "Packs Only", "pack"),
        ]
        if self._show_empty_packs:
            filter_items.extend([
                ("Content Packs", "pack:content"),
                ("UI Packs", "pack:ui"),
                ("Libraries", "pack:library"),
                ("Extensions", "pack:extension"),
            ])
        filter_items.extend([
            ("Standalone Only", "standalone"),
            ("Enabled Only", "enabled"),
            ("Disabled Only", "disabled"),
        ])
        for label, key in filter_items:
            self.type_filter.addItem(label, key)
        self.type_filter.currentIndexChanged.connect(lambda _i: self._rebuild_list())

        self.sort_combo = QComboBox()
        self.sort_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.sort_combo.setMinimumContentsLength(10)
        for label, key in (
            ("Sort: Name", "name"),
            ("Sort: Type", "type"),
            ("Sort: Pack", "pack"),
            ("Sort: Pack Type", "pack_type"),
            ("Sort: Folder / ID", "id"),
        ):
            self.sort_combo.addItem(label, key)
        sort_idx: int = self.sort_combo.findData(self._sort_by)
        if sort_idx >= 0:
            self.sort_combo.setCurrentIndex(sort_idx)
        else:
            self._sort_by = "name"
        self.sort_combo.currentIndexChanged.connect(self._on_sort_combo_changed)

        self.sort_order_btn = QPushButton()
        self.sort_order_btn.setToolTip("Toggle sort direction (A-Z / Z-A)")
        self._update_sort_order_btn()
        self.sort_order_btn.clicked.connect(self._on_sort_order_toggled)

        filter_row.addWidget(self.type_filter, stretch=1)
        filter_row.addWidget(self.sort_combo, stretch=1)
        filter_row.addWidget(self.sort_order_btn)
        return filter_row

    def _build_folder_bar(self) -> QFrame:
        self.folder_bar = QFrame()
        self.folder_bar.setObjectName("ActionRow")
        fb_layout = QVBoxLayout(self.folder_bar)
        fb_layout.setContentsMargins(10, 8, 10, 8)
        fb_layout.setSpacing(4)

        fb_top = QHBoxLayout()
        fb_top.setSpacing(8)
        self.back_btn = QPushButton("Back")
        apply_button_icon(self.back_btn, UiIcon.ARROW_LEFT, size=13)
        self.back_btn.setObjectName("RowBtn")
        self.back_btn.clicked.connect(self.exit_folder)
        fb_top.addWidget(self.back_btn)

        self.folder_title_lbl = QLabel("")
        self.folder_title_lbl.setStyleSheet("font-weight: bold;")
        fb_top.addWidget(self.folder_title_lbl, stretch=1)
        fb_layout.addLayout(fb_top)

        self.folder_desc_lbl = QLabel("")
        self.folder_desc_lbl.setObjectName("HelperText")
        self.folder_desc_lbl.setWordWrap(True)
        fb_layout.addWidget(self.folder_desc_lbl)

        self.folder_bar.hide()
        return self.folder_bar

    def _build_mod_list(self) -> QListWidget:
        self.mod_list = QListWidget()
        self.mod_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.mod_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.mod_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.mod_list.setMouseTracking(True)
        self.mod_list.setUniformItemSizes(True)
        self.mod_list.setSpacing(2)
        self.mod_list.setItemDelegate(ModCatalogDelegate(self.mod_list))
        self.mod_list.itemSelectionChanged.connect(self.selection_changed.emit)
        self.mod_list.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.mod_list.customContextMenuRequested.connect(self._on_list_context_menu)
        return self.mod_list

    def _on_list_context_menu(self, local_pos: QPoint) -> None:
        clicked_item: Optional[QListWidgetItem] = self.mod_list.itemAt(local_pos)
        if clicked_item is not None:
            self.mod_list.setCurrentItem(clicked_item)
        else:
            self.mod_list.setCurrentRow(-1)
        self.item_context_menu_requested.emit(
            self.mod_list.viewport().mapToGlobal(local_pos)
        )

    def _update_view_mode_btn(self) -> None:
        if self._view_mode == "folders":
            self.view_mode_btn.setText("Flat")
            apply_button_icon(self.view_mode_btn, UiIcon.FLAT_LIST, size=13)
        else:
            self.view_mode_btn.setText("Folders")
            apply_button_icon(self.view_mode_btn, UiIcon.FOLDER, size=13)

    def _update_sort_order_btn(self) -> None:
        if self._sort_ascending:
            self.sort_order_btn.setText("A-Z")
            apply_button_icon(self.sort_order_btn, UiIcon.ARROW_UP, size=12)
        else:
            self.sort_order_btn.setText("Z-A")
            apply_button_icon(self.sort_order_btn, UiIcon.ARROW_DOWN, size=12)

    def _save_sort_settings(self) -> None:
        SettingsManager.get().update_settings(
            mod_catalog_sort_by=self._sort_by,
            mod_catalog_sort_ascending=self._sort_ascending,
        )

    def set_view_mode(self, mode: str) -> None:
        """Switches between 'flat' and 'folders' view modes and persists the preference."""
        normalized: str = "folders" if mode == "folders" else "flat"
        if self._view_mode == normalized:
            return
        self._view_mode = normalized
        self._current_folder = None
        self._update_view_mode_btn()
        SettingsManager.get().update_settings(mod_catalog_view_mode=self._view_mode)
        self._rebuild_list()

    def _on_view_mode_toggled(self) -> None:
        self.set_view_mode("flat" if self._view_mode == "folders" else "folders")

    def enter_folder(self, folder_key: str) -> None:
        """Navigates into a modpack or standalone folder in folder view."""
        if self._view_mode != "folders":
            self.set_view_mode("folders")
        self._current_folder = folder_key
        self._rebuild_list()

    def exit_folder(self) -> None:
        """Returns to the root directory view."""
        if self._current_folder is None:
            return
        self._current_folder = None
        self._rebuild_list()

    def _on_sort_combo_changed(self, _index: int) -> None:
        if self._is_updating_controls:
            return
        self._sort_by = str(self.sort_combo.currentData() or "name")
        self._save_sort_settings()
        self._rebuild_list()

    def _on_sort_order_toggled(self) -> None:
        self._sort_ascending = not self._sort_ascending
        self._update_sort_order_btn()
        self._save_sort_settings()
        self._rebuild_list()

    def _on_item_double_clicked(self, item: QListWidgetItem) -> None:
        kind: str = item.data(ROLE_KIND) or "mod"
        if kind == "folder":
            folder: Optional[CatalogFolderInfo] = item.data(ROLE_FOLDER)
            if folder is not None:
                self.enter_folder(folder.folder_key)
            return
        mod_id: Optional[str] = item.data(ROLE_MOD_ID)
        if mod_id is not None:
            self.mod_activated.emit(mod_id)

    def set_type_filter(self, filter_key: str) -> None:
        """Selects the matching type filter entry if present."""
        idx: int = self.type_filter.findData(filter_key)
        if idx >= 0:
            self.type_filter.setCurrentIndex(idx)

    def set_sort_by(self, sort_key: str) -> None:
        """Selects the matching sort option if present."""
        idx: int = self.sort_combo.findData(sort_key)
        if idx >= 0:
            self.sort_combo.setCurrentIndex(idx)

    def get_selected_mod_id(self) -> Optional[str]:
        """Returns the mod_id associated with the currently selected mod row, or None."""
        item: Optional[QListWidgetItem] = self.mod_list.currentItem()
        if item is None:
            selected = self.mod_list.selectedItems()
            item = selected[0] if selected else None
        if item is None or item.data(ROLE_KIND) != "mod":
            return None
        return item.data(ROLE_MOD_ID)

    def get_selected_entry(self) -> Optional[ModEntryInfo]:
        """Returns the ModEntryInfo for the currently selected row, if any."""
        mod_id: Optional[str] = self.get_selected_mod_id()
        return self._entries_by_id.get(mod_id) if mod_id is not None else None

    def get_selected_folder(self) -> Optional[CatalogFolderInfo]:
        """Returns the CatalogFolderInfo if a folder row is currently selected."""
        item: Optional[QListWidgetItem] = self.mod_list.currentItem()
        if item is None:
            selected: list[QListWidgetItem] = self.mod_list.selectedItems()
            item = selected[0] if selected else None
        if item is None or item.data(ROLE_KIND) != "folder":
            return None
        return item.data(ROLE_FOLDER)

    def get_current_pack_folder(self) -> Optional[CatalogFolderInfo]:
        """Returns the active modpack folder info when navigated inside one."""
        if self._view_mode != "folders" or not self._current_folder:
            return None
        if self._current_folder == STANDALONE_FOLDER_KEY:
            return None
        for folder in self._build_folder_infos():
            if folder.folder_key == self._current_folder and folder.pack_id is not None:
                return folder
        return None

    def select_mod_id(self, mod_id: str) -> None:
        """Selects the row matching `mod_id`, navigating into its folder if needed."""
        entry: Optional[ModEntryInfo] = self._entries_by_id.get(mod_id)
        if self._view_mode == "folders" and entry is not None:
            target_folder: str = entry.pack_id or STANDALONE_FOLDER_KEY
            if self._current_folder != target_folder:
                self._current_folder = target_folder
                self._rebuild_list(preserve_selection=False)

        for row in range(self.mod_list.count()):
            item: Optional[QListWidgetItem] = self.mod_list.item(row)
            if (
                item is not None
                and item.data(ROLE_KIND) == "mod"
                and item.data(ROLE_MOD_ID) == mod_id
            ):
                self.mod_list.setCurrentItem(item)
                self.mod_list.scrollToItem(item)
                break
        self.selection_changed.emit()

    def _entry_pack_type_rank(self, entry: ModEntryInfo) -> int:
        if not entry.pack_id:
            return 4
        pack_obj: Optional[ModPack] = self._packs_by_id.get(entry.pack_id)
        pack_type: ModPackType = (
            pack_obj.pack_type if pack_obj is not None else ModPackType.CONTENT
        )
        return PACK_TYPE_SORT_ORDER.get(pack_type, 0)

    def _folder_sort_key(self, folder: CatalogFolderInfo) -> tuple[int, str, str]:
        if self._sort_by in ("pack_type", "type"):
            rank: int = (
                4
                if folder.is_standalone
                else PACK_TYPE_SORT_ORDER.get(folder.pack_type, 0)
            )
            return (rank, folder.name.lower(), folder.folder_key.lower())
        if self._sort_by == "id":
            return (
                1 if folder.is_standalone else 0,
                (folder.pack_id or folder.folder_key).lower(),
                folder.name.lower(),
            )
        return (
            1 if folder.is_standalone else 0,
            folder.name.lower(),
            folder.folder_key.lower(),
        )

    def _sort_key(self, entry: ModEntryInfo) -> tuple[int, str, str]:
        if self._sort_by == "pack_type":
            return (
                self._entry_pack_type_rank(entry),
                (entry.pack_name or "").lower(),
                entry.display_name.lower(),
            )
        if self._sort_by == "type":
            return (0, entry.entity_type.lower(), entry.display_name.lower())
        if self._sort_by == "pack":
            return (0, (entry.pack_name or "").lower(), entry.display_name.lower())
        if self._sort_by == "id":
            return (0, entry.mod_id.lower(), entry.display_name.lower())
        return (0, entry.display_name.lower(), entry.mod_id.lower())

    def _flat_row_sort_key(
        self, payload: ModEntryInfo | CatalogFolderInfo
    ) -> tuple[int, str, str]:
        if isinstance(payload, CatalogFolderInfo):
            if self._sort_by == "pack_type":
                return (
                    PACK_TYPE_SORT_ORDER.get(payload.pack_type, 0),
                    payload.name.lower(),
                    payload.folder_key.lower(),
                )
            if self._sort_by == "type":
                return (
                    1,
                    get_pack_type_display(payload.pack_type).lower(),
                    payload.name.lower(),
                )
            if self._sort_by == "id":
                return (
                    0,
                    (payload.pack_id or payload.folder_key).lower(),
                    payload.name.lower(),
                )
            return (0, payload.name.lower(), payload.folder_key.lower())
        return self._sort_key(payload)

    def populate(
        self,
        entries: list[ModEntryInfo],
        packs: Optional[dict[str, ModPack]] = None,
    ) -> None:
        """Reloads list rows from entries while preserving sort order and selection."""
        self._entries = list(entries)
        self._entries_by_id = {e.mod_id: e for e in entries}
        self._packs_by_id = dict(packs) if packs is not None else {}
        if not self._packs_by_id:
            for e in entries:
                if e.pack_id is None or e.pack_id in self._packs_by_id:
                    continue
                pack_obj: Optional[ModPack] = ModPackRegistry.get_pack(e.pack_id)
                if pack_obj is not None:
                    self._packs_by_id[e.pack_id] = pack_obj
        self._rebuild_list()

    def _entry_matches_filters(
        self, entry: ModEntryInfo, query: str, selected_type: str
    ) -> bool:
        raw_type: str = entry.entity_type.lower()
        pack_id: str = (entry.pack_id or "").strip()

        if selected_type.startswith("pack:"):
            target_pt: str = selected_type.split(":", 1)[1]
            pack_obj: Optional[ModPack] = (
                self._packs_by_id.get(pack_id) if pack_id else None
            )
            matches_type = (
                pack_obj is not None and str(pack_obj.pack_type) == target_pt
            )
        else:
            type_checks: dict[str, bool] = {
                "all": True,
                "pack": bool(pack_id),
                "standalone": not bool(pack_id),
                "enabled": not entry.is_disabled,
                "disabled": entry.is_disabled,
            }
            matches_type = type_checks.get(selected_type, raw_type == selected_type)
        if not matches_type:
            return False
        if not query:
            return True

        tags_text: str = " ".join(entry.tags).lower()
        pack_name_text: str = (entry.pack_name or "").lower()
        return (
            query in entry.display_name.lower() or
            query in pack_name_text or
            query in entry.mod_id.lower() or
            query in raw_type or
            query in tags_text
        )

    def _build_pack_folder_info(
        self, pack_id: str, children: list[ModEntryInfo]
    ) -> CatalogFolderInfo:
        pack_obj: Optional[ModPack] = self._packs_by_id.get(pack_id)
        if pack_obj is not None:
            name: str = pack_obj.name
            pack_type: ModPackType = pack_obj.pack_type
            version: str = pack_obj.version
            app_version: str = pack_obj.app_version
            folder_path: Optional[Path] = pack_obj.folder_path
            author: str = pack_obj.author
            author_id: str = pack_obj.author_id
            description: str = pack_obj.description
            tags: list[str] = list(pack_obj.manifest.tags)
            deps: list[str] = list(pack_obj.manifest.dependencies)
            opt_deps: list[str] = list(pack_obj.manifest.optional_dependencies)
        else:
            name = (children[0].pack_name if children else None) or pack_id
            pack_type = ModPackType.CONTENT
            version = ""
            app_version = ""
            folder_path = None
            author = ""
            author_id = ""
            description = ""
            tags = []
            deps = []
            opt_deps = []

        dep_error: str = ""
        if folder_path is not None:
            dep_snap = resolve_dependency_states(folder_path.parent)
            dep_error = dep_snap.disabled_packs_by_dep.get(pack_id, "")
        dep_disabled: bool = bool(dep_error)
        user_disabled: bool = SettingsManager.get().is_pack_disabled(pack_id)

        pack_compat = get_pack_compatibility(
            app_version,
            [(c.app_version, c.config_version) for c in children],
        )
        return CatalogFolderInfo(
            folder_key=pack_id,
            name=name,
            is_standalone=False,
            pack_id=pack_id,
            pack_type=pack_type,
            folder_path=folder_path,
            version=version,
            app_version=pack_compat.effective_app_version,
            author=author,
            author_id=author_id,
            description=description,
            tags=tags,
            entries=children,
            is_outdated=pack_compat.is_outdated,
            outdated_reason=pack_compat.reason,
            is_disabled=user_disabled or dep_disabled,
            disabled_by_dependency=dep_disabled,
            dependency_error=dep_error,
            dependencies=deps,
            optional_dependencies=opt_deps,
        )

    def _build_folder_infos(self) -> list[CatalogFolderInfo]:
        pack_entries: dict[str, list[ModEntryInfo]] = {}
        standalone_entries: list[ModEntryInfo] = []
        for entry in self._entries:
            if entry.pack_id:
                pack_entries.setdefault(entry.pack_id, []).append(entry)
            else:
                standalone_entries.append(entry)

        all_pack_ids: set[str] = set(pack_entries.keys()) | set(self._packs_by_id.keys())
        folders: list[CatalogFolderInfo] = [
            self._build_pack_folder_info(pid, pack_entries.get(pid, []))
            for pid in all_pack_ids
            if self._show_empty_packs or bool(pack_entries.get(pid))
        ]
        if standalone_entries:
            folders.append(
                CatalogFolderInfo(
                    folder_key=STANDALONE_FOLDER_KEY,
                    name="Standalone Mods",
                    is_standalone=True,
                    pack_id=None,
                    description="Individual standalone entities, items, and structures",
                    entries=standalone_entries,
                )
            )
        return folders

    def _folder_matches_filters(
        self, folder: CatalogFolderInfo, query: str, selected_type: str
    ) -> Optional[CatalogFolderInfo]:
        if selected_type == "pack" and folder.is_standalone:
            return None
        if selected_type.startswith("pack:"):
            target_pt: str = selected_type.split(":", 1)[1]
            if folder.is_standalone or str(folder.pack_type) != target_pt:
                return None
        if selected_type == "standalone" and not folder.is_standalone:
            return None
        if selected_type == "enabled" and folder.is_disabled:
            return None

        if selected_type == "disabled" and folder.is_disabled:
            matching_children = list(folder.entries)
        else:
            matching_children = [
                e for e in folder.entries
                if self._entry_matches_filters(e, query, selected_type)
            ]

        is_broad_type: bool = (
            selected_type in ("all", "pack", "standalone")
            or selected_type.startswith("pack:")
        )
        folder_meta_match: bool = bool(query) and (
            query in folder.name.lower() or
            query in (folder.pack_id or "").lower() or
            query in str(folder.pack_type).lower() or
            query in folder.description.lower() or
            query in " ".join(folder.tags).lower()
        )
        if query or not is_broad_type:
            if not matching_children and not (folder_meta_match and is_broad_type):
                if not (
                    not folder.is_standalone
                    and not folder.entries
                    and not query
                    and selected_type.startswith("pack:")
                ):
                    return None
            display_entries = matching_children
        else:
            display_entries = folder.entries

        return CatalogFolderInfo(
            folder_key=folder.folder_key,
            name=folder.name,
            is_standalone=folder.is_standalone,
            pack_id=folder.pack_id,
            pack_type=folder.pack_type,
            folder_path=folder.folder_path,
            version=folder.version,
            app_version=folder.app_version,
            author=folder.author,
            description=folder.description,
            tags=folder.tags,
            entries=display_entries,
            is_outdated=folder.is_outdated,
            outdated_reason=folder.outdated_reason,
            is_disabled=folder.is_disabled,
            disabled_by_dependency=folder.disabled_by_dependency,
            dependency_error=folder.dependency_error,
            dependencies=list(folder.dependencies),
            optional_dependencies=list(folder.optional_dependencies),
        )

    def _rebuild_folder_root_view(self, query: str, selected_type: str) -> None:
        self.folder_bar.hide()
        sorted_folders: list[CatalogFolderInfo] = sorted(
            self._build_folder_infos(),
            key=self._folder_sort_key,
            reverse=not self._sort_ascending,
        )
        shown_folders: int = 0
        for folder in sorted_folders:
            display_folder = self._folder_matches_filters(folder, query, selected_type)
            if display_folder is None:
                continue
            item = QListWidgetItem(display_folder.name)
            item.setData(ROLE_KIND, "folder")
            item.setData(ROLE_FOLDER, display_folder)
            tip: str = display_folder.description or display_folder.name
            if display_folder.is_outdated and display_folder.outdated_reason:
                tip = f"{tip}\nWarning: {display_folder.outdated_reason}"
            if display_folder.disabled_by_dependency and display_folder.dependency_error:
                tip = f"{tip}\nMissing Dependency: {display_folder.dependency_error}"
            item.setToolTip(tip)
            self.mod_list.addItem(item)
            shown_folders += 1

        word: str = "folder" if shown_folders == 1 else "folders"
        self.status_label.setText(
            f"{shown_folders} {word} ({len(self._entries)} total mods)"
        )

    def _rebuild_entries_view(self, query: str, selected_type: str) -> bool:
        if self._view_mode == "folders" and self._current_folder is not None:
            folder_lookup = {f.folder_key: f for f in self._build_folder_infos()}
            cur_info: Optional[CatalogFolderInfo] = folder_lookup.get(
                self._current_folder
            )
            if cur_info is None:
                self._current_folder = None
                return False

            title_text: str = (
                f"{cur_info.name} (v{cur_info.version})"
                if cur_info.version
                else cur_info.name
            )
            if not cur_info.is_standalone and cur_info.pack_type != ModPackType.CONTENT:
                title_text = f"{title_text} [{get_pack_type_display(cur_info.pack_type)}]"
            self.folder_title_lbl.setText(title_text)
            if cur_info.description.strip():
                self.folder_desc_lbl.setText(cur_info.description.strip())
                self.folder_desc_lbl.show()
            else:
                self.folder_desc_lbl.hide()
            self.folder_bar.show()
            pool = cur_info.entries
        else:
            self.folder_bar.hide()
            pool = self._entries

        rows: list[ModEntryInfo | CatalogFolderInfo] = [
            entry
            for entry in pool
            if self._entry_matches_filters(entry, query, selected_type)
        ]

        empty_packs_shown: int = 0
        if (
            self._show_empty_packs and
            self._view_mode == "flat" and
            self._current_folder is None
        ):
            for folder in self._build_folder_infos():
                if folder.is_standalone or folder.entries:
                    continue
                display_folder = self._folder_matches_filters(
                    folder, query, selected_type
                )
                if display_folder is None:
                    continue
                rows.append(display_folder)
                empty_packs_shown += 1

        rows.sort(key=self._flat_row_sort_key, reverse=not self._sort_ascending)

        for payload in rows:
            if not isinstance(payload, CatalogFolderInfo):
                item = QListWidgetItem(payload.display_name)
                item.setData(ROLE_KIND, "mod")
                item.setData(ROLE_ENTRY, payload)
                item.setData(ROLE_MOD_ID, payload.mod_id)
                mod_tip: str = f"{payload.display_name} ({payload.mod_id})"
                if payload.is_outdated and payload.outdated_reason:
                    mod_tip = f"{mod_tip}\nWarning: {payload.outdated_reason}"
                if payload.disabled_by_dependency and payload.dependency_error:
                    mod_tip = (
                        f"{mod_tip}\nMissing Dependency: {payload.dependency_error}"
                    )
                item.setToolTip(mod_tip)
                self.mod_list.addItem(item)
                continue

            item = QListWidgetItem(payload.name)
            item.setData(ROLE_KIND, "folder")
            item.setData(ROLE_FOLDER, payload)
            tip: str = payload.description or payload.name
            if payload.is_outdated and payload.outdated_reason:
                tip = f"{tip}\nWarning: {payload.outdated_reason}"
            if payload.disabled_by_dependency and payload.dependency_error:
                tip = (
                    f"{tip}\nMissing Dependency: "
                    f"{payload.dependency_error}"
                )
            item.setToolTip(tip)
            self.mod_list.addItem(item)

        shown_count: int = len(rows)
        total_items: int = len(pool) + empty_packs_shown
        if query or selected_type != "all":
            self.status_label.setText(f"Showing {shown_count} of {total_items} items")
        else:
            self.status_label.setText(f"{total_items} items")
        return True

    def _restore_selection(
        self, prev_mod_id: Optional[str], prev_folder_key: Optional[str]
    ) -> bool:
        if prev_mod_id is not None:
            for row in range(self.mod_list.count()):
                item: Optional[QListWidgetItem] = self.mod_list.item(row)
                if (
                    item is not None
                    and item.data(ROLE_KIND) == "mod"
                    and item.data(ROLE_MOD_ID) == prev_mod_id
                ):
                    self.mod_list.setCurrentItem(item)
                    return True
            return False

        if prev_folder_key is not None:
            for row in range(self.mod_list.count()):
                item = self.mod_list.item(row)
                if item is None or item.data(ROLE_KIND) != "folder":
                    continue
                f_info: Optional[CatalogFolderInfo] = item.data(ROLE_FOLDER)
                if f_info is not None and f_info.folder_key == prev_folder_key:
                    self.mod_list.setCurrentItem(item)
                    return True
        return False

    def _rebuild_list(self, *, preserve_selection: bool = True) -> None:
        prev_mod_id: Optional[str] = (
            self.get_selected_mod_id() if preserve_selection else None
        )
        prev_folder: Optional[CatalogFolderInfo] = (
            self.get_selected_folder() if preserve_selection else None
        )
        prev_folder_key: Optional[str] = prev_folder.folder_key if prev_folder else None

        query: str = self.search_input.text().strip().lower()
        selected_type: str = str(self.type_filter.currentData() or "all").lower()

        self.mod_list.blockSignals(True)
        self.mod_list.clear()

        if self._view_mode == "folders" and self._current_folder is None:
            self._rebuild_folder_root_view(query, selected_type)
        elif not self._rebuild_entries_view(query, selected_type):
            self.mod_list.blockSignals(False)
            self._rebuild_list(preserve_selection=False)
            return

        restored: bool = self._restore_selection(prev_mod_id, prev_folder_key)
        self.mod_list.blockSignals(False)
        if not restored:
            self.mod_list.setCurrentRow(-1)
        self.selection_changed.emit()
