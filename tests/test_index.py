"""Index tests — pure SQLite, no network, no API."""
from __future__ import annotations

from pathlib import Path

import pytest

from su_kb_mcp.index import IndexStore, _strip_markdown_for_search


def _write_page(
    root: Path,
    *,
    page_id: str,
    title: str,
    body: str,
    ancestors: list[str] | None = None,
    labels: list[str] | None = None,
    subdir: str = "ITSAI",
) -> Path:
    """Write a minimal markdown page with frontmatter to root/subdir/<title>.md."""
    ancestors = ancestors or []
    labels = labels or []
    folder = root / subdir
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{title}.md"
    fm_lines = [
        "---",
        "type: source/confluence",
        f'page_id: "{page_id}"',
        f"title: '{title}'",
        "space: ITSAI",
        "version: 1",
        "version_when: 2026-05-12T00:00:00Z",
        f"source_url: https://example.com/{page_id}",
    ]
    if ancestors:
        fm_lines.append("ancestors:")
        for a in ancestors:
            fm_lines.append(f'  - "[[{a}]]"')
    fm_lines.append("tags:")
    fm_lines.append("  - source/confluence")
    fm_lines.append("  - confluence/itsai")
    for label in labels:
        fm_lines.append(f"  - label/{label}")
    fm_lines.append("---")
    fm_lines.append("")
    fm_lines.append(body)
    path.write_text("\n".join(fm_lines), encoding="utf-8")
    return path


def test_rebuild_indexes_pages(tmp_path: Path):
    _write_page(tmp_path, page_id="1", title="Claude FAQ",
                body="How do I use Claude Code?")
    _write_page(tmp_path, page_id="2", title="Copilot FAQ",
                body="Microsoft Copilot integration setup.")
    store = IndexStore(tmp_path / "idx.db")
    stats = store.rebuild_from_directory(tmp_path)
    assert stats.files_seen == 2
    assert stats.pages_upserted == 2
    assert stats.pages_purged == 0
    assert stats.failures == []


def test_search_finds_pages(tmp_path: Path):
    _write_page(tmp_path, page_id="1", title="Claude Setup",
                body="Step-by-step Claude Code installation guide.")
    _write_page(tmp_path, page_id="2", title="Copilot Notes",
                body="Microsoft Copilot deployment overview.")
    store = IndexStore(tmp_path / "idx.db")
    store.rebuild_from_directory(tmp_path)

    hits = store.search("claude", limit=10)
    titles = [h.title for h in hits]
    assert "Claude Setup" in titles
    # Title-weighted BM25 — Claude Setup should beat Copilot Notes for "claude"
    assert hits[0].title == "Claude Setup"


def test_search_returns_snippets(tmp_path: Path):
    _write_page(tmp_path, page_id="1", title="Onboarding",
                body="The university provides Claude Enterprise access "
                     "for all enrolled students with a valid NetID.")
    store = IndexStore(tmp_path / "idx.db")
    store.rebuild_from_directory(tmp_path)
    hits = store.search("netid")
    assert hits
    assert "netid" in hits[0].snippet.lower()


def test_purge_removes_deleted_pages(tmp_path: Path):
    _write_page(tmp_path, page_id="1", title="Keep Me", body="alpha")
    p2 = _write_page(tmp_path, page_id="2", title="Delete Me", body="beta")
    store = IndexStore(tmp_path / "idx.db")
    store.rebuild_from_directory(tmp_path)
    assert len(store.search("alpha")) + len(store.search("beta")) == 2

    # Remove the second file and re-index
    p2.unlink()
    stats = store.rebuild_from_directory(tmp_path)
    assert stats.pages_purged == 1
    assert store.search("beta") == []
    assert store.search("alpha") != []


def test_pages_for_classification_initially_all(tmp_path: Path):
    _write_page(tmp_path, page_id="1", title="A", body="x")
    _write_page(tmp_path, page_id="2", title="B", body="y")
    store = IndexStore(tmp_path / "idx.db")
    store.rebuild_from_directory(tmp_path)
    pending = store.list_pages_for_classification()
    assert len(pending) == 2


def test_set_classification_persists(tmp_path: Path):
    _write_page(tmp_path, page_id="1", title="A", body="x")
    store = IndexStore(tmp_path / "idx.db")
    store.rebuild_from_directory(tmp_path)

    store.set_classification(
        "1", type_="faq", audience=["student"], tools=["claude"],
        tags=["getting-started"], confidence=0.9, at_version=1,
    )
    pending = store.list_pages_for_classification()
    assert pending == []  # nothing pending now

    hits = store.search("x")
    assert hits[0].type == "faq"
    assert hits[0].audience == ["student"]


def test_filter_by_type(tmp_path: Path):
    _write_page(tmp_path, page_id="1", title="Setup A", body="install steps")
    _write_page(tmp_path, page_id="2", title="Policy B", body="install rules")
    store = IndexStore(tmp_path / "idx.db")
    store.rebuild_from_directory(tmp_path)
    store.set_classification("1", type_="how-to", audience=["student"],
                             tools=[], tags=["x"], confidence=0.9, at_version=1)
    store.set_classification("2", type_="policy", audience=["staff"],
                             tools=[], tags=["x"], confidence=0.9, at_version=1)

    only_howto = store.search("install", filter_type="how-to")
    assert [h.title for h in only_howto] == ["Setup A"]


def test_strip_markdown_drops_formatting():
    md = (
        "# Heading\n\n"
        "Some **bold** and *italic* text with `code` and [[Page Name|alias]]\n\n"
        "```python\nprint('x')\n```\n"
    )
    out = _strip_markdown_for_search(md)
    assert "Heading" in out
    assert "bold" in out
    assert "italic" in out
    assert "alias" in out
    assert "*" not in out
    assert "#" not in out
    assert "[[" not in out


def test_skip_files_without_page_id(tmp_path: Path):
    bad = tmp_path / "ITSAI" / "Orphan.md"
    bad.parent.mkdir(parents=True)
    bad.write_text("---\ntitle: 'No ID'\n---\n\nbody", encoding="utf-8")
    store = IndexStore(tmp_path / "idx.db")
    stats = store.rebuild_from_directory(tmp_path)
    assert stats.files_seen == 1
    assert stats.pages_skipped == 1
    assert stats.pages_upserted == 0
