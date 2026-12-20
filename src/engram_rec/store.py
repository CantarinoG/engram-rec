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


def parse_time_range(value: str | None, now: float | None = None) -> tuple[float | None, float | None]:
    """'2h' (the last 2 hours) or 'START/END' with ISO-8601 timestamps; either side may be empty."""
    if not value:
        return None, None
    if "/" not in value:
        return parse_since(value, now), None
    from datetime import datetime

    start, end = (p.strip() for p in value.split("/", 1))
    to_ts = lambda s: datetime.fromisoformat(s).timestamp() if s else None  # noqa: E731
    return to_ts(start), to_ts(end)


def timeline(conn: sqlite3.Connection, start: float | None, end: float | None,
             limit: int = 50) -> list[dict]:
    """Captures in chronological order within [start, end]; the newest `limit` if truncated."""
    rows = conn.execute(
        "SELECT id, ts, source, app_id, title, text FROM captures"
        " WHERE (?1 IS NULL OR ts >= ?1) AND (?2 IS NULL OR ts <= ?2)"
        " ORDER BY ts DESC LIMIT ?3", (start, end, limit)).fetchall()
    return [dict(r) for r in reversed(rows)]
