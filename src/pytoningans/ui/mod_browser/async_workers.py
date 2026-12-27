"""
PyToNingans Mod Browser - Async Background Workers
==================================================
Provides dedicated QThread worker implementations for non-blocking
catalog synchronization, mod downloads/installations, and authentication requests.
Keeps the main desktop UI responsive with 0ms freezing.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Optional, Literal
from PySide6.QtCore import QThread, Signal

from ...utils import track_worker as track_worker

if TYPE_CHECKING:
    from PySide6.QtCore import QObject
    from .client import ModBrowserClient
    from .models import CommunityModItem
    from .auth import AuthManager
    from .supabase_client import SupabaseClient

type _InstallWorkerAction = Literal["install", "update", "uninstall"]
type _AuthWorkerAction = Literal["signin", "signup"]


class CatalogSyncWorker(QThread):
    """Background worker for querying and synchronizing community catalog from Supabase."""

    sync_completed = Signal(bool, str, int)
    """Broadcasts the following: `(success, message, total_mods_count)`."""

    def __init__(self, client: ModBrowserClient, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.client: ModBrowserClient = client

    def run(self) -> None:
        try:
            success, msg = self.client.refresh_catalog_from_cloud()
            count: int = len(self.client._catalog_items)
            self.sync_completed.emit(success, msg, count)
        except Exception as e:
            self.sync_completed.emit(False, f"Catalog sync error: {e}", 0)


class ModInstallWorker(QThread):
    """
    Background worker for non-blocking mod package downloading, extraction, or updates.
    """

    install_completed = Signal(bool, str, object)
    """
    Passes a tuple of type:\n
    `(success: bool, message: str, CommunityModItem)`.
    """

    def __init__(
        self,
        client: ModBrowserClient,
        mod_item: CommunityModItem,
        action: _InstallWorkerAction = "install",
        parent: Optional[QObject] = None,
    ) -> None:
        """
        Install, uninstall, or update a mod/modpack.

        Args:
            client (ModBrowserClient): ModBrowserClient instance
            mod_item (CommunityModItem): CommunityModItem instance
            action (_InstallWorkerAction, optional): "(install | uninstall | update)".
                Defaults to "install".
            parent (Optional[QObject], optional): Optional widget tree parent. Defaults to None.
        """
        super().__init__(parent)
        self.client: ModBrowserClient = client
        self.mod_item: CommunityModItem = mod_item
        self.action: _InstallWorkerAction = action

    def run(self) -> None:
        """
        Attempts to either install, update, or uninstall the provided `mod_item`.\n
        Emits `install_completed` Signal.
        """
        try:
            match self.action:
                case "install":
                    success, msg = self.client.install_mod(self.mod_item)
                case "update":
                    success, msg = self.client.update_mod(self.mod_item)
                case "uninstall":
                    success, msg = self.client.uninstall_mod(self.mod_item)
                case _:
                    success, msg = False, f"Unknown action '{self.action}'."

            self.install_completed.emit(success, msg, self.mod_item)
        except Exception as e:
            self.install_completed.emit(False, f"Operation failed: {e}", self.mod_item)


class BatchModInstallWorker(QThread):
    """Background worker installing/updating an ordered queue of mods and dependencies."""

    progress_changed = Signal(int, int, str)
    batch_completed = Signal(bool, str, object)
    """Emits `(all_success, summary_message, results_list)`."""

    def __init__(
        self,
        client: ModBrowserClient,
        queue: Sequence[tuple[CommunityModItem, _InstallWorkerAction]],
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self.client: ModBrowserClient = client
        self.queue: list[tuple[CommunityModItem, _InstallWorkerAction]] = list(queue)

    def run(self) -> None:
        total: int = len(self.queue)
        results: list[tuple[str, bool, str]] = []
        failed_msgs: list[str] = []
        for idx, (mod_item, action) in enumerate(self.queue, start=1):
            verb: str = (
                "Updating"
                if action == "update"
                else ("Uninstalling" if action == "uninstall" else "Installing")
            )
            self.progress_changed.emit(idx, total, f"{verb} '{mod_item.name}' ({idx}/{total})...")
            try:
                match action:
                    case "install":
                        ok, msg = self.client.install_mod(mod_item)
                    case "update":
                        ok, msg = self.client.update_mod(mod_item)
                    case "uninstall":
                        ok, msg = self.client.uninstall_mod(mod_item)
                    case _:
                        ok, msg = False, f"Unknown action '{action}'."
            except Exception as e:
                ok, msg = False, f"Operation failed: {e}"
            results.append((mod_item.name, ok, msg))
            if not ok:
                failed_msgs.append(f"{mod_item.name}: {msg}")

        succeeded: int = sum(1 for _, ok, _ in results if ok)
        if not failed_msgs:
            summary: str = f"Successfully installed/updated {succeeded} of {total} mod(s)."
            self.batch_completed.emit(True, summary, results)
        else:
            summary = (
                f"Completed {succeeded} of {total} mod(s).\n\nErrors:\n• "
                + "\n• ".join(failed_msgs)
            )
            self.batch_completed.emit(False, summary, results)


class AuthWorker(QThread):
    """Background worker for asynchronous Supabase Auth sign-in and sign-up requests."""

    auth_completed = Signal(bool, str, object)
    """
    Passes a tuple of type:\n
    `(success: bool, message: str, Optional[UserProfile])`.
    """

    def __init__(
        self,
        auth: AuthManager,
        action: _AuthWorkerAction,
        email: str,
        password: str,
        username: str = "",
        remember_me: bool = False,
        parent: Optional[QObject] = None,
    ) -> None:
        """
        Request a sign-in or sign-up for Supabase Auth.

        Args:
            auth (AuthManager): AuthManager instance
            action (_AuthWorkerAction): "(signin | signup)"
            email (str): User email
            password (str): User password
            username (str, optional): Optional username. Defaults to "".
            parent (Optional[QObject], optional): Optional widget tree parent. Defaults to None.
        """
        super().__init__(parent)
        self.auth: AuthManager = auth
        self.action: _AuthWorkerAction = action
        self.email: str = email
        self.password: str = password
        self.username: str = username
        self.remember_me: bool = remember_me

    def run(self) -> None:
        """
        Attempts a request for the user to either sign-in or sign-up
        with the Supabase Auth.\n
        Emits `auth_completed` Signal.
        """
        try:
            match self.action:
                case "signin":
                    res = self.auth.sign_in_with_password(
                        self.email, self.password, remember_me=self.remember_me
                    )
                    self.auth_completed.emit(res.success, res.message, res.profile)
                case "signup":
                    res = self.auth.sign_up(
                        self.email, self.password, self.username,
                        remember_me=self.remember_me
                    )
                    self.auth_completed.emit(res.success, res.message, res.profile)
                case _:
                    self.auth_completed.emit(
                        False, f"Unknown auth action '{self.action}'", None
                    )
        except Exception as e:
            self.auth_completed.emit(False, f"Authentication error: {e}", None)


class AdminCheckWorker(QThread):
    """Background worker for checking admin status without blocking the UI thread."""

    check_completed = Signal(bool)

    def __init__(self, cloud: SupabaseClient, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.cloud: SupabaseClient = cloud

    def run(self) -> None:
        try:
            self.check_completed.emit(self.cloud.is_admin())
        except Exception:
            self.check_completed.emit(False)


class CollectionsSyncWorker(QThread):
    """Background worker for syncing community mod collections from Supabase."""

    sync_completed = Signal(bool, str, int)

    def __init__(
        self, client: ModBrowserClient, parent: Optional[QObject] = None
    ) -> None:
        super().__init__(parent)
        self.client: ModBrowserClient = client

    def run(self) -> None:
        try:
            if not self.client._catalog_items and self.client.cloud.is_configured:
                self.client.refresh_catalog_from_cloud()
            ok, msg = self.client.refresh_collections_from_cloud()
            self.sync_completed.emit(ok, msg, len(self.client._community_collections))
        except Exception as exc:
            self.sync_completed.emit(False, f"Collections sync error: {exc}", 0)


class CollectionPublishWorker(QThread):
    """Background worker for publishing or unpublishing a community mod collection."""

    completed = Signal(bool, str, object)

    def __init__(
        self,
        client: ModBrowserClient,
        action: Literal["publish", "unpublish"],
        *,
        collection: object = None,
        collection_id: str = "",
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self.client: ModBrowserClient = client
        self.action: Literal["publish", "unpublish"] = action
        self.collection: object = collection
        self.collection_id: str = collection_id

    def run(self) -> None:
        try:
            if self.action == "publish":
                ok, msg, item = self.client.publish_community_collection(self.collection)
                self.completed.emit(ok, msg, item)
                return
            if self.action == "unpublish":
                ok, msg = self.client.unpublish_community_collection(self.collection_id)
                self.completed.emit(ok, msg, None)
                return
            self.completed.emit(
                False, f"Unknown collection action '{self.action}'.", None
            )
        except Exception as exc:
            self.completed.emit(False, f"Collection request failed: {exc}", None)
