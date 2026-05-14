# SU KB MCP — Operational Guide

This document is the operator's manual for the SU Confluence knowledge-base MCP server. It's written for someone who didn't build the system but needs to run it, debug it, or hand it off.

For service design and rationale, see `docs/team-alignment-v2.md`.
For the build plan and phase history, see `docs/build-plan-v2.md`.
For connecting Claude clients, see `docs/MCP_CONNECTION.md`.

---

## What this service does

Three things, in sequence:

1. **Sync** — pulls Confluence pages from Syracuse's tenant (`answers.atlassian.syr.edu`) as Markdown files with YAML frontmatter
2. **Index + classify** — builds a SQLite FTS5 search index over the Markdown corpus and enriches each page with LLM-derived metadata (type, audience, tools, tags)
3. **Serve** — exposes the index to Claude clients via an MCP server with three tools (`search_kb`, `get_page`, `status`)

The system is read-only against Confluence. Authors keep working in Confluence; the service consumes their work, never modifies it.

---

## Prerequisites

| Requirement | Why |
|---|---|
| Python 3.12+ | Type hints rely on 3.12 syntax |
| [uv](https://github.com/astral-sh/uv) | Project and dependency management |
| Git | Source control |
| Atlassian API token | Confluence auth (see `docs/TOKEN_ROTATION.md`) |
| Anthropic API key (optional) | LLM classification |
| Network access to `api.atlassian.com` | Confluence Cloud gateway |

PowerShell on Windows is the primary tested shell. Bash on Linux should work identically but is less tested.

---

## First-time setup

```powershell
# Clone the repo
git clone <repo-url> su-kb-mcp
cd su-kb-mcp

# Install dependencies (production set only)
uv sync

# Or install with dev tools (pytest, ruff, respx)
uv sync --extra dev

# Copy the env template and fill in real values
Copy-Item .env.example .env
notepad .env

# At minimum, you need to set:
#   CONFLUENCE_API_TOKEN  — your Atlassian API token
# Other settings have working defaults.

# Verify the install
uv run su-kb --help

# Verify auth against Confluence
uv run su-kb status
```

The `status` output should show `confluence_auth_ok: true`. If it doesn't, double-check the token and email in `.env`.

---

## The five commands you'll use

### 1. `su-kb sync` — pull Confluence to Markdown

```powershell
# Full sync of configured spaces (default: ITSAI)
uv run su-kb sync

# Dry-run (logs what would happen, writes nothing)
uv run su-kb sync --dry-run

# Sync a single page by ID
uv run su-kb sync --page 488210484
```

Output goes to `./output/<space>/<ancestor path>/<title>.md`. Pages listed in `CONFLUENCE_SKIP_PAGE_IDS` are excluded.

A successful sync prints something like:

```
Sync complete: wrote=31 skipped=3 failed=0 in 5.8s
```

### 2. `su-kb index` — build the search index

```powershell
uv run su-kb index
```

Reads everything under `./output/` and (re)builds the FTS5 index at `.su-kb/index.db`. Idempotent — re-running is cheap. Pages deleted from Confluence are purged from the index on next run.

### 3. `su-kb classify` — enrich with LLM metadata

```powershell
# Classify any pages not yet classified (or whose version has changed)
uv run su-kb classify

# Force re-classification of every page (rarely needed)
uv run su-kb classify --force
```

Requires `ANTHROPIC_API_KEY` in `.env`. Each page costs roughly $0.002 to classify with Claude Haiku 4.5. Re-runs cost $0 if no pages have changed since last classification.

### 4. `su-kb search` — query the index from the command line

```powershell
uv run su-kb search "claude code setup"
uv run su-kb search "FERPA" --type policy --limit 3
uv run su-kb search "install" --audience student --json
```

Useful for verifying the index works and for debugging poor MCP results.

### 5. `su-kb-mcp-server` — run the MCP server

```powershell
# Local stdio mode (default — no auth)
uv run su-kb-mcp-server

# Pilot mode (configured via .env settings)
$env:MCP_TRANSPORT="http"
$env:MCP_AUTH_MODE="jwt"
uv run su-kb-mcp-server
```

The stdio server is started automatically by Claude clients (Claude Desktop, Claude Code) when they're registered with `claude mcp add`. You shouldn't usually need to start it manually.

---

## Routine operations

### Daily / scheduled sync

For pilot, set up a Windows Task Scheduler entry (or systemd timer on Linux) running this every 6 hours:

```powershell
cd C:\path\to\su-kb-mcp
uv run su-kb sync
uv run su-kb index
uv run su-kb classify
```

Sync is incremental — only changed pages re-sync. Index purges deleted pages. Classify only touches pages whose version has changed.

Typical full cycle: 10-30 seconds and a few cents per day.

### Adding pages to the skip list

When test pages or broken pages appear and shouldn't reach the index:

1. Find the page ID in Confluence (right side of the page URL, e.g. `488210484`)
2. Add it to `CONFLUENCE_SKIP_PAGE_IDS` in `.env` (comma-separated, no spaces)
3. Run `uv run su-kb sync` — the page is now excluded
4. Run `uv run su-kb index` — the skipped page is purged from the search index too

### Rotating the Atlassian API token

See `docs/TOKEN_ROTATION.md`. Short version: generate a new token at `id.atlassian.com/manage-profile/security/api-tokens`, replace the value in `.env`, run `uv run su-kb status` to verify, revoke the old token.

### Rotating the Anthropic API key

Same idea: generate at `console.anthropic.com/settings/keys`, replace `ANTHROPIC_API_KEY` in `.env`, run `uv run su-kb status` to verify. The key only affects `classify`; sync and search work without it.

### Checking service health

```powershell
uv run su-kb status
```

Reports:
- Configuration values (base URL, email, output paths)
- Confluence auth (`true` / `false`)
- Index page counts (total, classified, unclassified)
- DB size

### Running the search-quality eval

```powershell
uv run su-kb eval
```

Runs the 42-query golden set against the current index. Quality bar: hit@3 ≥ 0.85, per-category breakdown shows where the weak spots are.

To gate a code change on quality:

```powershell
uv run su-kb eval --fail-below 0.85
# Exits with code 1 if overall hit@3 drops below the threshold
```

---

## Troubleshooting

### `Configuration error: ...`

`.env` is missing a required field or has a malformed value. The error message names the field. Most common: `CONFLUENCE_API_TOKEN` empty, or `CONFLUENCE_BASE_URL` has a trailing slash.

### `auth_ok: false (401 on ...)`

The Atlassian API token is wrong, expired, or doesn't match the email. Generate a new token, update `.env`, run `status` again.

### `sqlite3.DatabaseError: database disk image is malformed`

The SQLite index got corrupted (rare, usually from a crash mid-write). Fix:

```powershell
Remove-Item -Recurse -Force .\.su-kb\
uv run su-kb index
uv run su-kb classify
```

The index rebuilds from the Markdown corpus in under 10 seconds. Classifications are cached by version, so `classify` will re-classify all pages once and then cache.

### Claude Code doesn't see the MCP tools

```powershell
# Verify the server is registered
claude mcp list

# If `su-kb` isn't in the list, re-register:
claude mcp add su-kb --scope user -- uv run --directory "<path-to-repo>" su-kb-mcp-server

# Start a fresh Claude Code session (existing sessions don't pick up new MCPs)
```

If the server is registered but tools still don't appear, check Claude Code's MCP log for startup errors.

### `su-kb-mcp-server` crashes immediately

Run it directly to see the error:

```powershell
uv run su-kb-mcp-server
```

Most common causes:
- `Configuration error` — `.env` missing required fields
- `ModuleNotFoundError: fastmcp` — `uv sync` hasn't been run
- `Refusing to start with inconsistent MCP auth config` — `.env` has incompatible auth/transport settings (e.g. HTTP without JWT). Read the printed error.

### Sync warnings about unhandled macros

Lines like `483525103:unhandled-macro:iframe` mean the page uses a Confluence macro the converter doesn't know. The page still syncs; the macro is just dropped. Currently `iframe` and `view-file` are deferred. To add support, edit `src/su_kb_mcp/converter.py`.

---

## File layout

```
su-kb-mcp/
├── pyproject.toml                  # Project metadata, dependencies, entry points
├── .env                            # Local config (gitignored)
├── .env.example                    # Template for .env
├── .gitignore
├── README.md                       # Quick-start instructions
├── docs/
│   ├── OPERATIONS.md               # This document
│   ├── MCP_CONNECTION.md           # How to connect Claude clients
│   ├── TOKEN_ROTATION.md           # Atlassian API token rotation
│   ├── team-alignment-v2.md        # Service proposal for leadership
│   ├── phase-a-prototype-v2.md     # Original prototype history
│   └── build-plan-v2.md            # Phased implementation plan
├── src/su_kb_mcp/
│   ├── __init__.py
│   ├── auth.py                     # JWT user context + audience policy
│   ├── classifier.py               # LLM classification via Anthropic
│   ├── cli.py                      # `su-kb` CLI (sync/index/search/etc)
│   ├── client.py                   # Async httpx wrapper for Confluence
│   ├── config.py                   # Pydantic Settings from .env
│   ├── converter.py                # Confluence storage XHTML → Markdown
│   ├── eval.py                     # Golden-set scoring framework
│   ├── index.py                    # SQLite FTS5 index + classification I/O
│   ├── logging_setup.py            # stderr-only logger with token redaction
│   ├── mcp_server.py               # FastMCP server (search_kb, get_page, status)
│   ├── sync_engine.py              # Orchestrates client + walker + converter + writer
│   ├── walker.py                   # Confluence page-tree discovery
│   └── writer.py                   # Atomic Markdown file writer
├── tests/                          # 60+ pytest tests
│   ├── test_auth.py                # Audience policy + JWT context
│   ├── test_client.py              # Confluence client with respx mocks
│   ├── test_converter.py           # XHTML → Markdown conversion
│   ├── test_eval.py                # Eval scoring math
│   ├── test_index.py               # FTS5 indexing and search
│   ├── test_mcp_server.py          # MCP tool implementations
│   └── test_writer.py              # Atomic writes and path-traversal
├── eval/
│   └── golden_queries.json         # 42-query eval set
├── output/                         # Synced Markdown (gitignored)
└── .su-kb/                         # Index database (gitignored)
    └── index.db
```

---

## What runs in each mode

| Mode | Transport | Auth | Use case |
|---|---|---|---|
| Local dev (default) | stdio | off | Your machine, your Claude client |
| Local dev with auth | stdio or HTTP | jwt | Verifying the auth path |
| Pilot (Phase 4 target) | HTTP | jwt | SU VM, remote Claude clients with SU SSO |

The same server code handles all three modes. Mode is selected by environment variables (`MCP_TRANSPORT`, `MCP_AUTH_MODE`). See `.env.example` for the full set.

The server refuses to start in unsafe combinations (e.g., HTTP without auth). Error messages are explicit about what's wrong.

---

## What's deliberately not here

For pilot scope, the following are explicitly out of scope:

- **Wider content scope.** Currently only ITSAI space; expanding to other SU Confluence spaces is a Phase C decision after pilot.
- **Vector embeddings.** FTS5 with BM25 is sufficient at this scale (>85% hit@3 on the eval). If paraphrase queries become a problem at scale, sqlite-vec + RRF is the documented next step.
- **Web UI / admin dashboard.** Claude is the UI. The CLI is the operator interface.
- **High availability.** Single server; if it crashes a sync is delayed by a few hours. Acceptable for pilot.
- **Per-user analytics dashboard.** Logs go to wherever Aaron Starr's Fabric pipeline expects; querying analytics is his pipeline's job, not ours.

---

## Handoff checklist

If you're the next operator taking this over:

- [ ] Clone the repo
- [ ] Generate a new Atlassian API token under your own account, put it in `.env`
- [ ] Generate a new Anthropic API key under your own account (or the team's), put it in `.env`
- [ ] Run `uv sync --extra dev` and `uv run pytest` — all tests should pass
- [ ] Run `uv run su-kb status` — should show `confluence_auth_ok: true`
- [ ] Run `uv run su-kb sync && uv run su-kb index && uv run su-kb classify` — should match expected page counts
- [ ] Run `uv run su-kb eval` — should be ≥85% hit@3
- [ ] Register the MCP server with your Claude client (`claude mcp add ...`)
- [ ] Test a real query in Claude — confirm it calls the tools and cites sources
- [ ] Revoke the previous operator's API tokens
- [ ] Update this README with your contact info or note that you're the operator

---

## Contact and continuity

Original author: Shahaan Khan (szkhan@syr.edu), summer 2026 intern.
Co-research: Julian Hernandez, summer 2026 intern.

After Aug 2026, named ITS owner: _________ (to be filled in before handoff).
