import os
import time

from engram_rec import service, sway
from engram_rec.config import Config
from engram_rec.db import connect
from engram_rec.retention import prune_frames
from engram_rec.store import insert_capture

DAY = 86400


def add(conn, cfg, ts, name):
    f = cfg.frames_dir / time.strftime("%Y-%m-%d", time.localtime(ts)) / f"{name}.webp"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(b"x")
    insert_capture(conn, ts=ts, app_id="a", title=name, text=f"text {name}", phash=0, frame_path=str(f))
    return f


def test_prune_removes_old_frames_keeps_text(tmp_path):
    cfg = Config(data_dir=tmp_path, frame_retention=3)
    conn = connect(cfg.db_path)
    now = time.time()
    old, fresh = add(conn, cfg, now - 5 * DAY, "old"), add(conn, cfg, now - 1 * DAY, "fresh")
    assert prune_frames(conn, cfg, now) == 1
    assert not old.exists() and fresh.exists()
    assert not old.parent.exists()  # empty day dir removed
    rows = {r["title"]: r["frame_path"] for r in conn.execute("SELECT title, frame_path FROM captures")}
    assert rows["old"] is None and rows["fresh"] == str(fresh)
    # text survives and stays searchable
    assert conn.execute("SELECT COUNT(*) FROM captures_fts WHERE captures_fts MATCH 'old'").fetchone()[0] == 1
    assert prune_frames(conn, cfg, now) == 0  # idempotent


def test_prune_zero_means_text_only(tmp_path):
    cfg = Config(data_dir=tmp_path, frame_retention=0)
    conn = connect(cfg.db_path)
    f = add(conn, cfg, time.time() - 1, "x")
    assert prune_frames(conn, cfg) == 1 and not f.exists()


def test_prune_tolerates_missing_file(tmp_path):
    cfg = Config(data_dir=tmp_path, frame_retention=1)
    conn = connect(cfg.db_path)
    add(conn, cfg, time.time() - 3 * DAY, "gone").unlink()
    assert prune_frames(conn, cfg) == 1


def test_find_socket_discovers_when_env_stale(tmp_path, monkeypatch):
    sock = tmp_path / f"sway-ipc.{os.getuid()}.123.sock"
    sock.touch()
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("SWAYSOCK", str(tmp_path / "stale.sock"))
    assert sway.find_socket() == str(sock)
    sock.unlink()
    import pytest
    with pytest.raises(RuntimeError):
        sway.find_socket()


def test_wayland_display_discovery(tmp_path, monkeypatch):
    (tmp_path / "wayland-1").touch()
    (tmp_path / "wayland-1.lock").touch()
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    sway.ensure_wayland_display()
    assert os.environ["WAYLAND_DISPLAY"] == "wayland-1"


def test_unit_file(tmp_path, monkeypatch):
    monkeypatch.setattr(service.shutil, "which", lambda _: "/usr/bin/uv")
    path = service.install(tmp_path / "u" / "engram-rec.service")
    text = path.read_text()
    assert f"ExecStart=/usr/bin/uv --directory {service.PROJECT_ROOT} run --no-sync engram-rec run" in text
    assert "CPUSchedulingPolicy=idle" in text
    assert "WantedBy=default.target" in text and "Restart=always" in text
