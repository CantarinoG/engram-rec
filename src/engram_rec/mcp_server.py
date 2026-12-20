"""Read-only MCP server (stdio). Never writes to the database."""
from __future__ import annotations

import json
import time
from datetime import datetime

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from .config import load_config
from .db import connect
from .status import get_status
from .store import parse_time_range, search, timeline

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True)
MAX_TEXT = 700  # chars of OCR text per capture in timeline-style results

mcp = MCPServer(
    "engram-rec",
    instructions=(
        "Local memory of what the user saw on their screen (OCR text with app/window "
        "metadata). Use `search` for a topic, `recent_context` for what they are doing now, "
        "`timeline` for a specific period. Results are OCR text and may contain errors."
    ),
)


def _when(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")


def _clip(text: str, n: int = MAX_TEXT) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[:n] + "…"


def _conn():
    cfg = load_config()
    if not cfg.db_path.exists():
        return None
    return connect(cfg.db_path, read_only=True)


def _format_timeline(rows: list[dict]) -> str:
    if not rows:
        return "No captures in that period."
    return "\n\n".join(
        f"[{_when(r['ts'])}] {r['app_id']} — {r['title']}\n{_clip(r['text'])}" for r in rows
    )


@mcp.tool(annotations=READ_ONLY)
def search_memory(query: str, source: str | None = None, time_range: str | None = None,
                  limit: int = 10) -> str:
    """Full-text search over everything captured. `time_range` is a duration like '2h' or '3d'
    (the last N), or 'START/END' ISO timestamps. `source` filters e.g. 'screen'."""
    conn = _conn()
    if conn is None:
        return "No database yet; the capture daemon has never run."
    start, end = parse_time_range(time_range)
    rows = search(conn, query, source=source, since=start, until=end, limit=min(limit, 50))
    if not rows:
        return "No matches."
    return "\n\n".join(
        f"[{_when(r['ts'])}] {r['app_id']} — {r['title']}\n{r['snippet'].replace(chr(10), ' ')}"
        for r in rows
    )


@mcp.tool(name="timeline", annotations=READ_ONLY)
def timeline_tool(start: str, end: str | None = None, limit: int = 40) -> str:
    """Chronological captures between two ISO-8601 timestamps (end defaults to now),
    e.g. start='2026-12-20T09:00'. Returns the newest `limit` if the period is long."""
    conn = _conn()
    if conn is None:
        return "No database yet; the capture daemon has never run."
    s, e = parse_time_range(f"{start}/{end or ''}")
    return _format_timeline(timeline(conn, s, e, limit=min(limit, 200)))


@mcp.tool(annotations=READ_ONLY)
def recent_context(minutes: int = 15, limit: int = 30) -> str:
    """What was on screen in the last `minutes` minutes, oldest first."""
    conn = _conn()
    if conn is None:
        return "No database yet; the capture daemon has never run."
    since = time.time() - max(minutes, 1) * 60
    return _format_timeline(timeline(conn, since, None, limit=min(limit, 200)))


@mcp.tool(annotations=READ_ONLY)
def status() -> str:
    """Hub status: capture count, first/last capture time, storage, retention."""
    return json.dumps(get_status(load_config()), indent=2)


def serve() -> None:
    mcp.run("stdio")
