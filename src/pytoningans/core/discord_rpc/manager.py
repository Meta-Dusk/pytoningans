"""Thread-safe, offline-first Discord Rich Presence manager singleton."""
from __future__ import annotations

import queue, threading, time
from typing import Any, Optional

from PySide6.QtCore import QCoreApplication, QObject, QTimer, Signal

from ..settings import SettingsManager
from .context_mixin import _DiscordContextMixin
from .ipc_client import _DiscordIPCClient
from .models import (
    DEFAULT_DISCORD_CLIENT_ID,
    _PresenceContext,
    _QueueItem,
    _WindowFocusFilter,
)
from .worker_mixin import _DiscordWorkerMixin


class DiscordRPCManager(_DiscordContextMixin, _DiscordWorkerMixin, QObject):
    """
    Thread-safe, offline-first Discord Rich Presence manager.
    All IPC operations run on a dedicated daemon thread so Qt's UI thread never blocks.
    """

    status_changed = Signal(str, str)
    """
    Emits `(status_key, status_message)` where `status_key` can be:\n
    `[disabled, connecting, connected, failed]`
    """

    _instance: Optional[DiscordRPCManager] = None

    def __init__(self) -> None:
        super().__init__()
        self._ipc = _DiscordIPCClient()
        self._queue: queue.Queue[_QueueItem] = queue.Queue()
        self._lock = threading.Lock()
        self._start_timestamp: int = int(time.time())
        self._status_key: str = "disabled"
        self._status_message: str = "Disabled (offline-first)"
        self._desired_enabled: bool = False
        self._has_failed_once: bool = False
        self._last_client_id: str = ""
        self._base_details: str = "Desktop Entities & Sandbox"
        self._base_state: str = "Idle on Desktop"
        self._contexts: dict[str, _PresenceContext] = {}
        self._context_order: list[str] = []
        self._installed_filters: dict[str, _WindowFocusFilter] = {}
        self._current_activity: dict[str, Any] = {
            "details": self._base_details,
            "state": self._base_state,
            "timestamps": {"start": self._start_timestamp},
            "assets": {
                "large_image": "icon",
                "large_text": "PyToNingans",
            },
            "buttons": [
                {
                    "label": "View Source",
                    "url": "https://github.com/Meta-Dusk/pytoningans",
                },
                {
                    "label": "Documentation",
                    "url": "https://meta-dusk.github.io/pytoningans/",
                },
            ],
        }
        self._shutdown_flag: bool = False
        self._pending_status: Optional[tuple[str, str]] = None
        self._status_timer: Optional[QTimer] = None
        if (
            threading.current_thread() is threading.main_thread() and
            QCoreApplication.instance() is not None
        ):
            timer = QTimer(self)
            timer.setInterval(100)
            timer.timeout.connect(self._flush_pending_status)
            timer.start()
            self._status_timer = timer
        self._worker = threading.Thread(
            target=self._worker_loop,
            name="DiscordRPCWorker",
            daemon=True,
        )
        self._worker.start()

    @classmethod
    def get(cls) -> DiscordRPCManager:
        if cls._instance is None:
            cls._instance = DiscordRPCManager()
        return cls._instance

    @property
    def status(self) -> tuple[str, str]:
        with self._lock:
            return self._status_key, self._status_message

    def _set_status(self, key: str, message: str) -> None:
        with self._lock:
            self._status_key = key
            self._status_message = message
            if threading.current_thread() is not threading.main_thread():
                self._pending_status = (key, message)
                return
        try:
            self.status_changed.emit(key, message)
        except RuntimeError:
            pass

    def _flush_pending_status(self) -> None:
        with self._lock:
            pending: Optional[tuple[str, str]] = self._pending_status
            self._pending_status = None
        if pending is None:
            return
        try:
            self.status_changed.emit(pending[0], pending[1])
        except RuntimeError:
            pass

    def _effective_client_id(self) -> str:
        custom_id: str = SettingsManager.get().settings.discord_client_id.strip()
        return custom_id or DEFAULT_DISCORD_CLIENT_ID

    @staticmethod
    def _sanitize_field(value: str) -> Optional[str]:
        """Normalizes text to satisfy Discord IPC's 2..128 character requirement."""
        cleaned: str = value.strip()
        if not cleaned:
            return None
        if len(cleaned) == 1:
            cleaned = f"{cleaned} "
        return cleaned[:128]

    def _snapshot_activity_locked(self) -> dict[str, Any]:
        """
        Creates a thread-safe deep copy of `_current_activity` while holding `self._lock`.
        """
        excluded_keys: set[str] = {"assets", "timestamps", "buttons", "party"}
        snapshot: dict[str, Any] = {
            k: v for k, v in self._current_activity.items() if k not in excluded_keys
        }
        if "timestamps" in self._current_activity:
            snapshot["timestamps"] = dict(self._current_activity["timestamps"])
        if "assets" in self._current_activity:
            assets: dict[str, Any] = {
                k: v for k, v in self._current_activity["assets"].items() if v
            }
            if assets:
                snapshot["assets"] = assets
        if "buttons" in self._current_activity:
            buttons: list[dict[str, str]] = [
                dict(btn) for btn in self._current_activity["buttons"]
            ]
            if buttons:
                snapshot["buttons"] = buttons
        if "party" in self._current_activity:
            party = dict(self._current_activity["party"])
            if "size" in party:
                party["size"] = list(party["size"])
            snapshot["party"] = party
        return snapshot

    def sync_with_settings(self) -> None:
        """
        Aligns RPC connection state with the current `AppSettings`
        without auto-retrying failures.
        """
        if not SettingsManager.get().settings.enable_discord_rpc:
            with self._lock:
                self._desired_enabled = False
                self._has_failed_once = False
            self._queue.put(("disconnect", None))
            return

        client_id: str = self._effective_client_id()
        with self._lock:
            self._desired_enabled = True
            if (
                self._status_key in ("connected", "connecting") and
                client_id == self._last_client_id
            ):
                return
            if self._has_failed_once and client_id == self._last_client_id:
                # Never auto-retry after a failed connection;
                # wait for explicit user retry
                return
            self._last_client_id = client_id

        self._queue.put(("connect", client_id))

    def reconnect(self) -> None:
        """Explicit user-triggered connection retry."""
        if not SettingsManager.get().settings.enable_discord_rpc:
            with self._lock:
                self._desired_enabled = False
            self._set_status("disabled", "Disabled (enable Discord Rich Presence first)")
            return

        client_id: str = self._effective_client_id()
        with self._lock:
            self._desired_enabled = True
            self._has_failed_once = False
            self._last_client_id = client_id

        self._queue.put(("connect", client_id))

    @staticmethod
    def _sanitize_buttons(buttons: list[tuple[str, str]]) -> list[dict[str, str]]:
        """
        Normalizes up to 2 (label, url) pairs for Discord's 32-char label and HTTPS rules.
        """
        sanitized: list[dict[str, str]] = []
        for raw_label, raw_url in buttons[:2]:
            label: str = raw_label.strip()[:32]
            url: str = raw_url.strip()[:512]
            if label and (url.startswith("https://") or url.startswith("http://")):
                sanitized.append({"label": label, "url": url})
        return sanitized

    def update_presence(
        self,
        *,
        details: Optional[str] = None,
        state: Optional[str] = None,
        large_image: Optional[str] = None,
        large_text: Optional[str] = None,
        small_image: Optional[str] = None,
        small_text: Optional[str] = None,
        party_size: Optional[tuple[int, int]] = None,
        buttons: Optional[list[tuple[str, str]]] = None,
        reset_timer: bool = False,
    ) -> None:
        """
        Queues a non-blocking, deep-copied Rich Presence activity update if connected.
        """
        with self._lock:
            if details is not None:
                sanitized_details: Optional[str] = self._sanitize_field(details)
                if sanitized_details is not None:
                    self._current_activity["details"] = sanitized_details

            if state is not None:
                sanitized_state: Optional[str] = self._sanitize_field(state)
                if sanitized_state is not None:
                    self._current_activity["state"] = sanitized_state
                else:
                    self._current_activity.pop("state", None)

            if large_image is not None:
                cleaned_img: str = large_image.strip()
                if cleaned_img:
                    self._current_activity.setdefault(
                        "assets", {}
                    )["large_image"] = cleaned_img
                else:
                    self._current_activity.get(
                        "assets", {}
                    ).pop("large_image", None)

            if large_text is not None:
                sanitized_large_text: Optional[str] = self._sanitize_field(large_text)
                if sanitized_large_text is not None:
                    self._current_activity.setdefault(
                        "assets", {}
                    )["large_text"] = sanitized_large_text
                else:
                    self._current_activity.get("assets", {}).pop("large_text", None)

            if small_image is not None:
                cleaned_small: str = small_image.strip()
                if cleaned_small:
                    self._current_activity.setdefault(
                        "assets", {}
                    )["small_image"] = cleaned_small
                else:
                    self._current_activity.get("assets", {}).pop("small_image", None)

            if small_text is not None:
                sanitized_small_text: Optional[str] = self._sanitize_field(small_text)
                if sanitized_small_text is not None:
                    self._current_activity.setdefault(
                        "assets", {}
                    )["small_text"] = sanitized_small_text
                else:
                    self._current_activity.get("assets", {}).pop("small_text", None)

            if party_size is not None:
                current_count, max_count = party_size
                if current_count > 0 and max_count >= current_count:
                    self._current_activity["party"] = {
                        "id": f"pytoningans-{self._start_timestamp}",
                        "size": [current_count, max_count],
                    }
                else:
                    self._current_activity.pop("party", None)

            if buttons is not None:
                sanitized_buttons: list[dict[str, str]] = self._sanitize_buttons(buttons)
                if sanitized_buttons:
                    self._current_activity["buttons"] = sanitized_buttons
                else:
                    self._current_activity.pop("buttons", None)

            if reset_timer:
                self._start_timestamp = int(time.time())
                self._current_activity["timestamps"] = {"start": self._start_timestamp}

            is_connected: bool = self._status_key == "connected"
            activity_snapshot: Optional[dict[str, Any]] = (
                self._snapshot_activity_locked() if is_connected else None
            )

        if is_connected and activity_snapshot is not None:
            self._queue.put(("update", activity_snapshot))

    def shutdown(self) -> None:
        """Cleanly disconnects IPC and terminates the background worker."""
        if (
            self._status_timer is not None
            and threading.current_thread() is threading.main_thread()
        ):
            self._status_timer.stop()
            self._status_timer = None
        with self._lock:
            self._desired_enabled = False
            self._pending_status = None
        self._shutdown_flag = True
        self._queue.put(("shutdown", None))
        if self._worker.is_alive() and threading.current_thread() is not self._worker:
            self._worker.join(timeout=1.0)
