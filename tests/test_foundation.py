import sqlite3

import pytest

from engram_rec.cli import main
from engram_rec.config import load_config
from engram_rec.db import SCHEMA_VERSION, connect
from engram_rec.status import get_status


def test_defaults_when_no_config(tmp_path):
    cfg = load_config(tmp_path / "missing.toml")
    assert cfg.frame_retention == 3 and cfg.idle_seconds == 60
    assert cfg.exclude_app_ids == []


def test_config_overrides_and_rejects_unknown(tmp_path):
    f = tmp_path / "c.toml"
    f.write_text('frame_retention = 0\nblob_store = "~/x"\n')
    cfg = load_config(f)
    assert cfg.frame_retention == 0 and cfg.frames_dir.name == "x"
    f.write_text("bogus = 1\n")
    with pytest.raises(ValueError):
        load_config(f)


def test_schema_and_fts(tmp_path):
    conn = connect(tmp_path / "t.db")
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    conn.execute("INSERT INTO captures (ts, source, text, title) VALUES (1, 'screen', 'hello quantum world', 'Notes')")
    conn.commit()
    hit = conn.execute("SELECT rowid FROM captures_fts WHERE captures_fts MATCH 'quantum'").fetchall()
    assert len(hit) == 1
    conn.execute("DELETE FROM captures")
    conn.commit()
    assert conn.execute("SELECT rowid FROM captures_fts WHERE captures_fts MATCH 'quantum'").fetchall() == []


def test_idempotent_upload_key(tmp_path):
    conn = connect(tmp_path / "t.db")
    q = "INSERT INTO captures (ts, source, device, content_hash) VALUES (1,'screen','phone','abc')"
    conn.execute(q)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(q)


def test_migrate_is_idempotent_and_rejects_newer(tmp_path):
    connect(tmp_path / "t.db").close()
    connect(tmp_path / "t.db").close()
    c = sqlite3.connect(tmp_path / "t.db")
    c.execute(f"PRAGMA user_version={SCHEMA_VERSION + 1}")
    c.commit()
    with pytest.raises(RuntimeError):
        connect(tmp_path / "t.db")


def test_status_and_cli(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ENGRAM_REC_CONFIG", str(tmp_path / "none.toml"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert main(["status"]) == 0
    assert "missing" in capsys.readouterr().out
    assert main(["init"]) == 0
    st = get_status(load_config())
    assert st["db_exists"] and st["captures"] == 0
    assert main(["status", "--json"]) == 0
