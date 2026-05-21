"""Confluence metadata reconnaissance.

Phase M13: dump every available metadata field from Confluence for each page
in scope, then aggregate into a gold-standard reference document.

This module is READ-ONLY against Confluence and produces local files only.
Real names (users, groups, account IDs) are preserved in output for fidelity;
all outputs land under `.su-kb/recon/` (already gitignored as part of `.su-kb/`)
or under `docs/internal/` which is gitignored explicitly.

Out of scope for M13 (deliberately):
- Attachments. We don't currently sync them; recon doesn't need to enumerate them.
- v2 REST API. Handled as an optional follow-up pass in M13.T7 if useful.
- Changing what the sync engine pulls. Recon informs M14+; it doesn't touch sync.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from su_kb_mcp.client import ConfluenceClient

log = logging.getLogger(__name__)


# All v1 REST expansion targets worth pulling for recon.
#
# Notes:
# - Attachments are deliberately excluded per M13 scope decision.
# - Some expansions return empty objects if the page lacks that data or the
#   token can't see it. Empty != absent; `classify_expansions` separates
#   the two so the recon report can show "requested 40, 23 had content".
# - Body is requested in every documented format so we can see the differences
#   side by side in the catalog.
ALL_EXPANSIONS_V1: tuple[str, ...] = (
    # ── Core identity & relationships ───────────────────────────────────────
    "ancestors",
    "container",
    "operations",
    # ── Space (and its sub-fields) ──────────────────────────────────────────
    "space",
    "space.description",
    "space.homepage",
    "space.icon",
    "space.permissions",
    # ── Version ─────────────────────────────────────────────────────────────
    "version",
    "version.collaborators",
    # ── Body in every documented format ─────────────────────────────────────
    "body.storage",
    "body.view",
    "body.export_view",
    "body.atlas_doc_format",
    "body.styled_view",
    # ── Children & descendants (pages + comments only, no attachments) ──────
    "childTypes.page",
    "childTypes.comment",
    "children.page",
    "children.comment",
    "descendants.page",
    "descendants.comment",
    # ── History (audit / authorship signals) ────────────────────────────────
    "history",
    "history.lastUpdated",
    "history.previousVersion",
    "history.nextVersion",
    "history.contributors",
    "history.contributors.publishers.users",
    # ── Extensions (Confluence's misc bucket) ───────────────────────────────
    "extensions.position",
    "extensions.resolution",
    "extensions.inlineProperties",
    # ── Metadata families ───────────────────────────────────────────────────
    "metadata.currentuser",
    "metadata.labels",
    "metadata.likes",
    "metadata.properties",
    "metadata.frontend",
    "metadata.editorHtml",
    # ── Restrictions (page-level ACL — critical for the admin tier) ─────────
    "restrictions.read",
    "restrictions.read.restrictions.user",
    "restrictions.read.restrictions.group",
    "restrictions.update",
    "restrictions.update.restrictions.user",
    "restrictions.update.restrictions.group",
)


def all_expansions_string() -> str:
    """Return the v1 ?expand= query parameter value.

    Comma-separated, ready to pass to ConfluenceClient.get_page(expand=...).
    """
    return ",".join(ALL_EXPANSIONS_V1)


@dataclass
class ReconResult:
    """Outcome of a single-page metadata dump."""

    page_id: str
    title: str
    raw_path: Path
    top_level_keys: list[str]
    populated_expansions: list[str] = field(default_factory=list)
    empty_expansions: list[str] = field(default_factory=list)

    @property
    def total_requested(self) -> int:
        return len(self.populated_expansions) + len(self.empty_expansions)

    def summary_line(self) -> str:
        return (
            f"page={self.page_id} title={self.title!r} "
            f"populated={len(self.populated_expansions)}/{self.total_requested} "
            f"-> {self.raw_path}"
        )


async def dump_page_metadata(
    *,
    client: ConfluenceClient,
    page_id: str,
    output_dir: Path,
) -> ReconResult:
    """Fetch one page with maximum expansion, save raw JSON, return a summary.

    output_dir is typically `.su-kb/recon/` (already gitignored under `.su-kb/`).
    The function creates output_dir if it doesn't exist.

    Raises whatever ConfluenceClient.get_page raises (auth/not-found/etc).
    """
    output_dir.mkdir(parents=True, exist_ok=True)

    page = await client.get_page(page_id, expand=all_expansions_string())

    target = output_dir / f"{page_id}.json"
    target.write_text(
        json.dumps(page, indent=2, sort_keys=True, ensure_ascii=False),
        encoding="utf-8",
    )
    log.info("Wrote raw metadata to %s", target)

    populated, empty = classify_expansions(page)
    return ReconResult(
        page_id=page_id,
        title=page.get("title", "(no title)"),
        raw_path=target,
        top_level_keys=sorted(page.keys()),
        populated_expansions=populated,
        empty_expansions=empty,
    )


def classify_expansions(
    page: dict[str, Any],
    expansions: tuple[str, ...] = ALL_EXPANSIONS_V1,
) -> tuple[list[str], list[str]]:
    """For each expansion path requested, did it land with content?

    Returns (populated, empty). Empty means the field came back missing,
    None, empty list/dict/string, or as a pagination wrapper whose `results`
    list is empty.
    """
    populated: list[str] = []
    empty: list[str] = []
    for path in expansions:
        if _has_value(page, path):
            populated.append(path)
        else:
            empty.append(path)
    return populated, empty


def _has_value(obj: Any, dotted_path: str) -> bool:
    """Walk a dotted path; return True if the leaf has non-empty content.

    Treated as empty: missing key, None, empty list/dict/str, and Confluence
    pagination wrappers (`{results: [], start, limit, size, _links}`) whose
    `results` array is empty.
    """
    current: Any = obj
    for part in dotted_path.split("."):
        if not isinstance(current, dict) or part not in current:
            return False
        current = current[part]

    if current is None:
        return False
    if isinstance(current, (list, str)) and len(current) == 0:
        return False
    if isinstance(current, dict):
        if not current:
            return False
        # Pagination wrappers: distinguish "empty result set" from "has data"
        if "results" in current and isinstance(current["results"], list):
            return len(current["results"]) > 0
    return True


# Fields where we collect distinct value samples in aggregate_distributions,
# not just presence. Everything else gets presence-only treatment because
# either the values are too verbose (body.*, space.permissions) or not
# meaningfully comparable across pages (history.lastUpdated, version, etc).
_VALUE_SAMPLE_FIELDS = (
    "metadata.labels",
    "ancestors",
    "history.contributors.publishers.users",
    "operations",
    "space.type",
    "childTypes.page",
    "childTypes.comment",
)


# -----------------------------------------------------------------------------
# Corpus walker (M13.T4)
# -----------------------------------------------------------------------------

async def walk_corpus_metadata(
    client: "ConfluenceClient",
    space_key: str,
    output_dir: Path,
    force_refresh: bool = False,
) -> dict[str, list]:
    """Walk every page in `space_key` and dump full metadata for each.

    Version-aware caching:
    - If `{output_dir}/{page_id}.json` does not exist, the page is fetched.
    - If it exists and `force_refresh=False`, a cheap version-only fetch
      is performed; the cached file is reused only when its version.number
      matches the live version.
    - If `force_refresh=True`, every page is refetched.

    Returns a result dict with three lists:
      - fetched:  pages newly written this run
      - skipped:  pages whose cached JSON was current
      - errors:   pages where listing or fetching failed (walk does not abort)

    The full metadata fetch for each page is delegated to dump_page_metadata,
    which writes `{output_dir}/{page_id}.json` with all expansions in
    ALL_EXPANSIONS_V1.
    """
    output_dir.mkdir(parents=True, exist_ok=True)

    result: dict[str, list] = {"fetched": [], "skipped": [], "errors": []}

    try:
        page_list = [p async for p in client.list_pages_in_space(space_key)]
    except Exception as exc:
        result["errors"].append({
            "page_id": None,
            "title": None,
            "error": f"list_pages_in_space failed: {type(exc).__name__}: {exc}",
        })
        return result

    for page_summary in page_list:
        page_id = str(page_summary.get("id", "")).strip()
        title = page_summary.get("title", "<no title>")

        if not page_id:
            result["errors"].append({
                "page_id": None,
                "title": title,
                "error": "page listing entry missing id",
            })
            continue

        target = output_dir / f"{page_id}.json"

        try:
            if not force_refresh and target.exists():
                cached_version = _read_cached_version(target)
                if cached_version is not None:
                    live_version = await _fetch_live_version(client, page_id)
                    if live_version is not None and live_version == cached_version:
                        result["skipped"].append({
                            "page_id": page_id,
                            "title": title,
                            "version": cached_version,
                            "reason": "up_to_date",
                        })
                        continue

            await dump_page_metadata(client=client, page_id=page_id, output_dir=output_dir)
            final_version = _read_cached_version(target)
            result["fetched"].append({
                "page_id": page_id,
                "title": title,
                "version": final_version,
            })
        except Exception as exc:
            result["errors"].append({
                "page_id": page_id,
                "title": title,
                "error": f"{type(exc).__name__}: {exc}",
            })

    return result


def _read_cached_version(path: Path) -> int | None:
    """Read just version.number from a cached page JSON. None if missing/unparseable."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    version = data.get("version")
    if not isinstance(version, dict):
        return None
    number = version.get("number")
    return number if isinstance(number, int) else None


async def _fetch_live_version(client: "ConfluenceClient", page_id: str) -> int | None:
    """Cheap fetch returning only the version field. None on any failure
    (treated as 'unknown, refresh to be safe' by the caller)."""
    try:
        page = await client.get_page(page_id, expand="version")
    except Exception:
        return None
    version = page.get("version")
    if not isinstance(version, dict):
        return None
    number = version.get("number")
    return number if isinstance(number, int) else None


# -----------------------------------------------------------------------------
# Distributions aggregator (M13.T4 feeder for T5)
# -----------------------------------------------------------------------------

def aggregate_distributions(output_dir: Path) -> dict[str, Any]:
    """Walk all per-page JSONs in output_dir and compute:
      - presence_rates: for each of the 42 expansions in ALL_EXPANSIONS_V1,
        count and percentage of pages where it was 'populated'
      - value_samples: for selected lightweight fields, distinct values and
        their occurrence counts across the corpus
      - errors: list of files that failed to parse

    The output is suitable to dump directly as distributions.json and to
    render into the M13.T5 human-readable report.
    """
    page_files = sorted(
        p for p in output_dir.glob("*.json") if p.name != "distributions.json"
    )

    page_count = 0
    presence_counts: dict[str, int] = {exp: 0 for exp in ALL_EXPANSIONS_V1}
    value_samples: dict[str, dict] = {field: {} for field in _VALUE_SAMPLE_FIELDS}
    errors: list[dict] = []

    for path in page_files:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append({
                "file": path.name,
                "error": f"{type(exc).__name__}: {exc}",
            })
            continue

        page_count += 1
        populated, _ = classify_expansions(data)
        populated_set = set(populated)
        for exp in ALL_EXPANSIONS_V1:
            if exp in populated_set:
                presence_counts[exp] += 1

        for field in _VALUE_SAMPLE_FIELDS:
            _collect_value_sample(field, data, value_samples[field])

    return {
        "page_count": page_count,
        "presence_rates": {
            exp: {
                "count": presence_counts[exp],
                "percentage": (
                    round((presence_counts[exp] / page_count) * 100, 1)
                    if page_count
                    else 0.0
                ),
            }
            for exp in ALL_EXPANSIONS_V1
        },
        "value_samples": value_samples,
        "errors": errors,
    }


def _collect_value_sample(field: str, page: dict, accumulator: dict) -> None:
    """Dispatch to the right collector for `field`. Mutates accumulator.

    Accumulator shape is a flat {value_string: count} dict. For complex
    objects (publishers, ancestors) the value_string is a stable readable
    summary like 'Aaron Starr <acstarr@syr.edu>'.
    """
    if field == "metadata.labels":
        labels = (
            page.get("metadata", {})
                .get("labels", {})
                .get("results", [])
        )
        for label in labels:
            name = label.get("name") if isinstance(label, dict) else None
            if name:
                accumulator[name] = accumulator.get(name, 0) + 1

    elif field == "ancestors":
        for ancestor in page.get("ancestors", []) or []:
            if not isinstance(ancestor, dict):
                continue
            title = ancestor.get("title", "<no title>")
            kind = ancestor.get("type", "?")
            key = f"{title} ({kind})"
            accumulator[key] = accumulator.get(key, 0) + 1

    elif field == "history.contributors.publishers.users":
        users = (
            page.get("history", {})
                .get("contributors", {})
                .get("publishers", {})
                .get("users", [])
        )
        for user in users or []:
            if not isinstance(user, dict):
                continue
            name = user.get("displayName", "<no name>")
            email = user.get("email", "")
            key = f"{name} <{email}>" if email else name
            accumulator[key] = accumulator.get(key, 0) + 1

    elif field == "operations":
        ops = page.get("operations", []) or []
        op_keys = sorted(
            f"{op.get('operation', '?')}:{op.get('targetType', '?')}"
            for op in ops
            if isinstance(op, dict)
        )
        if op_keys:
            key = ", ".join(op_keys)
            accumulator[key] = accumulator.get(key, 0) + 1

    elif field == "space.type":
        space_type = page.get("space", {}).get("type")
        if space_type:
            accumulator[space_type] = accumulator.get(space_type, 0) + 1

    elif field == "childTypes.page":
        value = page.get("childTypes", {}).get("page", {}).get("value")
        if value is not None:
            key = "has_pages" if value else "no_pages"
            accumulator[key] = accumulator.get(key, 0) + 1

    elif field == "childTypes.comment":
        value = page.get("childTypes", {}).get("comment", {}).get("value")
        if value is not None:
            key = "has_comments" if value else "no_comments"
            accumulator[key] = accumulator.get(key, 0) + 1
