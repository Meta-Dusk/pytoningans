"""Actions for attaching a verified online creator account to local mods/packs."""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from PySide6.QtWidgets import QDialog, QMessageBox

from ....core.audio import AudioManager, SystemSound
from ....core.mod_manager import (
    attach_verified_account,
    read_local_author_info,
    resolve_mod_path,
)
from ...mod_browser.auth import AuthManager
from ...mod_browser.components import AuthDialog
from .common import refresh_hub_after_change

if TYPE_CHECKING:
    from pathlib import Path
    from ....core.mod_manager import ModEntryInfo
    from ...mod_catalog import CatalogFolderInfo
    from ..hub import ModManagerHub


def _link_target_dir(
    hub: ModManagerHub,
    target_dir: Path,
    *,
    display_name: str,
    is_pack: bool,
    select_mod_id: Optional[str] = None,
) -> None:
    auth: AuthManager = AuthManager.get()
    if not auth.is_signed_in_account or auth.current_user is None:
        auth_dlg = AuthDialog(hub)
        if auth_dlg.exec() != QDialog.DialogCode.Accepted:
            return
        if not auth.is_signed_in_account or auth.current_user is None:
            QMessageBox.information(
                hub,
                "Verified Account Required",
                "Please sign in with a verified online account (GitHub, Google, "
                "or Email) to link it to this local mod or modpack.",
            )
            return

    user = auth.current_user
    current_info = read_local_author_info(target_dir, is_pack=is_pack)
    current_label: str = current_info.author or "Unset"
    confirm: QMessageBox.StandardButton = QMessageBox.question(
        hub,
        "Attach Verified Account",
        (
            f"Attach your verified account '{user.username}' "
            f"({user.display_provider}) to '{display_name}'?\n\n"
            f"Current author: {current_label}\n"
            "This stamps your account UUID into the local manifest so its "
            "author profile links straight to your online account."
        ),
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
    )
    if confirm != QMessageBox.StandardButton.Yes:
        return

    result = attach_verified_account(
        target_dir,
        author=user.username,
        author_id=user.id,
    )
    if not result.success:
        QMessageBox.warning(hub, "Link Failed", result.message)
        return

    AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)
    refresh_hub_after_change(hub, select_mod_id=select_mod_id)
    QMessageBox.information(hub, "Account Linked", result.message)


def attach_verified_account_to_pack_folder(
    hub: ModManagerHub, folder: CatalogFolderInfo
) -> None:
    """Attaches the signed-in verified account to a modpack folder and its sub-mods."""
    if folder.pack_id is None:
        return
    pack_dir: Path = folder.folder_path or (hub.mod_manager.mods_dir / folder.pack_id)
    _link_target_dir(hub, pack_dir, display_name=folder.name, is_pack=True)


def attach_verified_account_to_selected(hub: ModManagerHub) -> None:
    """Attaches the signed-in verified account to the currently selected item."""
    folder: Optional[CatalogFolderInfo] = hub.catalog_table.get_selected_folder()
    if folder is not None:
        attach_verified_account_to_pack_folder(hub, folder)
        return

    entry: Optional[ModEntryInfo] = hub.catalog_table.get_selected_entry()
    if entry is None:
        return
    if entry.pack_id:
        resolved = resolve_mod_path(hub.mod_manager.mods_dir, entry.mod_id)
        pack_dir: Path = (
            hub.mod_manager.mods_dir / resolved.pack_id
            if resolved.pack_id
            else (hub.mod_manager.mods_dir / entry.pack_id)
        )
        _link_target_dir(
            hub,
            pack_dir,
            display_name=entry.pack_name or entry.pack_id,
            is_pack=True,
            select_mod_id=entry.mod_id,
        )
        return

    _link_target_dir(
        hub,
        entry.folder_path,
        display_name=entry.display_name,
        is_pack=False,
        select_mod_id=entry.mod_id,
    )
