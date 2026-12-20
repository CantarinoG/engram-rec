"""Writing captures and searching them."""
from __future__ import annotations

import re
import sqlite3
import time

_DURATION = re.compile(r"^(\d+(?:\.\d+)?)([smhd])$")


def parse_since(value: str, now: float | None = None) -> float:
    """'30m', '2h', '3d' -> unix timestamp that long ago."""
    m = _DURATION.match(value.strip())
    if not m:
        raise ValueError(f"bad duration {value!r}; use e.g. 30m, 2h, 3d")
    secs = float(m.group(1)) * {"s": 1, "m": 60, "h": 3600, "d": 86400}[m.group(2)]
    return (now or time.time()) - secs


def insert_capture(conn: sqlite3.Connection, *, ts: float, app_id: str, title: str,
                   text: str, phash: int, frame_path: str | None, source: str = "screen",
                   device: str = "local", url: str | None = None) -> int:
    with conn:
        cur = conn.execute(
            "INSERT INTO captures (ts, source, device, app_id, title, url, text, phash, frame_path)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (ts, source, device, app_id, title, url, text, f"{phash:016x}", frame_path),
        )
    return cur.lastrowid


def fts_query(user_query: str) -> str:
    """Quote every word so punctuation can't break FTS5 syntax; AND them."""
    words = re.findall(r"\w+", user_query)
    return " ".join(f'"{w}"' for w in words)


def search(conn: sqlite3.Connection, query: str, *, source: str | None = None,
           since: float | None = None, until: float | None = None, limit: int = 20) -> list[dict]:
    q = fts_query(query)
    if not q:
        return []
    sql = ("SELECT c.id, c.ts, c.source, c.app_id, c.title,"
           " snippet(captures_fts, 0, '[', ']', '…', 24) AS snippet"
           " FROM captures_fts JOIN captures c ON c.id = captures_fts.rowid"
           " WHERE captures_fts MATCH ?")
    args: list = [q]
    if source:
        sql += " AND c.source = ?"; args.append(source)
    if since is not None:
        sql += " AND c.ts >= ?"; args.append(since)
    if until is not None:
        sql += " AND c.ts <= ?"; args.append(until)
    sql += " ORDER BY rank LIMIT ?"; args.append(limit)
    return [dict(r) for r in conn.execute(sql, args)]
