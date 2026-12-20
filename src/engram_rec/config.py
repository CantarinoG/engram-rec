"""Configuration: a TOML file with defaults, overridable by environment."""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path


def _xdg(var: str, fallback: str) -> Path:
    return Path(os.environ.get(var) or Path.home() / fallback)


def default_config_path() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config") / "engram-rec" / "config.toml"


def default_data_dir() -> Path:
    return _xdg("XDG_DATA_HOME", ".local/share") / "engram-rec"


@dataclass
class Config:
    data_dir: Path = field(default_factory=default_data_dir)
    # Where temporary frames live; defaults to <data_dir>/frames.
    blob_store: Path | None = None
    # Days to keep frames; 0 = text-only (delete right after OCR).
    frame_retention: float = 3
    idle_seconds: int = 60
    timer_seconds: int = 8
    whole_screen: bool = False
    # Patterns for app id, title and URL. Ships empty; user-edited.
    exclude_app_ids: list[str] = field(default_factory=list)
    exclude_titles: list[str] = field(default_factory=list)
    exclude_urls: list[str] = field(default_factory=list)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "engram.db"

    @property
    def frames_dir(self) -> Path:
        return self.blob_store or self.data_dir / "frames"


def load_config(path: Path | None = None) -> Config:
    path = path or Path(os.environ.get("ENGRAM_REC_CONFIG") or default_config_path())
    cfg = Config()
    if not path.exists():
        return cfg
    with path.open("rb") as f:
        raw = tomllib.load(f)
    unknown = set(raw) - set(Config.__dataclass_fields__)
    if unknown:
        raise ValueError(f"unknown config keys in {path}: {', '.join(sorted(unknown))}")
    for key in ("data_dir", "blob_store"):
        if key in raw:
            raw[key] = Path(raw[key]).expanduser()
    for key, value in raw.items():
        setattr(cfg, key, value)
    return cfg
