"""
PyToNingans - Optional Discord Rich Presence (IPC)
==================================================
Offline-first, zero-dependency Discord Rich Presence client using Discord's
local IPC pipe/socket on a dedicated background daemon thread.
Never blocks the Qt main thread and never auto-retries after a failed connect.
"""
from __future__ import annotations

import json, os, platform, queue, socket, struct, threading, time, uuid, weakref
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication

from .settings import SettingsManager

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget
    from io import FileIO

DEFAULT_DISCORD_CLIENT_ID: str = "1579151064412725278"

type _JsonDict = dict[str, Any]
type _QueueItem = tuple[str, Optional[str | _JsonDict]]

_OP_HANDSHAKE = 0
_OP_FRAME = 1
_OP_CLOSE = 2

# TODO: Refactor DiscordIPCClient to be more modular or have mixins instead
class _DiscordIPCClient:
    """Minimal pure-stdlib Discord local IPC transport."""

    def __init__(self) -> None:
        self._pipe: Optional[FileIO] = None
        self._sock: Optional[socket.socket] = None
        self._is_windows: bool = platform.system() == "Windows"

    @property
    def is_connected(self) -> bool:
        return self._pipe is not None or self._sock is not None

    def connect(self, client_id: str) -> None:
        self.close()
        if self._is_windows:
            for idx in range(10):
                pipe_path: str = rf"\\.\pipe\discord-ipc-{idx}"
                try:
                    self._pipe = open(pipe_path, "r+b", buffering=0)
                    break
                except OSError:
                    continue
            if self._pipe is None:
                raise ConnectionError("Discord desktop client not detected.")
        else:
            runtime_dir: str = (
                os.environ.get("XDG_RUNTIME_DIR") or
                os.environ.get("TMPDIR") or
                os.environ.get("TMP") or
                "/tmp"
            )
            af_unix: Optional[int] = getattr(socket, "AF_UNIX", None)
            if af_unix is None:
                raise ConnectionError(
                    "Unix domain sockets are not supported on this platform."
                )

            for idx in range(10):
                sock_path: str = os.path.join(runtime_dir, f"discord-ipc-{idx}")
                if not os.path.exists(sock_path):
                    continue
                sock = socket.socket(af_unix, socket.SOCK_STREAM)
                sock.settimeout(3.0)
                try:
                    sock.connect(sock_path)
                    self._sock = sock
                    break
                except OSError:
                    sock.close()
            if self._sock is None:
                raise ConnectionError(
                    "Discord desktop client not detected."
                )

        self._send(_OP_HANDSHAKE, {"v": 1, "client_id": client_id})
        opcode, resp = self._recv()
        if opcode != _OP_FRAME or resp.get("evt") == "ERROR":
            msg: str = resp.get("data", {}).get(
                "message", "Discord handshake failed."
            )
            self.close()
            raise ConnectionError(msg)

    def set_activity(self, activity: dict[str, Any]) -> None:
        if not self.is_connected:
            raise ConnectionError("Not connected to Discord.")
        payload: dict[str, Any] = {
            "cmd": "SET_ACTIVITY",
            "args": {
                "pid": os.getpid(),
                "activity": activity,
            },
            "nonce": uuid.uuid4().hex,
        }
        self._send(_OP_FRAME, payload)
        opcode, resp = self._recv()
        if opcode != _OP_FRAME or resp.get("evt") == "ERROR":
            msg: str = resp.get("data", {}).get(
                "message", "Discord rejected activity update."
            )
            raise ConnectionError(msg)

    def clear_activity(self) -> None:
        if not self.is_connected:
            return
        payload: dict[str, Any] = {
            "cmd": "SET_ACTIVITY",
            "args": {"pid": os.getpid()},
            "nonce": uuid.uuid4().hex,
        }
        self._send(_OP_FRAME, payload)
        self._recv()

    def close(self) -> None:
        if self._pipe is not None:
            try:
                self._send(_OP_CLOSE, {})
            except Exception:
                pass
            try:
                self._pipe.close()
            except Exception:
                pass
            self._pipe = None

        if self._sock is not None:
            try:
                self._send(_OP_CLOSE, {})
            except Exception:
                pass
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None

    def _send(self, opcode: int, payload: dict[str, Any]) -> None:
        encoded: bytes = json.dumps(payload).encode("utf-8")
        frame: bytes = struct.pack("<II", opcode, len(encoded)) + encoded
        if self._pipe is not None:
            self._pipe.write(frame)
            self._pipe.flush()
        elif self._sock is not None:
            self._sock.sendall(frame)

    def _read_exact(self, length: int) -> bytes:
        chunks: list[bytes] = []
        remaining: int = length
        data: bytes
        while remaining > 0:
            if self._pipe is not None:
                data = self._pipe.read(remaining)
            elif self._sock is not None:
                data = self._sock.recv(remaining)
            else:
                raise ConnectionError("IPC closed.")
            if not data:
                raise ConnectionError("Discord IPC connection closed.")
            chunks.append(data)
            remaining -= len(data)
        return b"".join(chunks)

    def _recv(self) -> tuple[int, dict[str, Any]]:
        header: bytes = self._read_exact(8)
        opcode, length = struct.unpack("<II", header)
        body: bytes = self._read_exact(length) if length > 0 else b"{}"
        return opcode, json.loads(body.decode("utf-8"))


@dataclass(kw_only=True, slots=True)
class _PresenceContext:
    key: str
    details: str
    state: str
    widget_ref: Optional[weakref.ref[QWidget]] = None


class _WindowFocusFilter(QObject):
    """Watches WindowActivate / Close on registered windows to keep RPC focus-aware."""

    def __init__(self, manager: DiscordRPCManager, key: str, parent: QWidget) -> None:
        super().__init__(parent)
        self._manager = manager
        self._key = key

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        event_type: QEvent.Type = event.type()
        if event_type == QEvent.Type.WindowActivate:
            self._manager.activate_context(self._key)
        elif event_type == QEvent.Type.Close:
            self._manager.pop_context(self._key)
        return False


class DiscordRPCManager(QObject):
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
        self._base_details: str = "Desktop Entities Engine"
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
        """Creates a thread-safe deep copy of `_current_activity` while holding `self._lock`."""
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
        Aligns RPC connection state with the current `AppSettings` without auto-retrying failures.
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
                # Never auto-retry after a failed connection; wait for explicit user retry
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
        """Normalizes up to 2 (label, url) pairs for Discord's 32-char label and HTTPS rules."""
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

    @staticmethod
    def _is_widget_focused_or_no_app_focus(widget: Optional[QWidget]) -> bool:
        """
        Returns True if `widget` is currently the active app window, or if no
        other app window/menu currently holds focus.
        """
        active_win: Optional[QWidget] = QApplication.activeWindow()
        if active_win is None:
            return True
        if widget is None:
            return False
        return active_win is widget or widget.isAncestorOf(active_win)

    def _apply_effective_presence_locked(self) -> Optional[dict[str, Any]]:
        """Resolves the top active context (or base presence) and returns a snapshot if changed."""
        # Prune any garbage-collected widgets
        alive_order: list[str] = []
        for k in self._context_order:
            ctx: Optional[_PresenceContext] = self._contexts.get(k)
            if ctx is None:
                continue
            if ctx.widget_ref is not None and ctx.widget_ref() is None:
                self._contexts.pop(k, None)
                self._installed_filters.pop(k, None)
                continue
            alive_order.append(k)
        self._context_order = alive_order

        if self._context_order:
            top_ctx = self._contexts[self._context_order[-1]]
            target_details = top_ctx.details
            target_state = top_ctx.state
        else:
            target_details = self._base_details
            target_state = self._base_state

        sanitized_details = self._sanitize_field(target_details) or "Desktop Companions"
        sanitized_state = self._sanitize_field(target_state)

        changed: bool = False
        if self._current_activity.get("details") != sanitized_details:
            self._current_activity["details"] = sanitized_details
            changed = True
        if sanitized_state is not None:
            if self._current_activity.get("state") != sanitized_state:
                self._current_activity["state"] = sanitized_state
                changed = True
        elif "state" in self._current_activity:
            self._current_activity.pop("state", None)
            changed = True

        if changed and self._status_key == "connected":
            return self._snapshot_activity_locked()
        return None

    def set_base_presence(
        self,
        *,
        details: Optional[str] = None,
        state: Optional[str] = None,
    ) -> None:
        """Updates the fallback desktop presence used when no window context is active."""
        with self._lock:
            if details is not None:
                self._base_details = details
            if state is not None:
                self._base_state = state
            snapshot = self._apply_effective_presence_locked()
        if snapshot is not None:
            self._queue.put(("update", snapshot))

    def push_context(
        self,
        key: str,
        *,
        details: str,
        state: str,
        widget: Optional[QWidget] = None,
        require_focus: bool = True,
    ) -> None:
        """
        Pushes or updates a scoped window context on the presence stack.
        When `require_focus` is True, `details` only takes over if `widget` is
        focused or no other app window is currently focused.
        """
        if widget is not None and key not in self._installed_filters:
            filter = _WindowFocusFilter(self, key, widget)
            widget.installEventFilter(filter)
            self._installed_filters[key] = filter

        can_promote: bool = (
            (not require_focus) or self._is_widget_focused_or_no_app_focus(widget)
        )
        widget_ref: Optional[weakref.ReferenceType[QWidget]] = (
            weakref.ref(widget) if widget is not None else None
        )

        with self._lock:
            self._contexts[key] = _PresenceContext(
                key=key,
                details=details,
                state=state,
                widget_ref=widget_ref,
            )
            if key not in self._context_order:
                if can_promote:
                    self._context_order.append(key)
                else:
                    self._context_order.insert(0, key)
            elif can_promote:
                self._context_order.remove(key)
                self._context_order.append(key)

            snapshot: Optional[dict[str, Any]] = self._apply_effective_presence_locked()

        if snapshot is not None:
            self._queue.put(("update", snapshot))

    def activate_context(self, key: str) -> None:
        """Promotes an existing context to the top of the stack when its window is focused."""
        with self._lock:
            if key not in self._contexts:
                return
            if key in self._context_order:
                self._context_order.remove(key)
            self._context_order.append(key)
            snapshot: Optional[dict[str, Any]] = self._apply_effective_presence_locked()
        if snapshot is not None:
            self._queue.put(("update", snapshot))

    def update_context(
        self,
        key: str,
        *,
        details: Optional[str] = None,
        state: Optional[str] = None,
    ) -> None:
        """Updates an existing context's fields without altering focus order."""
        with self._lock:
            ctx: Optional[_PresenceContext] = self._contexts.get(key)
            if ctx is None:
                return
            if details is not None:
                ctx.details = details
            if state is not None:
                ctx.state = state
            snapshot: Optional[dict[str, Any]] = self._apply_effective_presence_locked()
        if snapshot is not None:
            self._queue.put(("update", snapshot))

    def pop_context(self, key: str) -> None:
        """Removes a window context from the stack and restores the next active presence."""
        with self._lock:
            self._contexts.pop(key, None)
            if key in self._context_order:
                self._context_order.remove(key)
            self._installed_filters.pop(key, None)
            snapshot = self._apply_effective_presence_locked()
        if snapshot is not None:
            self._queue.put(("update", snapshot))

    def shutdown(self) -> None:
        """Cleanly disconnects IPC and terminates the background worker."""
        if (
            self._status_timer is not None and
            threading.current_thread() is threading.main_thread()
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
                if self._on_connect(arg): continue

            if cmd == "update":
                if self._on_update(arg): continue
    
    def _on_connect(self, arg: object) -> bool:
        """Returns True if loop must be skipped."""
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
        """Returns True if loop must be skipped."""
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
