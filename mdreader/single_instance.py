from __future__ import annotations

import getpass
import hashlib
import json
import os
import struct
import time
from pathlib import Path
from typing import Any, Optional, cast

from PySide6.QtCore import QCoreApplication, QIODevice, QLockFile, QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


MAX_MESSAGE_BYTES = 64 * 1024
MAX_PATHS = 32
_HEADER = struct.Struct("!I")


class SingleInstance(QObject):
    pathsReceived = Signal(list)
    activateRequested = Signal()

    def __init__(
        self,
        name: str = "MdReader.Markdown.1",
        lock_path: Optional[Path] = None,
    ) -> None:
        super().__init__()
        if lock_path is None:
            app_data = Path(os.environ.get("APPDATA", Path.home() / ".config"))
            lock_path = app_data / "MdReader" / "instance.lock"
        self.lock_path = Path(lock_path)
        self._lock = QLockFile(str(self.lock_path))
        self._lock.setStaleLockTime(30_000)
        try:
            user = getpass.getuser()
        except OSError:
            user = os.environ.get("USERNAME", "unknown")
        identity = f"{user}\0{Path.home()}\0{self.lock_path.resolve(strict=False)}"
        digest = hashlib.sha256(identity.encode("utf-8", "surrogatepass")).hexdigest()[:20]
        self._server_name = f"{name}.{digest}"
        self._server: QLocalServer | None = None
        self._sockets: set[QLocalSocket] = set()
        self._buffers: dict[QLocalSocket, bytearray] = {}
        self._acquired = False

    def acquire(self) -> bool:
        if self._acquired:
            return True
        try:
            self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            return False

        locked = self._lock.tryLock(100)
        if not locked and self._lock.removeStaleLockFile():
            locked = self._lock.tryLock(100)
        if not locked:
            return False

        server = QLocalServer(self)
        # A leftover socket can only be removed after this process owns the lock.
        QLocalServer.removeServer(self._server_name)
        if not server.listen(self._server_name):
            server.close()
            server.deleteLater()
            self._lock.unlock()
            return False
        server.newConnection.connect(self._accept_connections)
        self._server = server
        self._acquired = True
        return True

    def send_to_primary(self, paths: list[str]) -> bool:
        if len(paths) > MAX_PATHS or any(not isinstance(path, str) for path in paths):
            return False
        try:
            payload = json.dumps(
                paths, ensure_ascii=False, separators=(",", ":")
            ).encode("utf-8")
        except (TypeError, ValueError, UnicodeError):
            return False
        if len(payload) > MAX_MESSAGE_BYTES:
            return False
        packet = _HEADER.pack(len(payload)) + payload

        socket = QLocalSocket()
        socket.connectToServer(self._server_name, QIODevice.OpenModeFlag.WriteOnly)
        if not socket.waitForConnected(1500):
            socket.abort()
            return False
        try:
            written = socket.write(packet)
            if written != len(packet):
                socket.abort()
                return False
            socket.flush()
            app = QCoreApplication.instance()
            if app is None:
                socket.waitForBytesWritten(2000)
            else:
                deadline = time.monotonic() + 2.0
                while socket.bytesToWrite() > 0 and time.monotonic() < deadline:
                    # Also supports an in-process secondary used by Qt integration tests.
                    QCoreApplication.processEvents()
                    if socket.bytesToWrite() > 0:
                        time.sleep(0.001)
            # The primary may validly close its end as soon as it has parsed JSON.
            if socket.bytesToWrite() > 0:
                socket.abort()
                return False
            if socket.state() != QLocalSocket.LocalSocketState.UnconnectedState:
                socket.disconnectFromServer()
            return True
        except (OSError, RuntimeError):
            socket.abort()
            return False

    def _accept_connections(self) -> None:
        server = self._server
        if server is None:
            return
        while server.hasPendingConnections():
            socket = server.nextPendingConnection()
            if socket is None:
                continue
            self._sockets.add(socket)
            self._buffers[socket] = bytearray()
            socket.readyRead.connect(lambda current=socket: self._read_socket(current))
            socket.disconnected.connect(
                lambda current=socket: self._socket_disconnected(current)
            )
            if socket.bytesAvailable():
                self._read_socket(socket)

    def _read_socket(self, socket: QLocalSocket) -> None:
        buffer = self._buffers.get(socket)
        if buffer is None:
            return
        buffer.extend(cast(Any, socket.readAll()))
        if len(buffer) > _HEADER.size + MAX_MESSAGE_BYTES:
            self._drop_socket(socket)
            return
        if len(buffer) < _HEADER.size:
            return

        payload_size = _HEADER.unpack(buffer[: _HEADER.size])[0]
        if payload_size > MAX_MESSAGE_BYTES:
            self._drop_socket(socket)
            return
        message_size = _HEADER.size + payload_size
        if len(buffer) < message_size:
            return
        if len(buffer) != message_size:
            self._drop_socket(socket)
            return

        try:
            message = json.loads(bytes(buffer[_HEADER.size:]).decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError):
            self._drop_socket(socket)
            return
        if (
            not isinstance(message, list)
            or len(message) > MAX_PATHS
            or any(not isinstance(path, str) for path in message)
        ):
            self._drop_socket(socket)
            return

        self._buffers.pop(socket, None)
        if message:
            for path in message:
                self.pathsReceived.emit([path])
        else:
            self.activateRequested.emit()
        socket.disconnectFromServer()

    def _drop_socket(self, socket: QLocalSocket) -> None:
        self._buffers.pop(socket, None)
        self._sockets.discard(socket)
        socket.abort()
        socket.deleteLater()

    def _socket_disconnected(self, socket: QLocalSocket) -> None:
        self._buffers.pop(socket, None)
        self._sockets.discard(socket)
        socket.deleteLater()

    def close(self) -> None:
        server = self._server
        self._server = None
        if server is not None:
            server.close()
            server.deleteLater()
        for socket in list(self._sockets):
            socket.abort()
            socket.deleteLater()
        self._sockets.clear()
        self._buffers.clear()
        if self._acquired:
            self._lock.unlock()
            self._acquired = False
