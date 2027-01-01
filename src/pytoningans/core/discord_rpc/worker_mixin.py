"""Background IPC worker thread loop mixin for `DiscordRPCManager`."""
from __future__ import annotations

import queue
from typing import TYPE_CHECKING, Any, Optional

from .models import DEFAULT_DISCORD_CLIENT_ID, _JsonDict, _QueueItem

if TYPE_CHECKING:
    import threading

    from .ipc_client import _DiscordIPCClient


class _DiscordWorkerMixin:
    """Runs Discord IPC connect, disconnect, and coalesced update commands off-thread."""

    if TYPE_CHECKING:
        _ipc: _DiscordIPCClient
        _queue: queue.Queue[_QueueItem]
        _lock: threading.Lock
        _shutdown_flag: bool
        _desired_enabled: bool
        _has_failed_once: bool

        def _set_status(self, key: str, message: str) -> None: ...
        def _snapshot_activity_locked(self) -> dict[str, Any]: ...

    def _worker_loop(self) -> None:
        while not self._shutdown_flag:
            try:
                cmd, arg = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue

            if cmd == "shutdown":
                self._ipc.close()
                break

            if cmd == "disconnect":
                if self._ipc.is_connected:
                    try:
                        self._ipc.clear_activity()
                    except Exception:
                        pass
                    self._ipc.close()
                self._set_status("disabled", "Disabled (offline-first)")
                continue

            if cmd == "connect":
                if self._on_connect(arg):
                    continue

            if cmd == "update":
                if self._on_update(arg):
                    continue

    def _on_connect(self, arg: object) -> bool:
        """Returns True if loop must continue to the next queued command."""
        with self._lock:
            should_connect: bool = self._desired_enabled
        if not should_connect:
            return True

        client_id = str(arg or DEFAULT_DISCORD_CLIENT_ID)
        self._set_status("connecting", "Connecting to Discord...")
        try:
            self._ipc.connect(client_id)
            with self._lock:
                still_enabled = self._desired_enabled
                activity_snapshot = (
                    self._snapshot_activity_locked() if still_enabled else None
                )

            if not still_enabled or activity_snapshot is None:
                self._ipc.close()
                self._set_status("disabled", "Disabled (offline-first)")
                return True

            self._ipc.set_activity(activity_snapshot)
            with self._lock:
                self._has_failed_once = False
            self._set_status("connected", "Connected to Discord")
        except Exception as exc:
            self._ipc.close()
            with self._lock:
                self._has_failed_once = True
            self._set_status("failed", f"Not connected: {exc}")
        return True

    def _on_update(self, arg: Optional[str | _JsonDict]) -> bool:
        """Returns True if loop must continue to the next queued command."""
        latest_activity: Optional[str | _JsonDict] = arg
        deferred: list[_QueueItem] = []
        while True:
            try:
                next_cmd, next_arg = self._queue.get_nowait()
            except queue.Empty:
                break
            if next_cmd == "update":
                latest_activity = next_arg
            else:
                deferred.append((next_cmd, next_arg))

        for item in deferred:
            self._queue.put(item)

        if any(c in ("disconnect", "shutdown") for c, _ in deferred):
            return True
        if not self._ipc.is_connected:
            return True

        if not isinstance(latest_activity, dict):
            return True
        try:
            self._ipc.set_activity(latest_activity)
        except Exception as exc:
            self._ipc.close()
            with self._lock:
                self._has_failed_once = True
            self._set_status("failed", f"Disconnected: {exc}")
        return False
