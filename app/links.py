from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import unquote, urldefrag

SUPPORTED_SUFFIXES = {".md", ".markdown", ".txt"}
MARKDOWN_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")


def _extract_link_target(raw_target: str) -> str:
    target = raw_target.strip()
    if target.startswith("<") and ">" in target:
        return target[1 : target.index(">")].strip()
    return target.split(maxsplit=1)[0]


def normalize_note_link(raw_target: str, source_rel_path: str, notes_dir: Path) -> str | None:
    target = _extract_link_target(raw_target)
    if not target:
        return None

    target = unquote(target)
    target, _ = urldefrag(target)
    target = target.split("?", 1)[0].strip()

    lowered = target.lower()
    if lowered.startswith(("http://", "https://", "mailto:")):
        return None
    if target.startswith("#") or target.startswith("/"):
        return None

    source_abs = (notes_dir / source_rel_path).resolve(strict=False)
    candidate_abs = (source_abs.parent / target).resolve(strict=False)

    try:
        rel = candidate_abs.relative_to(notes_dir.resolve())
    except ValueError:
        return None

    if rel.suffix.lower() not in SUPPORTED_SUFFIXES:
        return None

    return rel.as_posix()


def extract_outgoing_links(content: str, source_rel_path: str, notes_dir: Path) -> list[str]:
    links: list[str] = []
    seen: set[str] = set()
    for match in MARKDOWN_LINK_RE.finditer(content):
        normalized = normalize_note_link(match.group(1), source_rel_path, notes_dir)
        if normalized and normalized not in seen:
            seen.add(normalized)
            links.append(normalized)
    return links
