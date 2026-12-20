"""Minimal sway IPC client (i3 protocol over the unix socket, stdlib only)."""
from __future__ import annotations

import json
import os
import socket
import struct
from dataclasses import dataclass

MAGIC = b"i3-ipc"
GET_TREE = 4
SUBSCRIBE = 2
_EVENT_BIT = 0x80000000


@dataclass(frozen=True)
class Window:
    con_id: int
    app_id: str
    title: str
    x: int
    y: int
    w: int
    h: int

    @property
    def geometry(self) -> str:
        return f"{self.x},{self.y} {self.w}x{self.h}"


def pack(msg_type: int, payload: bytes = b"") -> bytes:
    return MAGIC + struct.pack("=II", len(payload), msg_type) + payload


def _read_exact(sock: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("sway IPC closed")
        buf += chunk
    return buf


def read_message(sock: socket.socket) -> tuple[int, object]:
    header = _read_exact(sock, 14)
    if header[:6] != MAGIC:
        raise ValueError("bad IPC magic")
    length, msg_type = struct.unpack("=II", header[6:])
    return msg_type, json.loads(_read_exact(sock, length))


def connect() -> socket.socket:
    path = os.environ.get("SWAYSOCK")
    if not path:
        raise RuntimeError("SWAYSOCK is not set; is sway running?")
    sock = socket.socket(socket.AF_UNIX)
    sock.connect(path)
    return sock


def request(msg_type: int, payload: bytes = b""):
    with connect() as sock:
        sock.sendall(pack(msg_type, payload))
        return read_message(sock)[1]


def find_focused(node: dict) -> Window | None:
    """Return the focused application window in a get_tree result."""
    if node.get("focused") and (node.get("app_id") or node.get("window_properties") or node.get("pid")):
        r = node["rect"]
        props = node.get("window_properties") or {}
        return Window(
            con_id=node["id"],
            app_id=node.get("app_id") or props.get("class") or "",
            title=node.get("name") or "",
            x=r["x"], y=r["y"], w=r["width"], h=r["height"],
        )
    for child in node.get("nodes", []) + node.get("floating_nodes", []):
        found = find_focused(child)
        if found:
            return found
    return None


def focused_window() -> Window | None:
    return find_focused(request(GET_TREE))


def subscribe_window_events():
    """Yield window event dicts forever; raises on connection loss."""
    sock = connect()
    try:
        sock.sendall(pack(SUBSCRIBE, b'["window"]'))
        read_message(sock)  # subscribe reply
        while True:
            msg_type, body = read_message(sock)
            if msg_type & _EVENT_BIT:
                yield body
    finally:
        sock.close()
