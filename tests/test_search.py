from __future__ import annotations

from pathlib import Path

from app.db import get_connection, init_db
from app.indexer import reindex_notes
from app.search import search_notes


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_search_returns_expected_notes(tmp_path: Path):
    notes_dir = tmp_path / "notes"
    db_path = tmp_path / "index.sqlite"

    _write(notes_dir / "projects" / "alpha.md", "# Alpha\nPython FastAPI notes")
    _write(notes_dir / "projects" / "beta.txt", "Beta project references SQLite")
    _write(notes_dir / "journal.md", "Random personal log")

    conn = get_connection(db_path)
    init_db(conn)
    reindex_notes(conn, notes_dir)

    results = search_notes(conn, "fastapi")
    assert any(r["path"] == "projects/alpha.md" for r in results)

    filtered = search_notes(conn, "project", path_prefix="projects/")
    assert all(r["path"].startswith("projects/") for r in filtered)

    txt_only = search_notes(conn, "sqlite", file_type="txt")
    assert len(txt_only) == 1
    assert txt_only[0]["path"] == "projects/beta.txt"
