"""
PyToNingans - Reusable Mod Catalog Table & Picker Popup
=======================================================
Provides a searchable, filterable, sortable 4-column table of installed mods and
pack sub-entities, shared between ModManagerHub and SpawnPanel's picker popup.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QFrame, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QWidget,
)

from pytoningans.core.constants import EntityType
from .mod_editor.components import CustomSizeGrip
from .title_bar import CustomTitleBar

if TYPE_CHECKING:
    from PySide6.QtCore import QModelIndex
    from pytoningans.core.mod_manager import ModManager
    from pytoningans.core.mod_manager.discovery import ModEntryInfo


def load_mod_preview_pixmap(entry: ModEntryInfo, size: int = 96) -> QPixmap:
    """
    Loads frame 0 of a mod's sprite_sheet.png without mutating ModManager state,
    scaled cleanly with nearest-neighbor/aspect-ratio preservation.
    """
    sheet_path: Path = entry.folder_path / "sprite_sheet.png"
    if not sheet_path.is_file():
        return QPixmap()

    sheet = QPixmap(str(sheet_path))
    if sheet.isNull():
        return QPixmap()

    rows, cols = 1, 1
    cfg_path: Path = entry.folder_path / "config.json"
    if cfg_path.is_file():
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            rows = max(1, int(data.get("rows", 1) or 1))
            cols = max(1, int(data.get("columns", 1) or 1))
        except Exception:
            rows, cols = 1, 1

    frame_w: int = max(1, sheet.width() // cols)
    frame_h: int = max(1, sheet.height() // rows)
    frame: QPixmap = sheet.copy(0, 0, frame_w, frame_h)
    return frame.scaled(
        size, size,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.FastTransformation,
    )


class ModCatalogTableWidget(QWidget):
    """Searchable, filterable, sortable 4-column table for installed mods and packs."""

    selection_changed = Signal()
    mod_activated = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._current_sort_col: int = 1
        self._current_sort_order: Qt.SortOrder = Qt.SortOrder.AscendingOrder
        self._entries_by_id: dict[str, ModEntryInfo] = {}
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0); layout.setSpacing(8)

        # Filter and Search Bar
        filter_layout = QHBoxLayout()
        filter_layout.setSpacing(8)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Filter by name, pack, tags, or folder...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._apply_filter)

        self.type_filter = QComboBox()
        self.type_filter.addItem("All Types", "all")
        self.type_filter.addItem("Entities Only", EntityType.ENTITY)
        self.type_filter.addItem("Structures Only", EntityType.STRUCTURE)
        self.type_filter.addItem("Items Only", EntityType.ITEM)
        self.type_filter.addItem("Packs Only", "pack")
        self.type_filter.addItem("Standalone Only", "standalone")
        self.type_filter.currentIndexChanged.connect(self._apply_filter)

        filter_layout.addWidget(self.search_input, stretch=2)
        filter_layout.addWidget(self.type_filter, stretch=1)
        layout.addLayout(filter_layout)

        # 4-Column Table
        self.mod_table = QTableWidget()
        self.mod_table.setColumnCount(4)
        self.mod_table.setHorizontalHeaderLabels(
            ["Entity Type", "Entity Name", "Pack", "Folder (ID)"]
        )

        header = self.mod_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        header.setSortIndicatorShown(True)
        header.setSectionsClickable(True)
        header.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mod_table.setColumnWidth(2, 130)
        self.mod_table.setColumnWidth(3, 180)

        self.mod_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.mod_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.mod_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.mod_table.setAlternatingRowColors(True)
        self.mod_table.verticalHeader().setVisible(False)
        self.mod_table.setShowGrid(True)
        self.mod_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.mod_table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        header.sortIndicatorChanged.connect(self._on_sort_changed)
        self.mod_table.itemSelectionChanged.connect(self.selection_changed.emit)
        self.mod_table.cellDoubleClicked.connect(self._on_cell_double_clicked)

        layout.addWidget(self.mod_table)

        self.status_label = QLabel("0 mods installed")
        self.status_label.setObjectName("HelperText")
        layout.addWidget(self.status_label)

    def _on_cell_double_clicked(self, _row: int, _col: int) -> None:
        mod_id: Optional[str] = self.get_selected_mod_id()
        if mod_id is not None:
            self.mod_activated.emit(mod_id)

    def set_type_filter(self, filter_key: str) -> None:
        """Selects the matching type filter entry if present."""
        idx: int = self.type_filter.findData(filter_key)
        if idx >= 0:
            self.type_filter.setCurrentIndex(idx)

    def get_selected_mod_id(self) -> Optional[str]:
        """Returns the mod_id associated with the currently selected row."""
        selected_rows: list[QModelIndex] = self.mod_table.selectionModel().selectedRows()
        row: int
        item: Optional[QTableWidgetItem]
        if selected_rows:
            row = selected_rows[0].row()
            item = self.mod_table.item(row, 3)
            if item is not None:
                return item.data(Qt.ItemDataRole.UserRole) or item.text()

        row = self.mod_table.currentRow()
        if row >= 0:
            item = self.mod_table.item(row, 3)
            if item is not None:
                return item.data(Qt.ItemDataRole.UserRole) or item.text()

        return None

    def get_selected_entry(self) -> Optional[ModEntryInfo]:
        """Returns the ModEntryInfo for the currently selected row, if any."""
        mod_id: Optional[str] = self.get_selected_mod_id()
        return self._entries_by_id.get(mod_id) if mod_id is not None else None

    def select_mod_id(self, mod_id: str) -> None:
        """Selects the row matching the specified mod_id."""
        for row in range(self.mod_table.rowCount()):
            item: Optional[QTableWidgetItem] = self.mod_table.item(row, 3)
            if item and (
                item.data(Qt.ItemDataRole.UserRole) == mod_id or
                item.text() == mod_id
            ):
                self.mod_table.selectRow(row)
                break
        self.selection_changed.emit()

    def populate(self, entries: list[ModEntryInfo]) -> None:
        """Reloads table rows from entries while preserving sort order and selection."""
        prev_selected: Optional[str] = self.get_selected_mod_id()
        self._entries_by_id = {e.mod_id: e for e in entries}

        self.mod_table.setSortingEnabled(False)
        self.mod_table.setRowCount(len(entries))

        for row, entry in enumerate(entries):
            type_item = QTableWidgetItem(entry.entity_type.capitalize())
            type_item.setData(Qt.ItemDataRole.UserRole, entry.entity_type.lower())
            type_item.setToolTip(f"Entity Type: {entry.entity_type.capitalize()}")

            name_item = QTableWidgetItem(entry.display_name)
            name_item.setData(Qt.ItemDataRole.UserRole, entry.display_name)
            name_item.setToolTip(f"Mod Name: {entry.display_name}")

            pack_label = entry.pack_name if entry.pack_name else "(Standalone)"
            pack_item = QTableWidgetItem(pack_label)
            pack_item.setData(Qt.ItemDataRole.UserRole, entry.pack_id or "")
            pack_item.setToolTip(f"Pack: {pack_label}")

            folder_item = QTableWidgetItem(entry.mod_id)
            folder_item.setData(Qt.ItemDataRole.UserRole, entry.mod_id)
            folder_item.setData(Qt.ItemDataRole.UserRole + 1, " ".join(entry.tags))
            folder_item.setToolTip(f"Mod Identifier: {entry.mod_id}")

            self.mod_table.setItem(row, 0, type_item)
            self.mod_table.setItem(row, 1, name_item)
            self.mod_table.setItem(row, 2, pack_item)
            self.mod_table.setItem(row, 3, folder_item)

        self.mod_table.setSortingEnabled(True)
        self.mod_table.horizontalHeader().setSortIndicator(
            self._current_sort_col, self._current_sort_order
        )
        self.mod_table.sortItems(self._current_sort_col, self._current_sort_order)
        self._on_sort_changed(self._current_sort_col, self._current_sort_order)

        self._apply_filter()

        if prev_selected is not None:
            self.select_mod_id(prev_selected)
        else:
            self.selection_changed.emit()

    def _on_sort_changed(self, sort_col: int, order: Qt.SortOrder) -> None:
        base_labels: list[str] = ["Entity Type", "Entity Name", "Pack", "Folder / ID"]
        if 0 <= sort_col < len(base_labels):
            self._current_sort_col = sort_col
            self._current_sort_order = order
        
        is_ascending_sort: bool = self._current_sort_order == Qt.SortOrder.AscendingOrder
        for col, base in enumerate(base_labels):
            item: Optional[QTableWidgetItem] = self.mod_table.horizontalHeaderItem(col)
            text: str = ""
            tooltip: str = ""
            if col == self._current_sort_col:
                direction_str: str = "\n▲ (A-Z)" if is_ascending_sort else "\n▼ (Z-A)"
                text = f"{base}{direction_str}"
                tooltip = (
                    f"Sorted {
                        'A to Z (Ascending)' if is_ascending_sort else 'Z to A (Descending)'
                    }. "
                    "Click to reverse sort direction."
                )
            else:
                text = base
                tooltip = f"Click to sort by {base} (A-Z)"

            if item is not None:
                item.setText(text)
                item.setToolTip(tooltip)
            else:
                header_item = QTableWidgetItem(text)
                header_item.setToolTip(tooltip)
                self.mod_table.setHorizontalHeaderItem(col, header_item)

    def _apply_filter(self) -> None:
        query: str = self.search_input.text().strip().lower()
        selected_type: str = str(self.type_filter.currentData() or "all").lower()

        visible_count: int = 0
        total_count: int = self.mod_table.rowCount()

        for row in range(total_count):
            type_item: Optional[QTableWidgetItem] = self.mod_table.item(row, 0)
            name_item: Optional[QTableWidgetItem] = self.mod_table.item(row, 1)
            pack_item: Optional[QTableWidgetItem] = self.mod_table.item(row, 2)
            folder_item: Optional[QTableWidgetItem] = self.mod_table.item(row, 3)

            if not (type_item and name_item and pack_item and folder_item):
                continue

            raw_type: str = str(
                type_item.data(Qt.ItemDataRole.UserRole) or type_item.text()
            ).lower()
            pack_id: str = str(
                pack_item.data(Qt.ItemDataRole.UserRole) or ""
            ).strip()
            
            matches_type: bool
            if selected_type == "all":
                matches_type = True
            elif selected_type == "pack":
                matches_type = bool(pack_id)
            elif selected_type == "standalone":
                matches_type = not bool(pack_id)
            else:
                matches_type = raw_type == selected_type

            tags_text: str = str(
                folder_item.data(Qt.ItemDataRole.UserRole + 1) or ""
            ).lower()
            matches_query: bool = (
                not query
                or query in name_item.text().lower()
                or query in pack_item.text().lower()
                or query in folder_item.text().lower()
                or query in raw_type
                or query in tags_text
            )

            show_row: bool = matches_type and matches_query
            self.mod_table.setRowHidden(row, not show_row)
            if show_row: visible_count += 1

        if query or selected_type != "all":
            self.status_label.setText(f"Showing {visible_count} of {total_count} mods")
        else:
            self.status_label.setText(f"{total_count} mods installed")


class ModPickerPopup(QDialog):
    """
    Searchable, sortable table popup with an inline sprite preview
    for picking a mod to spawn.
    """

    def __init__(
        self,
        mod_manager: ModManager,
        *,
        initial_category: str = "all",
        current_mod_id: Optional[str] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.mod_manager: ModManager = mod_manager
        self.selected_mod_id: Optional[str] = current_mod_id

        self.setWindowTitle("Select Mod to Spawn")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(880, 480); self.setMinimumSize(600, 340)

        self._setup_ui()
        self.catalog_table.populate(self.mod_manager.get_detailed_mod_list())
        self.catalog_table.set_type_filter(initial_category)
        if current_mod_id is not None:
            self.catalog_table.select_mod_id(current_mod_id)
        self._update_preview()

        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)

    def _setup_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0); root_layout.setSpacing(0)

        self.title_bar = CustomTitleBar(self, "Select Mod to Spawn")
        root_layout.addWidget(self.title_bar)

        content = QWidget()
        content_layout = QHBoxLayout(content)
        content_layout.setContentsMargins(14, 14, 14, 14)
        content_layout.setSpacing(14)

        self.catalog_table = ModCatalogTableWidget(self)
        self.catalog_table.selection_changed.connect(self._update_preview)
        self.catalog_table.mod_activated.connect(self._on_mod_activated)
        content_layout.addWidget(self.catalog_table, stretch=3)

        # Right column: Quick Inline Preview + Confirm/Cancel
        preview_card = QFrame()
        preview_card.setObjectName("ActionRow")
        preview_card.setFixedWidth(200)
        preview_layout = QVBoxLayout(preview_card)
        preview_layout.setContentsMargins(12, 12, 12, 12)
        preview_layout.setSpacing(8)

        preview_hdr = QLabel("Preview:")
        preview_hdr.setObjectName("SectionHeader")
        preview_layout.addWidget(preview_hdr)

        self.preview_thumb = QLabel("No Preview")
        self.preview_thumb.setFixedSize(112, 112)
        self.preview_thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_thumb.setStyleSheet(
            "background-color: #181825; border: 1px solid #313244; "
            "border-radius: 6px; color: #6c7086;"
        )
        preview_layout.addWidget(
            self.preview_thumb, alignment=Qt.AlignmentFlag.AlignCenter
        )

        self.preview_name_lbl = QLabel("No mod selected")
        self.preview_name_lbl.setWordWrap(True)
        self.preview_name_lbl.setStyleSheet("font-weight: bold; font-size: 13px;")
        preview_layout.addWidget(self.preview_name_lbl)

        self.preview_meta_lbl = QLabel("")
        self.preview_meta_lbl.setObjectName("HelperText")
        self.preview_meta_lbl.setWordWrap(True)
        preview_layout.addWidget(self.preview_meta_lbl)

        self.preview_tags_lbl = QLabel("")
        self.preview_tags_lbl.setObjectName("HelperText")
        self.preview_tags_lbl.setWordWrap(True)
        preview_layout.addWidget(self.preview_tags_lbl)

        preview_layout.addStretch()

        self.select_btn = QPushButton("Select Mod")
        self.select_btn.setObjectName("PrimaryBtn")
        self.select_btn.setEnabled(False)
        self.select_btn.clicked.connect(self._on_confirm_clicked)
        preview_layout.addWidget(self.select_btn)

        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        preview_layout.addWidget(cancel_btn)

        content_layout.addWidget(preview_card, stretch=0)
        root_layout.addWidget(content)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )
        self.grip.raise_()

    def _update_preview(self) -> None:
        entry: Optional[ModEntryInfo] = self.catalog_table.get_selected_entry()
        if entry is None:
            self.preview_thumb.setPixmap(QPixmap())
            self.preview_thumb.setText("No Selection")
            self.preview_name_lbl.setText("No mod selected")
            self.preview_meta_lbl.setText("")
            self.preview_tags_lbl.setText("")
            self.select_btn.setEnabled(False)
            return

        pix: QPixmap = load_mod_preview_pixmap(entry, size=96)
        if not pix.isNull():
            self.preview_thumb.setText("")
            self.preview_thumb.setPixmap(pix)
        else:
            self.preview_thumb.setPixmap(QPixmap())
            self.preview_thumb.setText("No Sprite")

        self.preview_name_lbl.setText(entry.display_name)
        pack_text: str = (
            f"Pack: {entry.pack_name}" if entry.pack_name else "Standalone"
        )
        self.preview_meta_lbl.setText(
            f"Type: {entry.entity_type.capitalize()}\n{pack_text}"
        )
        if entry.tags:
            self.preview_tags_lbl.setText("Tags: " + ", ".join(entry.tags[:6]))
        else:
            self.preview_tags_lbl.setText("")
        self.select_btn.setEnabled(True)

    def _on_mod_activated(self, mod_id: str) -> None:
        self.selected_mod_id = mod_id
        self.accept()

    def _on_confirm_clicked(self) -> None:
        mod_id: Optional[str] = self.catalog_table.get_selected_mod_id()
        if mod_id is not None:
            self.selected_mod_id = mod_id
            self.accept()
