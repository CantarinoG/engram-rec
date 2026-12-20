"""Capture loop. Capture never waits on OCR: frames go into a queue."""
from __future__ import annotations

import logging
import queue
import subprocess
import threading
import time
from dataclasses import dataclass

from . import gates, imaging, ocr, sway
from .config import Config
from .db import connect
from .retention import prune_frames
from .store import insert_capture

log = logging.getLogger("engram-rec")
PRUNE_EVERY = 3600  # seconds


@dataclass
class Job:
    ts: float
    window: sway.Window
    png: bytes
    phash: int


def grab(window: sway.Window | None, whole_screen: bool) -> bytes:
    cmd = ["grim", "-t", "png", "-l", "1"]
    if not whole_screen and window:
        cmd += ["-g", window.geometry]
    proc = subprocess.run(cmd + ["-"], capture_output=True, timeout=15)
    if proc.returncode != 0:
        raise RuntimeError(f"grim failed: {proc.stderr.decode(errors='replace')[:200]}")
    return proc.stdout


def watch_events(triggers: queue.Queue, stop: threading.Event) -> None:
    """Push a trigger on focus / title change; reconnect if sway restarts."""
    while not stop.is_set():
        try:
            for ev in sway.subscribe_window_events():
                if ev.get("change") in ("focus", "title"):
                    triggers.put(ev["change"])
        except Exception as e:  # noqa: BLE001
            log.warning("sway event stream lost: %s", e)
            stop.wait(3)


class Processor:
    """OCR worker: text dedup, frame storage, indexing."""

    def __init__(self, cfg: Config, jobs: queue.Queue):
        self.cfg, self.jobs = cfg, jobs
        self.last_text: dict[int, str] = {}

    def handle(self, conn, job: Job, ocr_fn=ocr.ocr) -> int | None:
        text = ocr_fn(job.png, self.cfg.ocr_langs)
        if not text:
            return None
        prev = self.last_text.get(job.window.con_id)
        if prev is not None and imaging.text_similarity(prev, text) >= self.cfg.text_similarity:
            return None
        self.last_text[job.window.con_id] = text
        frame = None
        if self.cfg.frame_retention > 0:
            frame = str(imaging.save_webp(job.png, self.cfg.frames_dir, job.ts, self.cfg.frame_max_width))
        return insert_capture(conn, ts=job.ts, app_id=job.window.app_id, title=job.window.title,
                              text=text, phash=job.phash, frame_path=frame)

    def _prune(self, conn) -> None:
        try:
            if n := prune_frames(conn, self.cfg):
                log.info("retention: removed %d expired frames", n)
        except Exception:  # noqa: BLE001
            log.exception("retention failed")

    def run(self) -> None:
        conn = connect(self.cfg.db_path)
        self._prune(conn)
        last_prune = time.monotonic()
        while True:
            try:
                job = self.jobs.get(timeout=60)
            except queue.Empty:
                job = False  # idle tick
            if time.monotonic() - last_prune >= PRUNE_EVERY:
                self._prune(conn)
                last_prune = time.monotonic()
            if job is False:
                continue
            if job is None:
                break
            try:
                if (rid := self.handle(conn, job)) is not None:
                    log.info("stored #%d %s — %s", rid, job.window.app_id, job.window.title[:60])
            except Exception:  # noqa: BLE001
                log.exception("processing failed")
        conn.close()


def run(cfg: Config, stop: threading.Event) -> None:
    sway.ensure_wayland_display()
    sway.find_socket()  # fail fast (systemd restarts us) if sway isn't up yet
    ocr.check_available(cfg.ocr_langs)
    connect(cfg.db_path).close()
    triggers: queue.Queue = queue.Queue()
    jobs: queue.Queue = queue.Queue(maxsize=50)
    idle = gates.IdleWatcher(cfg.idle_seconds, on_active=lambda: triggers.put("resume"))
    suspend = gates.SuspendDetector()
    idle.start()
    threading.Thread(target=watch_events, args=(triggers, stop), daemon=True).start()
    worker = threading.Thread(target=Processor(cfg, jobs).run)
    worker.start()

    last_hash: dict[int, int] = {}
    last_capture = 0.0
    log.info("capturing (idle %ds, timer %ds)", cfg.idle_seconds, cfg.timer_seconds)
    try:
        while not stop.is_set():
            try:
                reason = triggers.get(timeout=cfg.timer_seconds)
                while not triggers.empty():
                    triggers.get_nowait()
            except queue.Empty:
                reason = "timer"
            if suspend.just_resumed() or gates.is_paused(cfg) or idle.idle or gates.is_locked():
                continue
            if time.monotonic() - last_capture < cfg.min_interval:
                continue
            try:
                win = sway.focused_window()
                if not win or gates.is_excluded(cfg, win.app_id, win.title):
                    continue
                png = grab(win, cfg.whole_screen)
                ph = imaging.dhash(png)
                last_capture = time.monotonic()
                prev = last_hash.get(win.con_id)
                last_hash[win.con_id] = ph
                if prev is not None and imaging.hamming(prev, ph) <= cfg.phash_distance:
                    continue
                jobs.put_nowait(Job(time.time(), win, png, ph))
                log.debug("queued (%s) %s", reason, win.app_id)
            except queue.Full:
                log.warning("OCR queue full; dropping frame")
            except Exception:  # noqa: BLE001
                log.exception("capture failed")
    finally:
        idle.stop()
        try:  # shutdown drops queued frames; only the in-flight one finishes
            while True:
                jobs.get_nowait()
        except queue.Empty:
            pass
        jobs.put(None)
        worker.join()
