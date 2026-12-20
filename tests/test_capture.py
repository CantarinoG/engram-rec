import io
import queue
import socket
import time

import pytest
from PIL import Image, ImageDraw

from engram_rec import gates, imaging, sway
from engram_rec.config import Config
from engram_rec.daemon import Job, Processor
from engram_rec.db import connect
from engram_rec.store import fts_query, parse_since, search


def png(draw_text=None, size=(200, 100), color="white") -> bytes:
    img = Image.new("RGB", size, color)
    if draw_text:
        ImageDraw.Draw(img).rectangle((10, 10, 150, 60), fill="black")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def test_dhash_dedup():
    a, b, c = png(), png(), png(draw_text=True)
    assert imaging.hamming(imaging.dhash(a), imaging.dhash(b)) == 0
    assert imaging.hamming(imaging.dhash(a), imaging.dhash(c)) > 2


def test_text_similarity():
    assert imaging.text_similarity("hello world foo", "Hello  world foo") == 1.0
    assert imaging.text_similarity("alpha beta", "gamma delta") == 0.0


def test_exclusions_are_case_insensitive_globs():
    cfg = Config(exclude_app_ids=["keepass"], exclude_titles=["*bank*"], exclude_urls=["facebook.com"])
    assert gates.is_excluded(cfg, "KeePassXC", "x")
    assert gates.is_excluded(cfg, "firefox", "My Bank - Login")
    assert gates.is_excluded(cfg, "firefox", "Feed | facebook.com")
    assert not gates.is_excluded(cfg, "firefox", "docs")
    assert not gates.is_excluded(Config(), "anything", "anything")  # ships empty


def test_pause_file(tmp_path):
    cfg = Config(data_dir=tmp_path)
    assert not gates.is_paused(cfg)
    cfg.pause_file.touch()
    assert gates.is_paused(cfg)


def test_suspend_detector(monkeypatch):
    d = gates.SuspendDetector(tolerance=5)
    assert not d.just_resumed()
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 600)  # wall jumps, monotonic doesn't
    assert d.just_resumed()
    assert not d.just_resumed()


def test_find_focused():
    tree = {"id": 1, "nodes": [{"id": 2, "nodes": [], "floating_nodes": [
        {"id": 3, "focused": True, "app_id": "foot", "name": "~", "pid": 9,
         "rect": {"x": 5, "y": 6, "width": 700, "height": 400}}]}]}
    w = sway.find_focused(tree)
    assert (w.app_id, w.geometry) == ("foot", "5,6 700x400")
    assert sway.find_focused({"id": 1, "focused": True, "nodes": []}) is None  # empty workspace


def test_ipc_framing():
    a, b = socket.socketpair()
    a.sendall(sway.pack(4, b'{"x": 1}'))
    # server side reply shares the same framing
    assert sway.read_message(b) == (4, {"x": 1})


def test_fts_query_neutralizes_syntax():
    assert fts_query('foo-bar "baz" OR*') == '"foo" "bar" "baz" "OR"'
    assert fts_query("   ") == ""


def test_parse_since():
    assert parse_since("2h", now=10000) == 10000 - 7200
    with pytest.raises(ValueError):
        parse_since("soon")


def test_processor_stores_dedups_and_retention(tmp_path):
    cfg = Config(data_dir=tmp_path, frame_retention=3)
    conn = connect(cfg.db_path)
    proc = Processor(cfg, queue.Queue())
    win = sway.Window(7, "foot", "term", 0, 0, 200, 100)
    job = lambda: Job(time.time(), win, png(), 0)  # noqa: E731
    assert proc.handle(conn, job(), ocr_fn=lambda *_: "quantum entanglement notes") is not None
    assert proc.handle(conn, job(), ocr_fn=lambda *_: "quantum entanglement notes") is None  # text dup
    assert proc.handle(conn, job(), ocr_fn=lambda *_: "") is None  # nothing to index
    row = conn.execute("SELECT frame_path FROM captures").fetchone()
    assert row["frame_path"].endswith(".webp")
    assert len(search(conn, "entanglement")) == 1
    assert search(conn, "entanglement", since=time.time() + 100) == []

    text_only = Config(data_dir=tmp_path / "b", frame_retention=0)
    conn2 = connect(text_only.db_path)
    Processor(text_only, queue.Queue()).handle(conn2, job(), ocr_fn=lambda *_: "hello there")
    assert conn2.execute("SELECT frame_path FROM captures").fetchone()["frame_path"] is None


def test_ocr_runs_in_own_session(monkeypatch):
    from engram_rec import ocr

    seen = {}

    def fake_run(cmd, **kw):
        seen.update(kw)
        class P: returncode, stdout, stderr = 0, b"hi", b""
        return P()

    monkeypatch.setattr(ocr.subprocess, "run", fake_run)
    assert ocr.ocr(b"x") == "hi" and seen["start_new_session"] is True
    assert seen["env"]["OMP_THREAD_LIMIT"] == "1"
