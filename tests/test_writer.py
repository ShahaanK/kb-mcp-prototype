"""Writer tests — temp dirs, no network."""
from __future__ import annotations

from pathlib import Path

import pytest

from su_kb_mcp.writer import compute_path, safe_filename, write_page


def test_safe_filename_strips_invalid():
    assert safe_filename("foo/bar") == "foo_bar"
    assert safe_filename("foo<>bar") == "foo__bar"
    assert safe_filename("  spaced  ") == "spaced"
    assert safe_filename("") == "untitled"
    assert safe_filename("." * 10) == "untitled"


def test_safe_filename_caps_length():
    long = "x" * 500
    assert len(safe_filename(long)) <= 180


def test_compute_path_layout(tmp_path: Path):
    p = compute_path(
        output_dir=tmp_path,
        space="ITSAI",
        ancestor_titles=["AI", "Claude"],
        title="FAQ",
    )
    assert p == tmp_path.resolve() / "ITSAI" / "AI" / "Claude" / "FAQ.md"


def test_compute_path_no_ancestors(tmp_path: Path):
    p = compute_path(
        output_dir=tmp_path,
        space="ITSAI",
        ancestor_titles=[],
        title="Home",
    )
    assert p == tmp_path.resolve() / "ITSAI" / "Home.md"


def test_write_page_writes_content(tmp_path: Path):
    target = tmp_path / "ITSAI" / "Hello.md"
    write_page(
        output_dir=tmp_path,
        target_path=target,
        frontmatter="---\ntitle: Hello\n---",
        body="# Hello\n\nworld",
    )
    text = target.read_text(encoding="utf-8")
    assert "title: Hello" in text
    assert "# Hello" in text
    assert "world" in text


def test_write_page_refuses_path_traversal(tmp_path: Path):
    """Writing outside the output dir must raise."""
    target = tmp_path.parent / "escape.md"
    with pytest.raises(ValueError, match="outside output dir"):
        write_page(
            output_dir=tmp_path,
            target_path=target,
            frontmatter="---\n---",
            body="x",
        )


def test_write_page_is_atomic(tmp_path: Path):
    """No temp files left in the target directory after a successful write."""
    target = tmp_path / "out.md"
    write_page(
        output_dir=tmp_path,
        target_path=target,
        frontmatter="---\n---",
        body="x",
    )
    leftovers = [p.name for p in tmp_path.iterdir() if p.name.startswith(".tmp-")]
    assert leftovers == []
    assert target.exists()
