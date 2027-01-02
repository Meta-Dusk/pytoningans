"""Searchable, sortable Catalogue-style popup dialog for picking a mod to spawn."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..mod_editor.components import CustomSizeGrip
from ..theme import (
    IconLabel,
    PillGroupWidget,
    PillTone,
    UiIcon,
    entity_type_pill_tone,
    get_themed_pixmap,
)
from ..title_bar import CustomTitleBar
from .catalog_widget import ModCatalogTableWidget
from .previews import (
    clear_mod_preview_cache,
    load_folder_preview_pixmap,
    load_mod_preview_pixmap,
)

if TYPE_CHECKING:
    from PySide6.QtGui import QResizeEvent
    from ...core.mod_manager import ModManager
    from ...core.mod_manager.discovery import ModEntryInfo
    from .models import CatalogFolderInfo


class ModPickerPopup(QDialog):
    """
    Searchable, sortable Catalogue-style popup with an inline sprite preview
    for picking a mod to spawn.
    """

    def __init__(
        self,
        mod_manager: ModManager,
        *,
        initial_category: str = "all",
        current_mod_id: Optional[str] = None,
        parent: Optional[QWidget] = None,
        defer_initial_populate: bool = False,
    ) -> None:
        super().__init__(parent)
        self.mod_manager: ModManager = mod_manager
        self.selected_mod_id: Optional[str] = current_mod_id
        self.outdated_confirmed: bool = False
        self._initial_category: str = initial_category
        self._initial_mod_id: Optional[str] = current_mod_id

        self.setWindowTitle("Select Mod to Spawn")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.resize(960, 540)
        self.setMinimumSize(680, 400)

        self._setup_ui()
        if not defer_initial_populate:
            self.finish_initial_populate()

        self.grip = CustomSizeGrip(self)
        self.grip.setFixedSize(16, 16)

    def finish_initial_populate(self) -> None:
        """Populates the catalog table and updates the initial preview card."""
        self.catalog_table.populate(
            self.mod_manager.get_detailed_mod_list(),
            packs=self.mod_manager.get_available_packs(),
        )
        self.catalog_table.set_type_filter(self._initial_category)
        if self._initial_mod_id is not None:
            self.catalog_table.select_mod_id(self._initial_mod_id)
        self._update_preview()

    def _setup_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self.title_bar = CustomTitleBar(self, "Select Mod to Spawn")
        root_layout.addWidget(self.title_bar)

        content = QWidget()
        content_layout = QHBoxLayout(content)
        content_layout.setContentsMargins(14, 14, 14, 14)
        content_layout.setSpacing(14)

        self.catalog_table = ModCatalogTableWidget(self, show_empty_packs=False)
        self.catalog_table.selection_changed.connect(self._update_preview)
        self.catalog_table.mod_activated.connect(self._on_mod_activated)
        self.catalog_table.refresh_requested.connect(self._on_refresh_clicked)
        content_layout.addWidget(self.catalog_table, stretch=3)

        # Right column: Quick Inline Preview + Confirm/Cancel
        preview_card = QFrame()
        preview_card.setObjectName("ActionRow")
        preview_card.setFixedWidth(230)
        preview_layout = QVBoxLayout(preview_card)
        preview_layout.setContentsMargins(12, 12, 12, 12)
        preview_layout.setSpacing(8)

        preview_hdr = QLabel("Preview:")
        preview_hdr.setObjectName("SectionHeader")
        preview_layout.addWidget(preview_hdr)

        preview_scroll = QScrollArea()
        preview_scroll.setObjectName("TransparentScrollArea")
        preview_scroll.setWidgetResizable(True)
        preview_scroll.setFrameShape(QFrame.Shape.NoFrame)
        preview_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        preview_scroll.viewport().setObjectName("TransparentScrollContent")

        preview_inner = QWidget()
        preview_inner.setObjectName("TransparentScrollContent")
        preview_inner_layout = QVBoxLayout(preview_inner)
        preview_inner_layout.setContentsMargins(0, 0, 4, 0)
        preview_inner_layout.setSpacing(8)

        self.preview_thumb = QLabel("No Preview")
        self.preview_thumb.setFixedSize(112, 112)
        self.preview_thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_thumb.setObjectName("ThumbPreviewBox")
        preview_inner_layout.addWidget(
            self.preview_thumb, alignment=Qt.AlignmentFlag.AlignCenter
        )

        self.preview_name_lbl = QLabel("No mod selected")
        self.preview_name_lbl.setMinimumWidth(0)
        self.preview_name_lbl.setWordWrap(True)
        self.preview_name_lbl.setStyleSheet("font-weight: bold; font-size: 13px;")
        preview_inner_layout.addWidget(self.preview_name_lbl)

        self.preview_meta_pills = PillGroupWidget(preview_inner)
        preview_inner_layout.addWidget(self.preview_meta_pills)

        self.preview_desc_lbl = QLabel("")
        self.preview_desc_lbl.setMinimumWidth(0)
        self.preview_desc_lbl.setObjectName("HelperText")
        self.preview_desc_lbl.setWordWrap(True)
        self.preview_desc_lbl.hide()
        preview_inner_layout.addWidget(self.preview_desc_lbl)

        self.preview_tags_pills = PillGroupWidget(preview_inner)
        preview_inner_layout.addWidget(self.preview_tags_pills)

        self.preview_warning_lbl = IconLabel(
            "", icon_name=UiIcon.WARNING, icon_size=14, icon_color="#fbbf24"
        )
        self.preview_warning_lbl.setMinimumWidth(0)
        self.preview_warning_lbl.setWordWrap(True)
        self.preview_warning_lbl.setStyleSheet(
            "IconLabel { background-color: rgba(217, 119, 6, 36); "
            "border: 1px solid #d97706; border-radius: 4px; padding: 4px 6px; }"
        )
        self.preview_warning_lbl.set_text_style("color: #fbbf24;")
        self.preview_warning_lbl.hide()
        preview_inner_layout.addWidget(self.preview_warning_lbl)

        preview_inner_layout.addStretch()
        preview_scroll.setWidget(preview_inner)
        preview_layout.addWidget(preview_scroll, stretch=1)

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

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.grip.move(
            self.width() - self.grip.width(),
            self.height() - self.grip.height(),
        )
        self.grip.raise_()

    def refresh_from_manager(self, force_refresh: bool = False) -> None:
        """Refreshes picker entries while preserving current folder and selection."""
        if force_refresh:
            clear_mod_preview_cache()
        self.catalog_table.populate(
            self.mod_manager.get_detailed_mod_list(force_refresh=force_refresh),
            packs=self.mod_manager.get_available_packs(),
        )
        self._update_preview()

    def _on_refresh_clicked(self) -> None:
        self.refresh_from_manager(force_refresh=True)

    def _update_preview(self) -> None:
        folder: Optional[CatalogFolderInfo] = self.catalog_table.get_selected_folder()
        if folder is not None:
            pix = load_folder_preview_pixmap(folder, size=96)
            if not pix.isNull():
                self.preview_thumb.setText("")
                self.preview_thumb.setPixmap(pix)
            else:
                self.preview_thumb.setText("")
                self.preview_thumb.setPixmap(
                    get_themed_pixmap(
                        UiIcon.FOLDER if folder.is_standalone else UiIcon.PACK,
                        size=48,
                    )
                )

            self.preview_name_lbl.setText(folder.name)
            folder_pills: list[tuple[str, PillTone]] = [
                (
                    "Standalone Mods" if folder.is_standalone else "Modpack",
                    PillTone.NEUTRAL if folder.is_standalone else PillTone.PACK,
                ),
                (
                    f"{len(folder.entries)} {'mod' if len(folder.entries) == 1 else 'mods'}",
                    PillTone.INFO,
                ),
            ]
            if folder.version:
                folder_pills.append((f"v{folder.version}", PillTone.MUTED))
            if not folder.is_standalone:
                folder_pills.append(
                    (f"App v{folder.app_version}", PillTone.MUTED)
                    if folder.app_version
                    else ("Legacy", PillTone.WARNING)
                )
            if folder.author:
                folder_pills.append((f"by {folder.author}", PillTone.NEUTRAL))
            self.preview_meta_pills.set_pills(folder_pills)

            if folder.description.strip():
                self.preview_desc_lbl.setText(folder.description.strip())
                self.preview_desc_lbl.show()
            else:
                self.preview_desc_lbl.hide()

            if folder.tags:
                tag_pills: list[tuple[str, PillTone]] = [
                    (t, PillTone.TAG) for t in folder.tags[:6]
                ]
                if len(folder.tags) > 6:
                    tag_pills.append((f"+{len(folder.tags) - 6}", PillTone.MUTED))
                self.preview_tags_pills.set_pills(tag_pills)
            else:
                self.preview_tags_pills.clear()

            if folder.is_outdated and folder.outdated_reason:
                self.preview_warning_lbl.setText(f"Outdated: {folder.outdated_reason}")
                self.preview_warning_lbl.show()
            else:
                self.preview_warning_lbl.hide()

            self.select_btn.setText("Open Folder")
            self.select_btn.setEnabled(True)
            return

        entry: Optional[ModEntryInfo] = self.catalog_table.get_selected_entry()
        if entry is None:
            self.preview_thumb.setPixmap(QPixmap())
            self.preview_thumb.setText("No Selection")
            self.preview_name_lbl.setText("No mod selected")
            self.preview_meta_pills.clear()
            self.preview_desc_lbl.hide()
            self.preview_tags_pills.clear()
            self.preview_warning_lbl.hide()
            self.select_btn.setText("Select Mod")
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
        entry_pills: list[tuple[str, PillTone]] = [
            (entry.entity_type.capitalize(), entity_type_pill_tone(entry.entity_type)),
            (
                (f"Pack: {entry.pack_name}", PillTone.PACK)
                if entry.pack_name
                else ("Standalone", PillTone.NEUTRAL)
            ),
            (
                (
                    f"v{entry.app_version}",
                    PillTone.WARNING if entry.is_outdated else PillTone.MUTED,
                )
                if entry.app_version
                else (f"Legacy (cfg v{entry.config_version})", PillTone.WARNING)
            ),
        ]
        self.preview_meta_pills.set_pills(entry_pills)
        self.preview_desc_lbl.hide()
        if entry.tags:
            tag_pills = [(t, PillTone.TAG) for t in entry.tags[:6]]
            if len(entry.tags) > 6:
                tag_pills.append((f"+{len(entry.tags) - 6}", PillTone.MUTED))
            self.preview_tags_pills.set_pills(tag_pills)
        else:
            self.preview_tags_pills.clear()
        if entry.is_outdated and entry.outdated_reason:
            self.preview_warning_lbl.setText(f"Outdated: {entry.outdated_reason}")
            self.preview_warning_lbl.show()
        else:
            self.preview_warning_lbl.hide()
        self.select_btn.setText("Select Mod")
        self.select_btn.setEnabled(True)

    def _confirm_if_outdated(self, entry: Optional[ModEntryInfo]) -> bool:
        if entry is None or not entry.is_outdated:
            self.outdated_confirmed = False
            return True
        reply = QMessageBox.warning(
            self,
            "Outdated Mod Selected",
            f"'{entry.display_name}' may not be fully compatible with this version of PyToNingans.\n\n"
            f"{entry.outdated_reason}\n\n"
            "Do you want to select it anyway?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.outdated_confirmed = True
            return True
        return False

    def _on_mod_activated(self, mod_id: str) -> None:
        entry: Optional[ModEntryInfo] = self.catalog_table._entries_by_id.get(mod_id)
        if not self._confirm_if_outdated(entry):
            return
        self.selected_mod_id = mod_id
        self.accept()

    def _on_confirm_clicked(self) -> None:
        folder: Optional[CatalogFolderInfo] = self.catalog_table.get_selected_folder()
        if folder is not None:
            self.catalog_table.enter_folder(folder.folder_key)
            return
        mod_id: Optional[str] = self.catalog_table.get_selected_mod_id()
        if mod_id is not None:
            entry: Optional[ModEntryInfo] = self.catalog_table.get_selected_entry()
            if not self._confirm_if_outdated(entry):
                return
            self.selected_mod_id = mod_id
            self.accept()
