"""Frame retention: a policy applied automatically, not a manual cleanup."""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from .config import Config


def prune_frames(conn: sqlite3.Connection, cfg: Config, now: float | None = None) -> int:
    """Delete frames older than `frame_retention` days (0 = all); keep the text rows.

    Returns the number of frames removed.
    """
    cutoff = (now or time.time()) - cfg.frame_retention * 86400
    rows = conn.execute(
        "SELECT id, frame_path FROM captures WHERE frame_path IS NOT NULL AND ts < ?", (cutoff,)
    ).fetchall()
    for row in rows:
        Path(row["frame_path"]).unlink(missing_ok=True)
    with conn:
        conn.executemany("UPDATE captures SET frame_path = NULL WHERE id = ?", [(r["id"],) for r in rows])
    _remove_empty_dirs(cfg.frames_dir)
    return len(rows)


def _remove_empty_dirs(root: Path) -> None:
    if not root.is_dir():
        return
    for d in root.iterdir():
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()
