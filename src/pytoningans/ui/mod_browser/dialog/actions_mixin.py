"""Catalog sync, batched card rendering, and mod action handlers."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QMessageBox
from shiboken6 import isValid

from ....core.audio import AudioManager, SystemSound
from ....core.discord_rpc import DiscordRPCManager
from ....core.mod_manager import (
    attach_verified_account,
    evaluate_dependencies,
    invalidate_mod_list_cache,
    resolve_dependency_states,
    resolve_mod_path,
)
from ....utils import run_async_task
from ...mod_inspector import ModInspectorDialog
from ..async_workers import (
    BatchModInstallWorker,
    CatalogSyncWorker,
    ModInstallWorker,
    track_worker,
)
from ..components import (
    AuthDialog,
    CreatorProfileDialog,
    DependencyInstallDialog,
    ModCardWidget,
    PublishModDialog,
    RatingDialog,
    UnpublishModDialog,
    build_creator_info_from_mod,
)
from .base import ModBrowserDialogBase

if TYPE_CHECKING:
    from ..models import CommunityModItem


class ModBrowserActionsMixin(ModBrowserDialogBase):
    """Handles syncing, filtering, card batching, and install/publish actions."""

    def _start_cloud_sync(self) -> None:
        """Asynchronously syncs community catalog from Supabase."""
        self._show_loading("Connecting to Supabase Cloud and syncing catalog...")
        worker = CatalogSyncWorker(self.client, parent=None)
        self._active_workers.append(worker)
        track_worker(worker)
        worker.sync_completed.connect(self._on_sync_completed)
        worker.finished.connect(lambda: self._cleanup_worker(worker))
        worker.start()

    def _on_sync_completed(self, success: bool, message: str, count: int) -> None:
        """Callback invoked when catalog synchronization completes."""
        if not isValid(self) or not isValid(self.loading_widget):
            return
        self._hide_loading()
        self._dlg()._update_status_indicator()
        self._apply_filters()
        if not success:
            QMessageBox.warning(
                self,
                "Cloud Connection",
                f"Could not connect to Supabase Cloud:\n{message}\n\n"
                "Running in offline catalog mode.",
            )

    def _refresh_catalog(self, *, clear_cache: bool = True) -> None:
        """Refreshes catalog entries from live cloud or local offline storage."""
        if clear_cache:
            self.client.clear_catalog_cache()
        if self.client.is_online and self.client.cloud.is_configured:
            self._start_cloud_sync()
        else:
            self.client.go_offline()
            self._dlg()._update_status_indicator()
            self._apply_filters()

    def _apply_filters(self) -> None:
        """Re-queries the client and updates the rendered card widgets."""
        mod_items: list[CommunityModItem] = self.client.fetch_mods(
            query=self.filter_bar.query,
            category=self.filter_bar.category,
            sort_by=self.filter_bar.sort_by,
            installed_only=self.filter_bar.installed_only,
        )

        self._render_generation += 1
        gen: int = self._render_generation
        self._pending_render_items = []

        self.cards_container.setUpdatesEnabled(False)
        try:
            for card in self._cards:
                card.hide()
                self.cards_layout.removeWidget(card)
                card.deleteLater()
            self._cards.clear()

            if not mod_items:
                if self._settings.enable_debug_mode:
                    self.empty_label.setText(
                        "No mods found matching your search criteria.\n"
                        "(Developer Mode Active: Use 'Debug' above to load sample mods)"
                    )
                else:
                    self.empty_label.setText(
                        "No mods found matching your search criteria."
                    )
                self.empty_label.setVisible(True)
                self.count_label.setText("0 mods found")
                return

            self.empty_label.setVisible(False)
            self._pending_render_items = list(mod_items)
            self._pending_render_total = len(mod_items)
            self._pending_render_installed = sum(
                1 for item in mod_items if item.is_installed
            )
            self._pending_installed_versions = resolve_dependency_states(
                self.mod_manager.mods_dir
            ).installed
            self.count_label.setText(f"Loading {self._pending_render_total} mods...")
        finally:
            self.cards_container.setUpdatesEnabled(True)

        self._render_cards_batch(gen)

    def _render_cards_batch(self, gen: int, batch_size: int = 6) -> None:
        if (
            gen != self._render_generation
            or not isValid(self)
            or not isValid(self.cards_container)
        ):
            return

        chunk: list[CommunityModItem] = self._pending_render_items[:batch_size]
        del self._pending_render_items[:batch_size]
        if chunk:
            self.cards_container.setUpdatesEnabled(False)
            try:
                for mod_item in chunk:
                    card = ModCardWidget(
                        mod_item,
                        parent=self.cards_container,
                        online_mode=self._settings.online_mode,
                        mods_dir=self.mod_manager.mods_dir,
                        installed_versions=self._pending_installed_versions,
                    )
                    card.install_requested.connect(self._on_install_requested)
                    card.uninstall_requested.connect(self._on_uninstall_requested)
                    card.update_requested.connect(self._on_update_requested)
                    card.inspect_requested.connect(self._on_inspect_requested)
                    card.rate_requested.connect(self._on_rate_requested)
                    card.publish_requested.connect(self._on_card_publish_requested)
                    card.unpublish_requested.connect(self._on_unpublish_requested)
                    card.link_account_requested.connect(
                        self._on_link_account_requested
                    )
                    card.dependency_clicked.connect(self._on_dependency_clicked)
                    card.creator_clicked.connect(self._on_creator_clicked)

                    self.cards_layout.addWidget(card)
                    self._cards.append(card)
            finally:
                self.cards_container.setUpdatesEnabled(True)

        if self._pending_render_items:
            QTimer.singleShot(0, lambda g=gen: self._render_cards_batch(g))
        else:
            self.count_label.setText(
                f"Showing {self._pending_render_total} mods "
                f"({self._pending_render_installed} installed)"
            )

    def _on_link_account_requested(self, item: CommunityModItem) -> None:
        """Attaches the signed-in verified online account to a local mod or modpack."""
        if not self.auth.is_signed_in_account or self.auth.current_user is None:
            auth_dlg = AuthDialog(self)
            if auth_dlg.exec() != QDialog.DialogCode.Accepted:
                return
            if not self.auth.is_signed_in_account or self.auth.current_user is None:
                QMessageBox.information(
                    self,
                    "Verified Account Required",
                    "Please sign in with a verified online account (GitHub, Google, "
                    "or Email) to link it to this local mod or modpack.",
                )
                return

        user = self.auth.current_user
        target_dir: Path = self.mod_manager.mods_dir / item.id
        if not target_dir.exists():
            resolved = resolve_mod_path(self.mod_manager.mods_dir, item.id)
            if resolved.mod_dir is not None and resolved.mod_dir.exists():
                target_dir = (
                    self.mod_manager.mods_dir / resolved.pack_id
                    if resolved.pack_id
                    else resolved.mod_dir
                )

        confirm: QMessageBox.StandardButton = QMessageBox.question(
            self,
            "Link Verified Account",
            (
                f"Attach your verified account '{user.username}' "
                f"({user.display_provider}) to '{item.name}'?\n\n"
                f"Current author: {item.author}\n"
                "This updates the local manifest so its author link resolves to "
                "your online creator profile."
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
            QMessageBox.warning(self, "Link Failed", result.message)
            return

        AudioManager.get().play_ui_action(SystemSound.ACTION_EDIT)
        QMessageBox.information(self, "Account Linked", result.message)
        self._apply_filters()
        self.mods_updated.emit()

    def _on_card_publish_requested(self, item: CommunityModItem) -> None:
        """Opens publish dialog with this specific local mod/modpack preselected."""
        print(f"Attempting to publish mod: {item.id}")
        publish_dlg = PublishModDialog(
            self.mod_manager, self.client, self, selected_mod_id=item.id
        )
        if publish_dlg.exec() == QDialog.DialogCode.Accepted:
            self._apply_filters()

    def _on_publish_clicked(self) -> None:
        """Opens the publish mod dialog, requiring creator authentication."""
        if not self.auth.is_authenticated:
            auth_dlg = AuthDialog(self)
            if auth_dlg.exec() != QDialog.DialogCode.Accepted:
                return

        publish_dlg = PublishModDialog(self.mod_manager, self.client, self)
        if publish_dlg.exec() == QDialog.DialogCode.Accepted:
            self._refresh_catalog()
            self.mods_updated.emit()

    def _on_dependency_clicked(self, mod_id: str) -> None:
        """Filters the catalog search bar to locate a clicked dependency."""
        self.filter_bar.search_input.setText(mod_id)

    def _on_creator_clicked(self, item: CommunityModItem) -> None:
        """Opens the public Creator Profile viewer for the clicked author."""
        info = build_creator_info_from_mod(item)
        dlg = CreatorProfileDialog(
            info,
            catalog_items=self.client._catalog_items,
            show_filter_actions=True,
            parent=self,
        )
        dlg.filter_author_requested.connect(self.filter_bar.search_input.setText)
        dlg.item_selected.connect(self.filter_bar.search_input.setText)
        dlg.exec()

    def _run_install_flow(self, item: CommunityModItem, *, action: str) -> None:
        installed = resolve_dependency_states(self.mod_manager.mods_dir).installed
        has_deps: bool = bool(item.dependencies or item.optional_dependencies)
        if has_deps:
            report = evaluate_dependencies(
                item.dependencies,
                item.optional_dependencies,
                installed,
                check_enabled=True,
            )
            should_prompt: bool = action == "install" or not report.is_satisfied
            if should_prompt:
                catalog_by_id = {m.id: m for m in self.client._catalog_items}
                dlg = DependencyInstallDialog(
                    item,
                    catalog_by_id,
                    installed,
                    root_action="update" if action == "update" else "install",
                    parent=self,
                )
                if dlg.exec() != QDialog.DialogCode.Accepted:
                    return
                queue = dlg.selected_plan.queue
                if len(queue) > 1:
                    self._show_loading(
                        f"Downloading and installing {len(queue)} interconnected mods..."
                    )
                    worker = BatchModInstallWorker(self.client, queue, parent=None)
                    self._active_workers.append(worker)
                    track_worker(worker)
                    worker.progress_changed.connect(self._on_batch_progress)
                    worker.batch_completed.connect(self._on_batch_completed)
                    worker.finished.connect(lambda: self._cleanup_worker(worker))
                    worker.start()
                    return

        loading_text: str = (
            f"Updating '{item.name}' to version {item.version}..."
            if action == "update"
            else f"Downloading and installing '{item.name}'..."
        )
        self._show_loading(loading_text)
        worker_single = ModInstallWorker(
            self.client,
            item,
            action="update" if action == "update" else "install",
            parent=None,
        )
        self._active_workers.append(worker_single)
        track_worker(worker_single)
        worker_single.install_completed.connect(self._on_install_completed)
        worker_single.finished.connect(lambda: self._cleanup_worker(worker_single))
        worker_single.start()

    def _on_batch_progress(self, _current: int, _total: int, text: str) -> None:
        if isValid(self) and isValid(self.loading_status_lbl):
            self.loading_status_lbl.setText(text)

    def _on_batch_completed(
        self, success: bool, message: str, _results: object
    ) -> None:
        if not isValid(self) or not isValid(self.loading_widget):
            return
        self._hide_loading()
        invalidate_mod_list_cache(self.mod_manager.mods_dir)
        if success:
            QMessageBox.information(self, "Installation Complete", message)
        else:
            QMessageBox.warning(self, "Installation Completed with Errors", message)
        self._apply_filters()
        self.mods_updated.emit()

    def _on_install_requested(self, item: CommunityModItem) -> None:
        """Asynchronously installs a community mod or modpack package."""
        self._run_install_flow(item, action="install")

    def _on_update_requested(self, item: CommunityModItem) -> None:
        """Asynchronously updates an installed mod or modpack."""
        self._run_install_flow(item, action="update")

    def _on_install_completed(
        self, success: bool, message: str, item: CommunityModItem
    ) -> None:
        """Callback invoked when background download/install/update finishes."""
        if not isValid(self) or not isValid(self.loading_widget):
            return
        self._hide_loading()
        invalidate_mod_list_cache(self.mod_manager.mods_dir)
        if success:
            QMessageBox.information(self, "Installation Complete", message)
            self._apply_filters()
            self.mods_updated.emit()
        else:
            QMessageBox.critical(self, "Installation Error", message)

    def _on_uninstall_requested(self, item: CommunityModItem) -> None:
        """Prompts and removes an installed mod or modpack."""
        confirm: QMessageBox.StandardButton = QMessageBox.question(
            self,
            "Confirm Uninstall",
            (
                f"Are you sure you want to uninstall '{item.name}'?\n"
                "This will remove its local files from your mods directory."
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return

        success, message = self.client.uninstall_mod(item)
        if success:
            QMessageBox.information(self, "Uninstalled", message)
            self._apply_filters()
            self.mods_updated.emit()
        else:
            QMessageBox.critical(self, "Uninstall Error", message)

    def _on_inspect_requested(self, item: CommunityModItem) -> None:
        """Inspects locally installed mod/modpack files and runs AST safety audit."""
        target_dir: Path = self.mod_manager.mods_dir / item.id
        if not target_dir.exists():
            resolved = resolve_mod_path(self.mod_manager.mods_dir, item.id)
            if resolved.mod_dir is not None and resolved.mod_dir.exists():
                target_dir = (
                    self.mod_manager.mods_dir / resolved.pack_id
                    if resolved.pack_id
                    else resolved.mod_dir
                )

        if target_dir.exists():
            dialog = ModInspectorDialog(target_dir, self)
            DiscordRPCManager.get().push_context(
                "mod_browser:inspect",
                details="Browsing Mods",
                state=f"Inspecting {item.name}",
                widget=dialog,
            )
            try:
                dialog.exec()
            finally:
                DiscordRPCManager.get().pop_context("mod_browser:inspect")
            return

        if item.repo_url:
            QMessageBox.information(
                self,
                "Mod Not Installed",
                "Mod Inspector audits locally installed mods.\n\n"
                "Click the 'GitHub' button on this card to inspect the source "
                "repository online, or install it first.",
            )
        else:
            QMessageBox.information(
                self,
                "Mod Not Installed",
                "Mod Inspector audits locally installed mods.\n"
                "Install this mod first to inspect its files.",
            )

    def _on_rate_requested(self, item: CommunityModItem) -> None:
        """Opens rating dialog and submits the score asynchronously when online."""
        rating_dlg = RatingDialog(item, self)
        if rating_dlg.exec() != QDialog.DialogCode.Accepted:
            return
        score: float = float(rating_dlg.selected_rating)
        clamped: float = max(1.0, min(10.0, score))
        success, msg = self.client.rate_mod(item.id, clamped, sync_cloud=False)
        if not success:
            QMessageBox.warning(self, "Rating Failed", msg)
            return
        if not self.client.cloud.is_configured:
            QMessageBox.information(self, "Rating Submitted", msg)
            self._apply_filters()
            return

        self._show_loading(f"Submitting rating for '{item.name}'...")

        def _on_success(cloud_res: tuple[bool, str]) -> None:
            self._hide_loading()
            cloud_ok, cloud_msg = cloud_res
            if cloud_ok:
                QMessageBox.information(self, "Rating Submitted", msg)
            else:
                QMessageBox.warning(
                    self,
                    "Rating Sync Warning",
                    f"{msg}\n\nNote: Could not sync to cloud ({cloud_msg}).",
                )
            self._apply_filters()

        def _on_error(exc: Exception) -> None:
            self._hide_loading()
            QMessageBox.warning(
                self,
                "Rating Sync Warning",
                f"{msg}\n\nNote: Could not sync to cloud ({exc}).",
            )
            self._apply_filters()

        run_async_task(
            lambda mod_id=item.id, val=clamped: self.client.cloud.submit_rating(
                mod_id, val
            ),
            on_success=_on_success,
            on_error=_on_error,
            guard=self,
        )

    def _on_unpublish_requested(self, mod_item: CommunityModItem) -> None:
        """Opens the unpublish modal dialog and removes the listing asynchronously."""
        unpublish_dlg = UnpublishModDialog(mod_item, self)
        result: int = unpublish_dlg.exec()
        print(f"Opened unpublish panel, returned: {QDialog.DialogCode(result).name}")
        if result != QDialog.DialogCode.Accepted:
            return

        mod_pack_type: str = "Modpack" if mod_item.is_pack else "Mod"
        self._show_loading(f"Unpublishing '{mod_item.name}'...")

        def _on_success(res: tuple[bool, str]) -> None:
            self._hide_loading()
            success, msg = res
            print(f"[unpublish_request] {msg}")
            if success:
                QMessageBox.information(self, f"Unpublished {mod_pack_type}", msg)
                self._refresh_catalog()
            else:
                QMessageBox.critical(self, f"Failed to Unpublish {mod_pack_type}", msg)

        def _on_error(exc: Exception) -> None:
            self._hide_loading()
            QMessageBox.critical(
                self,
                f"Failed to Unpublish {mod_pack_type}",
                f"An error occurred while unpublishing: {exc}",
            )

        run_async_task(
            lambda mod_id=mod_item.id: self.client.unpublish_mod(
                mod_id, refresh_catalog=False
            ),
            on_success=_on_success,
            on_error=_on_error,
            guard=self,
        )
