"""systemd user service for the capture daemon."""
from __future__ import annotations

import shutil
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
UNIT_PATH = Path.home() / ".config" / "systemd" / "user" / "engram-rec.service"


def command(uv: str, project: Path, *args: str) -> str:
    return f"{uv} --directory {project} run --no-sync engram-rec {' '.join(args)}".strip()


def unit_text(uv: str, project: Path) -> str:
    return f"""[Unit]
Description=engram-rec capture daemon
# sway is not a systemd target; the daemon waits for its socket by failing and
# being restarted until sway is up.
After=default.target

[Service]
ExecStart={command(uv, project, "run")}
Restart=always
RestartSec=5
# Only use CPU the foreground (e.g. a game) isn't using; children inherit this.
CPUSchedulingPolicy=idle
IOSchedulingClass=idle

[Install]
WantedBy=default.target
"""


def install(path: Path = UNIT_PATH) -> Path:
    uv = shutil.which("uv")
    if not uv:
        raise RuntimeError("uv not found on PATH")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(unit_text(uv, PROJECT_ROOT))
    return path
