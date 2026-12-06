"""
PyToNingans - Optional Discord Rich Presence (IPC)
==================================================
Offline-first, zero-dependency Discord Rich Presence client using Discord's
local IPC pipe/socket on a dedicated background daemon thread.
Never blocks the Qt main thread and never auto-retries after a failed connect.
"""
from __future__ import annotations

import json, os, platform, queue, socket, struct, threading, time, uuid
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import QObject, Signal

from .settings import SettingsManager

if TYPE_CHECKING:
    from io import FileIO

DEFAULT_DISCORD_CLIENT_ID: str = "1579151064412725278"

_OP_HANDSHAKE = 0
_OP_FRAME = 1
_OP_CLOSE = 2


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
                pipe_path = rf"\\.\pipe\discord-ipc-{idx}"
                try:
                    self._pipe = open(pipe_path, "r+b", buffering=0)
                    break
                except OSError:
                    continue
            if self._pipe is None:
                raise ConnectionError("Discord desktop client not detected.")
        else:
            runtime_dir: str = (
                os.environ.get("XDG_RUNTIME_DIR")
                or os.environ.get("TMPDIR")
                or os.environ.get("TMP")
                or "/tmp"
            )
            af_unix: Optional[int] = getattr(socket, "AF_UNIX", None)
            if af_unix is None:
                raise ConnectionError("Unix domain sockets are not supported on this platform.")

            for idx in range(10):
                sock_path = os.path.join(runtime_dir, f"discord-ipc-{idx}")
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
                raise ConnectionError("Discord desktop client not detected.")

        self._send(_OP_HANDSHAKE, {"v": 1, "client_id": client_id})
        opcode, resp = self._recv()
        if opcode != _OP_FRAME or resp.get("evt") == "ERROR":
            msg: str = resp.get("data", {}).get("message", "Discord handshake failed.")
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
            msg: str = resp.get("data", {}).get("message", "Discord rejected activity update.")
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


class DiscordRPCManager(QObject):
    """
    Thread-safe, offline-first Discord Rich Presence manager.
    All IPC operations run on a dedicated daemon thread so Qt's UI thread never blocks.
    """

    status_changed = Signal(str, str)
    """Emits (status_key, status_message) where status_key is disabled|connecting|connected|failed."""

    _instance: Optional[DiscordRPCManager] = None

    def __init__(self) -> None:
        super().__init__()
        self._ipc = _DiscordIPCClient()
        self._queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._lock = threading.Lock()
        self._start_timestamp: int = int(time.time())
        self._status_key: str = "disabled"
        self._status_message: str = "Disabled (offline-first)"
        self._desired_enabled: bool = False
        self._has_failed_once: bool = False
        self._last_client_id: str = ""
        self._current_activity: dict[str, Any] = {
            "details": "Desktop Companions",
            "state": "Idle on Desktop",
            "timestamps": {"start": self._start_timestamp},
            "assets": {
                "large_image": "icon",
                "large_text": "PyToNingans",
            },
        }
        self._shutdown_flag = False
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
        try:
            self.status_changed.emit(key, message)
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
        """Creates a thread-safe deep copy of _current_activity while holding self._lock."""
        snapshot: dict[str, Any] = {
            k: v for k, v in self._current_activity.items() if k not in ("assets", "timestamps")
        }
        if "timestamps" in self._current_activity:
            snapshot["timestamps"] = dict(self._current_activity["timestamps"])
        if "assets" in self._current_activity:
            assets: dict[str, Any] = {
                k: v for k, v in self._current_activity["assets"].items() if v
            }
            if assets:
                snapshot["assets"] = assets
        return snapshot

    def sync_with_settings(self) -> None:
        """Aligns RPC connection state with the current AppSettings without auto-retrying failures."""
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

    def update_presence(
        self, *,
        details: Optional[str] = None,
        state: Optional[str] = None,
        large_image: Optional[str] = None,
        large_text: Optional[str] = None,
        reset_timer: bool = False,
    ) -> None:
        """Queues a non-blocking, deep-copied Rich Presence activity update if connected."""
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
                    self._current_activity.get("assets", {}).pop("large_image", None)

            if large_text is not None:
                sanitized_large_text: Optional[str] = self._sanitize_field(large_text)
                if sanitized_large_text is not None:
                    self._current_activity.setdefault(
                        "assets", {}
                    )["large_text"] = sanitized_large_text
                else:
                    self._current_activity.get("assets", {}).pop("large_text", None)

            if reset_timer:
                self._start_timestamp = int(time.time())
                self._current_activity["timestamps"] = {"start": self._start_timestamp}

            is_connected: bool = self._status_key == "connected"
            activity_snapshot = self._snapshot_activity_locked() if is_connected else None

        if is_connected and activity_snapshot is not None:
            self._queue.put(("update", activity_snapshot))

    def shutdown(self) -> None:
        """Cleanly disconnects IPC and terminates the background worker."""
        with self._lock:
            self._desired_enabled = False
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
                with self._lock:
                    should_connect = self._desired_enabled
                if not should_connect:
                    continue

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
                        continue

                    self._ipc.set_activity(activity_snapshot)
                    with self._lock:
                        self._has_failed_once = False
                    self._set_status("connected", "Connected to Discord")
                except Exception as exc:
                    self._ipc.close()
                    with self._lock:
                        self._has_failed_once = True
                    self._set_status("failed", f"Not connected: {exc}")
                continue

            if cmd == "update":
                latest_activity = arg
                deferred: list[tuple[str, Any]] = []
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
                    continue
                if not self._ipc.is_connected:
                    continue

                try:
                    self._ipc.set_activity(latest_activity)
                except Exception as exc:
                    self._ipc.close()
                    with self._lock:
                        self._has_failed_once = True
                    self._set_status("failed", f"Disconnected: {exc}")
