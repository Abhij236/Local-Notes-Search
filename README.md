# Local Notes Search

Local-first notes indexer + search UI built with FastAPI and SQLite.

## Warning

**Indexes local files; keep DB local; don’t point at sensitive folders unless intended.**

## Features

- Recursive indexing of `.md`, `.markdown`, `.txt` files
- Incremental reindexing using `mtime` + `sha256` detection
- Backlinks via parsed Markdown links and normalized relative paths
- Search with SQLite FTS5 (fallback to `LIKE` if FTS5 unavailable)
- Filters: file type + path prefix
- Sort: relevance or recently modified
- Note view with safely rendered Markdown, outgoing links, backlinks, and related notes
- Local-only operation (no external network calls)

## Requirements

- Python 3.11+

## Install

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -e .[dev]
```

## Configure

Set environment variables:

- `NOTES_DIR` (absolute path to your notes folder)
- `DB_PATH` (path for local SQLite index DB)

Example:

```bash
export NOTES_DIR=/absolute/path/to/notes
export DB_PATH=./notes_index.sqlite
```
```cmd
set NOTES_DIR=/absolute/path/to/notes
set DB_PATH=./notes_index.sqlite
```

## Run

```bash
python3 -m uvicorn app.main:app --reload
```

Then open `http://127.0.0.1:8000/`.

## API

- `GET /` search page
- `GET /api/search?q=...&path_prefix=...&type=...&sort=...`
- `POST /api/reindex` (optional JSON body: `{"full": true|false}`)
- `GET /note/{path:path}` note view
- `GET /api/note/{path:path}` note JSON (metadata, links, backlinks, related)
- `GET /api/status` index status

## Testing

```bash
pytest
```
