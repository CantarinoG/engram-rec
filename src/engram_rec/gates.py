"""Hard gates: conditions under which nothing is captured."""
from __future__ import annotations

import fnmatch
import os
import shutil
import subprocess
import threading
import time
from collections.abc import Callable

from .config import Config


def matches_any(patterns: list[str], *values: str) -> bool:
    """Case-insensitive glob match anywhere in any value."""
    for pat in patterns:
        p = f"*{pat.lower()}*"
        if any(fnmatch.fnmatchcase(v.lower(), p) for v in values if v):
            return True
    return False


def is_excluded(cfg: Config, app_id: str, title: str, url: str = "") -> bool:
    # No URL source exists on sway yet, so URL patterns also match the title
    # (browsers put the page title there).
    return (
        matches_any(cfg.exclude_app_ids, app_id)
        or matches_any(cfg.exclude_titles, title)
        or matches_any(cfg.exclude_urls, url, title)
    )


def is_paused(cfg: Config) -> bool:
    return cfg.pause_file.exists()


def _graphical_session() -> str | None:
    """Session id when XDG_SESSION_ID isn't inherited (e.g. a systemd user service)."""
    if not shutil.which("loginctl"):
        return None
    out = subprocess.run(
        ["loginctl", "show-user", str(os.getuid()), "-p", "Display", "--value"],
        capture_output=True, text=True, timeout=5,
    ).stdout.strip()
    return out or None


def is_locked() -> bool:
    """Screen locked: logind LockedHint or a running swaylock."""
    session = os.environ.get("XDG_SESSION_ID") or _graphical_session()
    if session and shutil.which("loginctl"):
        out = subprocess.run(
            ["loginctl", "show-session", session, "-p", "LockedHint", "--value"],
            capture_output=True, text=True, timeout=5,
        ).stdout.strip()
        if out == "yes":
            return True
    if shutil.which("pgrep"):
        return subprocess.run(["pgrep", "-x", "swaylock"], capture_output=True).returncode == 0
    return False


class SuspendDetector:
    """CLOCK_MONOTONIC stops during suspend, wall clock does not: a growing
    gap between them means the machine just resumed."""

    def __init__(self, tolerance: float = 5.0):
        self.tolerance = tolerance
        self._wall, self._mono = time.time(), time.monotonic()

    def just_resumed(self) -> bool:
        wall, mono = time.time(), time.monotonic()
        gap = (wall - self._wall) - (mono - self._mono)
        self._wall, self._mono = wall, mono
        return gap > self.tolerance


class IdleWatcher:
    """Tracks input idleness via swayidle (ext-idle-notify)."""

    def __init__(self, idle_seconds: int, on_active: Callable[[], None] = lambda: None):
        self.idle_seconds = idle_seconds
        self.on_active = on_active
        self.idle = False
        self._proc: subprocess.Popen | None = None

    def start(self) -> None:
        if not shutil.which("swayidle"):
            return  # degrade: never idle
        self._proc = subprocess.Popen(
            ["swayidle", "-w", "timeout", str(self.idle_seconds), "echo idle",
             "resume", "echo active"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        )
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        assert self._proc and self._proc.stdout
        for line in self._proc.stdout:
            self.idle = line.strip() == "idle"
            if not self.idle:
                self.on_active()

    def stop(self) -> None:
        if self._proc:
            self._proc.terminate()
