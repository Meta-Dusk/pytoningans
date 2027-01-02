"""Dialog for creating or editing a curated ModCollection."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ...core.mod_manager import (
    IGNORED_MOD_FOLDERS,
    ModCollection,
    ModCollectionManager,
    get_available_packs,
    get_detailed_mod_list,
)
from ...core.settings import SettingsManager
from ...core.validation import (
    MAX_CREATOR_HANDLE_LEN,
    MAX_DESCRIPTION_LEN,
    MAX_ITEM_NAME_LEN,
    MAX_TAG_COUNT,
    MAX_TAG_LEN,
    normalize_tags,
)
from ...utils import get_main_icon
from ..mod_browser.auth import AuthManager
from ..mod_editor.components import CustomSizeGrip
from ..theme import UiIcon, get_active_palette, get_themed_icon
from ..title_bar import CustomTitleBar

if TYPE_CHECKING:
    from pathlib import Path
    from PySide6.QtGui import QResizeEvent
    from ...core.mod_manager import ModEntryInfo, ModPack

_ROLE_ITEM_ID: int = int(Qt.ItemDataRole.UserRole)
_ROLE_IS_PACK: int = int(Qt.ItemDataRole.UserRole) + 1
_ROLE_IS_ENABLED: int = int(Qt.ItemDataRole.UserRole) + 2


class CollectionEditorDialog(QDialog):
    """Frameless dialog to create or edit a local ModCollection."""

    def __init__(
        self,
        mods_dir: Path,
        collection_manager: ModCollectionManager,
        *,
        existing: Optional[ModCollection] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        title: str = "Edit Collection" if existing is not None else "New Collection"
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowIcon(get_main_icon())
        self.mods_dir: Path = mods_dir
        self.collection_manager: ModCollectionManager = collection_manager
        self._existing: Optional[ModCollection] = existing
        self._setup_ui(title)
        self._populate_items()
        self._update_count_label()

    def _setup_ui(self, title: str) -> None:
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setMinimumSize(560, 560)
        self.resize(600, 620)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.title_bar = CustomTitleBar(self, title)
        root.addWidget(self.title_bar)

        body = QWidget(self)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        name_lbl = QLabel("Collection Name:")
        name_lbl.setObjectName("SectionHeader")
        layout.addWidget(name_lbl)

        self.name_edit = QLineEdit()
        self.name_edit.setMaxLength(MAX_ITEM_NAME_LEN)
        self.name_edit.setPlaceholderText("e.g., Cozy Winter Setup")
        if self._existing is not None:
            self.name_edit.setText(self._existing.name)
        layout.addWidget(self.name_edit)

        desc_lbl = QLabel("Description:")
        desc_lbl.setObjectName("SectionHeader")
        layout.addWidget(desc_lbl)

        self.desc_edit = QPlainTextEdit()
        self.desc_edit.setPlaceholderText(
            "Describe the theme or experience this collection creates..."
        )
        self.desc_edit.setFixedHeight(64)
        if self._existing is not None:
            self.desc_edit.setPlainText(self._existing.description)
        layout.addWidget(self.desc_edit)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(10)

        author_col = QVBoxLayout()
        author_col.setSpacing(4)
        author_lbl = QLabel("Author:")
        author_lbl.setObjectName("SectionHeader")
        self.author_edit = QLineEdit()
        self.author_edit.setMaxLength(MAX_CREATOR_HANDLE_LEN)
        self.author_edit.setPlaceholderText("Creator name")
        auth: AuthManager = AuthManager.get()
        is_account_locked: bool = auth.is_signed_in_account
        account_name: str = auth.get_creator_name()
        if self._existing is not None:
            existing_author: str = self._existing.author.strip()
            if is_account_locked and (
                not existing_author or
                existing_author.lower() == account_name.lower()
            ):
                initial_author = account_name
            else:
                initial_author = self._existing.author
        else:
            initial_author = account_name
        self.author_edit.setText(initial_author)
        if is_account_locked:
            self.author_edit.setReadOnly(True)
            self.author_edit.setObjectName("ReadOnlyInput")
            if (
                self._existing is not None and
                self._existing.author.strip() and
                self._existing.author.strip().lower() != account_name.lower()
            ):
                lock_tip = (
                    "Author handle is locked while signed in. "
                    "Publishing will attribute to your signed-in account."
                )
            else:
                lock_tip = (
                    "Locked to your signed-in account handle. "
                    "Change your handle in Settings -> Profile."
                )
            self.author_edit.setToolTip(lock_tip)
            lock_action = self.author_edit.addAction(
                get_themed_icon(
                    UiIcon.SHIELD, size=14, color=get_active_palette().helper_text
                ),
                QLineEdit.ActionPosition.TrailingPosition,
            )
            lock_action.setToolTip(lock_tip)
        author_col.addWidget(author_lbl)
        author_col.addWidget(self.author_edit)

        tags_col = QVBoxLayout()
        tags_col.setSpacing(4)
        tags_lbl = QLabel("Tags (comma-separated):")
        tags_lbl.setObjectName("SectionHeader")
        self.tags_edit = QLineEdit()
        self.tags_edit.setPlaceholderText("cozy, winter, showcase")
        if self._existing is not None and self._existing.tags:
            self.tags_edit.setText(", ".join(self._existing.tags))
        tags_col.addWidget(tags_lbl)
        tags_col.addWidget(self.tags_edit)

        meta_row.addLayout(author_col, stretch=1)
        meta_row.addLayout(tags_col, stretch=1)
        layout.addLayout(meta_row)

        picker_header = QHBoxLayout()
        picker_header.setSpacing(8)
        picker_lbl = QLabel("Included Modpacks and Mods:")
        picker_lbl.setObjectName("SectionHeader")
        picker_header.addWidget(picker_lbl)
        picker_header.addStretch()

        self.count_label = QLabel("0 pack(s), 0 mod(s) selected")
        self.count_label.setObjectName("HelperText")
        picker_header.addWidget(self.count_label)
        layout.addLayout(picker_header)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(6)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Filter packs and mods...")
        self.search_edit.textChanged.connect(self._apply_filter)
        filter_row.addWidget(self.search_edit, stretch=1)

        sel_all_btn = QPushButton("Select All")
        sel_all_btn.clicked.connect(lambda: self._bulk_check(mode="all"))
        sel_enabled_btn = QPushButton("Currently Enabled")
        sel_enabled_btn.clicked.connect(lambda: self._bulk_check(mode="enabled"))
        clear_btn = QPushButton("Clear")
        clear_btn.clicked.connect(lambda: self._bulk_check(mode="none"))
        filter_row.addWidget(sel_all_btn)
        filter_row.addWidget(sel_enabled_btn)
        filter_row.addWidget(clear_btn)
        layout.addLayout(filter_row)

        self.items_list = QListWidget()
        self.items_list.itemChanged.connect(lambda _item: self._update_count_label())
        layout.addWidget(self.items_list, stretch=1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Save Collection")
        save_btn.setObjectName("PrimaryBtn")
        save_btn.clicked.connect(self._on_save_clicked)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        layout.addLayout(btn_row)

        root.addWidget(body, stretch=1)

        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )

    def _populate_items(self) -> None:
        self.items_list.blockSignals(True)
        self.items_list.clear()

        settings_mgr = SettingsManager.get()
        packs: dict[str, ModPack] = get_available_packs(
            self.mods_dir, IGNORED_MOD_FOLDERS, include_disabled=True
        )
        entries: list[ModEntryInfo] = get_detailed_mod_list(
            self.mods_dir, IGNORED_MOD_FOLDERS, include_disabled=True
        )
        pack_counts: dict[str, int] = {}
        for e in entries:
            if e.pack_id:
                pack_counts[e.pack_id] = pack_counts.get(e.pack_id, 0) + 1

        selected_packs: set[str] = (
            set(self._existing.packs) if self._existing is not None else set()
        )
        selected_mods: set[str] = (
            set(self._existing.mods) if self._existing is not None else set()
        )

        # Installed modpacks
        for pid, pack in sorted(packs.items(), key=lambda kv: kv[1].name.lower()):
            cnt: int = pack_counts.get(pid, 0)
            is_enabled: bool = not settings_mgr.is_pack_disabled(pid)
            state_txt: str = "" if is_enabled else " • Disabled"
            item = QListWidgetItem(
                f"[Pack] {pack.name} ({cnt} {'mod' if cnt == 1 else 'mods'}{state_txt})"
            )
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked if pid in selected_packs else Qt.CheckState.Unchecked
            )
            item.setData(_ROLE_ITEM_ID, pid)
            item.setData(_ROLE_IS_PACK, True)
            item.setData(_ROLE_IS_ENABLED, is_enabled)
            item.setToolTip(f"Pack ID: {pid}")
            self.items_list.addItem(item)

        # Installed standalone mods
        standalone: list[ModEntryInfo] = [e for e in entries if e.pack_id is None]
        for entry in sorted(standalone, key=lambda e: e.display_name.lower()):
            is_enabled = not settings_mgr.is_mod_disabled(entry.mod_id)
            state_txt = "" if is_enabled else " • Disabled"
            item = QListWidgetItem(
                f"[Mod] {entry.display_name} "
                f"({entry.entity_type.capitalize()}{state_txt})"
            )
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked
                if entry.mod_id in selected_mods
                else Qt.CheckState.Unchecked
            )
            item.setData(_ROLE_ITEM_ID, entry.mod_id)
            item.setData(_ROLE_IS_PACK, False)
            item.setData(_ROLE_IS_ENABLED, is_enabled)
            item.setToolTip(f"Mod ID: {entry.mod_id}")
            self.items_list.addItem(item)

        # Preserve any missing (uninstalled) IDs already in the collection
        installed_pack_ids: set[str] = set(packs.keys())
        installed_mod_ids: set[str] = {e.mod_id for e in entries}
        for missing_pid in sorted(selected_packs - installed_pack_ids):
            item = QListWidgetItem(f"[Missing Pack] {missing_pid}")
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            item.setForeground(QColor("#f87171"))
            item.setData(_ROLE_ITEM_ID, missing_pid)
            item.setData(_ROLE_IS_PACK, True)
            item.setData(_ROLE_IS_ENABLED, False)
            self.items_list.addItem(item)

        for missing_mid in sorted(selected_mods - installed_mod_ids):
            item = QListWidgetItem(f"[Missing Mod] {missing_mid}")
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            item.setForeground(QColor("#f87171"))
            item.setData(_ROLE_ITEM_ID, missing_mid)
            item.setData(_ROLE_IS_PACK, False)
            item.setData(_ROLE_IS_ENABLED, False)
            self.items_list.addItem(item)

        self.items_list.blockSignals(False)

    def _apply_filter(self, text: str) -> None:
        query: str = text.strip().lower()
        for row in range(self.items_list.count()):
            item: QListWidgetItem = self.items_list.item(row)
            if item is None:
                continue
            item_id: str = str(item.data(_ROLE_ITEM_ID) or "").lower()
            visible: bool = (
                not query or query in item.text().lower() or query in item_id
            )
            item.setHidden(not visible)

    def _bulk_check(self, *, mode: str) -> None:
        self.items_list.blockSignals(True)
        for row in range(self.items_list.count()):
            item: QListWidgetItem = self.items_list.item(row)
            if item is None or item.isHidden():
                continue
            if mode == "all":
                item.setCheckState(Qt.CheckState.Checked)
            elif mode == "none":
                item.setCheckState(Qt.CheckState.Unchecked)
            elif mode == "enabled":
                is_en: bool = bool(item.data(_ROLE_IS_ENABLED))
                item.setCheckState(
                    Qt.CheckState.Checked if is_en else Qt.CheckState.Unchecked
                )
        self.items_list.blockSignals(False)
        self._update_count_label()

    def _update_count_label(self) -> None:
        pack_cnt: int = 0
        mod_cnt: int = 0
        for row in range(self.items_list.count()):
            item: QListWidgetItem = self.items_list.item(row)
            if item is None or item.checkState() != Qt.CheckState.Checked:
                continue
            if bool(item.data(_ROLE_IS_PACK)):
                pack_cnt += 1
            else:
                mod_cnt += 1
        self.count_label.setText(f"{pack_cnt} pack(s), {mod_cnt} mod(s) selected")

    def _on_save_clicked(self) -> None:
        if not self.name_edit.text().strip():
            QMessageBox.warning(
                self, "Missing Name", "Please enter a name for the collection."
            )
            self.name_edit.setFocus()
            return
        desc: str = self.desc_edit.toPlainText().strip()
        if len(desc) > MAX_DESCRIPTION_LEN:
            QMessageBox.warning(
                self,
                "Description Too Long",
                f"Description must be {MAX_DESCRIPTION_LEN} characters or fewer.",
            )
            self.desc_edit.setFocus()
            return
        raw_tags: list[str] = [
            t.strip() for t in self.tags_edit.text().split(",") if t.strip()
        ]
        if len(raw_tags) > MAX_TAG_COUNT:
            QMessageBox.warning(
                self,
                "Too Many Tags",
                f"Collections support at most {MAX_TAG_COUNT} tags.",
            )
            self.tags_edit.setFocus()
            return
        if any(len(t) > MAX_TAG_LEN for t in raw_tags):
            QMessageBox.warning(
                self,
                "Tag Too Long",
                f"Each tag must be {MAX_TAG_LEN} characters or fewer.",
            )
            self.tags_edit.setFocus()
            return
        self.accept()

    def build_collection(self) -> ModCollection:
        """Constructs a ModCollection from the dialog's current form state."""
        name: str = self.name_edit.text().strip()
        packs: list[str] = []
        mods: list[str] = []
        for row in range(self.items_list.count()):
            item: QListWidgetItem = self.items_list.item(row)
            if item is None or item.checkState() != Qt.CheckState.Checked:
                continue
            item_id: str = str(item.data(_ROLE_ITEM_ID) or "").strip()
            if not item_id:
                continue
            if bool(item.data(_ROLE_IS_PACK)):
                packs.append(item_id)
            else:
                mods.append(item_id)

        col_id: str = (
            self._existing.id
            if self._existing is not None
            else self.collection_manager.make_unique_id(name)
        )
        raw_tags: list[str] = normalize_tags(self.tags_edit.text())
        auth: AuthManager = AuthManager.get()
        account_name: str = auth.get_creator_name()
        if auth.is_signed_in_account and (
            self._existing is None or
            not self._existing.author.strip() or
            self._existing.author.strip().lower() == account_name.lower()
        ):
            author_val: str = account_name
        else:
            author_val = self.author_edit.text().strip()
        return ModCollection(
            id=col_id,
            name=name,
            description=self.desc_edit.toPlainText().strip(),
            author=author_val,
            tags=raw_tags,
            packs=packs,
            mods=mods,
            created_at=self._existing.created_at if self._existing is not None else "",
        )
