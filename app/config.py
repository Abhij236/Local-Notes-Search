from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AppConfig:
    notes_dir: Path
    db_path: Path


def load_config() -> AppConfig:
    notes_dir_raw = os.getenv("NOTES_DIR", str(Path.cwd()))
    db_path_raw = os.getenv("DB_PATH", "./notes_index.sqlite")

    notes_dir = Path(notes_dir_raw).expanduser().resolve()
    db_path = Path(db_path_raw).expanduser().resolve()

    return AppConfig(notes_dir=notes_dir, db_path=db_path)
