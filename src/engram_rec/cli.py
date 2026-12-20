from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime

from .config import load_config
from .db import connect
from .status import get_status


def _fmt_ts(ts: float | None) -> str:
    return datetime.fromtimestamp(ts).isoformat(timespec="seconds") if ts else "never"


def cmd_init(args) -> int:
    cfg = load_config()
    connect(cfg.db_path).close()
    cfg.frames_dir.mkdir(parents=True, exist_ok=True)
    print(f"initialized {cfg.db_path}")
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
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
