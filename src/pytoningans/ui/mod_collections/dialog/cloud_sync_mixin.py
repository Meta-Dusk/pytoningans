"""Cloud publishing and missing-mod batch installation for ModCollectionsDialog."""
from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Optional

from PySide6.QtWidgets import QDialog, QMessageBox
from shiboken6 import isValid

from ....core.mod_manager import (
    ModCollection,
    invalidate_mod_list_cache,
    parse_dependency_spec,
)
from ....utils import track_worker
from ...mod_browser.async_workers import (
    BatchModInstallWorker,
    CatalogSyncWorker,
    CollectionPublishWorker,
)
from ...mod_browser.auth import AuthManager
from ...mod_browser.components.auth_dialog import AuthDialog
from .base import ModCollectionsDialogBase

if TYPE_CHECKING:
    from PySide6.QtWidgets import QAbstractButton
    from ...mod_browser import CommunityModItem
    from ...mod_browser.auth import UserProfile
    from ...mod_browser.client import ModBrowserClient


class CollectionCloudSyncMixin(ModCollectionsDialogBase):
    """Handles publishing collections to Supabase and installing missing mods."""

    def _on_publish_clicked(self) -> None:
        col_id: Optional[str] = self._current_collection_id()
        if col_id is None or col_id not in self._collections_by_id:
            return
        col: ModCollection = self._collections_by_id[col_id]
        if not col.packs and not col.mods:
            QMessageBox.warning(
                self,
                "Empty Collection",
                "Add at least one modpack or mod before publishing a collection.",
            )
            return

        if not self._browser_client.cloud.is_configured:
            QMessageBox.warning(
                self,
                "Cloud Not Configured",
                "Supabase Cloud is not configured. Connect to cloud in Mod Browser first.",
            )
            return

        auth = AuthManager.get()
        user: Optional[UserProfile] = auth.current_user
        if user is None or not user.id or user.id.startswith("local_"):
            auth_dlg = AuthDialog(self)
            if auth_dlg.exec() != QDialog.DialogCode.Accepted:
                return
            user = auth.current_user
            if user is None or not user.id or user.id.startswith("local_"):
                return

        if (
            not self._browser_client._catalog_items and
            self._browser_client.cloud.is_configured
        ):
            self.publish_btn.setEnabled(False)
            worker = CatalogSyncWorker(self._browser_client)
            worker.sync_completed.connect(
                lambda _ok, _msg, _cnt, target_col=col: self._on_catalog_synced_for_publish(
                    target_col
                )
            )
            self._active_worker = worker
            track_worker(worker)
            worker.start()
            return

        self._continue_publish_after_catalog_check(col)

    def _on_catalog_synced_for_publish(self, col: ModCollection) -> None:
        if not isValid(self):
            return
        self.publish_btn.setEnabled(True)
        self._active_worker = None
        self._continue_publish_after_catalog_check(col)

    def _continue_publish_after_catalog_check(self, col: ModCollection) -> None:
        catalog_ids: set[str] = {item.id for item in self._browser_client._catalog_items}
        target_col: ModCollection = col

        if catalog_ids:
            published_packs: list[str] = [p for p in col.packs if p in catalog_ids]
            published_mods: list[str] = [m for m in col.mods if m in catalog_ids]
            local_only: list[str] = [
                item_id for item_id in (col.packs + col.mods)
                if item_id not in catalog_ids
            ]

            if not published_packs and not published_mods:
                QMessageBox.warning(
                    self,
                    "No Published Items in Collection",
                    f"None of the mods or modpacks in '{col.name}' are published in the "
                    "Community Mod Browser yet, so other users would not be able to "
                    "download them.\n\nPublish at least one mod or modpack first.",
                )
                return

            if local_only:
                msg_box = QMessageBox(self)
                msg_box.setWindowTitle("Local-Only Items Detected")
                msg_box.setIcon(QMessageBox.Icon.Warning)
                preview = "\n• ".join(local_only[:8])
                if len(local_only) > 8:
                    preview += "\n• ..."
                msg_box.setText(
                    f"{len(local_only)} item(s) in '{col.name}' are not published in the "
                    f"Community Mod Browser:\n• {preview}\n\n"
                    "Other users can only auto-download published items."
                )
                pub_only_btn = msg_box.addButton(
                    "Publish Published Items Only", QMessageBox.ButtonRole.AcceptRole
                )
                all_btn = msg_box.addButton(
                    "Publish All Anyway", QMessageBox.ButtonRole.ActionRole
                )
                msg_box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
                msg_box.exec()
                clicked: QAbstractButton = msg_box.clickedButton()
                if clicked == pub_only_btn:
                    target_col = ModCollection(
                        id=col.id,
                        name=col.name,
                        description=col.description,
                        author=col.author,
                        tags=list(col.tags),
                        packs=published_packs,
                        mods=published_mods,
                        created_at=col.created_at,
                    )
                elif clicked != all_btn:
                    return

        self.publish_btn.setEnabled(False)
        worker = CollectionPublishWorker(
            self._browser_client, "publish", collection=target_col
        )
        worker.completed.connect(self._on_publish_completed)
        self._active_worker = worker
        track_worker(worker)
        worker.start()

    def _on_publish_completed(
        self, ok: bool, msg: str, _item: object
    ) -> None:
        if not isValid(self):
            return
        self.publish_btn.setEnabled(True)
        self._active_worker = None
        if ok:
            self.community_tab.refresh_from_cache()
            QMessageBox.information(self, "Collection Published", msg)
        else:
            QMessageBox.warning(self, "Publish Failed", msg)

    def _on_install_missing_clicked(self) -> None:
        col_id: Optional[str] = self._current_collection_id()
        if col_id is None or col_id not in self._reports_by_id:
            return
        missing_ids: tuple[str, ...] = self._reports_by_id[col_id].missing_ids
        if not missing_ids:
            return

        client: ModBrowserClient = self._browser_client

        catalog_ids: set[str] = {item.id for item in client._catalog_items}
        needs_sync: bool = (
            any(mid not in catalog_ids for mid in missing_ids)
            and client.cloud.is_configured
        )
        if needs_sync:
            self._set_install_busy(True, "Syncing community catalog...")
            worker = CatalogSyncWorker(client)
            worker.sync_completed.connect(
                lambda ok, msg, _cnt, mids=missing_ids: self._on_catalog_synced_for_install(
                    ok, msg, mids
                )
            )
            self._active_worker = worker
            track_worker(worker)
            worker.start()
            return

        self._launch_missing_installs(missing_ids)

    def _on_catalog_synced_for_install(
        self, ok: bool, msg: str, missing_ids: tuple[str, ...]
    ) -> None:
        if not isValid(self):
            return
        if not ok:
            self._set_install_busy(False, f"Catalog sync failed: {msg}")
        self._launch_missing_installs(missing_ids)

    def _launch_missing_installs(self, missing_ids: tuple[str, ...]) -> None:
        client: ModBrowserClient = self._browser_client
        catalog_by_id: dict[str, CommunityModItem] = {
            item.id: item for item in client._catalog_items
        }
        client.sync_installed_status(list(catalog_by_id.values()))

        ordered_items: list[CommunityModItem] = []
        visited: set[str] = set()
        not_found: list[str] = []
        missing_set: set[str] = set(missing_ids)

        def _collect(mid: str) -> None:
            if mid in visited:
                return
            visited.add(mid)
            item: Optional[CommunityModItem] = catalog_by_id.get(mid)
            if item is None:
                if mid in missing_set:
                    not_found.append(mid)
                return
            if item.is_installed:
                return
            for raw_req in item.dependencies:
                spec = parse_dependency_spec(raw_req, is_optional=False)
                if spec.is_valid and spec.mod_id:
                    _collect(spec.mod_id)
            ordered_items.append(item)

        for req_id in missing_ids:
            _collect(req_id)

        if not ordered_items:
            self._set_install_busy(False)
            missing_txt: str = ", ".join(not_found or missing_ids)
            QMessageBox.information(
                self,
                "Not Found in Browser",
                f"None of the missing items could be found in the community catalog:\n\n"
                f"{missing_txt}",
            )
            return

        if not_found:
            reply: QMessageBox.StandardButton = QMessageBox.question(
                self,
                "Install Available Missing Items",
                f"Found {len(ordered_items)} downloadable item(s) in the catalog.\n"
                f"Not found in catalog ({len(not_found)}): {', '.join(not_found)}\n\n"
                "Install the available items now?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                self._set_install_busy(False)
                return

        queue: list[tuple[CommunityModItem, Literal["install", "update", "uninstall"]]]
        queue = [(item, "install") for item in ordered_items]
        self._set_install_busy(True, f"Downloading {len(queue)} item(s)...")
        batch_worker = BatchModInstallWorker(client, queue)
        batch_worker.progress_changed.connect(self._on_batch_progress)
        batch_worker.batch_completed.connect(self._on_batch_completed)
        self._active_worker = batch_worker
        track_worker(batch_worker)
        batch_worker.start()

    def _on_batch_progress(self, _cur: int, _total: int, text: str) -> None:
        if not isValid(self):
            return
        self.install_status_lbl.setText(text)
        self.install_status_lbl.show()

    def _on_batch_completed(
        self, all_ok: bool, summary: str, _results: object
    ) -> None:
        if not isValid(self):
            return
        self._set_install_busy(False)
        invalidate_mod_list_cache(self.mod_manager.mods_dir)
        self._dlg()._refresh_collections()
        self.collections_applied.emit()
        if all_ok:
            QMessageBox.information(self, "Install Complete", summary)
        else:
            QMessageBox.warning(self, "Install Completed with Errors", summary)
