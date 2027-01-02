"""
PyToNingans Mod Creation Dialog
===============================
Provides an interactive creation wizard for standalone entity/item/structure mods,
new modpack containers with shared controllers, and adding child entities into modpacks.
"""
from __future__ import annotations

import json, re, shutil
from pathlib import Path
from typing import TYPE_CHECKING, Optional, Any

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QVBoxLayout,
    QWidget, QTextEdit
)

from ..core.api.modpack import ModPackConfig, ModPackType, get_pack_type_display
from ..core.config_schema import ModConfig
from ..core.constants import (
    AnimationMeta, EntityState, EntityType, ItemState, StructureState
)
from ..core.mod_manager import (
    build_pack_script_boilerplate, get_available_packs, sync_pack_manifest,
)
from ..core.validation import MAX_CREATOR_HANDLE_LEN
from ..utils.paths import get_app_version
from .theme import UiIcon, get_active_palette, get_themed_icon
from .title_bar import CustomTitleBar
from .hints import clean_hint_title, create_hint_widget, hint_spec_from_text
from .mod_browser.auth import AuthManager

if TYPE_CHECKING:
    from PySide6.QtGui import QDragEnterEvent, QDropEvent
    from ..core.mod_manager import ModPack


class ModCreationDialog(QDialog):
    """Wizard for creating standalone mods, new modpack bundles, or child entities in modpacks."""

    def __init__(self, mods_dir: str | Path, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.mods_dir: Path = Path(mods_dir)
        self.selected_image_path: Optional[Path] = None
        self.new_mod_folder: str = ""
        self.is_pack_creation: bool = False
        self.created_pack_type: ModPackType = ModPackType.CONTENT

        self._setup_ui()
        self._on_mode_changed(0)

    def _setup_ui(self) -> None:
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.resize(520, 600)
        self.setAcceptDrops(True)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0); main_layout.setSpacing(0)

        self.title_bar = CustomTitleBar(self, "Create New Mod or Modpack", can_minimize=False, can_maximize=False)
        main_layout.addWidget(self.title_bar)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(20, 20, 20, 20); layout.setSpacing(10)

        # Creation Mode Selector
        mode_layout = QHBoxLayout()
        mode_layout.addWidget(QLabel("<b>Creation Target:</b>"))
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Standalone Mod (Single Object)", userData="standalone")
        self.mode_combo.addItem("New Modpack (Content Bundle)", userData="new_pack")
        self.mode_combo.addItem("Add Object into Existing Modpack", userData="pack_child")
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        mode_layout.addWidget(self.mode_combo, stretch=1)
        layout.addLayout(mode_layout)

        form = QFormLayout()

        # Pack Type selector (only shown when creating a new pack)
        self.pack_type_combo = QComboBox()
        self.pack_type_combo.addItem(
            "Content Pack (Entities, Items, Structures)", userData=ModPackType.CONTENT
        )
        self.pack_type_combo.addItem(
            "UI / Tool Pack (Custom Windows, HUDs, Menus)", userData=ModPackType.UI
        )
        self.pack_type_combo.addItem(
            "Library Pack (Shared Python Helpers & APIs)", userData=ModPackType.LIBRARY
        )
        self.pack_type_combo.addItem(
            "Extension Pack (World Hooks, Physics & Effects)",
            userData=ModPackType.EXTENSION,
        )
        self.pack_type_combo.currentIndexChanged.connect(self._on_pack_type_changed)
        self.pack_type_row = self._add_form_row(
            form,
            "Pack Type:",
            self.pack_type_combo,
            "Choose whether this pack bundles spawnable content, UI tools, shared library APIs, or world extensions.",
        )

        # Target Pack selector (only shown when adding to existing pack)
        self.pack_selector_combo = QComboBox()
        self.pack_selector_row = self._add_form_row(
            form, "Target Modpack:", self.pack_selector_combo,
            "Select which installed modpack will contain this new entity."
        )

        # Sub-folder category (only shown when adding to existing pack)
        self.sub_cat_combo = QComboBox()
        self.sub_cat_combo.addItem("entities", "entities")
        self.sub_cat_combo.addItem("items", "items")
        self.sub_cat_combo.addItem("structures", "structures")
        self.sub_cat_row = self._add_form_row(
            form, "Category Folder:", self.sub_cat_combo,
            "Subfolder inside the modpack where files will be stored."
        )

        # Common inputs: folder and name
        self.folder_input = QLineEdit()
        self.folder_input.setPlaceholderText("e.g. my_cool_entity")
        self.folder_row = self._add_form_row(
            form, "Folder / ID:", self.folder_input,
            "Internal folder name on disk (letters, numbers, hyphens, and underscores only)."
        )

        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("e.g. My Cool Entity")
        self.name_row = self._add_form_row(
            form, "Display Name:", self.name_input,
            "Human-readable title displayed in menus."
        )

        # Creator / Author handle and Description
        auth: AuthManager = AuthManager.get()
        is_account_locked: bool = auth.is_signed_in_account
        default_author: str = auth.get_creator_name()
        self.author_input = QLineEdit(default_author)
        self.author_input.setMaxLength(MAX_CREATOR_HANDLE_LEN)
        self.author_input.setPlaceholderText("e.g. YourName")
        author_hint: str = (
            "Your creator handle or username (defaults to your Profile setting)."
        )
        if is_account_locked:
            lock_tip: str = (
                "Locked to your signed-in account handle. "
                "Change your handle in Settings -> Profile."
            )
            self.author_input.setReadOnly(True)
            self.author_input.setObjectName("ReadOnlyInput")
            self.author_input.setToolTip(lock_tip)
            lock_action = self.author_input.addAction(
                get_themed_icon(
                    UiIcon.SHIELD, size=14, color=get_active_palette().helper_text
                ),
                QLineEdit.ActionPosition.TrailingPosition,
            )
            lock_action.setToolTip(lock_tip)
            author_hint = (
                "Locked to your signed-in account handle. "
                "Update it in Settings -> Profile if you want to rename your account."
            )
        self.author_row = self._add_form_row(
            form, "Author Handle:", self.author_input, author_hint
        )

        self.desc_input = QTextEdit()
        self.desc_input.setPlaceholderText("Brief description of the modpack and its contents...")
        self.desc_input.setMaximumHeight(65)
        self.desc_row = self._add_form_row(
            form, "Pack Description:", self.desc_input,
            "Short summary of what this pack provides."
        )

        # Entity specific fields: Grid dimensions and Entity Type
        self.cols_spin = QSpinBox()
        self.cols_spin.setRange(1, 999); self.cols_spin.setValue(4)
        self.cols_row = self._add_form_row(
            form, "Authoring Columns:", self.cols_spin,
            "Columns dividing the sprite sheet evenly (used to compute base tile width)."
        )

        self.rows_spin = QSpinBox()
        self.rows_spin.setRange(1, 999)
        self.rows_spin.setValue(len(EntityState))
        self.rows_row = self._add_form_row(
            form, "Authoring Rows:", self.rows_spin,
            "Rows dividing the sprite sheet evenly (used to compute base tile height)."
        )

        self.type_combo = QComboBox()
        self.type_combo.addItem("Living Entity", userData=EntityType.ENTITY)
        self.type_combo.addItem("Static Structure (Single Sprite)", userData="static_structure")
        self.type_combo.addItem("Animated Structure (Multi-State)", userData="animated_structure")
        self.type_combo.addItem("Static Item (Single Sprite)", userData="static_item")
        self.type_combo.addItem("Animated Item (Multi-State)", userData="animated_item")
        self.type_combo.currentIndexChanged.connect(self._on_type_changed)
        self.type_row = self._add_form_row(form, "Entity Type:", self.type_combo)

        layout.addLayout(form)

        # Sprite Sheet Selection (Entity / Item / Structure only)
        self.sprite_widget = QWidget()
        sprite_box = QVBoxLayout(self.sprite_widget)
        sprite_box.setContentsMargins(0, 0, 0, 0); sprite_box.setSpacing(6)

        img_layout = QHBoxLayout()
        self.img_btn = QPushButton("Select Sprite Sheet (.png)")
        self.img_btn.clicked.connect(self._select_image)
        self.img_label = QLabel("No image selected")
        img_layout.addWidget(self.img_btn)
        img_layout.addWidget(self.img_label, stretch=1)
        sprite_box.addLayout(img_layout)

        # Image Preview Box
        self.preview_label = QLabel("Drag and Drop PNG here\nor use the button above")
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_label.setStyleSheet("border: 2px dashed #888; color: #888; border-radius: 5px;")
        self.preview_label.setMinimumHeight(150)
        sprite_box.addWidget(self.preview_label)

        layout.addWidget(self.sprite_widget)
        layout.addStretch()

        # Dialog Buttons
        btn_layout = QHBoxLayout()
        self.create_btn = QPushButton("Create Mod"); self.create_btn.clicked.connect(self._create_mod)
        self.cancel_btn = QPushButton("Cancel"); self.cancel_btn.clicked.connect(self.reject)

        btn_layout.addStretch()
        btn_layout.addWidget(self.cancel_btn)
        btn_layout.addWidget(self.create_btn)
        layout.addLayout(btn_layout)

        main_layout.addWidget(content)

    def _add_form_row(
        self, form: QFormLayout, label_text: str, field_widget: QWidget, tooltip: str = ""
    ) -> tuple[QWidget, QWidget]:
        if tooltip:
            lbl = self._create_info_label(label_text, tooltip)
        else:
            lbl = QLabel(label_text)
        form.addRow(lbl, field_widget)
        return lbl, field_widget

    def _set_row_visible(self, row: tuple[QWidget, QWidget], visible: bool) -> None:
        row[0].setVisible(visible)
        row[1].setVisible(visible)

    def _on_mode_changed(self, _: int) -> None:
        mode: str = self.mode_combo.currentData()
        is_pack: bool = mode == "new_pack"
        is_child: bool = mode == "pack_child"

        # Visibility toggles
        self._set_row_visible(self.pack_type_row, is_pack)
        self._set_row_visible(self.pack_selector_row, is_child)
        self._set_row_visible(self.sub_cat_row, is_child)
        self._set_row_visible(self.author_row, not is_child)
        self._set_row_visible(self.desc_row, is_pack)
        self._set_row_visible(self.cols_row, not is_pack)
        self._set_row_visible(self.rows_row, not is_pack)
        self._set_row_visible(self.type_row, not is_pack)
        self.sprite_widget.setVisible(not is_pack)

        if is_pack:
            self.create_btn.setText("Create Modpack")
            self._on_pack_type_changed(self.pack_type_combo.currentIndex())
        elif is_child:
            self.create_btn.setText("Add to Modpack")
            self.folder_input.setPlaceholderText("e.g. goblin_warrior")
            self.name_input.setPlaceholderText("e.g. Goblin Warrior")
            self._populate_pack_selector()
        else:
            self.create_btn.setText("Create Mod")
            self.folder_input.setPlaceholderText("e.g. my_cool_entity")
            self.name_input.setPlaceholderText("e.g. My Cool Entity")

    def _on_pack_type_changed(self, _: int) -> None:
        if self.mode_combo.currentData() != "new_pack":
            return
        pack_type: ModPackType = (
            self.pack_type_combo.currentData() or ModPackType.CONTENT
        )
        if pack_type == ModPackType.UI:
            self.folder_input.setPlaceholderText("e.g. my_overlay_tool")
            self.name_input.setPlaceholderText("e.g. My Overlay Tool")
            self.desc_input.setPlaceholderText(
                "Custom UI / tool pack providing windows, overlays, or Control Panel actions..."
            )
        elif pack_type == ModPackType.LIBRARY:
            self.folder_input.setPlaceholderText("e.g. shared_helpers_lib")
            self.name_input.setPlaceholderText("e.g. Shared Helpers Library")
            self.desc_input.setPlaceholderText(
                "Reusable Python helper API shared across dependent mods and packs..."
            )
        elif pack_type == ModPackType.EXTENSION:
            self.folder_input.setPlaceholderText("e.g. ambient_weather_ext")
            self.name_input.setPlaceholderText("e.g. Ambient Weather Extension")
            self.desc_input.setPlaceholderText(
                "Engine / world extension adding hooks, ambient effects, or behaviors..."
            )
        else:
            self.folder_input.setPlaceholderText("e.g. fantasy_creatures_pack")
            self.name_input.setPlaceholderText("e.g. Fantasy Creatures Pack")
            self.desc_input.setPlaceholderText(
                "Brief description of the modpack and its contents..."
            )

    def _populate_pack_selector(self) -> None:
        self.pack_selector_combo.clear()
        packs: dict[str, ModPack] = get_available_packs(self.mods_dir)
        for pack_id, pack in packs.items():
            type_label: str = get_pack_type_display(pack.pack_type)
            self.pack_selector_combo.addItem(
                f"{pack.name} ({pack_id}) [{type_label}]", userData=pack_id
            )
        if self.pack_selector_combo.count() == 0:
            self.pack_selector_combo.addItem("No existing modpacks found", userData=None)

    def _on_type_changed(self, _: int) -> None:
        selected_type: str = self.type_combo.currentData()
        match selected_type:
            case "static_structure":
                self.cols_spin.setValue(1)
                self.rows_spin.setValue(1)
            case "animated_structure" | EntityType.STRUCTURE:
                self.cols_spin.setValue(4)
                self.rows_spin.setValue(len(StructureState))
            case "static_item":
                self.cols_spin.setValue(1)
                self.rows_spin.setValue(1)
            case "animated_item":
                self.cols_spin.setValue(4)
                self.rows_spin.setValue(len(ItemState))
            case _:
                self.cols_spin.setValue(4)
                self.rows_spin.setValue(len(EntityState))

    def _create_info_label(self, text: str, tooltip_text: str) -> QWidget:
        lbl = QLabel(text)
        spec = hint_spec_from_text(
            clean_hint_title(text, fallback="New Mod"),
            tooltip_text,
            category="New Mod",
            help_topic="builtin:mod_manager",
        )
        return create_hint_widget(lbl, spec, spacing=5)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            url: QUrl = event.mimeData().urls()[0]
            if url.isLocalFile() and url.toLocalFile().lower().endswith(".png"):
                event.acceptProposedAction()
                return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        url: QUrl = event.mimeData().urls()[0]
        self._set_image(Path(url.toLocalFile()))
        event.acceptProposedAction()

    def _select_image(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Select Sprite Sheet", "", "Images (*.png)"
        )
        if file_path:
            self._set_image(Path(file_path))

    def _set_image(self, path: Path) -> None:
        self.selected_image_path = path
        self.img_label.setText(path.name)
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            return
        scaled: QPixmap = pixmap.scaled(
            450, 150,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.preview_label.setPixmap(scaled)
        self.preview_label.setStyleSheet("border: 2px solid #555; border-radius: 5px;")

    def _create_mod(self) -> None:
        mode = self.mode_combo.currentData()
        folder_name: str = self.folder_input.text().strip()
        display_name: str = self.name_input.text().strip()

        if not folder_name or not display_name:
            QMessageBox.warning(self, "Error", "Folder name and display name are required.")
            return

        if not re.match(r"^[a-zA-Z0-9_-]+$", folder_name):
            QMessageBox.warning(
                self, "Error",
                "Folder name can only contain letters, numbers, hyphens, and underscores.",
            )
            return

        if folder_name.lower() in {"api", "__pycache__"}:
            QMessageBox.warning(self, "Error", f"'{folder_name}' is a reserved engine folder name.")
            return

        # Case 1: Create New Modpack Container
        if mode == "new_pack":
            self._create_new_pack(folder_name, display_name)
            return

        # Case 2: Create Child Entity inside Modpack
        if mode == "pack_child":
            self._create_pack_child(folder_name, display_name)
            return

        # Case 3: Create Standalone Mod
        self._create_standalone_mod(folder_name, display_name)

    def _resolve_author_handle(self) -> str:
        """Returns the authoritative creator handle, enforcing the account name when signed in."""
        auth: AuthManager = AuthManager.get()
        if auth.is_signed_in_account:
            return auth.get_creator_name()
        return self.author_input.text().strip() or auth.get_creator_name()

    def _create_new_pack(self, folder_name: str, display_name: str) -> None:
        target_dir: Path = self.mods_dir / folder_name
        if target_dir.exists():
            QMessageBox.warning(
                self, "Error", f"A folder named '{folder_name}' already exists."
            )
            return

        try:
            pack_type: ModPackType = (
                self.pack_type_combo.currentData() or ModPackType.CONTENT
            )
            target_dir.mkdir(parents=True, exist_ok=True)
            if pack_type == ModPackType.CONTENT:
                (target_dir / "entities").mkdir(exist_ok=True)
                (target_dir / "items").mkdir(exist_ok=True)
                (target_dir / "structures").mkdir(exist_ok=True)

            auth: AuthManager = AuthManager.get()
            author: str = self._resolve_author_handle()
            author_id: str = (
                auth.current_user.id
                if (auth.is_signed_in_account and auth.current_user is not None)
                else ""
            )
            default_desc: dict[ModPackType, str] = {
                ModPackType.CONTENT: "Content pack containing multiple mods.",
                ModPackType.UI: "UI / tool pack adding custom menus or windows.",
                ModPackType.LIBRARY: "Shared library pack exposing reusable Python APIs.",
                ModPackType.EXTENSION: "Extension pack hooking into world and entity systems.",
            }
            desc: str = (
                self.desc_input.toPlainText().strip() or default_desc[pack_type]
            )

            manifest: dict[str, Any] = ModPackConfig(
                id=folder_name,
                name=display_name,
                pack_type=pack_type,
                version="1.0.0",
                app_version=get_app_version(),
                author=author,
                author_id=author_id,
                description=desc,
                shared_script="pack.py",
            ).to_dict()
            (target_dir / "pack.json").write_text(
                json.dumps(manifest, indent=4), encoding="utf-8"
            )

            # Scaffold tailored starter pack controller
            (target_dir / "pack.py").write_text(
                build_pack_script_boilerplate(display_name, pack_type=pack_type),
                encoding="utf-8",
            )

            self.new_mod_folder = folder_name
            self.is_pack_creation = True
            self.created_pack_type = pack_type
            self.accept()

        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to create modpack: {str(e)}")

    def _create_pack_child(self, folder_name: str, display_name: str) -> None:
        pack_id: str = self.pack_selector_combo.currentData()
        if not pack_id:
            QMessageBox.warning(self, "Error", "Please select a target modpack.")
            return

        category: str = self.sub_cat_combo.currentData() or "entities"
        target_dir: Path = self.mods_dir / pack_id / category / folder_name

        if target_dir.exists():
            QMessageBox.warning(
                self, "Error",
                f"'{folder_name}' already exists in pack '{pack_id}/{category}'."
            )
            return

        if self.selected_image_path is None:
            QMessageBox.warning(
                self, "Error", "Please select a sprite sheet (.png)."
            )
            return

        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy(self.selected_image_path, target_dir / "sprite_sheet.png")

            cols: int = self.cols_spin.value()
            rows: int = self.rows_spin.value()
            self._generate_default_config(
                display_name, target_dir / "config.json", cols=cols, rows=rows
            )

            # Sync pack.json sub_mods list with the live filesystem
            sync_pack_manifest(self.mods_dir / pack_id)

            self.new_mod_folder = f"{pack_id}:{category}/{folder_name}"
            self.is_pack_creation = False
            self.accept()

        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to create pack entity: {str(e)}")

    def _create_standalone_mod(self, folder_name: str, display_name: str) -> None:
        if self.selected_image_path is None:
            QMessageBox.warning(self, "Error", "Please select a sprite sheet (.png).")
            return

        target_dir: Path = self.mods_dir / folder_name
        if target_dir.exists():
            QMessageBox.warning(self, "Error", f"A mod folder named '{folder_name}' already exists.")
            return

        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy(self.selected_image_path, target_dir / "sprite_sheet.png")

            cols: int = self.cols_spin.value()
            rows: int = self.rows_spin.value()
            self._generate_default_config(display_name, target_dir / "config.json", cols=cols, rows=rows)

            self.new_mod_folder = folder_name
            self.is_pack_creation = False
            self.accept()

        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to create mod: {str(e)}")

    def _generate_default_config(
        self, display_name: str, config_path: Path,
        *, cols: int = 4, rows: int = len(EntityState)
    ) -> None:
        selected_data: str = self.type_combo.currentData()
        is_static: bool = selected_data in ("static_item", "static_structure")
        entity_type: EntityType
        state_animations: dict[str, str]

        if selected_data in ("static_item", "animated_item", EntityType.ITEM):
            entity_type = EntityType.ITEM
            state_enum = ItemState
        elif selected_data in ("static_structure", "animated_structure", EntityType.STRUCTURE):
            entity_type = EntityType.STRUCTURE
            state_enum = StructureState
        else:
            entity_type = EntityType.ENTITY
            state_enum = EntityState

        if is_static:
            animations = {
                "idle": AnimationMeta(
                    row=0,
                    start_frame=0,
                    end_frame=0,
                    loop=True
                )
            }
            state_animations = {state.value: "idle" for state in state_enum}
        else:
            animations = {
                "idle": AnimationMeta(
                    row=0,
                    start_frame=0,
                    end_frame=max(0, cols - 1),
                    loop=True,
                )
            }
            state_animations = {state_enum.IDLE.value: "idle"}

        new_config = ModConfig(
            name=display_name,
            entity_type=entity_type,
            is_static=is_static,
            columns=cols,
            rows=rows,
            animations=animations,
            state_animations=state_animations,
        )

        config_dict = new_config.to_dict()
        auth: AuthManager = AuthManager.get()
        author_val: str = self._resolve_author_handle()
        config_dict["author"] = author_val
        if auth.is_signed_in_account and auth.current_user is not None:
            config_dict["author_id"] = auth.current_user.id

        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(config_dict, f, indent=4)
