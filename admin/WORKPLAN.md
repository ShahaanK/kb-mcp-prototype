# WORKPLAN.md

## Legend

- `[✅]` Complete
- `[⏳]` In progress
- `[🚫]` Blocked (external dependency)
- `[❌]` Abandoned
- `[ ]` Not started
- `🆕` Added during execution (not in original plan)
- `🔄` Pivoted from earlier scope

## Active Plan

### Milestone 1: Phase A Prototype (Personal Vault)
- [✅] M1.T1 — Acquire Atlassian API token for `answers.atlassian.syr.edu` (Shahaan)
- [✅] M1.T2 — Verify auth against SU's Confluence Cloud tenant (Shahaan)
- [✅] M1.T3 — Diagnose custom-domain-Cloud detection failure in off-the-shelf tool (Shahaan)
- [✅] M1.T4 — Implement URL rewrite to api.atlassian.com gateway (Shahaan)
- [✅] M1.T5 — Manually extract 28 ITSAI page URLs via browser script (Shahaan)
- [✅] M1.T6 — Export pages to Obsidian-flavored Markdown with frontmatter (Shahaan)
- [✅] M1.T7 — Set up CLAUDE.md schema in the Obsidian vault (Shahaan)
- [✅] M1.T8 — Verify Claude Code answers SU-specific questions against the vault (Shahaan)
- [❌] M1.T9 — Production-deploy the Obsidian vault for community use (Team) — abandoned, see V2.0

### Milestone 2: Phase 1 — Custom Sync Pipeline 🔄
- [✅] M2.T1 — Project skeleton: pyproject.toml, .env.example, .gitignore (Shahaan)
- [✅] M2.T2 — Async httpx Confluence client with Basic auth and retries (Shahaan)
- [✅] M2.T3 — Confluence storage-XHTML to Markdown converter (Shahaan)
- [✅] M2.T4 — Walker via REST API with flat space listing (Shahaan)
- [✅] M2.T5 — Atomic Markdown writer with path-traversal defense (Shahaan)
- [✅] M2.T6 — Sync engine orchestrating client + walker + converter + writer (Shahaan)
- [✅] M2.T7 — `su-kb sync`, `su-kb status` CLI commands (Shahaan)
- [✅] M2.T8 — Parity verification against Phase A export (Shahaan)
- [✅] M2.T9 🆕 — Fix tree-walker missing pages-under-folders; switch to flat listing (Shahaan)

### Milestone 3: Phase 2 — Search and Classification
- [✅] M3.T1 — SQLite FTS5 standalone schema with BM25 weighted ranking (Shahaan)
- [✅] M3.T2 — `su-kb index` CLI; rebuild from disk; idempotent (Shahaan)
- [✅] M3.T3 — Claude Haiku 4.5 classifier via Anthropic tool-use API (Shahaan)
- [✅] M3.T4 — Parallel classification with single batched DB write (Shahaan)
- [✅] M3.T5 — Classification caching by (page_id, version) (Shahaan)
- [✅] M3.T6 — `su-kb search` with `--type` and `--audience` filters (Shahaan)
- [✅] M3.T7 — `su-kb classify` CLI with cost reporting (Shahaan)
- [✅] M3.T8 🆕 — Rewrite from triggered FTS5 to standalone (corrupted on edge case) (Shahaan)

### Milestone 4: Phase 3 — MCP Server
- [✅] M4.T1 — FastMCP 3.x server with stdio transport (Shahaan)
- [✅] M4.T2 — `search_kb` tool with type and audience filters (Shahaan)
- [✅] M4.T3 — `get_page` tool returning full markdown content (Shahaan)
- [✅] M4.T4 — `status` tool for service health checks (Shahaan)
- [✅] M4.T5 — Register MCP server with `claude mcp add` (Shahaan)
- [✅] M4.T6 — End-to-end verification: Claude Code calls tools, cites sources (Shahaan)
- [✅] M4.T7 — Citation guidance in `search_kb` docstring (Shahaan)

### Milestone 5: Julian's Research Synthesis Integration 🆕
- [✅] M5.T1 — Receive and review Phase B Research Synthesis from Julian
- [✅] M5.T2 — Adopt F1: Streamable HTTP transport over SSE (Shahaan)
- [✅] M5.T3 — Adopt F2: JWT auth via SU SSO with FastMCP JWTVerifier (Shahaan)
- [✅] M5.T4 — Adopt F3: api.atlassian.com gateway URL per Atlassian RFC-35 (Shahaan)
- [✅] M5.T5 — Document F4: Haiku cache prefix + Batch API for bulk classify (Shahaan)
- [✅] M5.T6 — Adopt F5: Golden eval set in week 3, not week 9 (Shahaan)
- [✅] M5.T7 — Adopt F6: `fastmcp` standalone, NOT `mcp.server.fastmcp` shim (Shahaan)
- [✅] M5.T8 — Adopt F7: Day-1 observability primitives (planning) (Shahaan)
- [✅] M5.T9 — Produce v2 planning docs (team-alignment, phase-a, build-plan) (Shahaan)
- [✅] M5.T10 — Draft reply to Julian with 2 questions back (Shahaan)
- [✅] M5.T11 — Add MIGRATION_gateway_url.md operational note (Shahaan)

### Milestone 6: Phase 4 — Auth, Transport, and Evaluation
- [✅] M6.T1 — `auth.py` module: JWT user context + effective audience (Shahaan)
- [✅] M6.T2 — Settings for JWKS URL, issuer, audience, role mappings (Shahaan)
- [✅] M6.T3 — Audience hard-filter via JWT-derived role in search_kb (Shahaan)
- [✅] M6.T4 — Audience hard-filter via JWT-derived role in get_page (Shahaan)
- [✅] M6.T5 — Streamable HTTP transport opt-in via MCP_TRANSPORT=http (Shahaan)
- [✅] M6.T6 — Config consistency validation refuses unsafe combos (Shahaan)
- [✅] M6.T7 — `su-kb mint-jwt` CLI for dev-time token inspection (Shahaan)
- [✅] M6.T8 — 16 auth tests; LLM-cannot-widen-access verified (Shahaan)
- [✅] M6.T9 — `eval.py` module: hit@k, MRR@k, per-category scoring (Shahaan)
- [✅] M6.T10 — `su-kb eval` CLI with --fail-below threshold (Shahaan)
- [✅] M6.T11 — Seed 42-query golden set across 4 categories (Shahaan)
- [✅] M6.T12 — Eval scoring math verified at 85.7% hit@3 (Shahaan)

### Milestone 7: Option B Cleanup (Phase 4 Polish) 🆕
- [✅] M7.T1 — Fix categorization bug (MFA query moved from acronym to negative) (Shahaan)
- [✅] M7.T2 — Add CONFLUENCE_SKIP_PAGE_IDS config setting (Shahaan)
- [✅] M7.T3 — Apply skip-list filter in sync engine (Shahaan)
- [✅] M7.T4 — Write OPERATIONS.md operator manual (Shahaan)
- [✅] M7.T5 — Generate State-of-Project Word doc v2 for team meeting (Shahaan)
- [❌] M7.T6 — Apply skip list to deployed env to exclude test pages (Shahaan) — abandoned, user prefers to keep test pages visible during build phase

### Milestone 8: External Asks (Option C) 🚫
- [ ] M8.T1 — Identify SU's SSO identity provider (decision gate G1) (SU leadership)
- [ ] M8.T2 — Obtain Aaron Starr's Fabric pipeline log schema (decision gate G2) (Aaron Starr)
- [ ] M8.T3 — Atlassian read-only service account creation (decision gate G3) (Atlassian admin)
- [ ] M8.T4 — SU VM provisioning request (decision gate G4) (ITS infrastructure)
- [ ] M8.T5 — Name ITS owner for sustainability post-August (decision gate G5) (Manager)
- [ ] M8.T6 — Draft three outreach messages (manager, Aaron, ITS) (Shahaan)
- [ ] M8.T7 — Send outreach messages (Shahaan)

### Milestone 9: Optional Quality Improvement (Hybrid Search)
- [ ] M9.T1 — Choose embedding model (OpenAI text-embedding-3-small vs local) (Shahaan)
- [ ] M9.T2 — Add sqlite-vec dependency and migration (Shahaan)
- [ ] M9.T3 — `su-kb embed` CLI to generate page embeddings (Shahaan)
- [ ] M9.T4 — Reciprocal Rank Fusion combining FTS5 + vector results (Shahaan)
- [ ] M9.T5 — Re-run eval; verify paraphrase category jumps from 70% to 90%+ (Shahaan)

### Milestone 10: VM Migration and Pilot Deployment 🚫
- [ ] M10.T1 — Provision SU VM (blocked on M8.T4) (Shahaan + ITS)
- [ ] M10.T2 — Configure secret manager integration (Shahaan)
- [ ] M10.T3 — Switch to scoped service-account API token (blocked on M8.T3) (Shahaan)
- [ ] M10.T4 — Configure production JWT validation (blocked on M8.T1) (Shahaan)
- [ ] M10.T5 — Configure logging adapter for Aaron's pipeline (blocked on M8.T2) (Shahaan)
- [ ] M10.T6 — Set up scheduled sync via systemd timer or Task Scheduler (Shahaan)
- [ ] M10.T7 — Reverse proxy with HTTPS termination (Shahaan + ITS)
- [ ] M10.T8 — End-to-end test against production SU SSO (Shahaan)

### Milestone 11: Pilot and Handoff
- [ ] M11.T1 — Recruit 5-10 ITS staff pilot volunteers (Shahaan + Manager)
- [ ] M11.T2 — Onboarding doc for pilot users (Shahaan)
- [ ] M11.T3 — Pilot kickoff with onboarding sessions (Shahaan)
- [ ] M11.T4 — Daily monitoring of usage logs (Shahaan)
- [ ] M11.T5 — Weekly pilot user surveys (Shahaan)
- [ ] M11.T6 — Iterate on quality issues surfaced by pilot (Shahaan)
- [ ] M11.T7 — Final report with pilot data and lessons learned (Shahaan)
- [ ] M11.T8 — Knowledge transfer to named ITS owner (Shahaan + owner)
- [ ] M11.T9 — Revoke intern's personal API tokens (Shahaan)
- [ ] M11.T10 — Sustainability plan documented (Shahaan)

---

## Changelog

### 2026-04 (approx)
- (Shahaan) 🆕 M1.* — Started Phase A prototype as personal Obsidian vault for learning SU's AI ecosystem
- (Shahaan) ⏳ M1.T3 — Off-the-shelf `confluence-markdown-exporter` failing against custom-domain Cloud
- (Shahaan) ⏳ M1.T4 — Worked around via URL rewrite to api.atlassian.com gateway (later confirmed correct per RFC-35)

### 2026-05-09 (approx)
- (Team) 🔄 V1 → V2 — Pivoted from personal Obsidian vault to multi-user MCP service for SU community
- (Shahaan) ✅ M1.* — Phase A prototype complete; 28 pages, working end-to-end
- (Shahaan) 🆕 M2.* — Started Phase 1 backend rebuild without off-the-shelf tooling

### 2026-05-10 (approx)
- (Shahaan) ✅ M2.T2 — Async httpx Confluence client working; auth verified against gateway URL
- (Shahaan) ⏳ M2.T4 — Initial walker missed pages-under-folders; tree traversal isn't enough on Cloud
- (Shahaan) 🆕 M2.T9 — Switched walker to flat space-listing approach; caught 3 more pages than Phase A

### 2026-05-11 (approx)
- (Shahaan) ✅ M2.* — Phase 1 complete; 31 pages synced, 0 failures
- (Shahaan) ⏳ M3.T1 — FTS5 with triggers corrupted on an edge case
- (Shahaan) 🆕 M3.T8 — Rewrote with standalone FTS5 schema; no triggers, manual sync
- (Shahaan) ✅ M3.* — Phase 2 complete; 31 pages classified for $0.0664

### 2026-05-12
- (Julian) 🆕 M5.* — Delivered Phase B Research Synthesis with seven findings (F1-F7)
- (Shahaan) 🔄 M5.T2-T8 — Reviewed all seven findings; adopting all of them
- (Shahaan) ✅ M5.T9 — Produced v2 planning docs incorporating Julian's findings
- (Shahaan) ✅ M5.T10 — Drafted reply to Julian with two questions back (cloud-id verify, auth ownership)
- (Shahaan) ✅ M5.T11 — Created MIGRATION_gateway_url.md note

### 2026-05-13 (today)
- (Shahaan) ✅ M4.* — Phase 3 MCP server complete; verified end-to-end via Claude Code
- (Shahaan) ✅ M4.T7 — Updated search_kb docstring to require source URL citation
- (Shahaan) ✅ M6.T1-T8 — Phase 4 auth: JWT scaffold, audience hardening, 16 tests pass
- (Shahaan) ✅ M6.T9-T12 — Eval framework + 42-query golden set; baseline 87.8% hit@3
- (Shahaan) ⏳ M6.T11 — Discovered eval categorization bug (audience-restricted should be negative)
- (Shahaan) ✅ M7.T1 — Fixed eval categorization; new baseline 85.7% hit@3
- (Shahaan) ✅ M7.T2-T3 — Added test-page filter mechanism (code in place; not used in current .env)
- (Shahaan) ❌ M7.T6 — User chose to keep test pages visible during build phase
- (Shahaan) ✅ M7.T4 — Wrote OPERATIONS.md operator manual
- (Shahaan) ✅ M7.T5 — Generated State-of-Project Word doc v2

### Upcoming (planned)
- (Shahaan) M8.T6 — Draft three external outreach messages
- (Shahaan) M8.T7 — Send messages; begin waiting on responses
- (Optional) M9.* — Hybrid search if user wants quality bump on paraphrase queries
- (Blocked on external) M10.* — VM migration once decisions land
