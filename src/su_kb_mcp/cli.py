"""Command-line interface for the SU KB MCP service."""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from rich.console import Console
from rich.table import Table

from su_kb_mcp import __version__
from su_kb_mcp.client import ConfluenceAuthError, ConfluenceClient
from su_kb_mcp.config import Settings, load_settings
from su_kb_mcp.index import IndexStore, SearchHit
from su_kb_mcp.logging_setup import configure_logging
from su_kb_mcp.sync_engine import run_sync

console = Console(stderr=False)


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="su-kb",
        description="Syracuse University Confluence knowledge-base sync + MCP server.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # ── sync ─────────────────────────────────────────────────────────────────
    sync_p = sub.add_parser("sync", help="Sync configured Confluence spaces.")
    sync_p.add_argument(
        "--page", dest="page_ids", action="append",
        help="Sync only the given page ID(s); can be repeated.",
    )
    sync_p.add_argument("--dry-run", action="store_true",
        help="Log what would be synced, write nothing.")

    # ── index ────────────────────────────────────────────────────────────────
    index_p = sub.add_parser("index", help="Build the search index from synced files.")
    index_p.add_argument("--rebuild", action="store_true",
        help="Drop and rebuild the index from scratch.")

    # ── search ───────────────────────────────────────────────────────────────
    search_p = sub.add_parser("search", help="Full-text search across synced pages.")
    search_p.add_argument("query", help="Search query.")
    search_p.add_argument("--limit", type=int, default=10, help="Max hits to return.")
    search_p.add_argument("--type", dest="filter_type", default=None,
        help="Filter to a classified type (how-to, reference, faq, concept, policy).")
    search_p.add_argument("--audience", dest="filter_audience", default=None,
        help="Filter to a classified audience (student, staff, faculty, internal-its).")
    search_p.add_argument("--json", action="store_true",
        help="Output JSON instead of a table.")

    # ── classify ─────────────────────────────────────────────────────────────
    cls_p = sub.add_parser("classify",
        help="Use Claude Haiku to classify pages (type/audience/tools/tags).")
    cls_p.add_argument("--force", action="store_true",
        help="Re-classify every page regardless of cached version.")

    # ── status / version ─────────────────────────────────────────────────────
    sub.add_parser("status", help="Verify configuration, auth, and index health.")
    sub.add_parser("version", help="Print version and exit.")

    args = parser.parse_args()

    try:
        settings = load_settings()
    except Exception as e:
        console.print(f"[red]Configuration error:[/red] {e}")
        console.print("Check your .env file against .env.example")
        return 2

    configure_logging(settings)

    if args.command == "version":
        console.print(f"su-kb {__version__}")
        return 0
    if args.command == "status":
        return asyncio.run(_run_status(settings))
    if args.command == "sync":
        return asyncio.run(_run_sync(settings, args))
    if args.command == "index":
        return _run_index(settings, args)
    if args.command == "search":
        return _run_search(settings, args)
    if args.command == "classify":
        return asyncio.run(_run_classify(settings, args))

    return 0


# ── status ───────────────────────────────────────────────────────────────────


async def _run_status(settings: Settings) -> int:
    table = Table(title="su-kb status", show_header=False)
    table.add_column("key", style="cyan")
    table.add_column("value")
    table.add_row("version", __version__)
    table.add_row("base_url", str(settings.confluence_base_url))
    table.add_row("email", settings.confluence_email)
    table.add_row(
        "api_token",
        "[set]" if settings.confluence_api_token.get_secret_value() else "[MISSING]",
    )
    table.add_row("spaces", ", ".join(settings.confluence_spaces))
    table.add_row("output_dir", str(settings.output_dir))
    table.add_row("index_db", str(settings.index_db_path))
    table.add_row(
        "anthropic_key",
        "[set]" if settings.has_anthropic_key() else "[unset — classify disabled]",
    )

    async with ConfluenceClient(settings) as client:
        try:
            ok = await client.verify_auth()
            table.add_row("confluence_auth_ok",
                "[green]true[/green]" if ok else "[red]false[/red]")
        except ConfluenceAuthError as e:
            table.add_row("confluence_auth_ok", f"[red]false ({e})[/red]")

    # Index stats — only meaningful if the DB has been built
    if settings.index_db_path.exists():
        store = IndexStore(settings.index_db_path)
        st = store.stats()
        table.add_row("indexed_pages", str(st["total_pages"]))
        table.add_row("classified_pages", str(st["classified_pages"]))
        table.add_row("db_size_bytes", str(st["db_size_bytes"]))
    else:
        table.add_row("indexed_pages", "[dim]index not built — run `su-kb index`[/dim]")

    console.print(table)
    return 0


# ── sync ─────────────────────────────────────────────────────────────────────


async def _run_sync(settings: Settings, args) -> int:  # noqa: ANN001
    try:
        report = await run_sync(
            settings,
            only_page_ids=args.page_ids,
            dry_run=args.dry_run,
        )
    except ConfluenceAuthError as e:
        console.print(f"[red]Auth failed:[/red] {e}")
        return 1
    except KeyboardInterrupt:
        console.print("[yellow]Sync interrupted[/yellow]")
        return 130

    console.print(
        f"[green]Sync complete:[/green] "
        f"wrote={report.pages_written} skipped={report.pages_skipped} "
        f"failed={report.pages_failed} in {report.elapsed_seconds:.1f}s"
    )
    if report.warnings:
        unique = sorted(set(report.warnings))
        console.print(f"[yellow]{len(unique)} unique warnings[/yellow]")
        for w in unique[:20]:
            console.print(f"  • {w}")
        if len(unique) > 20:
            console.print(f"  … and {len(unique) - 20} more")

    return 0 if report.pages_failed == 0 else 1


# ── index ────────────────────────────────────────────────────────────────────


def _run_index(settings: Settings, args) -> int:  # noqa: ANN001
    root = Path(settings.output_dir).resolve()
    if not root.exists():
        console.print(f"[red]Output dir doesn't exist:[/red] {root}")
        console.print("Run [bold]su-kb sync[/bold] first.")
        return 1

    if args.rebuild and settings.index_db_path.exists():
        settings.index_db_path.unlink()
        console.print(f"[dim]Dropped existing index at {settings.index_db_path}[/dim]")

    store = IndexStore(settings.index_db_path)
    stats = store.rebuild_from_directory(root)

    console.print(
        f"[green]Index built:[/green] "
        f"files={stats.files_seen} "
        f"upserted={stats.pages_upserted} "
        f"skipped={stats.pages_skipped} "
        f"purged={stats.pages_purged}"
    )
    if stats.failures:
        console.print(f"[yellow]{len(stats.failures)} failures[/yellow]")
        for f in stats.failures[:10]:
            console.print(f"  • {f}")
    return 0 if not stats.failures else 1


# ── search ───────────────────────────────────────────────────────────────────


def _run_search(settings: Settings, args) -> int:  # noqa: ANN001
    if not settings.index_db_path.exists():
        console.print("[red]No index found.[/red] Run [bold]su-kb index[/bold] first.")
        return 1

    store = IndexStore(settings.index_db_path)
    hits = store.search(
        args.query,
        limit=args.limit,
        filter_type=args.filter_type,
        filter_audience=args.filter_audience,
    )

    if args.json:
        from su_kb_mcp.index import search_hits_to_json
        console.print(search_hits_to_json(hits))
        return 0

    if not hits:
        console.print(f"[dim]No matches for {args.query!r}[/dim]")
        return 0

    console.print(
        f"[bold]{len(hits)}[/bold] result(s) for "
        f"[cyan]{args.query!r}[/cyan]"
        f"{f' (type={args.filter_type})' if args.filter_type else ''}"
        f"{f' (audience={args.filter_audience})' if args.filter_audience else ''}\n"
    )
    for i, h in enumerate(hits, 1):
        meta = []
        if h.type:
            meta.append(f"type={h.type}")
        if h.audience:
            meta.append(f"audience={','.join(h.audience)}")
        meta_str = f"  [dim]({'; '.join(meta)})[/dim]" if meta else ""
        console.print(f"[bold]{i}. {h.title}[/bold]{meta_str}")
        console.print(f"   [dim]{h.source_url}[/dim]")
        console.print(f"   {_clean_snippet(h.snippet)}\n")
    return 0


def _clean_snippet(s: str) -> str:
    """Render FTS5 «match» markers as rich [yellow]..[/yellow]."""
    return s.replace("«", "[yellow]").replace("»", "[/yellow]")


# ── classify ─────────────────────────────────────────────────────────────────


async def _run_classify(settings: Settings, args) -> int:  # noqa: ANN001
    if not settings.has_anthropic_key():
        console.print(
            "[red]ANTHROPIC_API_KEY not set.[/red]\n"
            "Get a key at https://console.anthropic.com and add to .env:\n"
            "  [cyan]ANTHROPIC_API_KEY=sk-ant-...[/cyan]"
        )
        return 1
    if not settings.index_db_path.exists():
        console.print("[red]No index found.[/red] Run [bold]su-kb index[/bold] first.")
        return 1

    # Lazy import — anthropic SDK is heavy, defer until needed
    from su_kb_mcp.classifier import Classifier, estimate_cost_usd

    classifier = Classifier(settings)
    try:
        report = await classifier.classify_all_pending(force=args.force)
    except KeyboardInterrupt:
        console.print("[yellow]Classification interrupted[/yellow]")
        return 130

    cost = estimate_cost_usd(report.total_input_tokens, report.total_output_tokens)
    console.print(
        f"[green]Classification complete:[/green] "
        f"classified={report.classified} "
        f"low-confidence={report.low_confidence} "
        f"failed={report.failed}\n"
        f"[dim]Tokens: in={report.total_input_tokens} out={report.total_output_tokens} "
        f"~${cost:.4f}[/dim]"
    )
    if report.failures:
        console.print(f"[yellow]{len(report.failures)} failures[/yellow]")
        for f in report.failures[:10]:
            console.print(f"  • {f}")

    return 0 if report.failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
