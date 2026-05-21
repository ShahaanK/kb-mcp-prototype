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

    # ── metadata-recon (Phase M13) ───────────────────────────────────────────
    recon_p = sub.add_parser(
        "metadata-recon",
        help=(
            "Dump full Confluence metadata for recon (M13). "
            "Internal-only output — see docs/internal/README.md."
        ),
    )
    recon_group = recon_p.add_mutually_exclusive_group(required=True)
    recon_group.add_argument(
        "--page-id",
        dest="recon_page_id",
        help="Dump metadata for a single page by ID (M13.T3).",
    )
    recon_group.add_argument(
        "--space",
        dest="recon_space",
        help="Dump metadata for every page in a space (M13.T4 — lands next).",
    )
    recon_p.add_argument(
        "--output-dir",
        dest="recon_output_dir",
        default="docs/internal/recon",
        help="Directory for raw JSON dumps (default: docs/internal/recon).",
    )
    recon_p.add_argument(
        "--force",
        action="store_true",
        help="Refetch every page even if its cached JSON is up to date.",
    )

    # ── status / version ─────────────────────────────────────────────────────
    sub.add_parser("status", help="Verify configuration, auth, and index health.")
    sub.add_parser("version", help="Print version and exit.")

    # ── eval (Phase 4) ───────────────────────────────────────────────────────
    eval_p = sub.add_parser(
        "eval",
        help="Run the golden query set against the search index and score it.",
    )
    eval_p.add_argument(
        "--queries", type=Path,
        default=Path("eval/golden_queries.json"),
        help="Path to the golden-set JSON file. Default: eval/golden_queries.json",
    )
    eval_p.add_argument(
        "--json", action="store_true",
        help="Emit the full report as JSON instead of a table.",
    )
    eval_p.add_argument(
        "--fail-below", type=float, default=None,
        help="Exit with code 1 if overall hit@3 falls below this threshold. "
             "Useful for CI guards (e.g., --fail-below 0.85).",
    )

    # ── mint-jwt (Phase 4 — dev only) ────────────────────────────────────────
    mint_p = sub.add_parser(
        "mint-jwt",
        help="Mint a dev JWT for local MCP auth testing. Dev use only.",
    )
    mint_p.add_argument("--netid", default="szkhan",
        help="NetID to put in the `sub` claim. Default: szkhan.")
    mint_p.add_argument(
        "--role",
        choices=["student", "staff", "internal-its"],
        default="student",
        help="Role tier for the user. Determines which groups are stamped in. "
             "Default: student.",
    )
    mint_p.add_argument("--ttl-minutes", type=int, default=60,
        help="Token lifetime in minutes. Default: 60.")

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
    if args.command == "metadata-recon":
        return asyncio.run(_run_metadata_recon(settings, args))
    if args.command == "mint-jwt":
        return _run_mint_jwt(settings, args)
    if args.command == "eval":
        return _run_eval(settings, args)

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


# ── mint-jwt (dev only) ──────────────────────────────────────────────────────


def _run_mint_jwt(settings: Settings, args) -> int:  # noqa: ANN001
    """Mint a development JWT for local MCP auth testing.

    This produces an HS256-signed token. Production uses RS256 + JWKS via
    FastMCP's JWTVerifier; this is only for local development against a
    matching dev verifier config.

    Required settings: MCP_DEV_JWT_SECRET, MCP_JWT_ISSUER, MCP_JWT_AUDIENCE.
    """
    if not settings.mcp_dev_jwt_secret:
        console.print(
            "[red]MCP_DEV_JWT_SECRET not set.[/red] Add a strong random value "
            "to .env for local-only auth testing."
        )
        return 1
    if not settings.mcp_jwt_issuer or not settings.mcp_jwt_audience:
        console.print(
            "[red]MCP_JWT_ISSUER and MCP_JWT_AUDIENCE must both be set[/red] "
            "to mint a dev JWT (the verifier checks them)."
        )
        return 1

    try:
        import jwt
    except ImportError:
        console.print(
            "[red]PyJWT not installed.[/red] Run `uv sync` to install."
        )
        return 1

    from datetime import UTC, datetime, timedelta

    now = datetime.now(UTC)
    groups: list[str] = []
    if args.role == "staff":
        groups = list(settings.mcp_staff_groups)
        if not groups:
            console.print(
                "[yellow]No MCP_STAFF_GROUPS configured — minted token will "
                "only grant student-tier access.[/yellow]"
            )
    elif args.role == "internal-its":
        groups = list(settings.mcp_internal_its_groups)
        if not groups:
            console.print(
                "[yellow]No MCP_INTERNAL_ITS_GROUPS configured — minted token "
                "will only grant student-tier access.[/yellow]"
            )

    payload = {
        "sub": args.netid,
        "iss": settings.mcp_jwt_issuer,
        "aud": settings.mcp_jwt_audience,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=args.ttl_minutes)).timestamp()),
        settings.mcp_roles_claim: groups,
    }
    token = jwt.encode(
        payload,
        settings.mcp_dev_jwt_secret.get_secret_value(),
        algorithm="HS256",
    )
    console.print(f"[green]Dev JWT (TTL {args.ttl_minutes}min, role={args.role}):[/green]")
    console.print(token)
    console.print()
    console.print(
        "[dim]Use with curl:[/dim]\n"
        f"  curl -H 'Authorization: Bearer {token[:40]}...' "
        f"http://{settings.mcp_http_host}:{settings.mcp_http_port}/..."
    )
    return 0


# ── eval ─────────────────────────────────────────────────────────────────────


def _run_eval(settings: Settings, args) -> int:  # noqa: ANN001
    """Run the golden query set and print scores."""
    if not settings.index_db_path.exists():
        console.print("[red]No index found.[/red] Run [bold]su-kb index[/bold] first.")
        return 1

    queries_path: Path = args.queries
    if not queries_path.exists():
        console.print(f"[red]Queries file not found:[/red] {queries_path}")
        console.print(
            "Pass --queries to point at a JSON file, or create "
            "eval/golden_queries.json with the seed query set."
        )
        return 1

    from su_kb_mcp.eval import load_queries_from_json, run_eval

    queries = load_queries_from_json(queries_path)
    store = IndexStore(settings.index_db_path)
    report = run_eval(queries, store, k=10)

    if args.json:
        console.print(report.to_json())
    else:
        _render_eval_table(report)

    if args.fail_below is not None and report.hit_at_3_pct < args.fail_below:
        console.print(
            f"[red]FAIL: hit@3 {report.hit_at_3_pct:.2%} "
            f"< threshold {args.fail_below:.2%}[/red]"
        )
        return 1
    return 0


def _render_eval_table(report) -> None:  # noqa: ANN001
    """Pretty-print eval results to the terminal."""
    summary = Table(title="Eval — summary", show_header=False)
    summary.add_column("metric", style="cyan")
    summary.add_column("value")
    summary.add_row("queries", str(report.total))
    summary.add_row(
        "hit@3",
        f"{report.hit_at_3_pct:.1%} ({report.hits_at_3}/{report.total})",
    )
    summary.add_row("MRR@10", f"{report.mrr_at_10:.3f}")
    console.print(summary)

    cat_table = Table(title="Eval — by category")
    cat_table.add_column("category", style="cyan")
    cat_table.add_column("queries", justify="right")
    cat_table.add_column("hit@3 / no-results", justify="right")
    cat_table.add_column("MRR@10", justify="right")
    for cat in sorted(report.by_category):
        scores = report.by_category[cat]
        if cat == "negative":
            cat_table.add_row(
                cat,
                str(int(scores["total"])),
                f"{scores['no_results_rate']:.1%}",
                "—",
            )
        else:
            cat_table.add_row(
                cat,
                str(int(scores["total"])),
                f"{scores['hit_at_3']:.1%}",
                f"{scores['mrr_at_10']:.3f}",
            )
    console.print(cat_table)

    if report.failures:
        console.print(f"\n[yellow]Failures ({len(report.failures)}):[/yellow]")
        for r in report.failures[:20]:
            expected = sorted(r.query.expected_page_ids) or "[nothing expected]"
            console.print(
                f"  [red]✗[/red] [{r.query.category}] {r.query.query!r}"
            )
            console.print(
                f"      expected: {expected}; "
                f"got top 5: {r.returned_page_ids[:5]}"
            )
            if r.query.note:
                console.print(f"      [dim]note: {r.query.note}[/dim]")
        if len(report.failures) > 20:
            console.print(f"  … and {len(report.failures) - 20} more")


# ── metadata-recon ───────────────────────────────────────────────────────────


async def _run_metadata_recon(settings: Settings, args) -> int:  # noqa: ANN001
    """M13.T4: dump full Confluence metadata.

    --page-id: dump one page's metadata (T3 path).
    --space:   walk every page in the space, dump each, aggregate distributions (T4).
    """
    import json as _json

    from su_kb_mcp.recon import (
        ALL_EXPANSIONS_V1,
        aggregate_distributions,
        dump_page_metadata,
        walk_corpus_metadata,
    )

    output_dir = Path(args.recon_output_dir).resolve()

    async with ConfluenceClient(settings) as client:
        try:
            ok = await client.verify_auth()
        except ConfluenceAuthError as e:
            console.print(f"[red]Auth failed:[/red] {e}")
            return 1
        if not ok:
            console.print("[red]Auth not OK — fix .env before running recon[/red]")
            return 1

        if args.recon_page_id is not None:
            output_dir.mkdir(parents=True, exist_ok=True)
            try:
                result = await dump_page_metadata(
                    client=client,
                    page_id=args.recon_page_id,
                    output_dir=output_dir,
                )
            except Exception as e:  # noqa: BLE001
                console.print(
                    f"[red]Recon failed for page {args.recon_page_id}:[/red] {e}"
                )
                return 1
            console.print(f"[green]Recon complete[/green] for {result.title!r}")
            console.print(f"  raw JSON: [cyan]{result.raw_path}[/cyan]")
            console.print(
                f"  populated expansions: "
                f"[bold]{len(result.populated_expansions)}[/bold] / "
                f"{result.total_requested}"
            )
            if result.empty_expansions:
                preview = ", ".join(result.empty_expansions[:8])
                more = (
                    f" ... (+{len(result.empty_expansions) - 8} more)"
                    if len(result.empty_expansions) > 8
                    else ""
                )
                console.print(f"  [dim]empty expansions: {preview}{more}[/dim]")
            return 0

        if args.recon_space is not None:
            console.print(
                f"Walking space [bold]{args.recon_space}[/bold] into {output_dir} "
                f"(force={args.force})"
            )
            walk_result = await walk_corpus_metadata(
                client,
                args.recon_space,
                output_dir,
                force_refresh=args.force,
            )
            fetched = len(walk_result["fetched"])
            skipped = len(walk_result["skipped"])
            n_errors = len(walk_result["errors"])
            console.print(
                f"  fetched: [green]{fetched}[/green]   "
                f"skipped (up to date): [yellow]{skipped}[/yellow]   "
                f"errors: [red]{n_errors}[/red]"
            )
            if n_errors:
                for err in walk_result["errors"][:10]:
                    console.print(
                        f"    [red]x[/red] {err.get('page_id', '?')} "
                        f"{err.get('title', '')}: {err.get('error', '')}"
                    )
                if n_errors > 10:
                    console.print(f"    ... and {n_errors - 10} more")

            distributions = aggregate_distributions(output_dir)
            dist_path = output_dir / "distributions.json"
            dist_path.write_text(
                _json.dumps(distributions, indent=2, sort_keys=False),
                encoding="utf-8",
            )
            console.print(f"[green]Wrote[/green] {dist_path}")

            page_count = distributions["page_count"]
            console.print(f"\n[bold]Presence rates across {page_count} pages[/bold]")
            pres_table = Table(show_header=True, header_style="bold")
            pres_table.add_column("Expansion", overflow="fold")
            pres_table.add_column("Populated", justify="right")
            pres_table.add_column("%", justify="right")
            for exp in ALL_EXPANSIONS_V1:
                rate = distributions["presence_rates"][exp]
                pres_table.add_row(exp, str(rate["count"]), f"{rate['percentage']}%")
            console.print(pres_table)

            label_counts = distributions["value_samples"].get("metadata.labels", {})
            if label_counts:
                console.print("\n[bold]Distinct labels observed[/bold]")
                label_table = Table(show_header=True, header_style="bold")
                label_table.add_column("Label")
                label_table.add_column("Pages", justify="right")
                for name, count in sorted(
                    label_counts.items(), key=lambda kv: (-kv[1], kv[0])
                ):
                    label_table.add_row(name, str(count))
                console.print(label_table)
            else:
                console.print(
                    "\n[yellow]No labels found on any page in this corpus.[/yellow]"
                )
            return 0 if n_errors == 0 else 1

    console.print("[red]Pass --page-id or --space.[/red]")
    return 2


if __name__ == "__main__":
    sys.exit(main())
