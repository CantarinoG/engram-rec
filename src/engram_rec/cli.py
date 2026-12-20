from __future__ import annotations

import argparse
import json
import logging
import signal
import sys
import threading
from datetime import datetime

from .config import load_config
from .db import connect
from .status import get_status
from .store import parse_since, search


def _fmt_ts(ts: float | None) -> str:
    return datetime.fromtimestamp(ts).isoformat(timespec="seconds") if ts else "never"


def cmd_init(args) -> int:
    cfg = load_config()
    connect(cfg.db_path).close()
    cfg.frames_dir.mkdir(parents=True, exist_ok=True)
    print(f"initialized {cfg.db_path}")
    return 0


def cmd_run(args) -> int:
    from . import daemon

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("PIL").setLevel(logging.WARNING)
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    daemon.run(load_config(), stop)
    return 0


def cmd_mcp(args) -> int:
    from .mcp_server import serve

    serve()
    return 0


def cmd_prune(args) -> int:
    from .retention import prune_frames

    cfg = load_config()
    if not cfg.db_path.exists():
        print("no database yet", file=sys.stderr)
        return 1
    conn = connect(cfg.db_path)
    print(f"removed {prune_frames(conn, cfg)} expired frames")
    return 0


def cmd_install_service(args) -> int:
    from . import service

    path = service.install()
    print(f"wrote {path}\nenable it with:\n  systemctl --user daemon-reload\n  systemctl --user enable --now engram-rec")
    return 0


def cmd_pause(args) -> int:
    f = load_config().pause_file
    f.parent.mkdir(parents=True, exist_ok=True)
    f.touch()
    print("paused")
    return 0


def cmd_resume(args) -> int:
    load_config().pause_file.unlink(missing_ok=True)
    print("resumed")
    return 0


def cmd_toggle(args) -> int:
    return cmd_resume(args) if load_config().pause_file.exists() else cmd_pause(args)


def cmd_search(args) -> int:
    cfg = load_config()
    if not cfg.db_path.exists():
        print("no database yet; run `engram-rec init`", file=sys.stderr)
        return 1
    conn = connect(cfg.db_path, read_only=True)
    rows = search(conn, args.query, source=args.source, limit=args.limit,
                  since=parse_since(args.since) if args.since else None)
    for r in rows:
        print(f"{_fmt_ts(r['ts'])}  {r['app_id']} — {r['title'][:50]}\n    {r['snippet'].replace(chr(10), ' ')}")
    if not rows:
        print("no matches")
    return 0


def cmd_status(args) -> int:
    st = get_status(load_config())
    if args.json:
        print(json.dumps(st, indent=2))
        return 0
    print(f"engram-rec {st['version']}")
    print(f"database   {st['db_path']} ({'present' if st['db_exists'] else 'missing, run `engram-rec init`'})")
    if st["db_exists"]:
        print(f"schema     v{st['schema_version']} (expected v{st['schema_expected']})")
        print(f"captures   {st['captures']} (last: {_fmt_ts(st['last_capture_ts'])})")
    print(f"frames     {st['frames_dir']} ({st['frames_bytes'] / 1e6:.1f} MB, keep {st['frame_retention_days']} d)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="engram-rec")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init", help="create the database and data directories").set_defaults(func=cmd_init)
    p = sub.add_parser("status", help="show hub status")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_status)
    p = sub.add_parser("run", help="run the capture daemon in the foreground")
    p.add_argument("-v", "--verbose", action="store_true")
    p.set_defaults(func=cmd_run)
    sub.add_parser("mcp", help="run the read-only MCP server on stdio").set_defaults(func=cmd_mcp)
    sub.add_parser("prune", help="delete frames past frame_retention now").set_defaults(func=cmd_prune)
    sub.add_parser("install-service", help="write the systemd user unit").set_defaults(func=cmd_install_service)
    sub.add_parser("pause", help="stop capturing").set_defaults(func=cmd_pause)
    sub.add_parser("resume", help="resume capturing").set_defaults(func=cmd_resume)
    sub.add_parser("toggle", help="toggle pause (bind to a hotkey)").set_defaults(func=cmd_toggle)
    p = sub.add_parser("search", help="full-text search captured text")
    p.add_argument("query")
    p.add_argument("--since", help="e.g. 30m, 2h, 3d")
    p.add_argument("--source")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(func=cmd_search)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
