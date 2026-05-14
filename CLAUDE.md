# CLAUDE.md

This file orients Claude Code (or any new contributor) to the SU KB MCP project. Read this first when starting a new session.

## What this project is

A read-only knowledge-base service that lets Syracuse University's Enterprise Claude users ask natural-language questions and get answers grounded in SU's existing Confluence documentation. It's a Model Context Protocol (MCP) server that any SU Claude client (Claude Desktop, Claude Code, Claude web) connects to. The service syncs SU's ITSAI Confluence space to local Markdown, indexes it with SQLite FTS5 plus LLM-derived classification, and exposes three tools: `search_kb`, `get_page`, and `status`.

Engineering is largely complete. Phases 1–4 of the original build plan are done. Pilot deployment is blocked on five external decisions (see `admin/WORKPLAN.md` decision gates).

## People

- **Shahaan Khan** (szkhan@syr.edu) — primary author, ITS Data & AI summer intern 2026
- **Julian Hernandez** — co-research; produced the Phase B research synthesis whose findings (F1–F7) shaped the v2 plans
- **Aaron Starr** — runs SU's existing Claude governance pipelines in Microsoft Fabric; alignment target for our logs
- **Named ITS owner (post-August 2026)** — TBD, decision-gate G5

## File layout

```
su-kb-mcp/
├── CLAUDE.md                       # This file
├── README.md                       # User-facing quick-start
├── pyproject.toml                  # Project metadata, deps, entry points
├── .env                            # Local config (gitignored)
├── .env.example                    # Template
├── admin/
│   ├── VISION.md                   # What we're building and why
│   ├── WORKPLAN.md                 # Milestones, task status, changelog
│   └── WORKLOG.md                  # Dated work session entries
├── docs/
│   ├── OPERATIONS.md               # Operator manual (setup, daily ops, troubleshooting)
│   ├── MCP_CONNECTION.md           # How to connect Claude clients
│   ├── TOKEN_ROTATION.md           # Atlassian API token rotation procedure
│   ├── team-alignment-v2.md        # Leadership-facing service proposal
│   ├── phase-a-prototype-v2.md     # Original prototype history + lessons
│   ├── build-plan-v2.md            # Phased implementation plan
│   ├── MIGRATION_gateway_url.md    # Notes on the Confluence URL switch
│   └── reply-to-julian.md          # Draft reply to research synthesis
├── src/su_kb_mcp/
│   ├── auth.py                     # JWT user context + audience policy
│   ├── classifier.py               # LLM classification via Anthropic
│   ├── cli.py                      # `su-kb` CLI (sync/index/search/eval/mint-jwt)
│   ├── client.py                   # Async httpx wrapper for Confluence
│   ├── config.py                   # Pydantic Settings from .env
│   ├── converter.py                # Confluence storage XHTML → Markdown
│   ├── eval.py                     # Golden-set scoring framework
│   ├── index.py                    # SQLite FTS5 + classification I/O
│   ├── logging_setup.py            # stderr logger with token redaction
│   ├── mcp_server.py               # FastMCP server (search_kb, get_page, status)
│   ├── sync_engine.py              # Orchestrates sync end-to-end
│   ├── walker.py                   # Confluence page-tree discovery
│   └── writer.py                   # Atomic Markdown file writer
├── tests/                          # 60+ pytest tests
├── eval/
│   └── golden_queries.json         # 42-query eval set (10/10/10/12 by category)
├── output/                         # Synced Markdown (gitignored)
└── .su-kb/                         # Index database (gitignored)
```

## How to navigate this codebase

- **Want to know what to do next?** Read `admin/WORKPLAN.md`. The "In Progress" and "Blocked" items there are the active work.
- **Want to know why a decision was made?** Read `admin/WORKLOG.md` for dated narratives.
- **Want to operate the running service?** Read `docs/OPERATIONS.md`.
- **Want to connect a Claude client?** Read `docs/MCP_CONNECTION.md`.
- **Want to make a change to the auth or audience logic?** Start with `src/su_kb_mcp/auth.py` and `tests/test_auth.py`. The audience policy is security-critical; tests are the spec.
- **Want to add a new MCP tool?** Pattern is in `src/su_kb_mcp/mcp_server.py`. Each tool is an `@mcp.tool()` async function; add to the file, add tests in `tests/test_mcp_server.py`.
- **Want to add a new CLI subcommand?** Pattern is in `src/su_kb_mcp/cli.py`. Add a subparser block, a dispatch line, and a `_run_xxx` implementation function.

## Quick-start commands

```powershell
# First time setup
uv sync --extra dev
Copy-Item .env.example .env
notepad .env   # fill in CONFLUENCE_API_TOKEN at minimum

# Verify
uv run su-kb status

# Daily operations
uv run su-kb sync      # Pull Confluence to Markdown
uv run su-kb index     # Build FTS5 index
uv run su-kb classify  # LLM-classify changed pages
uv run su-kb search "claude code"
uv run su-kb eval      # Run the 42-query quality eval

# MCP server (usually started by Claude clients automatically)
uv run su-kb-mcp-server
```

## Key empirical numbers (as of 2026-05-13)

- 34 pages synced from ITSAI; 0 sync failures
- 34 pages classified; total cost $0.07
- 60+ tests passing
- Eval: 85.7% hit@3, 0.773 MRR@10 across 42 golden queries
- Engineering velocity: 4 phases delivered in ~2 weeks

## What this project deliberately is NOT

To prevent scope creep, these are explicitly out of scope until Phase C:

- Wider Confluence spaces beyond ITSAI
- A web UI or admin dashboard (Claude is the UI)
- Vector embeddings (FTS5 with BM25 is sufficient at current scale; sqlite-vec is the documented escape hatch if paraphrase queries underperform with real users)
- Markdown-first authoring workflow for ITS staff (authors stay in Confluence)
- High availability / failover (single VM is fine for pilot)
- Org-level Claude connector positioning (Phase C decision, gated on SOC 2 review)

## Working preferences for this project

Documented in earlier session memory; restated here for cross-session continuity:

1. Plan before executing on complex tasks
2. Interview-style — minimal spec, Claude asks clarifying questions first
3. Challenge outputs ("prove it works," "scrap and do the elegant version")
4. Include scope and format in opening prompts
5. Fresh conversations for fresh tasks
6. Iterate, not one-shot
7. Phase-gated work with checkpoints for large tasks
8. Scannable formatting, tables over prose where appropriate
9. Honest accounting; explicit "what's deliberately not here" callouts
10. No em-dashes
