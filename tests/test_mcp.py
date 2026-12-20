import asyncio
import json
import os
import time

import pytest

from engram_rec.db import connect
from engram_rec.store import insert_capture, parse_time_range, timeline


def seed(db, rows):
    conn = connect(db)
    for i, (ts, text) in enumerate(rows):
        insert_capture(conn, ts=ts, app_id="foot", title=f"t{i}", text=text, phash=i, frame_path=None)
    conn.close()


def test_parse_time_range():
    assert parse_time_range(None) == (None, None)
    s, e = parse_time_range("1h", now=10000)
    assert s == 10000 - 3600 and e is None
    s, e = parse_time_range("2026-12-20T09:00/2026-12-20T10:00")
    assert e - s == 3600
    assert parse_time_range("2026-12-20T09:00/")[1] is None


def test_timeline_order_and_limit(tmp_path):
    seed(tmp_path / "d.db", [(100, "a"), (200, "b"), (300, "c")])
    conn = connect(tmp_path / "d.db", read_only=True)
    assert [r["text"] for r in timeline(conn, None, None)] == ["a", "b", "c"]
    assert [r["text"] for r in timeline(conn, 150, None)] == ["b", "c"]
    assert [r["text"] for r in timeline(conn, None, None, limit=2)] == ["b", "c"]


def test_server_end_to_end(tmp_path):
    """Spawn the real stdio server and call every tool through an MCP client."""
    from mcp import Client, StdioServerParameters
    from mcp.client.stdio import stdio_client

    seed(tmp_path / "engram-rec" / "engram.db", [(time.time() - 60, "quarterly budget spreadsheet")])

    async def go():
        params = StdioServerParameters(command="engram-rec", args=["mcp"],
                                      env={"PATH": os.environ["PATH"], "XDG_DATA_HOME": str(tmp_path),
                                           "ENGRAM_REC_CONFIG": str(tmp_path / "none.toml")})
        async with stdio_client(params) as (r, w):
            from mcp import ClientSession
            async with ClientSession(r, w) as s:
                await s.initialize()
                tools = {t.name: t for t in (await s.list_tools()).tools}
                assert set(tools) == {"search_memory", "timeline", "recent_context", "status"}
                assert all(t.annotations.read_only_hint for t in tools.values())
                hit = await s.call_tool("search_memory", {"query": "budget", "time_range": "1h"})
                assert "budget" in hit.content[0].text
                rc = await s.call_tool("recent_context", {"minutes": 5})
                assert "quarterly" in rc.content[0].text
                none = await s.call_tool("search_memory", {"query": "zebra"})
                assert none.content[0].text == "No matches."
                st = await s.call_tool("status", {})
                assert json.loads(st.content[0].text)["captures"] == 1

    asyncio.run(go())
