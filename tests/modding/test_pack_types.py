"""Tests for first-class ModPackType support across API, lifecycle, discovery, and UI."""
from __future__ import annotations

import json
from typing import TYPE_CHECKING

from PySide6.QtCore import QRect
from PySide6.QtGui import QImage, QPainter, QPalette
from PySide6.QtWidgets import QMenu, QStyleOptionViewItem

from pytoningans.core.api import BaseModPack, ModPackConfig, ModPackType, PackMenuAction
from pytoningans.core.api.modpack import (
    catalog_entity_type_to_pack_type,
    get_pack_type_display,
    normalize_pack_type,
    pack_type_to_catalog_entity_type,
)
from pytoningans.core.entity_manager import EntityManager
from pytoningans.core.mod_manager import (
    ModCollection,
    ModCollectionManager,
    ModManager,
    ModPackRegistry,
    build_pack_script_boilerplate,
    force_upgrade_pack,
    get_available_packs,
    get_detailed_mod_list,
    load_pack_manifest,
    order_pack_dirs_by_dependencies,
)
from pytoningans.ui.main_menu import MainMenu
from pytoningans.ui.mod_browser.client.catalog_ops import _matches_category
from pytoningans.ui.mod_browser.client.local_scanner import LocalModScannerMixin
from pytoningans.ui.mod_browser.components.mod_card.helpers import (
    fallback_icon_for_type,
)
from pytoningans.ui.mod_browser.components.publish_dialog.manifest_helper import (
    inspect_local_mod_for_publish,
)
from pytoningans.ui.mod_catalog import (
    CatalogFolderInfo,
    ModCatalogDelegate,
    ModCatalogTableWidget,
    ModPickerPopup,
)
from pytoningans.ui.mod_catalog.models import ROLE_FOLDER, ROLE_KIND, ROLE_MOD_ID
from pytoningans.ui.mod_creation_dialog import ModCreationDialog
from pytoningans.ui.mod_manager_hub.preview_card import ModPreviewCard
from pytoningans.ui.mod_settings_dialog import ModSettingsDialog
from pytoningans.ui.theme import UiIcon, pack_type_icon, render_glyph_pixmap

if TYPE_CHECKING:
    from pathlib import Path
    from typing import Any, Optional
    from PySide6.QtWidgets import QApplication
    from pytoningans.core.settings import SettingsManager
    from pytoningans.ui.mod_browser.models import CommunityModItem


def _write_pack(
    mods_dir: Path,
    pack_id: str,
    *,
    name: str | None = None,
    pack_type: str | None = None,
    dependencies: list[str] | None = None,
    app_version: str = "0.17.0",
    script: str | None = None,
) -> Path:
    pack_dir: Path = mods_dir / pack_id
    pack_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {
        "id": pack_id,
        "name": name or pack_id.replace("_", " ").title(),
        "version": "1.0.0",
        "app_version": app_version,
        "author": "Tester",
        "description": f"Test {pack_id}",
        "shared_script": "pack.py",
        "sub_mods": [],
        "dependencies": dependencies or [],
        "optional_dependencies": [],
    }
    if pack_type is not None:
        manifest["pack_type"] = pack_type
    (pack_dir / "pack.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    if script is not None:
        (pack_dir / "pack.py").write_text(script, encoding="utf-8")
    return pack_dir


def test_pack_type_helpers_and_legacy_defaults() -> None:
    assert normalize_pack_type(None) == ModPackType.CONTENT
    assert normalize_pack_type("unknown") == ModPackType.CONTENT
    assert normalize_pack_type("UI") == ModPackType.UI
    assert normalize_pack_type(ModPackType.LIBRARY) == ModPackType.LIBRARY

    assert get_pack_type_display(ModPackType.CONTENT) == "Content Pack"
    assert get_pack_type_display(ModPackType.UI) == "UI Pack"
    assert get_pack_type_display(ModPackType.LIBRARY) == "Library"
    assert get_pack_type_display(ModPackType.EXTENSION) == "Extension"

    for ptype in ModPackType:
        cat_type: str = pack_type_to_catalog_entity_type(ptype)
        assert catalog_entity_type_to_pack_type(cat_type) == ptype

    cfg = ModPackConfig(id="demo", name="Demo", pack_type=ModPackType.UI)
    assert cfg.to_dict()["pack_type"] == "ui"


def test_manifest_and_topological_pack_ordering(tmp_path: Path) -> None:
    mods_dir: Path = tmp_path / "mods"
    p_app: Path = _write_pack(
        mods_dir,
        "z_ui_app",
        pack_type="ui",
        dependencies=["m_ext"],
    )
    p_ext: Path = _write_pack(
        mods_dir,
        "m_ext",
        pack_type="extension",
        dependencies=["a_core_lib"],
    )
    p_lib: Path = _write_pack(mods_dir, "a_core_lib", pack_type="library")
    p_legacy: Path = _write_pack(mods_dir, "b_legacy_content")  # missing pack_type

    legacy_manifest: Optional[ModPackConfig] = load_pack_manifest(p_legacy)
    assert legacy_manifest is not None
    assert legacy_manifest.pack_type == ModPackType.CONTENT

    ordered: list[Path] = order_pack_dirs_by_dependencies([p_app, p_ext, p_lib, p_legacy])
    ordered_ids = [p.name for p in ordered]
    assert ordered_ids.index("a_core_lib") < ordered_ids.index("m_ext")
    assert ordered_ids.index("m_ext") < ordered_ids.index("z_ui_app")

    # Cycle should never raise or drop packs
    c1: Path = _write_pack(mods_dir, "cyc_a", pack_type="library", dependencies=["cyc_b"])
    c2: Path = _write_pack(mods_dir, "cyc_b", pack_type="library", dependencies=["cyc_a"])
    cyc_ordered = order_pack_dirs_by_dependencies([c1, c2])
    assert {p.name for p in cyc_ordered} == {"cyc_a", "cyc_b"}


def test_pack_unloaded_hook_and_entity_manager_shutdown(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    mods_dir: Path = tmp_path / "mods"
    _write_pack(
        mods_dir,
        "unload_ext",
        pack_type="extension",
        script=(
            "from api import BaseModPack\n"
            "class ExtPack(BaseModPack):\n"
            "    def on_pack_loaded(self) -> None:\n"
            "        self.shared_state['events'] = ['loaded']\n"
            "    def on_pack_unloaded(self) -> None:\n"
            "        self.shared_state['events'].append('unloaded')\n"
        ),
    )
    ModPackRegistry.clear()
    try:
        mm = ModManager(mods_dir.as_posix())
        em = EntityManager(mm)
        packs = get_available_packs(mods_dir)
        assert "unload_ext" in packs
        pack = packs["unload_ext"]
        assert pack.pack_type == ModPackType.EXTENSION
        assert pack.shared_state["events"] == ["loaded"]

        em.shutdown()
        assert pack.shared_state["events"] == ["loaded", "unloaded"]
        assert not ModPackRegistry.is_pack_loaded("unload_ext")
    finally:
        ModPackRegistry.clear()
        ModPackRegistry.set_entity_manager(None)


def test_control_panel_mod_tools_submenu(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    mods_dir: Path = tmp_path / "mods"
    mods_dir.mkdir()
    ModPackRegistry.clear()
    mm = ModManager(mods_dir.as_posix())
    em = EntityManager(mm)
    menu = MainMenu(em)
    try:
        # Hidden when no active pack provides menu actions
        tools_menu = menu._build_tools_menu()
        titles = [a.text() for a in tools_menu.actions() if a.menu() is not None]
        assert "Mod Tools" not in titles

        # Populated when a loaded UI pack returns menu actions (escaping '&')
        clicked: list[int] = []

        class _UiPack(BaseModPack):
            def get_menu_actions(self) -> list[PackMenuAction]:
                return [
                    PackMenuAction(
                        label="Open Fluid & Sim",
                        callback=lambda: clicked.append(1),
                        tooltip="Launch tool",
                    )
                ]

        pack_dir: Path = _write_pack(
            mods_dir, "fluid_ui", name="Fluid UI", pack_type="ui"
        )
        manifest: Optional[ModPackConfig] = load_pack_manifest(pack_dir)
        assert manifest is not None
        from pytoningans.core.mod_manager.modpack import ModPack

        runtime_pack = ModPack(manifest=manifest, folder_path=pack_dir)
        runtime_pack.controller = _UiPack(pack_info=manifest)
        ModPackRegistry._active_packs["fluid_ui"] = runtime_pack

        tools_menu: QMenu = menu._build_tools_menu()
        mod_tools_act = next(
            (a for a in tools_menu.actions() if a.text() == "Mod Tools"), None
        )
        assert mod_tools_act is not None
        mod_tools_menu = mod_tools_act.menu()
        assert isinstance(mod_tools_menu, QMenu)
        sub_acts = mod_tools_menu.actions()
        assert len(sub_acts) == 1
        assert sub_acts[0].text() == "Open Fluid && Sim"
        sub_acts[0].trigger()
        assert clicked == [1]
    finally:
        ModPackRegistry.clear()
        menu.shutdown_dialogs()
        menu.close()
        em.shutdown()
        qapp.processEvents()


def test_mod_creation_dialog_templates_and_boilerplate(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    mods_dir: Path = tmp_path / "mods"
    mods_dir.mkdir()
    dlg = ModCreationDialog(mods_dir)
    try:
        dlg.mode_combo.setCurrentIndex(dlg.mode_combo.findData("new_pack"))
        dlg.pack_type_combo.setCurrentIndex(
            dlg.pack_type_combo.findData(ModPackType.UI)
        )
        dlg._create_new_pack("tool_ui_pack", "Tool UI Pack")
        ui_dir = mods_dir / "tool_ui_pack"
        assert (ui_dir / "pack.json").is_file()
        assert (ui_dir / "pack.py").is_file()
        assert not (ui_dir / "entities").exists()
        assert not (ui_dir / "items").exists()
        assert not (ui_dir / "structures").exists()
        assert dlg.created_pack_type == ModPackType.UI

        loaded = load_pack_manifest(ui_dir)
        assert loaded is not None and loaded.pack_type == ModPackType.UI

        # Content pack still creates entity/item/structure folders
        dlg.pack_type_combo.setCurrentIndex(
            dlg.pack_type_combo.findData(ModPackType.CONTENT)
        )
        dlg._create_new_pack("hero_content_pack", "Hero Pack")
        assert (mods_dir / "hero_content_pack" / "entities").is_dir()

        assert "get_public_api" in build_pack_script_boilerplate(
            "Lib", pack_type=ModPackType.LIBRARY
        )
        assert "get_entity_integrations" in build_pack_script_boilerplate(
            "Ext", pack_type=ModPackType.EXTENSION
        )
    finally:
        dlg.close()
        dlg.deleteLater()
        qapp.processEvents()


def test_catalog_flat_folder_views_picker_and_mod_settings_badges(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    mods_dir: Path = tmp_path / "mods"
    _write_pack(
        mods_dir,
        "my_ui_pack",
        name="My UI Pack",
        pack_type="ui",
        script=(
            "from api import BaseModPack\n"
            "class MyUi(BaseModPack):\n"
            "    def build_settings_ui(self, ui) -> None:\n"
            "        ui.add_label('UI pack setting')\n"
        ),
    )
    ModPackRegistry.clear()
    try:
        mm = ModManager(mods_dir.as_posix())
        packs = mm.get_available_packs(include_disabled=True)
        entries = get_detailed_mod_list(mods_dir, include_disabled=True)

        # Hub catalog (show_empty_packs=True) shows zero-submod pack in Flat & Folder views
        catalog = ModCatalogTableWidget(show_empty_packs=True)
        catalog.set_view_mode("flat")
        catalog.populate(entries, packs=packs)
        assert catalog.mod_list.count() == 1
        item = catalog.mod_list.item(0)
        assert item.data(ROLE_KIND) == "folder"
        assert item.data(ROLE_FOLDER).pack_type == ModPackType.UI

        catalog.set_type_filter("pack:ui")
        assert catalog.mod_list.count() == 1
        catalog.set_type_filter("pack:library")
        assert catalog.mod_list.count() == 0

        catalog.set_type_filter("all")
        catalog.set_view_mode("folders")
        assert catalog.mod_list.count() == 1

        # Spawn picker hides zero-submod non-content packs
        picker = ModPickerPopup(mm)
        assert picker.catalog_table.mod_list.count() == 0
        picker.close()
        picker.deleteLater()
        catalog.deleteLater()

        # Mod Settings displays pack-type badge pill
        em = EntityManager(mm)
        ms = ModSettingsDialog(em, defer_initial_refresh=True)
        ms.refresh_panels()
        assert ms.panel_list.count() == 1
        assert ms.panel_type_badge.isHidden() is False
        assert ms.panel_type_badge.text() == "UI Pack"
        ms.force_close()
        ms.deleteLater()
        em.shutdown()
        qapp.processEvents()
    finally:
        ModPackRegistry.clear()
        ModPackRegistry.set_entity_manager(None)


def test_zero_submod_pack_upgrade_collections_publish_and_browser_filters(
    tmp_path: Path,
) -> None:
    mods_dir: Path = tmp_path / "mods"
    pack_dir = _write_pack(
        mods_dir, "helper_lib",
        name="Helper Lib", pack_type="library", app_version="0.1.0"
    )

    ModPackRegistry.clear()
    try:
        # force_upgrade_pack handles zero-submod packs cleanly
        up_res = force_upgrade_pack(mods_dir, "helper_lib")
        assert up_res.success is True

        # Collections support zero-submod packs
        cm = ModCollectionManager(tmp_path / "collections.json")
        col = ModCollection(id="dev", name="Dev", packs=["helper_lib"])
        cm.save_collection(col)
        report = cm.evaluate_collection(col, mods_dir)
        assert report.is_fully_installed is True
        assert report.installed_count == 1

        # Publishing inspector preserves is_pack=True and stamps catalog entity_type="library"
        pub_info = inspect_local_mod_for_publish(pack_dir)
        assert pub_info.is_pack is True
        assert pub_info.entity_type == "library"

        # Local scanner emits entity_type="library" & category filters match cleanly
        class _DummyScanner(LocalModScannerMixin):
            def __init__(self, root: Path) -> None:
                self.mods_dir = root
                self._catalog_items = []

        scanned = _DummyScanner(mods_dir)._scan_local_packs(set())
        assert len(scanned) == 1
        assert scanned[0].is_pack is True
        assert scanned[0].entity_type == "library"

        item: CommunityModItem = scanned[0]
        assert _matches_category(item, "pack") is True
        assert _matches_category(item, "library") is True
        assert _matches_category(item, "ui_pack") is False
        assert _matches_category(item, "extension") is False
    finally:
        ModPackRegistry.clear()


def _write_minimal_mod(parent_dir: Path, mod_id: str, name: str) -> Path:
    mod_dir: Path = parent_dir / mod_id
    mod_dir.mkdir(parents=True, exist_ok=True)
    (mod_dir / "config.json").write_text(
        json.dumps(
            {
                "name": name,
                "entity_type": "entity",
                "app_version": "0.17.0",
                "config_version": 2,
                "columns": 1,
                "rows": 1,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return mod_dir


def _catalog_row_labels(catalog: ModCatalogTableWidget) -> list[str]:
    labels: list[str] = []
    for row in range(catalog.mod_list.count()):
        item = catalog.mod_list.item(row)
        if item.data(ROLE_KIND) == "folder":
            folder = item.data(ROLE_FOLDER)
            labels.append(f"folder:{folder.folder_key}")
        else:
            labels.append(f"mod:{item.data(ROLE_MOD_ID)}")
    return labels


def test_catalog_pack_type_sorting_flat_and_folders(
    qapp: QApplication, isolated_settings: SettingsManager, tmp_path: Path
) -> None:
    mods_dir: Path = tmp_path / "mods"
    content_dir = _write_pack(
        mods_dir, "z_content", name="Zeta Content", pack_type="content"
    )
    _write_minimal_mod(content_dir / "entities", "alpha_pet", "Alpha Pet")
    _write_pack(mods_dir, "m_ext", name="Mid Extension", pack_type="extension")
    _write_pack(mods_dir, "b_lib", name="Beta Library", pack_type="library")
    _write_pack(mods_dir, "a_ui", name="Alpha UI", pack_type="ui")
    _write_minimal_mod(mods_dir, "solo_pet", "Solo Pet")

    ModPackRegistry.clear()
    try:
        mm = ModManager(mods_dir.as_posix())
        packs = mm.get_available_packs(include_disabled=True)
        entries = get_detailed_mod_list(mods_dir, include_disabled=True)

        catalog = ModCatalogTableWidget(show_empty_packs=True)
        assert catalog.sort_combo.findData("pack_type") >= 0
        catalog.populate(entries, packs=packs)

        # Folder view sorted by pack_type ascending:
        # Content -> Extension -> Library -> UI -> Standalone
        catalog.set_view_mode("folders")
        catalog.set_sort_by("pack_type")
        if not catalog._sort_ascending:
            catalog._on_sort_order_toggled()
        assert _catalog_row_labels(catalog) == [
            "folder:z_content",
            "folder:m_ext",
            "folder:b_lib",
            "folder:a_ui",
            "folder:__standalone__",
        ]

        # Reversing sort order (Z-A) flips cleanly
        catalog._on_sort_order_toggled()
        assert _catalog_row_labels(catalog) == [
            "folder:__standalone__",
            "folder:a_ui",
            "folder:b_lib",
            "folder:m_ext",
            "folder:z_content",
        ]

        # Folder view sorted by name ascending keeps packs alphabetical
        # ahead of standalone
        catalog._on_sort_order_toggled()
        catalog.set_sort_by("name")
        assert _catalog_row_labels(catalog) == [
            "folder:a_ui",
            "folder:b_lib",
            "folder:m_ext",
            "folder:z_content",
            "folder:__standalone__",
        ]

        # Flat view sorted by pack_type groups items cleanly
        # (no empty packs dumped at bottom)
        catalog.set_view_mode("flat")
        catalog.set_sort_by("pack_type")
        flat_pack_type = _catalog_row_labels(catalog)
        assert flat_pack_type == [
            "mod:z_content:entities/alpha_pet",
            "folder:m_ext",
            "folder:b_lib",
            "folder:a_ui",
            "mod:solo_pet",
        ]

        # Flat view sorted by name interleaves entries and
        # non-content packs alphabetically
        catalog.set_sort_by("name")
        assert _catalog_row_labels(catalog) == [
            "mod:z_content:entities/alpha_pet",
            "folder:a_ui",
            "folder:b_lib",
            "folder:m_ext",
            "mod:solo_pet",
        ]
        catalog.deleteLater()
    finally:
        ModPackRegistry.clear()


def test_non_content_pack_visual_differences(
    qapp: QApplication, isolated_settings: SettingsManager
) -> None:
    assert pack_type_icon("ui") == UiIcon.PACK_UI
    assert pack_type_icon("ui_pack") == UiIcon.PACK_UI
    assert pack_type_icon("library") == UiIcon.PACK_LIBRARY
    assert pack_type_icon("extension") == UiIcon.PACK_EXTENSION
    assert pack_type_icon("content") == UiIcon.PACK

    for icon in (UiIcon.PACK_UI, UiIcon.PACK_LIBRARY, UiIcon.PACK_EXTENSION):
        pix = render_glyph_pixmap(icon, size=24, color="#34d399")
        assert not pix.isNull()
        img = pix.toImage()
        has_ink = any(
            img.pixelColor(x, y).alpha() > 0
            for y in range(img.height())
            for x in range(img.width())
        )
        assert has_ink is True

    assert fallback_icon_for_type("extension", is_pack=True) == UiIcon.PACK_EXTENSION
    assert fallback_icon_for_type("ui_pack", is_pack=True) == UiIcon.PACK_UI
    assert fallback_icon_for_type("library", is_pack=True) == UiIcon.PACK_LIBRARY

    # Delegate paints emerald left accent bar on Extension card vs Content card
    content_folder = CatalogFolderInfo(
        folder_key="c_pack",
        name="Content Pack",
        is_standalone=False,
        pack_id="c_pack",
        pack_type=ModPackType.CONTENT,
    )
    ext_folder = CatalogFolderInfo(
        folder_key="e_pack",
        name="Ext Pack",
        is_standalone=False,
        pack_id="e_pack",
        pack_type=ModPackType.EXTENSION,
    )
    delegate = ModCatalogDelegate()

    def _paint_folder(folder: CatalogFolderInfo) -> QImage:
        img = QImage(420, 58, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        painter = QPainter(img)
        opt = QStyleOptionViewItem()
        opt.rect = QRect(0, 0, 420, 58)
        pal = QPalette()
        pal.setColor(QPalette.ColorRole.Base, "#1e1e2e")
        pal.setColor(QPalette.ColorRole.Text, "#cdd6f4")
        opt.palette = pal
        delegate._paint_folder(painter, opt, folder)
        painter.end()
        return img

    c_img = _paint_folder(content_folder)
    e_img = _paint_folder(ext_folder)
    c_edge = c_img.pixelColor(5, 29)
    e_edge = e_img.pixelColor(5, 29)
    assert e_edge.green() > e_edge.red() + 40
    assert (e_edge.red(), e_edge.green(), e_edge.blue()) != (
        c_edge.red(),
        c_edge.green(),
        c_edge.blue(),
    )

    # Preview card shows "No Entities" pill, role hint, and accent border for empty Extension
    card = ModPreviewCard()
    try:
        card.show_folder(ext_folder)
        pill_texts = [p.text() for p in card.meta_pills._pills]
        assert "No Entities" in pill_texts
        assert "System Extension" in card.detail_lbl.text()
        assert "border-left" in card.styleSheet()

        card.show_empty()
        assert card.styleSheet() == ""
    finally:
        card.close()
        card.deleteLater()
