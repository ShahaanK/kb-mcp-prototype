"""Markdown file writer.

Owns path computation and atomic-write semantics. Refuses to write outside
the configured output directory — defense against malicious page titles that
might try to traverse out of the vault.
"""
from __future__ import annotations

import logging
import os
import re
import tempfile
from pathlib import Path

log = logging.getLogger(__name__)

MAX_FILENAME_LEN = 180
_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def safe_filename(title: str) -> str:
    """Replace filesystem-hostile characters; cap length.

    Trailing dots and spaces are stripped (Windows hates those). The result
    is always non-empty.
    """
    s = _INVALID.sub("_", title or "untitled")
    s = re.sub(r"\s+", " ", s).strip(" .")
    return (s[:MAX_FILENAME_LEN] or "untitled")


def compute_path(
    *,
    output_dir: Path,
    space: str,
    ancestor_titles: list[str],
    title: str,
) -> Path:
    """Compute the absolute output path for a page.

    Layout: <output>/<space>/<ancestor_1>/.../<ancestor_n>/<title>.md
    """
    parts = [safe_filename(a) for a in ancestor_titles]
    return (
        output_dir.resolve()
        / safe_filename(space)
        / Path(*parts)
        / f"{safe_filename(title)}.md"
    )


def write_page(
    *,
    output_dir: Path,
    target_path: Path,
    frontmatter: str,
    body: str,
) -> None:
    """Atomically write a page to disk after verifying the path is in-vault.

    Atomic = write to a temp file in the same directory, then rename. This
    means readers (Obsidian, search indexer) never see a half-written file.
    """
    out_root = output_dir.resolve()
    target = target_path.resolve()

    # Path-traversal defense: target must be strictly under out_root
    try:
        target.relative_to(out_root)
    except ValueError as e:
        raise ValueError(
            f"Refusing to write outside output dir: {target} not under {out_root}"
        ) from e

    target.parent.mkdir(parents=True, exist_ok=True)
    content = f"{frontmatter}\n\n{body}".encode("utf-8")

    # Tempfile in the same directory so the rename is atomic on all OSes
    fd, tmp_name = tempfile.mkstemp(
        prefix=".tmp-",
        suffix=".md",
        dir=str(target.parent),
    )
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(content)
        os.replace(tmp_name, target)
    except Exception:
        # Clean up the temp file if anything went wrong
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass
        raise
