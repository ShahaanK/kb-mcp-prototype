"""End-to-end sync orchestration.

For Phase 1 this is a simple full-pull: walk each configured space, fetch every
page, convert, write to disk. No state file, no change detection, no incremental
sync yet — that's Phase 2.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from su_kb_mcp.client import ConfluenceClient, ConfluenceAuthError
from su_kb_mcp.config import Settings
from su_kb_mcp.converter import build_frontmatter, convert_storage_to_markdown
from su_kb_mcp.walker import DiscoveredPage, Walker
from su_kb_mcp.writer import compute_path, write_page

log = logging.getLogger(__name__)


@dataclass
class SyncReport:
    """End-of-sync summary."""

    pages_written: int = 0
    pages_skipped: int = 0
    pages_failed: int = 0
    warnings: list[str] = field(default_factory=list)
    elapsed_seconds: float = 0.0


async def run_sync(
    settings: Settings,
    *,
    only_page_ids: list[str] | None = None,
    dry_run: bool = False,
) -> SyncReport:
    """Run a full sync of all configured spaces.

    If only_page_ids is set, sync just those pages (regardless of space membership).
    If dry_run, walk the tree and log what would happen but don't write anything.
    """
    started = datetime.now(UTC)
    report = SyncReport()

    async with ConfluenceClient(settings) as client:
        # Verify auth before walking — fail fast and loudly on bad creds
        if not await client.verify_auth():
            raise ConfluenceAuthError(
                "Auth check failed against Confluence. "
                "Verify CONFLUENCE_EMAIL and CONFLUENCE_API_TOKEN."
            )
        log.info("Auth OK against %s", settings.confluence_base_url)

        if only_page_ids:
            await _sync_page_ids(client, settings, only_page_ids, report, dry_run)
        else:
            walker = Walker(client)
            for space_key in settings.confluence_spaces:
                log.info("Walking space %s", space_key)
                async for discovered in walker.walk_space(space_key):
                    await _sync_one_page(
                        client, settings, discovered, report, dry_run
                    )

    report.elapsed_seconds = (datetime.now(UTC) - started).total_seconds()
    log.info(
        "Sync done: wrote=%d skipped=%d failed=%d in %.2fs",
        report.pages_written,
        report.pages_skipped,
        report.pages_failed,
        report.elapsed_seconds,
    )
    return report


async def _sync_page_ids(
    client: ConfluenceClient,
    settings: Settings,
    page_ids: list[str],
    report: SyncReport,
    dry_run: bool,
) -> None:
    """Sync an explicit list of pages by ID (single-page mode)."""
    for pid in page_ids:
        log.info("Syncing single page %s", pid)
        page = await client.get_page(pid)
        ancestor_titles = [a["title"] for a in page.get("ancestors", [])]
        discovered = DiscoveredPage(
            page_id=page["id"],
            title=page["title"],
            ancestors=ancestor_titles,
            parent_id=ancestor_titles[-1] if ancestor_titles else None,
        )
        await _sync_one_page(client, settings, discovered, report, dry_run)


async def _sync_one_page(
    client: ConfluenceClient,
    settings: Settings,
    discovered: DiscoveredPage,
    report: SyncReport,
    dry_run: bool,
) -> None:
    """Fetch, convert, and write a single page."""
    # Skip pages on the configured skip list (e.g. test pages, broken pages)
    if discovered.page_id in settings.confluence_skip_page_ids:
        log.info(
            "Skipping page %s (%r) — in CONFLUENCE_SKIP_PAGE_IDS",
            discovered.page_id, discovered.title,
        )
        report.pages_skipped += 1
        return

    try:
        page = await client.get_page(discovered.page_id)
    except Exception as e:  # broad — we want to keep going on per-page failures
        log.exception("Failed to fetch page %s: %s", discovered.page_id, e)
        report.pages_failed += 1
        return

    try:
        body = page.get("body", {}).get("storage", {}).get("value", "")
        result = convert_storage_to_markdown(body)
        if result.warnings:
            for w in result.warnings:
                report.warnings.append(f"{discovered.page_id}:{w}")

        space_key = page.get("space", {}).get("key", "unknown")
        version = page.get("version", {})
        labels = [
            label.get("name", "")
            for label in page.get("metadata", {}).get("labels", {}).get("results", [])
            if label.get("name")
        ]
        source_url = (
            f"{str(settings.confluence_public_base_url).rstrip('/')}/"
            f"spaces/{space_key}/pages/{page['id']}"
            )

        frontmatter = build_frontmatter(
            page_id=page["id"],
            title=page["title"],
            space=space_key,
            version=version.get("number", 0),
            version_when=version.get("when", ""),
            source_url=source_url,
            last_synced_iso=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            ancestors=discovered.ancestors,
            children=[],  # Phase 2: compute from walker results
            labels=labels,
        )

        target = compute_path(
            output_dir=Path(settings.output_dir),
            space=space_key,
            ancestor_titles=discovered.ancestors,
            title=page["title"],
        )

        if dry_run:
            log.info("[dry-run] would write %s", target)
            report.pages_skipped += 1
        else:
            write_page(
                output_dir=Path(settings.output_dir),
                target_path=target,
                frontmatter=frontmatter,
                body=result.markdown,
            )
            log.info("Wrote %s", target.relative_to(Path(settings.output_dir).resolve()))
            report.pages_written += 1
    except Exception as e:
        log.exception("Failed to process page %s: %s", discovered.page_id, e)
        report.pages_failed += 1
