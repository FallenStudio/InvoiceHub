"""Bounded local frames. Unix uses peer UID plus private filesystem permissions."""
from __future__ import annotations

import json
import os
import socket
import struct
import sys
from pathlib import Path

from invoice_hub.services.agent_policy import AgentError
from invoice_hub.services.agent_store import check_path

MAX_FRAME = 2 * 1024 * 1024


def encode(payload) -> bytes:
    return json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")


def decode(data: bytes) -> dict:
    def unique(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError("duplicate key")
            obj[key] = value
        return obj
    obj = json.loads(data, object_pairs_hook=unique, parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    if not isinstance(obj, dict):
        raise ValueError("object required")
    return obj


def verify_peer(sock) -> None:
    if sys.platform == "darwin":
        import ctypes
        uid, gid, size = ctypes.c_uint(), ctypes.c_uint(), ctypes.c_uint()
        size.value = ctypes.sizeof(uid)
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.getpeereid(sock.fileno(), ctypes.byref(uid), ctypes.byref(gid)) or uid.value != os.getuid():
            raise AgentError("AGENT_NOT_PAIRED")
    else:
        _, uid, _ = struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if uid != os.getuid():
            raise AgentError("AGENT_NOT_PAIRED")


class Channel:
    def __init__(self, connection, *, pipe=False):
        self.connection, self.pipe = connection, pipe
        self.reader = None if pipe else connection.makefile("rb")

    def send(self, payload):
        raw = encode(payload)
        if len(raw) > MAX_FRAME:
            raise AgentError("RESPONSE_TOO_LARGE", status_code=413)
        if self.pipe:
            self.connection.send_bytes(raw)
        else:
            self.connection.sendall(raw + b"\n")

    def receive(self):
        if self.pipe:
            if not self.connection.poll(610):
                raise TimeoutError
            data = self.connection.recv_bytes(MAX_FRAME)
        else:
            data = self.reader.readline(MAX_FRAME + 1)
            if not data:
                raise EOFError
            if len(data) > MAX_FRAME or not data.endswith(b"\n"):
                raise ValueError("frame too large")
        return decode(data)

    def close(self):
        if not self.pipe:
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        self.connection.close()
        if self.reader:
            self.reader.close()


def connect(root: Path) -> Channel:
    if os.name == "nt":
        import _winapi
        from multiprocessing.connection import PipeConnection

        from invoice_hub.platform.agent_pipe import address
        name = address(root)
        _winapi.WaitNamedPipe(name, 1000)
        handle = _winapi.CreateFile(name, 0xC0000000, 0, None, 3, 0x40000000, None)
        connection = PipeConnection(handle)
        try:
            from invoice_hub.platform.agent_pipe import verify_peer as verify_pipe_peer
            verify_pipe_peer(connection, server=True)
            _winapi.SetNamedPipeHandleState(handle, 2, None, None)
            return Channel(connection, pipe=True)
        except BaseException:
            connection.close()
            raise
    path = root / "gateway.sock"
    check_path(path)
    info = path.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise AgentError("AGENT_NOT_PAIRED")
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.settimeout(1)
        sock.connect(str(path))
        verify_peer(sock)
        sock.settimeout(610)
        return Channel(sock)
    except BaseException:
        sock.close()
        raise
