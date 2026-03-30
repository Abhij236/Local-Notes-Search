from __future__ import annotations

from pathlib import Path

from app.links import extract_outgoing_links, normalize_note_link


def test_link_normalization_handles_relative_parent_anchor_and_encoding(tmp_path: Path):
    notes_dir = tmp_path / "notes"
    (notes_dir / "folder").mkdir(parents=True)

    source = "folder/source.md"

    assert normalize_note_link("../other.md#section", source, notes_dir) == "other.md"
    assert normalize_note_link("../a%20b.md", source, notes_dir) == "a b.md"
    assert normalize_note_link("https://example.com/x.md", source, notes_dir) is None
    assert normalize_note_link("/abs/path.md", source, notes_dir) is None
    assert normalize_note_link("../../outside.md", source, notes_dir) is None


def test_extract_outgoing_links_filters_non_note_links(tmp_path: Path):
    notes_dir = tmp_path / "notes"
    (notes_dir / "proj").mkdir(parents=True)

    content = """
    [A](../a.md)
    [B](../a.md#intro)
    [External](https://example.com)
    [Mail](mailto:hello@example.com)
    [Image](../img.png)
    """

    links = extract_outgoing_links(content, "proj/current.md", notes_dir)
    assert links == ["a.md"]
