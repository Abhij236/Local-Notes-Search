from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from .db import is_fts_enabled, set_state
from .links import SUPPORTED_SUFFIXES, extract_outgoing_links

H1_RE = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)


@dataclass
class ReindexStats:
    scanned: int
    inserted: int
    updated: int
    unchanged: int
    deleted: int
    links_rebuilt: int


def _sha256_text(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8", errors="ignore")).hexdigest()


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")


def _extract_title(content: str, rel_path: str) -> str:
    match = H1_RE.search(content)
    if match:
        return match.group(1).strip()
    return Path(rel_path).stem


def _iter_note_files(notes_dir: Path) -> list[Path]:
    files: list[Path] = []
    for path in notes_dir.rglob("*"):
        if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES:
            files.append(path)
    files.sort()
    return files


def _sync_fts_row(conn: sqlite3.Connection, note_id: int, title: str, content: str, path: str) -> None:
    if not is_fts_enabled(conn):
        return
    conn.execute("DELETE FROM notes_fts WHERE rowid = ?", (note_id,))
    conn.execute(
        "INSERT INTO notes_fts(rowid, title, content, path, note_id) VALUES(?, ?, ?, ?, ?)",
        (note_id, title, content, path, note_id),
    )


def _delete_fts_row(conn: sqlite3.Connection, note_id: int) -> None:
    if is_fts_enabled(conn):
        conn.execute("DELETE FROM notes_fts WHERE rowid = ?", (note_id,))


def reindex_notes(conn: sqlite3.Connection, notes_dir: Path, full: bool = False) -> ReindexStats:
    notes_dir = notes_dir.resolve()
    files = _iter_note_files(notes_dir)

    existing_rows = conn.execute("SELECT id, path, mtime, sha256 FROM notes").fetchall()
    existing_by_path = {row["path"]: row for row in existing_rows}
    seen_paths: set[str] = set()

    inserted = updated = unchanged = links_rebuilt = 0

    for file_path in files:
        rel_path = file_path.relative_to(notes_dir).as_posix()
        seen_paths.add(rel_path)

        stat = file_path.stat()
        mtime = int(stat.st_mtime)
        size_bytes = int(stat.st_size)
        content = _read_text(file_path)
        sha = _sha256_text(content)

        existing = existing_by_path.get(rel_path)
        if (
            not full
            and existing
            and int(existing["mtime"]) == mtime
            and existing["sha256"] == sha
        ):
            unchanged += 1
            continue

        title = _extract_title(content, rel_path)
        outgoing_links = extract_outgoing_links(content, rel_path, notes_dir)
        outgoing_json = json.dumps(outgoing_links)

        conn.execute(
            """
            INSERT INTO notes(path, title, content, mtime, size_bytes, sha256, outgoing_links_json)
            VALUES(?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(path) DO UPDATE SET
                title = excluded.title,
                content = excluded.content,
                mtime = excluded.mtime,
                size_bytes = excluded.size_bytes,
                sha256 = excluded.sha256,
                outgoing_links_json = excluded.outgoing_links_json
            """,
            (rel_path, title, content, mtime, size_bytes, sha, outgoing_json),
        )

        row = conn.execute("SELECT id FROM notes WHERE path = ?", (rel_path,)).fetchone()
        note_id = int(row["id"])

        conn.execute("DELETE FROM links WHERE from_note_id = ?", (note_id,))
        for to_path in outgoing_links:
            conn.execute(
                "INSERT INTO links(from_note_id, to_path) VALUES(?, ?)",
                (note_id, to_path),
            )
        links_rebuilt += 1

        _sync_fts_row(conn, note_id, title, content, rel_path)

        if existing:
            updated += 1
        else:
            inserted += 1

    deleted = 0
    for row in existing_rows:
        if row["path"] in seen_paths:
            continue
        note_id = int(row["id"])
        conn.execute("DELETE FROM links WHERE from_note_id = ?", (note_id,))
        conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        _delete_fts_row(conn, note_id)
        deleted += 1

    set_state(conn, "last_index_time", str(int(time.time())))
    conn.commit()

    return ReindexStats(
        scanned=len(files),
        inserted=inserted,
        updated=updated,
        unchanged=unchanged,
        deleted=deleted,
        links_rebuilt=links_rebuilt,
    )
