"""Hub status summary, shared by the CLI and (later) the MCP `status` tool."""
from __future__ import annotations

from pathlib import Path

from . import __version__
from .config import Config
from .db import SCHEMA_VERSION, connect


def _dir_size(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def get_status(cfg: Config) -> dict:
    status: dict = {
        "version": __version__,
        "db_path": str(cfg.db_path),
        "db_exists": cfg.db_path.exists(),
        "frames_dir": str(cfg.frames_dir),
        "frame_retention_days": cfg.frame_retention,
        "frames_bytes": _dir_size(cfg.frames_dir),
    }
    if not cfg.db_path.exists():
        return status
    conn = connect(cfg.db_path, read_only=True)
    try:
        row = conn.execute("SELECT COUNT(*) n, MIN(ts) first, MAX(ts) last FROM captures").fetchone()
        status.update(
            schema_version=conn.execute("PRAGMA user_version").fetchone()[0],
            schema_expected=SCHEMA_VERSION,
            captures=row["n"],
            first_capture_ts=row["first"],
            last_capture_ts=row["last"],
        )
    finally:
        conn.close()
    return status
