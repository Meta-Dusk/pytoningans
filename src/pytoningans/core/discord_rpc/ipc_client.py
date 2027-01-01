"""Minimal pure-stdlib Discord local IPC pipe/socket transport."""
from __future__ import annotations

import json, os, socket, struct, sys, uuid
from typing import TYPE_CHECKING, Any, Optional

from .models import _OP_CLOSE, _OP_FRAME, _OP_HANDSHAKE

if TYPE_CHECKING:
    from io import FileIO


class _DiscordIPCClient:
    """Minimal pure-stdlib Discord local IPC transport."""

    def __init__(self) -> None:
        self._pipe: Optional[FileIO] = None
        self._sock: Optional[socket.socket] = None
        self._is_windows: bool = sys.platform == "win32"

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
                raise ConnectionError("Discord desktop client not detected.")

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
