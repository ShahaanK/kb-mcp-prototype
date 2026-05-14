"""Tests for the MCP server's tool implementations.

We test the tools as plain Python functions rather than going through the
FastMCP stdio transport. The transport is FastMCP's job; the logic is ours.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest


def _write_page(
    root: Path,
    *,
    page_id: str,
    title: str,
    body: str,
    space: str = "ITSAI",
    subdir: str = "ITSAI",
) -> Path:
    folder = root / subdir
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{title}.md"
    text = (
        f"---\n"
        f"type: source/confluence\n"
        f'page_id: "{page_id}"\n'
        f"title: '{title}'\n"
        f"space: {space}\n"
        f"version: 1\n"
        f"version_when: 2026-05-13T00:00:00Z\n"
        f"source_url: https://example.com/{page_id}\n"
        f"tags:\n"
        f"  - source/confluence\n"
        f"---\n\n"
        f"{body}\n"
    )
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def kb_env(tmp_path, monkeypatch):
    """Set up a minimal KB environment for testing the MCP tools."""
    # Write a few test pages
    _write_page(tmp_path, page_id="100", title="Claude Setup", body="Install via npm.")
    _write_page(tmp_path, page_id="200", title="Data Policy", body="FERPA applies.")

    # Point the settings at this temp dir via env vars
    monkeypatch.setenv("CONFLUENCE_EMAIL", "test@example.edu")
    monkeypatch.setenv("CONFLUENCE_API_TOKEN", "dummy-token")
    monkeypatch.setenv("CONFLUENCE_BASE_URL", "https://example.atlassian.net/wiki")
    monkeypatch.setenv("OUTPUT_DIR", str(tmp_path))
    monkeypatch.setenv("INDEX_DB_PATH", str(tmp_path / "idx.db"))
    monkeypatch.setenv("LOG_LEVEL", "WARNING")

    # Build the index
    from su_kb_mcp.config import Settings
    from su_kb_mcp.index import IndexStore

    settings = Settings()  # type: ignore[call-arg]
    store = IndexStore(settings.index_db_path)
    store.rebuild_from_directory(tmp_path)

    # Set one page's classification so type/audience filters can be tested
    store.set_classification(
        "100",
        type_="how-to",
        audience=["student", "staff"],
        tools=["claude"],
        tags=["setup"],
        confidence=0.9,
        at_version=1,
    )

    return tmp_path


def test_search_kb_returns_results(kb_env, monkeypatch):
    """The search_kb tool returns a dict with results matching the query."""
    # Force a fresh import so it picks up env-var-derived settings
    import importlib
    import su_kb_mcp.mcp_server as srv
    importlib.reload(srv)

    result = srv.search_kb("claude")
    assert result["query"] == "claude"
    assert result["count"] >= 1
    titles = [r["title"] for r in result["results"]]
    assert "Claude Setup" in titles


def test_search_kb_filter_by_type(kb_env, monkeypatch):
    import importlib
    import su_kb_mcp.mcp_server as srv
    importlib.reload(srv)

    # Page 100 is classified as how-to; page 200 has no classification
    out = srv.search_kb("setup", filter_type="how-to")
    titles = [r["title"] for r in out["results"]]
    assert "Claude Setup" in titles
    assert "Data Policy" not in titles  # not how-to


def test_get_page_returns_full_content(kb_env, monkeypatch):
    import importlib
    import su_kb_mcp.mcp_server as srv
    importlib.reload(srv)

    out = srv.get_page("100")
    assert out["page_id"] == "100"
    assert out["title"] == "Claude Setup"
    assert "Install via npm" in out["markdown"]
    assert out["type"] == "how-to"
    assert "student" in out["audience"]


def test_get_page_unknown_id_returns_error(kb_env, monkeypatch):
    import importlib
    import su_kb_mcp.mcp_server as srv
    importlib.reload(srv)

    out = srv.get_page("999999")
    assert out == {"error": "page_not_found", "page_id": "999999"}


def test_status_returns_index_stats(kb_env, monkeypatch):
    import importlib
    import su_kb_mcp.mcp_server as srv
    importlib.reload(srv)

    out = srv.status()
    assert out["service"] == "su-kb"
    assert out["ready"] is True
    assert out["indexed_pages"] == 2
    assert out["classified_pages"] == 1
    assert out["unclassified_pages"] == 1


def test_status_when_index_missing(tmp_path, monkeypatch):
    """If no index has been built, status should report ready: False."""
    monkeypatch.setenv("CONFLUENCE_EMAIL", "test@example.edu")
    monkeypatch.setenv("CONFLUENCE_API_TOKEN", "dummy-token")
    monkeypatch.setenv("CONFLUENCE_BASE_URL", "https://example.atlassian.net/wiki")
    monkeypatch.setenv("OUTPUT_DIR", str(tmp_path))
    monkeypatch.setenv("INDEX_DB_PATH", str(tmp_path / "nonexistent.db"))
    monkeypatch.setenv("LOG_LEVEL", "WARNING")

    import importlib
    import su_kb_mcp.mcp_server as srv
    importlib.reload(srv)

    out = srv.status()
    assert out["ready"] is False
    assert out["reason"] == "index_not_built"
