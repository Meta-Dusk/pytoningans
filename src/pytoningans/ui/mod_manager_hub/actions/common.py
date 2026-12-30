"""Shared hub refresh, editor synchronization, and restart helpers for Hub actions."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtWidgets import QMessageBox

from ....utils import restart_application
from ...mod_catalog import clear_mod_preview_cache

if TYPE_CHECKING:
    from PySide6.QtWidgets import QPushButton
    from ....core.entity_manager import EntityManager
    from ....core.mod_manager import ModManager
    from ..hub import ModManagerHub
    from ...mod_editor import ModEditorWindow


def refresh_hub_after_change(
    hub: ModManagerHub, *, select_mod_id: Optional[str] = None
) -> None:
    """
    Clears caches, reloads the catalog list, optionally re-selects a mod,
    and notifies listeners.
    """
    clear_mod_preview_cache()
    hub._refresh_list(force_refresh=True)
    if select_mod_id is not None:
        hub._select_folder(select_mod_id)
    hub.mods_updated.emit()


def close_editor_if_matching(
    hub: ModManagerHub,
    *,
    mod_id: Optional[str] = None,
    pack_id: Optional[str] = None,
) -> None:
    """Clears and hides the Mod Editor if it is currently holding a deleted mod or pack."""
    editor: Optional[ModEditorWindow] = hub.editor_window
    if editor is None:
        return
    cur_ed_mod: Optional[str] = editor._current_loaded_mod
    if mod_id is not None and cur_ed_mod == mod_id:
        editor.clear_loaded_mod(hide_window=True)
        return
    if pack_id and cur_ed_mod and cur_ed_mod.startswith(f"{pack_id}:"):
        editor.clear_loaded_mod(hide_window=True)


def reload_editor_if_upgraded(
    hub: ModManagerHub,
    *,
    upgraded_ids: set[str],
    pack_id: Optional[str] = None,
) -> None:
    """Reloads the Mod Editor (or clears if hidden) if its loaded mod was force-upgraded."""
    editor: Optional[ModEditorWindow] = hub.editor_window
    if editor is None:
        return
    cur_mod: Optional[str] = editor._current_loaded_mod
    if not cur_mod:
        return
    if cur_mod in upgraded_ids or (pack_id and cur_mod.startswith(f"{pack_id}:")):
        if editor.isVisible():
            editor.load_mod(cur_mod, force_reload=True)
        else:
            editor.clear_loaded_mod()


def has_active_instances(
    hub: ModManagerHub,
    *,
    mod_id: Optional[str] = None,
    pack_id: Optional[str] = None,
) -> bool:
    """Returns True if any active desktop entity/item/structure belongs to the target."""
    em: EntityManager = hub.main_menu.manager
    groups = (em.active_entities, em.active_items, em.active_structures)
    for group in groups:
        for obj in group:
            mm: Optional[ModManager] = obj.mod_manager
            if mm is None:
                continue
            obj_mod_id: str = mm.current_mod_folder or ""
            if mod_id is not None and obj_mod_id == mod_id:
                return True
            if pack_id is not None and obj_mod_id.startswith(f"{pack_id}:"):
                return True
    return False


def prompt_restart_for_toggle(
    hub: ModManagerHub, label: str, action: str
) -> None:
    """Prompts the user to restart PyToNingans after toggling scripted mods/packs."""
    msg_box = QMessageBox(hub)
    msg_box.setWindowTitle("Restart Required")
    msg_box.setIcon(QMessageBox.Icon.Information)
    msg_box.setText(
        f"{action.capitalize()} '{label}' requires restarting PyToNingans "
        "to cleanly load or unload its scripts and active instances."
    )
    restart_btn: QPushButton = msg_box.addButton(
        "Restart Now", QMessageBox.ButtonRole.AcceptRole
    )
    msg_box.addButton("Later", QMessageBox.ButtonRole.RejectRole)
    msg_box.exec()
    if msg_box.clickedButton() == restart_btn:
        restart_application()
