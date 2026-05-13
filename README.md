# SU KB MCP

Syracuse University Confluence knowledge-base sync + MCP server.

**Status:** Phase 1 (Week 1) — core HTTP client + CLI sync.

For project context, see:
- `docs/build-plan.md` — overall plan and timeline
- `docs/team-alignment.md` — service-level proposal for ITS
- `docs/phase-a-prototype.md` — what was built in the prototype this replaces
- `docs/TOKEN_ROTATION.md` — how to rotate the Atlassian API token

## What this is

A Python service that:

1. **Syncs Confluence pages** from `answers.atlassian.syr.edu` to local Markdown files.
2. (Coming in Phase 2) **Classifies and indexes** them for search.
3. (Coming in Phase 3) **Exposes them via MCP** so Claude can search and cite SU documentation.

Phase 1 is just the sync layer, runnable as a CLI.

## Prerequisites

- Python 3.12+
- [uv](https://github.com/astral-sh/uv) for dependency management
- An Atlassian API token from <https://id.atlassian.com/manage-profile/security/api-tokens>
- Read access in Confluence to the spaces you intend to sync

## Setup

```bash
# Clone (or copy) this repo, then:
cd su-kb-mcp

# Install dependencies
uv sync

# Copy the env template and fill in real values
cp .env.example .env
# Then open .env in your editor and set CONFLUENCE_API_TOKEN at minimum

# Verify the install
uv run su-kb --help
```

## Running a sync

```bash
# Sync configured spaces to ./output/
uv run su-kb sync

# Sync only specific page IDs
uv run su-kb sync --page 488210484

# Dry-run (list what would be synced, write nothing)
uv run su-kb sync --dry-run

# Verbose logging
LOG_LEVEL=DEBUG uv run su-kb sync
```

## Output shape

```
output/
└── <Space Name>/
    └── <ancestor path mirroring Confluence's tree>/
        └── <Page Title>.md
```

Each `.md` file has YAML frontmatter:

```yaml
---
type: source/confluence
page_id: "488210484"
title: "Claude - Frequently Asked Questions"
space: ITSAI
version: 17
version_when: 2026-05-10T19:22:11Z
last_synced: 2026-05-12T14:00:00Z
source_url: https://answers.atlassian.syr.edu/wiki/spaces/ITSAI/pages/488210484
ancestors:
  - "[[ITSAI Home]]"
  - "[[Claude]]"
labels:
  - claude
  - faq
---

# Page content here in Markdown…
```

## Development

```bash
# Run tests
uv run pytest

# Format + lint
uv run ruff format .
uv run ruff check . --fix

# Run a single test file with verbose output
uv run pytest tests/test_client.py -v
```

## Project layout

```
su-kb-mcp/
├── pyproject.toml
├── README.md
├── .env.example
├── .gitignore
├── docs/                       # Project docs (build plan, team alignment, etc.)
├── src/su_kb_mcp/
│   ├── __init__.py
│   ├── config.py               # Pydantic settings loaded from .env
│   ├── client.py               # httpx + Basic auth + retry against Confluence Cloud
│   ├── converter.py            # storage XHTML → Obsidian Markdown
│   ├── walker.py               # tree traversal: discover all pages in a space/subtree
│   ├── writer.py               # Markdown + frontmatter file writer with safe paths
│   ├── sync_engine.py          # orchestrates client + walker + converter + writer
│   ├── logging_setup.py        # stderr-only, token-redacting logger
│   └── cli.py                  # the `su-kb` command-line entry point
└── tests/
    ├── conftest.py
    ├── test_client.py
    ├── test_converter.py
    └── test_walker.py
```

## Out of scope for Phase 1

- Search (Phase 2)
- LLM-driven classification (Phase 2)
- MCP server transport (Phase 3)
- Service-account auth (Phase 4)
- VM hosting (Phase 4)
- Pilot user management (Phase 5)

If you find yourself wanting one of these, check the build plan to confirm it's a future phase, not something missed.

## Author

Shahaan Khan, ITS Data & AI Intern — Summer 2026
