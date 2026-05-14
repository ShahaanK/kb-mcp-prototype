"""SQLite FTS5-backed search index over the synced markdown corpus.

Design notes:
- `pages` table holds canonical metadata + body.
- `pages_fts` is a standalone FTS5 virtual table (no `content=` reference).
  We mirror searchable fields into it manually rather than via triggers; this is
  simpler and avoids the rowid-mismatch corruption mode triggers can hit on Windows.
- BM25 ranking with title weighted 5x over body — title matches matter most.
- WAL journal mode for better concurrency tolerance.
"""
from __future__ import annotations

import json
import logging
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Iterator

import frontmatter

log = logging.getLogger(__name__)


SCHEMA = """
CREATE TABLE IF NOT EXISTS pages (
    page_id            TEXT PRIMARY KEY,
    title              TEXT NOT NULL,
    space              TEXT,
    version            INTEGER,
    version_when       TEXT,
    source_url         TEXT,
    local_path         TEXT,
    ancestors          TEXT,
    labels             TEXT,
    body               TEXT,
    classified_type        TEXT,
    classified_audience    TEXT,
    classified_tools       TEXT,
    classified_tags        TEXT,
    classified_confidence  REAL,
    classified_at_version  INTEGER,
    last_indexed       TEXT
);

CREATE VIRTUAL TABLE IF NOT EXISTS pages_fts USING fts5(
    page_id UNINDEXED,
    title,
    body,
    ancestors,
    labels,
    classified_tags,
    tokenize='porter unicode61'
);
"""

# pages_fts column layout (0-based, including UNINDEXED):
#   0 page_id (UNINDEXED, weight 0 in BM25)
#   1 title
#   2 body
#   3 ancestors
#   4 labels
#   5 classified_tags


@dataclass
class SearchHit:
    """One result row from a search."""

    page_id: str
    title: str
    snippet: str
    score: float
    source_url: str
    local_path: str
    type: str | None
    audience: list[str]
    tools: list[str]


@dataclass
class IndexStats:
    files_seen: int = 0
    pages_upserted: int = 0
    pages_skipped: int = 0
    pages_purged: int = 0
    failures: list[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.failures is None:
            self.failures = []


class IndexStore:
    """SQLite FTS5 store. Open via `connect()` for transactional safety."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path, isolation_level=None)
        conn.row_factory = sqlite3.Row
        # WAL improves resilience to concurrent reads + sudden process exit.
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript(SCHEMA)
        conn.execute("BEGIN")
        try:
            yield conn
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    # ── Indexing ─────────────────────────────────────────────────────────────

    def rebuild_from_directory(self, root: Path) -> IndexStats:
        stats = IndexStats()
        seen_ids: set[str] = set()

        with self.connect() as conn:
            for md_path in sorted(root.rglob("*.md")):
                stats.files_seen += 1
                try:
                    page_id = self._upsert_from_file(conn, md_path, root)
                    if page_id:
                        seen_ids.add(page_id)
                        stats.pages_upserted += 1
                    else:
                        stats.pages_skipped += 1
                except Exception as e:
                    msg = f"{md_path.relative_to(root)}: {e}"
                    log.exception("Failed to index %s", md_path)
                    stats.failures.append(msg)

            if seen_ids:
                placeholders = ",".join("?" * len(seen_ids))
                # Purge stale rows from both tables
                cur = conn.execute(
                    f"DELETE FROM pages WHERE page_id NOT IN ({placeholders})",
                    list(seen_ids),
                )
                stats.pages_purged = cur.rowcount
                conn.execute(
                    f"DELETE FROM pages_fts WHERE page_id NOT IN ({placeholders})",
                    list(seen_ids),
                )

        log.info(
            "Index rebuild: files=%d upserted=%d skipped=%d purged=%d failures=%d",
            stats.files_seen,
            stats.pages_upserted,
            stats.pages_skipped,
            stats.pages_purged,
            len(stats.failures),
        )
        return stats

    def _upsert_from_file(
        self,
        conn: sqlite3.Connection,
        md_path: Path,
        root: Path,
    ) -> str | None:
        post = frontmatter.load(str(md_path))
        meta = post.metadata
        page_id = str(meta.get("page_id", "")).strip()
        if not page_id:
            return None

        title = str(meta.get("title", "")) or md_path.stem
        space = str(meta.get("space", ""))
        version = int(meta.get("version", 0) or 0)
        version_when = str(meta.get("version_when", ""))
        source_url = str(meta.get("source_url", ""))
        ancestors = "|".join(_extract_wikilinks(meta.get("ancestors", [])))
        labels = "|".join(
            t.removeprefix("label/")
            for t in meta.get("tags", [])
            if isinstance(t, str) and t.startswith("label/")
        )
        body_text = _strip_markdown_for_search(post.content)
        local_path = str(md_path.relative_to(root))
        now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

        # Preserve any existing classification so re-indexing doesn't blow it away
        existing = conn.execute(
            """
            SELECT classified_type, classified_audience, classified_tools,
                   classified_tags, classified_confidence, classified_at_version
            FROM pages WHERE page_id = ?
            """,
            (page_id,),
        ).fetchone()

        conn.execute(
            """
            INSERT INTO pages (
                page_id, title, space, version, version_when, source_url,
                local_path, ancestors, labels, body,
                classified_type, classified_audience, classified_tools,
                classified_tags, classified_confidence, classified_at_version,
                last_indexed
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(page_id) DO UPDATE SET
                title = excluded.title,
                space = excluded.space,
                version = excluded.version,
                version_when = excluded.version_when,
                source_url = excluded.source_url,
                local_path = excluded.local_path,
                ancestors = excluded.ancestors,
                labels = excluded.labels,
                body = excluded.body,
                last_indexed = excluded.last_indexed
            """,
            (
                page_id, title, space, version, version_when, source_url,
                local_path, ancestors, labels, body_text,
                existing["classified_type"] if existing else None,
                existing["classified_audience"] if existing else None,
                existing["classified_tools"] if existing else None,
                existing["classified_tags"] if existing else None,
                existing["classified_confidence"] if existing else None,
                existing["classified_at_version"] if existing else None,
                now_iso,
            ),
        )

        # Sync the FTS row: delete-then-insert is safe for upsert
        conn.execute("DELETE FROM pages_fts WHERE page_id = ?", (page_id,))
        conn.execute(
            """
            INSERT INTO pages_fts (page_id, title, body, ancestors, labels, classified_tags)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                page_id,
                title,
                body_text,
                ancestors,
                labels,
                existing["classified_tags"] if existing else "",
            ),
        )
        return page_id

    # ── Search ───────────────────────────────────────────────────────────────

    def search(
        self,
        query: str,
        *,
        limit: int = 10,
        filter_type: str | None = None,
        filter_audience: str | list[str] | set[str] | frozenset[str] | None = None,
    ) -> list[SearchHit]:
        """Full-text search with optional type and audience filters.

        `filter_audience` accepts either a single string (legacy CLI usage) or
        a collection. When a collection is passed, results match if their
        classified_audience contains ANY of the requested values (OR semantics).
        This is how the Phase 4 auth wrapper hard-filters by the user's
        effective audience set.
        """
        if not query.strip():
            return []

        fts_query = _escape_fts_query(query)
        params: list[object] = [fts_query]

        where_extra: list[str] = []
        if filter_type:
            where_extra.append("p.classified_type = ?")
            params.append(filter_type)
        if filter_audience:
            # Normalize to a list of audience strings
            if isinstance(filter_audience, str):
                audience_values = [filter_audience]
            else:
                audience_values = sorted(set(filter_audience))
            if audience_values:
                # OR together: any of the requested audiences may appear in
                # the page's pipe-delimited classified_audience field.
                like_clauses = " OR ".join(
                    ["p.classified_audience LIKE ?"] * len(audience_values)
                )
                where_extra.append(f"({like_clauses})")
                for v in audience_values:
                    params.append(f"%{v}%")

        extra_sql = (" AND " + " AND ".join(where_extra)) if where_extra else ""
        params.append(limit)

        # Snippet of body (column index 2 in the FTS table layout above)
        # BM25 weights skip the UNINDEXED page_id; one weight per indexed column:
        #   title=5, body=1, ancestors=0.5, labels=1, classified_tags=2
        sql = f"""
            SELECT
                p.page_id, p.title, p.source_url, p.local_path,
                p.classified_type, p.classified_audience, p.classified_tools,
                snippet(pages_fts, 2, '«', '»', '…', 24) AS snippet,
                bm25(pages_fts, 5.0, 1.0, 0.5, 1.0, 2.0) AS score
            FROM pages_fts
            JOIN pages p ON p.page_id = pages_fts.page_id
            WHERE pages_fts MATCH ?
            {extra_sql}
            ORDER BY score
            LIMIT ?
        """
        with self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        return [
            SearchHit(
                page_id=r["page_id"],
                title=r["title"],
                snippet=r["snippet"] or "",
                score=float(r["score"] or 0.0),
                source_url=r["source_url"] or "",
                local_path=r["local_path"] or "",
                type=r["classified_type"],
                audience=_split_pipe(r["classified_audience"]),
                tools=_split_pipe(r["classified_tools"]),
            )
            for r in rows
        ]

    # ── Classification I/O ───────────────────────────────────────────────────

    def list_pages_for_classification(
        self, *, force: bool = False
    ) -> list[dict[str, object]]:
        sql = """
            SELECT page_id, title, version, ancestors, labels, body,
                   classified_at_version
            FROM pages
            {where}
            ORDER BY page_id
        """
        where = (
            ""
            if force
            else "WHERE classified_at_version IS NULL OR classified_at_version <> version"
        )
        with self.connect() as conn:
            rows = conn.execute(sql.format(where=where)).fetchall()
        return [dict(r) for r in rows]

    def set_classifications_batch(
        self,
        updates: list[dict[str, object]],
    ) -> None:
        """Persist many classifications in one transaction.

        Each update dict has keys: page_id, type, audience, tools, tags,
        confidence, at_version. Writes both `pages` and `pages_fts` in one
        transaction so they can't diverge.
        """
        if not updates:
            return
        with self.connect() as conn:
            for u in updates:
                page_id = str(u["page_id"])
                tags_pipe = "|".join(u["tags"])  # type: ignore[arg-type]
                conn.execute(
                    """
                    UPDATE pages SET
                        classified_type = ?,
                        classified_audience = ?,
                        classified_tools = ?,
                        classified_tags = ?,
                        classified_confidence = ?,
                        classified_at_version = ?
                    WHERE page_id = ?
                    """,
                    (
                        u["type"],
                        "|".join(u["audience"]),  # type: ignore[arg-type]
                        "|".join(u["tools"]),  # type: ignore[arg-type]
                        tags_pipe,
                        u["confidence"],
                        u["at_version"],
                        page_id,
                    ),
                )
                conn.execute(
                    "UPDATE pages_fts SET classified_tags = ? WHERE page_id = ?",
                    (tags_pipe, page_id),
                )

    # Backwards-compat single-page setter — used by tests
    def set_classification(
        self,
        page_id: str,
        *,
        type_: str,
        audience: list[str],
        tools: list[str],
        tags: list[str],
        confidence: float,
        at_version: int,
    ) -> None:
        self.set_classifications_batch([{
            "page_id": page_id,
            "type": type_,
            "audience": audience,
            "tools": tools,
            "tags": tags,
            "confidence": confidence,
            "at_version": at_version,
        }])

    def stats(self) -> dict[str, object]:
        with self.connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM pages").fetchone()[0]
            classified = conn.execute(
                "SELECT COUNT(*) FROM pages WHERE classified_type IS NOT NULL"
            ).fetchone()[0]
            return {
                "total_pages": total,
                "classified_pages": classified,
                "unclassified_pages": total - classified,
                "db_path": str(self.db_path),
                "db_size_bytes": self.db_path.stat().st_size if self.db_path.exists() else 0,
            }


# ── Helpers ──────────────────────────────────────────────────────────────────


_MD_FORMATTING = re.compile(
    r"""
    ```.*?```           # fenced code blocks
    | `[^`]+`           # inline code
    | !\[\[.+?\]\]      # obsidian embeds
    | ^\s*[-*+]\s+      # list bullets
    | ^\s*#+\s+         # headings
    | [*_~]+            # bold/italic/strikethrough markers
    """,
    re.MULTILINE | re.DOTALL | re.VERBOSE,
)


def _strip_markdown_for_search(md: str) -> str:
    md = re.sub(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", lambda m: m.group(2) or m.group(1), md)
    md = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", md)
    md = _MD_FORMATTING.sub(" ", md)
    md = re.sub(r"\s+", " ", md)
    return md.strip()


def _extract_wikilinks(values: object) -> list[str]:
    if not isinstance(values, list):
        return []
    out: list[str] = []
    for v in values:
        if not isinstance(v, str):
            continue
        m = re.match(r"\[\[([^\]|]+)(?:\|.+)?\]\]", v.strip())
        if m:
            out.append(m.group(1))
    return out


def _split_pipe(value: str | None) -> list[str]:
    if not value:
        return []
    return [p for p in value.split("|") if p]


def _escape_fts_query(query: str) -> str:
    terms = []
    for term in query.split():
        clean = term.replace('"', '""')
        terms.append(f'"{clean}"')
    return " ".join(terms)


def search_hits_to_json(hits: list[SearchHit]) -> str:
    return json.dumps(
        [
            {
                "page_id": h.page_id,
                "title": h.title,
                "score": h.score,
                "snippet": h.snippet,
                "source_url": h.source_url,
                "type": h.type,
                "audience": h.audience,
                "tools": h.tools,
            }
            for h in hits
        ],
        indent=2,
    )
