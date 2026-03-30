from __future__ import annotations

from pathlib import Path
from typing import Literal
from urllib.parse import quote

import bleach
from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markdown_it import MarkdownIt
from markupsafe import Markup
from pydantic import BaseModel

from .config import AppConfig, load_config
from .db import get_connection, get_state, init_db
from .indexer import reindex_notes
from .search import related_notes, search_notes

ALLOWED_TAGS = list(bleach.sanitizer.ALLOWED_TAGS) + [
    "p",
    "pre",
    "code",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "hr",
    "br",
    "blockquote",
    "ul",
    "ol",
    "li",
    "table",
    "thead",
    "tbody",
    "tr",
    "td",
    "th",
    "em",
    "strong",
]
ALLOWED_ATTRS = {"a": ["href", "title"], "code": ["class"]}


class SearchResponse(BaseModel):
    results: list[dict]
    count: int


class StatusResponse(BaseModel):
    total_notes: int
    total_links: int
    last_index_time: int | None


class ReindexRequest(BaseModel):
    full: bool = False


class ReindexResponse(BaseModel):
    scanned: int
    inserted: int
    updated: int
    unchanged: int
    deleted: int
    links_rebuilt: int


def _safe_resolve_note_path(raw_path: str, notes_dir: Path) -> str:
    notes_root = notes_dir.resolve()
    candidate = (notes_root / raw_path).resolve(strict=False)
    try:
        rel = candidate.relative_to(notes_root)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid note path") from exc
    return rel.as_posix()


def _render_markdown_safe(content: str) -> str:
    parser = MarkdownIt("commonmark", {"linkify": False, "html": False})
    html = parser.render(content)
    return bleach.clean(html, tags=ALLOWED_TAGS, attributes=ALLOWED_ATTRS, strip=True)


def _get_note_payload(conn, rel_path: str) -> dict:
    note = conn.execute(
        "SELECT id, path, title, content, mtime, size_bytes FROM notes WHERE path = ?",
        (rel_path,),
    ).fetchone()
    if not note:
        raise HTTPException(status_code=404, detail="Note not found. Reindex and try again.")

    note_id = int(note["id"])
    outgoing = conn.execute(
        """
        SELECT l.to_path AS path, COALESCE(n.title, l.to_path) AS title
        FROM links l
        LEFT JOIN notes n ON n.path = l.to_path
        WHERE l.from_note_id = ?
        ORDER BY l.to_path
        """,
        (note_id,),
    ).fetchall()
    backlinks = conn.execute(
        """
        SELECT n.path, n.title
        FROM links l
        JOIN notes n ON n.id = l.from_note_id
        WHERE l.to_path = ?
        ORDER BY n.path
        """,
        (rel_path,),
    ).fetchall()

    related = related_notes(
        conn,
        note_id=note_id,
        title=note["title"],
        content=note["content"],
        limit=5,
    )

    outgoing_items = [dict(r) for r in outgoing]
    for item in outgoing_items:
        item["href_path"] = quote(item["path"], safe="/")

    backlink_items = [dict(r) for r in backlinks]
    for item in backlink_items:
        item["href_path"] = quote(item["path"], safe="/")

    for item in related:
        item["href_path"] = quote(item["path"], safe="/")

    payload = {
        "id": note_id,
        "path": note["path"],
        "title": note["title"],
        "content": note["content"],
        "mtime": note["mtime"],
        "size_bytes": note["size_bytes"],
        "outgoing_links": outgoing_items,
        "backlinks": backlink_items,
        "related": related,
    }
    return payload


def create_app(config: AppConfig | None = None) -> FastAPI:
    cfg = config or load_config()
    cfg.db_path.parent.mkdir(parents=True, exist_ok=True)

    app = FastAPI(title="Local Notes Search")
    templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
    app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")

    conn = get_connection(cfg.db_path)
    init_db(conn)
    app.state.config = cfg
    app.state.conn = conn

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        return templates.TemplateResponse(
            request,
            "index.html",
            {
                "title": "Local Notes Search",
                "notes_dir": str(cfg.notes_dir),
            },
        )

    @app.get("/api/status", response_model=StatusResponse)
    def status() -> StatusResponse:
        conn = app.state.conn
        total_notes = int(conn.execute("SELECT COUNT(*) AS c FROM notes").fetchone()["c"])
        total_links = int(conn.execute("SELECT COUNT(*) AS c FROM links").fetchone()["c"])
        last_index_raw = get_state(conn, "last_index_time")
        return StatusResponse(
            total_notes=total_notes,
            total_links=total_links,
            last_index_time=int(last_index_raw) if last_index_raw else None,
        )

    @app.post("/api/reindex", response_model=ReindexResponse)
    def reindex(payload: ReindexRequest | None = Body(default=None)) -> ReindexResponse:
        body = payload or ReindexRequest()
        stats = reindex_notes(app.state.conn, cfg.notes_dir, full=body.full)
        return ReindexResponse(**vars(stats))

    @app.get("/api/search", response_model=SearchResponse)
    def search(
        q: str = Query(default=""),
        path_prefix: str | None = Query(default=None),
        type: str | None = Query(default=None),  # noqa: A002
        sort: Literal["relevance", "recent"] = Query(default="relevance"),
    ) -> SearchResponse:
        results = search_notes(
            app.state.conn,
            q=q,
            path_prefix=path_prefix,
            file_type=type,
            sort=sort,
        )
        return SearchResponse(results=results, count=len(results))

    @app.get("/api/note/{path:path}")
    def api_note(path: str):
        rel_path = _safe_resolve_note_path(path, cfg.notes_dir)
        payload = _get_note_payload(app.state.conn, rel_path)
        payload["rendered_html"] = _render_markdown_safe(payload["content"])
        return payload

    @app.get("/note/{path:path}", response_class=HTMLResponse)
    def note_view(request: Request, path: str):
        rel_path = _safe_resolve_note_path(path, cfg.notes_dir)
        payload = _get_note_payload(app.state.conn, rel_path)
        rendered_html = _render_markdown_safe(payload["content"])
        return templates.TemplateResponse(
            request,
            "note.html",
            {
                "note": payload,
                "rendered_html": Markup(rendered_html),
            },
        )

    return app


app = create_app()
