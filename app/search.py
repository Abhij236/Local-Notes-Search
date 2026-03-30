from __future__ import annotations

import re
import sqlite3
from collections import Counter
from html import escape

from .db import is_fts_enabled

WORD_RE = re.compile(r"[A-Za-z0-9_]{2,}")
STOPWORDS = {
    "the",
    "and",
    "for",
    "with",
    "that",
    "this",
    "from",
    "have",
    "your",
    "you",
    "into",
    "are",
    "was",
    "were",
    "not",
    "but",
    "can",
    "will",
    "all",
    "any",
    "our",
    "out",
    "its",
    "use",
    "about",
    "note",
    "notes",
}


def _normalize_file_type(file_type: str | None) -> str | None:
    if not file_type:
        return None
    ft = file_type.lower().strip()
    if not ft:
        return None
    if not ft.startswith("."):
        ft = f".{ft}"
    return ft


def _normalize_prefix(path_prefix: str | None) -> str | None:
    if not path_prefix:
        return None
    prefix = path_prefix.strip().lstrip("/")
    return prefix or None


def _tokenize(query: str) -> list[str]:
    return [t.lower() for t in WORD_RE.findall(query) if len(t) > 1]


def _basic_snippet(content: str, terms: list[str], size: int = 180) -> str:
    if not content:
        return ""
    lower = content.lower()
    idx = 0
    for term in terms:
        pos = lower.find(term.lower())
        if pos != -1:
            idx = pos
            break
    start = max(0, idx - size // 3)
    end = min(len(content), start + size)
    snippet = escape(content[start:end].replace("\n", " "))
    for term in terms[:5]:
        snippet = re.sub(
            rf"(?i)({re.escape(term)})",
            r"<mark>\1</mark>",
            snippet,
        )
    return snippet


def _safe_fts_snippet(snippet: str) -> str:
    if not snippet:
        return ""
    safe = escape(snippet)
    safe = safe.replace("[[[", "<mark>").replace("]]]", "</mark>")
    return safe


def search_notes(
    conn: sqlite3.Connection,
    q: str,
    path_prefix: str | None = None,
    file_type: str | None = None,
    sort: str = "relevance",
    limit: int = 50,
) -> list[dict]:
    query = (q or "").strip()
    if not query:
        return []

    normalized_prefix = _normalize_prefix(path_prefix)
    normalized_file_type = _normalize_file_type(file_type)
    tokens = _tokenize(query)
    if not tokens:
        return []

    if is_fts_enabled(conn):
        match_query = " ".join(tokens)
        where_clauses = ["notes_fts MATCH ?"]
        params: list[object] = [match_query]
        if normalized_prefix:
            where_clauses.append("n.path LIKE ?")
            params.append(f"{normalized_prefix}%")
        if normalized_file_type:
            where_clauses.append("n.path LIKE ?")
            params.append(f"%{normalized_file_type}")

        order_by = "rank ASC"
        if sort == "recent":
            order_by = "n.mtime DESC"

        sql = f"""
        SELECT
            n.id,
            n.path,
            n.title,
            n.mtime,
            n.size_bytes,
            snippet(notes_fts, 1, '[[[', ']]]', ' … ', 18) AS snippet,
            bm25(notes_fts) AS rank
        FROM notes_fts
        JOIN notes n ON n.id = notes_fts.rowid
        WHERE {' AND '.join(where_clauses)}
        ORDER BY {order_by}
        LIMIT ?
        """
        params.append(limit)
        rows = conn.execute(sql, params).fetchall()
        results = [dict(row) for row in rows]
        for row in results:
            row["snippet"] = _safe_fts_snippet(row.get("snippet") or "")
        return results

    where_clauses = ["(title LIKE ? OR content LIKE ?)"]
    like_query = f"%{query}%"
    params = [like_query, like_query]
    if normalized_prefix:
        where_clauses.append("path LIKE ?")
        params.append(f"{normalized_prefix}%")
    if normalized_file_type:
        where_clauses.append("path LIKE ?")
        params.append(f"%{normalized_file_type}")

    order_by = "mtime DESC" if sort == "recent" else "mtime DESC"
    sql = f"""
    SELECT id, path, title, mtime, size_bytes, content
    FROM notes
    WHERE {' AND '.join(where_clauses)}
    ORDER BY {order_by}
    LIMIT ?
    """
    params.append(limit)
    rows = conn.execute(sql, params).fetchall()

    results: list[dict] = []
    for row in rows:
        item = dict(row)
        content = item.pop("content")
        item["snippet"] = _basic_snippet(content, tokens)
        item["rank"] = None
        results.append(item)
    return results


def related_notes(conn: sqlite3.Connection, note_id: int, title: str, content: str, limit: int = 5) -> list[dict]:
    terms = [t for t in _tokenize(f"{title} {content}") if t not in STOPWORDS and len(t) >= 3]
    if not terms:
        return []
    top_terms = [t for t, _ in Counter(terms).most_common(6)]

    if is_fts_enabled(conn):
        match_query = " OR ".join(top_terms)
        rows = conn.execute(
            """
            SELECT n.id, n.path, n.title, n.mtime, bm25(notes_fts) AS rank
            FROM notes_fts
            JOIN notes n ON n.id = notes_fts.rowid
            WHERE notes_fts MATCH ? AND n.id != ?
            ORDER BY rank ASC
            LIMIT ?
            """,
            (match_query, note_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    like_clauses = " OR ".join(["content LIKE ?" for _ in top_terms])
    params: list[object] = [f"%{t}%" for t in top_terms]
    params.extend([note_id, limit])
    rows = conn.execute(
        f"""
        SELECT id, path, title, mtime
        FROM notes
        WHERE ({like_clauses}) AND id != ?
        ORDER BY mtime DESC
        LIMIT ?
        """,
        params,
    ).fetchall()
    return [dict(r) for r in rows]
