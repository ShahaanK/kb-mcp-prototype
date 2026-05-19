# WORKLOG.md

## 2026-05-18 — Demo to Aaron Starr: Endorsement, Public/Admin Tier Pivot, New Investigations (Team)

**Context**: First substantive Aaron review of the joint work. Joint demo with Julian: he covered the Karpathy-inspired file architecture and ingest pipeline; Shahaan covered the MCP service and a live two-query demo from Claude Desktop. Aaron came in with the existing Rovo-backed Atlassian connector as the implicit comparison point.

**Work Completed**:
- Delivered demo. Julian: Obsidian graph view, raw-mirror principle, wiki synthesis, CLAUDE.md orientation, agentic tool flow (index, hubs, search, page). Shahaan: end-to-end architecture, 85.7% hit@3 numbers, live demo on "How do I install Claude Code at SU?" and a Gemini follow-up, codebase walkthrough including VISION.md and WORKPLAN.md.
- Aaron probed 16 distinct design areas. Notable ones: page-permission enforcement, version-aware sync, ownership, ginormous/empty page edge cases, AI tagging, cron cadence, Atlassian service-account licensing, VM sizing, model tier for classification, and the head-on connector comparison question.
- Sent four direct deliverables to Aaron on Teams: checklist of needs, meeting recording, PowerPoints, GitHub repo links (Shahaan's and Julian's).
- Delegated three investigations to Robert (M12.T1 through M12.T3).
- Two more investigations queued: Haiku vs Sonnet classification (Shahaan + Julian) and Atlassian connector comparison (whole team).

**Decisions Made**:
- Public-only for v1 pilot. Page-restriction enforcement deferred to admin tier.
- Two-tier product strategy formalized: ITS owns the public MCP through and through; departments own admin variants we provide as a template. Validated by Aaron after Shahaan proposed it mid-meeting.
- Stay on Claude for models. No GPT Nano. University preference and existing Enterprise relationship.
- Sync cadence leaning weekly or monthly, with version-check optimization to skip unchanged pages. Final number gated on Robert's edit-frequency analysis.
- AI-tagging investigation goes on the roadmap as low priority. Aaron called it "a small fish."
- G3 service account direction shifted: Atlassian unlikely to issue one because of per-user licensing. Likely going OAuth 2.0 instead.

**Impact**: Aaron is endorsing and pulling the project toward leadership. Concrete signals: he volunteered to talk to Ryan and Andrew about ownership, committed to chasing the VM, and asked for everything (recording, decks, repos) so he can take another pass. Four of five decision gates moved forward or de-risked in one conversation. The biggest unresolved gap is empirical: we still have not benchmarked our MCP against the existing Rovo connector on the same queries. That is now the highest-leverage artifact for the next Aaron conversation and any Ryan/Andrew pitch.

**Next Steps**:
- Robert: execute M12.T1, M12.T2, M12.T3
- Shahaan + Julian: M12.T4 (small Haiku vs Sonnet eval)
- Team: M12.T5 (connector comparison), once we have parallel access
- Shahaan: fix stale README timeline; observability primitives; deployment templates
- Waiting on Aaron: G2 log schema, G4 VM approval, G5 owner conversation outcome

## 2026-05-14 — Demo, Entra ID Confirmed, Julian Repo Review, Weekly Cadence (Shahaan)

**Context**: Demo delivered to team (not yet to Aaron -- that's next week). Aaron responded to SSO question with detailed Entra ID info. Reviewed Julian's su-kb-pipeline repo for integration opportunities. Established weekly reporting cadence.

**Work Completed**:
- Delivered demo of the full pipeline to team; system performed as expected on live queries
- Citation URL bug found and fixed: source links were using the API gateway URL instead of `answers.atlassian.syr.edu`
- Aaron confirmed SU Enterprise Claude uses **Microsoft Entra ID** for SSO (decision gate G1 answered)
  - JIT provisioning via "Claude Enterprise" enterprise app in Azure
  - Two groups: "Claude Enterprise" Entra group + "Claude-User-Exceptions" (direct members for visiting faculty, etc.)
  - SCIM provisioning migration planned (doesn't affect our JWT architecture)
- Aaron is working on getting a local VM/instance on SU infrastructure for hosting (G4 in progress, waiting on approval)
- Reviewed Julian's `su-kb-pipeline` repo (https://github.com/julianhernandez2155/su-kb-pipeline)
  - His chat layer uses full-context prompt caching (entire corpus in system prompt), not FTS5 retrieval
  - Architectural pivot proposal: agentic tool-surface MCP (Resources + Tools) vs our FTS5+RAG approach
  - Orientation files concept (CLAUDE.md + index.md) interesting for navigation but unproven at scale
  - His ingest pipeline handles 15+ macros and ADF fallback -- potential integration with our converter
  - 110 tests, 14/15 eval queries passing on raw-only corpus
- Decided to defer hybrid search (M9) -- 85.7% hit@3 is above the bar; paraphrase improvements can wait for real pilot feedback
- Created weekly status email template (`docs/WEEKLY-STATUS-TEMPLATE.md`) for Friday reports to Aaron
- Sent first weekly status email to Aaron, including outstanding questions (tenant ID, group claims, log schema, VM status)

**Decisions Made**:
- Skip hybrid search / embeddings for now. FTS5 at 85.7% is good enough for pilot; if paraphrase becomes a problem, better to fix with real user queries than speculative engineering
- Entra ID is the IdP. Config comments, docs, and .env.example can be updated to be Entra-specific
- Weekly Friday emails to Aaron are the communication cadence going forward

**Impact**: Two of five decision gates partially unblocked in one day. G1 (IdP) is confirmed as Entra. G4 (VM) is in motion. Three gates remain open: G2 (log schema), G3 (service account), G5 (post-August owner). Follow-up questions sent to Aaron; manager conversation still needed for G3/G5.

**Next Steps**: Build while waiting -- observability (F7), deployment templates, Entra config hardening. Demo to Aaron next week when he has availability.

---

## 2026-05-13 — Option B Cleanup: Eval Fix, Test Page Mechanism, Operator Docs (Shahaan)

**Context**: Phase 4 v1 complete (auth scaffolded, eval baseline at 87.8%). Decided to clean up loose ends before pushing forward — categorization bugs in eval, missing operator documentation, no formal report capturing the Phase 3+4 progress.

**Work Completed**:
- Fixed eval categorization: MFA query moved from "acronym" to "negative" (had expected_page_ids=[] which is a negative semantic). New baseline: 85.7% hit@3, 0.773 MRR@10 (still above the 85% bar).
- Added `CONFLUENCE_SKIP_PAGE_IDS` configuration setting with CSV parsing
- Implemented skip-list filter at top of `_sync_one_page` in `sync_engine.py`
- Wrote `docs/OPERATIONS.md` — 13KB operator manual covering setup, daily ops, troubleshooting, file layout, handoff checklist
- Generated `SU-KB-State-of-Project-v2.docx` — 14 pages, leadership audience, with empirical numbers from Phases 1-4
- Decision: user opted to keep test pages visible during build phase rather than apply the skip list

**Files Created**:
- `src/su_kb_mcp/auth.py` audience hardening (this morning)
- `eval/golden_queries.json` (42 queries, 10/10/10/12 split)
- `docs/OPERATIONS.md`
- `SU-KB-State-of-Project-v2.docx` (deliverable, not in repo)

**Files Modified**:
- `src/su_kb_mcp/config.py` (added skip-page-ids setting + validator update)
- `src/su_kb_mcp/sync_engine.py` (skip-list check)
- `.env.example` (documented the new setting; default now empty per user preference)

**Impact**: Engineering phase complete. The technical core works end-to-end with measured quality at 85.7% hit@3. The State-of-Project v2 doc is the artifact for the team meeting. Pilot timeline now depends on external decisions, not code.

**Next Steps**: Send three outreach messages per M8.T6 (manager about IdP, Aaron about log schema, ITS about VM), or optionally build hybrid search to push paraphrase from 70% to 90%+.

---

## 2026-05-13 — Phase 4: Eval Framework and 42-Query Golden Set (Shahaan)

**Context**: With Phase 3 MCP server complete and Phase 4 auth scaffolded, needed a quality bar to defend "search is good enough for pilot." Julian's F5 called for this at week 3 of Phase 3, but with engineering ahead of schedule, building it now lets us catch regressions immediately rather than at pilot time.

**Work Completed**:
- Built `eval.py` module with `EvalQuery`, `QueryResult`, `EvalReport` dataclasses
- Implemented `run_eval()` with hit@k, MRR@k, per-category breakdowns
- Added `su-kb eval` CLI command with `--fail-below` threshold for CI guards
- Wrote `test_eval.py` with 10 tests covering the scoring math
- Seeded 42-query golden set: 10 keyword-exact + 10 paraphrase + 10 acronym + 12 negative

**Problem Identified**: First run showed 57.5% hit@3 — well below the bar. Investigation revealed three distinct issues:
1. Five "audience-restricted" queries were correctly returning empty but being scored as failures (categorization bug; should have been "negative")
2. One "acronym" query with `expected_page_ids=[]` (RAG) was also miscategorized
3. Real paraphrase failures: 3 queries returning empty results because vocabulary doesn't match corpus (e.g., "student grades" doesn't find pages about FERPA-protected data)

**Solution Implemented**: Moved 6 miscategorized queries to "negative", which jumped headline hit@3 from 57.5% to 87.8%. Then later identified MFA query as also belonging in "negative", final baseline 85.7%.

**Impact**: Eval framework is the new quality gate. Future search-ranking changes get measured against the golden set; regressions surface immediately. The paraphrase weak spot (70% hit@3, 0.600 MRR) is now empirically documented as the trigger for Julian's F5 hybrid-search escape hatch if pilot users complain.

**Next Steps**: Decide whether to build hybrid search now (paraphrase → 90%+) or ship at "good enough" and revisit based on pilot feedback.

---

## 2026-05-13 — Phase 4: JWT Auth Scaffold and Audience Hardening (Shahaan)

**Context**: Phase 3 MCP server worked but had no authentication. With Julian's F2 calling for week-1 auth (not week-7) and the audience filter being LLM-controlled (Julian flagged this as a prompt-injection risk), need to make the auth path real before declaring Phase 4 complete.

**Work Completed**:
- Created `auth.py` module with `UserContext` dataclass and audience-narrowing semantics
- Implemented `context_from_jwt_claims()` mapping JWT groups to effective audience set
- Added `narrow_to()` method: LLM can intersect with user's allowed set but never widen
- Wired `JWTVerifier` + `RemoteAuthProvider` into `mcp_server.py` (opt-in via `MCP_AUTH_MODE=jwt`)
- Added Streamable HTTP transport opt-in via `MCP_TRANSPORT=http`
- Added config validation that refuses unsafe combos (HTTP without auth; JWT without JWKS)
- Added `su-kb mint-jwt` CLI for dev-time token inspection
- Wrote 16 tests covering audience policy, including the critical "student-user-asking-for-internal-content-gets-empty" case

**Files Created**:
- `src/su_kb_mcp/auth.py`
- `tests/test_auth.py`

**Files Modified**:
- `src/su_kb_mcp/config.py` (added MCP_AUTH_MODE, MCP_JWKS_URL, MCP_JWT_*, MCP_ROLES_CLAIM, group mappings, MCP_TRANSPORT, MCP_HTTP_*, MCP_DEV_JWT_SECRET)
- `src/su_kb_mcp/mcp_server.py` (auth wrapping, audience hard-filter, HTTP transport support)
- `src/su_kb_mcp/cli.py` (added mint-jwt subcommand)
- `src/su_kb_mcp/index.py` (search now accepts a set of audiences with OR semantics)
- `pyproject.toml` (added pyjwt[crypto] dep, version → 0.4.0)

**Impact**: Auth is now IdP-neutral at the JWKS-URL level. Whatever IdP SU leadership identifies (Entra, Shibboleth, ADFS), the configuration drops in via three env vars. Audience filtering is hard-enforced at the SQL layer; the language model cannot grant itself broader access by passing different filter parameters. All 16 tests pass.

**Next Steps**: Build eval framework so we have a quality bar before pilot.

---

## 2026-05-13 — Phase 3: MCP Server End-to-End in Claude Code (Shahaan)

**Context**: With Phase 1+2 complete and v2 plans in place, time to build the actual MCP server that exposes the search index to Claude clients. Decided on stdio transport + no auth for v1; HTTP + JWT come in Phase 4.

**Work Completed**:
- Wrote `mcp_server.py` with FastMCP 3.x using the standalone `fastmcp` import (NOT the `mcp.server.fastmcp` shim — per Julian's F6)
- Three tools: `search_kb`, `get_page`, `status`
- Type hints with `Literal` enums for filter parameters give Claude free guardrails on valid values
- Eager settings load so config errors surface at startup, not in tool calls
- Registered with Claude Code via `claude mcp add su-kb --scope user`
- Verified end-to-end: a real prompt "Use the SU knowledge base to find out how to install Claude Code at Syracuse" produced a correct, grounded answer with SU-specific install commands (`Install-DevTools.ps1`, `%OneDrive%\Apps-SU\`, "Anthropic Console account option 2") pulled from the actual Confluence page

**Problem Identified**: Claude's first answer didn't cite source URLs. The information was correct, but pilot users will need to verify against the canonical page.

**Solution Implemented**: Added "IMPORTANT: When you use information from a result, cite the source_url in your answer" to the `search_kb` docstring. Tool descriptions are what Claude reads to decide how to use tools, so the docstring is the right place.

**Files Created**:
- `src/su_kb_mcp/mcp_server.py`
- `tests/test_mcp_server.py`
- `docs/MCP_CONNECTION.md`

**Files Modified**:
- `pyproject.toml` (added `fastmcp>=3.0,<4`, su-kb-mcp-server entry point, version → 0.3.0)

**Impact**: Phase 3 v1 complete. The thing exists and works. Claude Code on the developer workstation calls the tools naturally and produces grounded answers with the actual SU procedures.

**Next Steps**: Phase 4 — JWT auth + Streamable HTTP transport for remote/pilot use.

---

## 2026-05-12 — Julian's Phase B Research Synthesis: Integration of F1-F7 (Shahaan)

**Context**: Julian Hernandez delivered a Phase B Research Synthesis document covering Nov 2025 MCP spec, FastMCP 3.x, Confluence Cloud API contracts, and enterprise OAuth patterns. Seven findings (F1-F7) flagged decisions worth revisiting before Phase 3 build started.

**Work Completed**:
Reviewed all seven findings; adopted all of them:
- F1: Use Streamable HTTP, not SSE (SSE is on deprecation path)
- F2: Build JWT auth in week 1, not week 7; use FastMCP's JWTVerifier with SQL hard-filter audience; document Entra-specific gotchas
- F3: The api.atlassian.com gateway URL is the documented Cloud API path per Atlassian RFC-35; custom-domain endpoint isn't contractually durable
- F4: Haiku 4.5 needs ≥4,096 token prompt prefix for caching; Batch API gives 50% discount for one-time bulk classification
- F5: Build golden eval set at week 3 (not week 9) with 30-50 queries
- F6: Use standalone `fastmcp` package, NOT `mcp.server.fastmcp` shim (the latter has no auth APIs)
- F7: Day-1 observability: separate /health and /ready, JSON logs with secret redaction, correlation IDs, Prometheus metrics, per-user rate limit on JWT sub (not IP)

**Problem Identified**: Original team-alignment doc said the Phase A "URL rewrite" was a "hack" we'd remove in Phase B. Per F3, the URL rewrite is actually the correct long-term path. v1 framing was wrong.

**Solution Implemented**: Produced v2 versions of all three planning docs:
- `team-alignment-v2.md` — auth specification upgraded from "identity headers" to JWT bearer
- `phase-a-prototype-v2.md` — "Hack 1" reframed as correct path
- `build-plan-v2.md` — auth moved to Phase 3 week 1; eval moved to week 3
Plus `MIGRATION_gateway_url.md` operational note and a `reply-to-julian.md` draft with two questions back to Julian (cloud-id verification, auth implementation ownership).

**Files Created**:
- `docs/team-alignment-v2.md`
- `docs/phase-a-prototype-v2.md`
- `docs/build-plan-v2.md`
- `docs/MIGRATION_gateway_url.md`
- `docs/reply-to-julian.md`

**Files Modified**:
- `pyproject.toml` (pinned `fastmcp>=3.0,<4` early)
- `.env.example` (gateway URL as default)

**Impact**: All seven research findings integrated before Phase 3 build started. The biggest impact was F2 (auth moved 6 weeks earlier in the plan) and F6 (using the right package — would have lost time discovering the shim has no auth APIs).

**Next Steps**: Switch the operational `.env` to the gateway URL and verify sync still works, then start Phase 3 MCP server build.

---

## 2026-05-11 (approx) — Phase 2: Search Index and Classification (Shahaan)

**Context**: With Phase 1 sync producing 31 ITSAI pages on disk, needed to make them queryable. Two pieces: full-text search index and LLM-derived metadata.

**Work Completed**:
- Built `index.py` with SQLite FTS5, BM25 weighted ranking (title 5x, body 1x, ancestors 0.5x, labels 1x, classified_tags 2x)
- Initial implementation used FTS5 triggers for auto-sync between `pages` and `pages_fts` tables
- Discovered the triggered schema corrupted on a specific upsert sequence
- Rewrote with standalone FTS5 (no `content=`, no triggers) and manual delete-then-insert per row
- Built `classifier.py` calling Claude Haiku 4.5 via Anthropic's tool-use API
- Schema-constrained classification output: type (5 enum values), audience (4 values), tools, tags, confidence
- Parallel calls with single batched DB write at the end (avoids concurrent-SQLite-writers corruption)
- Caching by (page_id, version) — re-runs are free unless pages changed
- Added CLI: `su-kb index`, `su-kb search`, `su-kb classify`

**Empirical result**: 31 pages classified for $0.0664 total. One page flagged low-confidence (the only existing "internal" page in ITSAI). Search latency under 50ms.

**Files Created**:
- `src/su_kb_mcp/index.py`
- `src/su_kb_mcp/classifier.py`
- `tests/test_index.py`
- `tests/test_classifier.py`

**Files Modified**:
- `src/su_kb_mcp/cli.py` (added index/search/classify subcommands)

**Impact**: Phase 2 complete. The corpus is queryable. Cost model is empirically established — full SU Confluence at 1000-2000 pages projects to $4-12 with prompt caching, well within budget.

**Next Steps**: Phase 3 — wrap the search index in an MCP server so Claude clients can call it.

---

## 2026-05-10 (approx) — Phase 1: Custom Sync Pipeline (Shahaan)

**Context**: Phase A prototype proved the technical concepts but relied on an off-the-shelf tool with custom-domain Cloud quirks. Rebuilding from scratch with a hand-rolled client removes a maintenance burden.

**Work Completed**:
- Project skeleton: `pyproject.toml`, `.env.example`, `.gitignore`, `uv`-managed
- `client.py`: async httpx wrapper with Basic auth, tenacity retries, 429 rate-limit handling, against the api.atlassian.com gateway URL
- `converter.py`: Confluence storage-XHTML to Obsidian-flavored Markdown — handles callouts (info/warning/note), code blocks, expand sections, wikilinks, attachment embeds, task lists, user mentions
- `writer.py`: atomic Markdown writes via temp-file + rename, with path-traversal defense
- `walker.py`: page discovery via REST API
- `sync_engine.py`: orchestration end-to-end
- `cli.py`: `su-kb sync`, `su-kb status`

**Problem Identified**: First walker implementation used recursive tree traversal (`/content/{id}/child/page`), but Cloud mixes pages and folders as separate content types. Pages nested inside folders weren't being discovered.

**Solution Implemented**: Switched to flat space-listing endpoint (`/content?spaceKey=ITSAI&type=page`) which returns all pages in the space regardless of folder nesting. This caught 3 pages the prototype's manual URL list had missed.

**Empirical result**: 31 pages synced from ITSAI (3 more than Phase A's 28), zero sync failures. Two unhandled-macro warnings (`iframe`, `view-file`) deferred to Phase 3.

**Files Created**: All `src/su_kb_mcp/*.py` files in this milestone; corresponding tests in `tests/`.

**Impact**: Phase 1 complete. Custom sync pipeline replaces the off-the-shelf tool; ~600 LOC, fully tested, no external maintenance dependency.

**Next Steps**: Phase 2 — build the search index and classification pipeline.

---

## 2026-05-09 (approx) — Project Pivot: From Personal Vault to MCP Service (Team)

**Context**: Phase A prototype (Obsidian vault for personal use) was working — 28 pages, Claude Code answering questions correctly. Realized the framing was too narrow for the actual value the technology could deliver.

**Problem Identified**:
1. Obsidian-as-UX requires every student to install Obsidian and sync a 500MB+ vault
2. Claude reads Markdown source directly; Obsidian's rendering layer isn't needed for the actual use case
3. SU Enterprise Claude is already deployed campus-wide; routing through MCP reaches the entire community
4. Per-query marginal cost is zero from this project's perspective because LLM inference is on the user's existing Enterprise Claude session

**Solution Implemented**: Pivoted scope from "personal Obsidian vault for the intern" to "remote MCP service for all SU Enterprise Claude users." Started Phase 1 rebuild with this broader scope in mind.

**Impact**: Major scope expansion, but unlocks far more value. The Obsidian vault remains useful for personal iteration on content shape but is explicitly not in the production architecture.

**Next Steps**: Begin Phase 1 — replace the off-the-shelf export tool with a hand-rolled async httpx client + converter.

---

## 2026-04 (approx) — Phase A Prototype: First Working Confluence-to-Claude Path (Shahaan)

**Context**: Onboarding to SU's AI documentation as the new intern. Wanted a unified searchable corpus instead of clicking through Confluence pages one at a time.

**Work Completed**:
- Generated Atlassian API token via individual SU account
- Used `confluence-markdown-exporter` off-the-shelf tool
- Tool initially failed because it couldn't auto-detect SU's custom-domain Confluence as a Cloud instance — tried Server/DC API endpoints that don't exist
- Worked around by manually extracting 28 ITSAI page URLs via a browser-side JavaScript snippet
- Rewrote each URL from `https://answers.atlassian.syr.edu/wiki/...` to `https://api.atlassian.com/ex/confluence/<cloud-id>/wiki/...` before feeding to the tool
- Cloud-id `3d4b11e9-f501-4773-8319-ed4bef172363` discovered once from a JWT cookie
- Wrote `CLAUDE.md` schema file at vault root explaining the content structure to Claude Code
- Verified Claude Code could answer "What's the difference between Claude Cowork and Claude Enterprise?" with citations to the source pages

**Problem Identified**: Personal Access Tokens (PATs) disabled for non-admin SU users; off-the-shelf tools have spotty support for custom-domain Cloud; manual URL list isn't scalable beyond a prototype.

**Impact**: Proved feasibility end-to-end. Every piece of the eventual production architecture (Confluence auth, conversion quality, Claude's tool-using behavior) was validated on real SU content. Set up the Phase 1 design with concrete known unknowns to resolve.

**Next Steps**: Pivot to the multi-user MCP service framing; rebuild the sync pipeline without off-the-shelf tooling so we can drop the URL-rewrite hack and the manual URL list.