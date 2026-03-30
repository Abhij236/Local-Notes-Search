from __future__ import annotations

from pathlib import Path

from app.db import get_connection, init_db
from app.indexer import reindex_notes


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_indexing_creates_rows_and_backlinks(tmp_path: Path):
    notes_dir = tmp_path / "notes"
    db_path = tmp_path / "index.sqlite"

    _write(notes_dir / "a.md", "# A\nSee [B](b.md)")
    _write(notes_dir / "b.md", "# B\nhello")
    _write(notes_dir / "nested" / "c.txt", "plain text")

    conn = get_connection(db_path)
    init_db(conn)

    stats = reindex_notes(conn, notes_dir, full=False)
    assert stats.scanned == 3
    assert stats.inserted == 3

    rows = conn.execute("SELECT path, title FROM notes ORDER BY path").fetchall()
    assert [r["path"] for r in rows] == ["a.md", "b.md", "nested/c.txt"]
    assert rows[0]["title"] == "A"

    backlink = conn.execute(
        """
        SELECT n.path
        FROM links l
        JOIN notes n ON n.id = l.from_note_id
        WHERE l.to_path = 'b.md'
        """
    ).fetchall()
    assert [r["path"] for r in backlink] == ["a.md"]


def test_incremental_updates_changed_file_and_deletes_removed(tmp_path: Path):
    notes_dir = tmp_path / "notes"
    db_path = tmp_path / "index.sqlite"

    a = notes_dir / "a.md"
    b = notes_dir / "b.md"
    _write(a, "# A\nhello")
    _write(b, "# B\nworld")

    conn = get_connection(db_path)
    init_db(conn)

    first = reindex_notes(conn, notes_dir)
    assert first.inserted == 2

    _write(a, "# A\nhello updated")
    b.unlink()

    second = reindex_notes(conn, notes_dir)
    assert second.updated == 1
    assert second.deleted == 1

    rows = conn.execute("SELECT path, content FROM notes ORDER BY path").fetchall()
    assert len(rows) == 1
    assert rows[0]["path"] == "a.md"
    assert "updated" in rows[0]["content"]
