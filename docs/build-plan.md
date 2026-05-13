# Build Plan — SU Answers KB Service (Phase B)

**Author:** Shahaan Khan
**Date:** May 2026
**Target:** Working pilot with 5–10 ITS staff via SU Enterprise Claude, by end of summer 2026
**Scope:** ITSAI space content (~30 pages)
**Host:** Workstation through build; SU-provided VM at pilot time

---

## TL;DR

Ten weeks. Five phases. Each phase ends with something demonstrable. The first three phases are pure build on a workstation; weeks 7–8 are the VM migration and pilot setup; weeks 9–10 are pilot, iteration, and handoff. The hardest weeks are 3 and 7 — classification quality and the hosting move. Everything else is mechanical.

```
Weeks 1–2   Foundation: client + converter rebuild       (working CLI sync)
Weeks 3–4   Search + classification                       (queryable corpus)
Weeks 5–6   MCP server + Claude integration              (working dev MCP)
Weeks 7–8   Move to SU VM + auth hardening               (pilot-ready service)
Weeks 9–10  Pilot, iterate, handoff documentation        (final report)
```

---

## Guiding principles

Before phases, the rules I'm building under:

1. **Working software at the end of every phase.** Each Friday, something demonstrable. No "we're 70% through a refactor" weeks.
2. **No off-the-shelf Confluence tooling.** Hand-rolled `httpx` client. We learned in Phase A that the off-the-shelf tools fight SU's custom-domain Cloud. Going direct removes that whole class of issue.
3. **Storage as files until proven otherwise.** Markdown files on disk + SQLite index. No databases until file-based hits a real limit (it won't, at this scale).
4. **Auth as the last thing, not the first.** Build the system around a single hardcoded service-account token. Real auth (OAuth, SU SSO) is week 7 work, not week 1.
5. **The MCP server is a thin layer.** All logic lives in libraries (sync engine, search, classification). The MCP server just exposes tools that call into them. This makes everything testable without going through Claude.
6. **Commit early, commit often.** Daily git pushes to a SU-internal repo. By week 3 the code should be readable enough that another ITS engineer could clone and run it.
7. **Tests come along with code, not after.** Each module gets ~3 happy-path tests as it's written. Phase 5 doesn't include a "now add tests" item because there shouldn't be one.

---

## Phase 1 — Foundation: client + converter rebuild

**Weeks 1–2** · **Goal:** A CLI that authenticates against SU Confluence, pulls the ITSAI page subtree by walking the API, and writes clean Markdown files to disk.

### Deliverables

- `confluence_mcp/` Python project initialized with `uv`, `pyproject.toml`, `.env.example`, `.gitignore`, `TOKEN_ROTATION.md`
- `client.py` — `httpx.AsyncClient` wrapper with Basic auth, retry/backoff, rate-limit handling
- `converter.py` — Confluence storage-format XHTML → Obsidian Markdown (ports the logic from Phase A's `cookie_export.py`)
- `walker.py` — page-tree traversal via REST API endpoints (no manual URL list, no API-gateway URL rewrite)
- `cli.py` — `python -m confluence_mcp sync` runs an end-to-end pull
- README with setup instructions
- Output validation: produce the same 28 ITSAI pages, diff them against Phase A output to confirm parity

### Risk and mitigation

| Risk | Mitigation |
|---|---|
| The custom-domain Cloud quirk reappears | Verified working in Phase A using `Authorization: Basic` against `/wiki/rest/api/...`. Replicate that path exactly. |
| Macros we didn't see in Phase A appear in the wider walk | Phase 1 walks only ITSAI (already inspected), so this defers naturally to later phases |
| Atlassian rate limits | At 30 pages, well under any threshold. Build in 100ms pacing anyway to set a habit. |

### Phase exit criteria

- `python -m confluence_mcp sync` from a clean machine, given `.env` with `CONFLUENCE_BASE_URL`, `CONFLUENCE_EMAIL`, `CONFLUENCE_API_TOKEN`, `OUTPUT_DIR`, produces 28 Markdown files
- Files have YAML frontmatter with at minimum: `page_id`, `version`, `source_url`, `last_synced`, `space`, `parent`, `ancestors`
- Diff against Phase A output: identical or improved Markdown structure
- README is good enough that I can hand it to another ITS engineer and they can run it

---

## Phase 2 — Search + classification

**Weeks 3–4** · **Goal:** The corpus is queryable by keyword search, and every page has LLM-derived metadata in its frontmatter.

### Deliverables

- `index.py` — SQLite FTS5 indexer; one row per page; indexes title, body, tags, ancestors
- `search.py` — query interface; returns ranked hits with snippets
- `classifier.py` — LLM-based classification (Claude Haiku via API) producing `type`, `audience`, `tools`, `tags` for each page; results merged into frontmatter
- `python -m confluence_mcp index` — builds the search index from synced Markdown
- `python -m confluence_mcp classify` — runs classification, with `--force` to re-classify and `--only <page_id>` for single pages
- `python -m confluence_mcp search "query"` — CLI search to validate ranking
- Cost-tracking output: each `classify` run prints token usage and dollar estimate

### Classification specifics

Each page gets a small prompt to Haiku with the title, first ~500 chars of body, ancestor titles, and any existing Confluence labels. Output is structured JSON with the four fields. Whole classification of 28 pages costs roughly $0.03; budget headroom is enormous.

A confidence score (0–1) accompanies each classification. Pages below 0.7 confidence get flagged for spot-check in the validation step.

### Risk and mitigation

| Risk | Mitigation |
|---|---|
| Classification is inconsistent across re-runs | Set Haiku temperature to 0; cache by page version hash so re-runs are deterministic |
| LLM hallucinates `audience` values not in the schema | Schema-constrained output via tool use; rejected outputs trigger a retry once, then fall back to `audience: unknown` |
| Search ranking is bad | At 28 pages, manual eyeballing is sufficient. Phase B will need more rigor. Note as future work. |
| SQLite FTS5 has known weaknesses with non-English content | None expected in scope; note for future. |

### Phase exit criteria

- All 28 ITSAI pages have full classified frontmatter
- `search "claude code"` returns the right top result
- Index can be rebuilt from scratch in under 10 seconds
- Manual spot-check on 10 random pages: classification is correct or "close enough that a human would agree" on ≥8 of 10

---

## Phase 3 — MCP server + Claude integration

**Weeks 5–6** · **Goal:** A FastMCP server exposing `search_kb`, `get_page`, and `status` tools. Connected to Claude Code on my workstation, then to a dev instance of Claude Desktop. Real queries work end-to-end.

### Deliverables

- `mcp_server.py` — FastMCP, stdio transport for local dev
- Three tools: `search_kb(query, limit=10)`, `get_page(page_id)`, `status()`
- Registered in Claude Code via `~/.claude.json`
- Registered in Claude Desktop via `claude_desktop_config.json`
- Internal test plan: 15 representative queries (from "how do I install Claude Code" to "what's the difference between Cowork and Enterprise") with expected behavior documented
- Demo script: a Markdown file walking the team through the queries, what Claude does, what it cites

### Risk and mitigation

| Risk | Mitigation |
|---|---|
| FastMCP API has shifted since I last looked | Pin a version verified working at week 5 start; check the changelog before importing |
| Claude doesn't use the tools as expected (e.g., answers from training data instead of searching) | Tool descriptions are everything — iterate on them. Worst case, system prompt hint in `CLAUDE.md` files |
| Search snippets aren't useful enough for Claude to write a good answer | Return more context per hit (the whole article, or large excerpts); 28 pages won't fill a context window |

### Phase exit criteria

- Both Claude Code and Claude Desktop on my workstation can call the MCP tools
- Demo queries return correct answers with citations to Confluence pages
- A non-engineer (anyone on the team) can watch a 10-minute demo and see Claude using the tools, including following citations back to source

---

## Phase 4 — VM migration + auth hardening

**Weeks 7–8** · **Goal:** The service runs on a SU-provided VM with HTTPS, proper auth, and a service account. Pilot users (5–10 ITS staff) can connect their Enterprise Claude clients to it.

### This is the riskiest phase

Everything before this is local Python — it works on my machine and probably yours. Week 7–8 is the operations work where surprises happen. Budgeting it as 2 weeks rather than 1 because of this.

### Deliverables

- VM provisioned with SU IT (Linux container or VM, doesn't matter which)
- HTTPS endpoint via reverse proxy (nginx, Caddy, or whatever SU prefers)
- MCP server reconfigured for HTTP/SSE transport (not stdio)
- Service account created on Atlassian side with scoped read-only access to ITSAI space
- Service account token stored in OS keychain or SU secret manager — not in `.env`
- Identity verification: each request from a Claude Enterprise client carries identity headers; server validates the user is in the configured SSO group(s)
- Sync schedule: cron / systemd timer running every 6 hours on the VM
- Health endpoint: `/health` returns sync status, last-error, page count, auth status
- Operational runbook: a Markdown doc covering "how to restart the service," "how to rotate the service-account token," "where logs live," "how to add a pilot user," "how to remove a pilot user"

### Risk and mitigation

| Risk | Mitigation |
|---|---|
| SU IT takes weeks to provision the VM | Start the request day 1 of week 7 (or earlier if I learn the lead time). If they're slow, fall back to a personal cloud VM for the demo, document the limitation honestly. |
| Identity headers from Claude Enterprise aren't what I expect | Verify with Anthropic docs and a test client before week 7. If undocumented, use a shared-secret approach as the pilot fallback. |
| Service account creation is gated by Atlassian admin approval | Start the request day 1 of week 7. Until then, use my personal token with the caveat documented in the pilot README. |
| HTTPS / cert setup hits enterprise SSO quirks | If SU provides a managed reverse proxy, lean on it. Otherwise Caddy is the path of least resistance. |
| TLS terminates somewhere we didn't expect, leaking the Atlassian token in logs | Token-redaction filter on all log output; verify by grepping a week's logs for the token (should never appear) |

### Phase exit criteria

- The MCP server runs on the VM and survives a reboot
- A pilot user on a different machine can connect their Claude Enterprise client to the MCP URL and successfully query
- A non-pilot user attempting to use the URL is rejected
- Service-account token rotation tested end-to-end
- Pilot README sent to the team with a one-line "add yourself to this list to join the pilot"

---

## Phase 5 — Pilot, iterate, handoff

**Weeks 9–10** · **Goal:** Real users using the service. Quality issues surfaced and addressed. Documentation good enough for someone else to take over.

### Pilot structure

- 5–10 pilot users from ITS, including at least 2 non-engineers
- Each user gets a 15-minute onboarding to add the MCP URL to their Claude Enterprise client
- Pilot Slack channel (or equivalent) for live feedback
- Usage logs reviewed daily; failed queries (no good answer found) reviewed within 24 hours
- Weekly survey: 3 questions on usefulness, accuracy, surprise

### Deliverables

- Two weeks of pilot data: query logs, success/failure flags, user feedback
- Iterations: anything obvious gets fixed in week 9; week 10 is observation + documentation
- Final operational documentation: complete enough that I could be hit by a bus and someone could keep the service running for 6 months
- Architecture doc: updated to reflect what was actually built (not what was planned)
- Lessons learned: an honest account of what went well, what didn't, what surprised me, what should be different in Phase C (student rollout)
- Sustainability plan: named owner from ITS, monthly check-in cadence, escalation contact, "when to sunset" criteria
- Final presentation to the team (slide deck and/or live demo)

### Risk and mitigation

| Risk | Mitigation |
|---|---|
| Classification quality complaints | Triage during week 9; ITSAI is small enough to manually correct the top-10 most-queried pages if needed |
| Performance issues at low scale (shouldn't happen) | If they do, profile and fix or document |
| Pilot users don't engage | Direct outreach; reduced friction onboarding; offer to add MCP URL for them; tie usage requests to specific known IT-question patterns |
| Project succeeds and team wants student rollout before I leave | Politely decline. Student rollout is Phase C; doing it inside 10 weeks is how this fails. |

### Phase exit criteria

- Pilot has run for 2 weeks with at least 5 active users
- Final report delivered to the team (separate from this plan; written in week 10)
- Code and operational docs are in a state where named successor can take over without me being on call
- Demo recorded for the team's reference

---

## Decision gates

Three points where the plan pauses for explicit input:

| Gate | When | Question | Default if no answer |
|---|---|---|---|
| **G1: Service account ready?** | End of Week 6 | Has Atlassian admin created the read-only service account? | Pilot with my personal token, documented limitation |
| **G2: VM ready?** | End of Week 7 | Has SU IT provisioned the VM? | Personal cloud VM as fallback for demo only |
| **G3: Expand pilot or hold?** | End of Week 10 | Were pilot results good enough to expand or should we hold and iterate? | Hold; recommend Phase C in fall semester |

---

## What I'm asking from the team

For the build to stay on track, I need three things in motion early:

1. **Atlassian service account request** — submitted Week 1, used by Week 7. Read-only access to ITSAI space; can expand later.
2. **VM provisioning request** — submitted Week 4, ready by Week 7. Linux, 2 vCPU, 4 GB RAM, ~5 GB disk. Outbound HTTPS to Atlassian Cloud. Inbound HTTPS from SU network.
3. **5 named pilot volunteers** — committed by end of Week 6. Folks willing to spend ~30 minutes per week using the service and giving feedback.

None of these block the build; they block the pilot. If they're not ready, I can defer to a personal-resources fallback for the demo while we wait, with the limitation documented.

---

## What's out of scope (deliberately)

To protect the timeline, these are explicitly **not** in the 10 weeks:

- Wider content (Answers space, other spaces) — Phase C
- Student access — Phase C
- Vector search / semantic embeddings — Phase C if FTS5 isn't enough
- Markdown-first authoring workflow for ITS staff — separate proposal if interesting
- Automatic page-edit suggestions back to authors — way out of scope
- Generative answer composition by the MCP server — Claude does that; server stays a retrieval layer
- Multi-language support — no current need
- Mobile UX or web UI — Claude is the UI
- A `/admin` dashboard — Phase C
- High availability / failover — single VM is fine for pilot
- Backups beyond "the markdown files are in git" — sufficient for content; logs are ephemeral

---

## Tracking

I'll keep a `weekly-status.md` in the repo. Each Friday entry:

- What I planned this week
- What I shipped
- What slipped, and why
- Top risk for next week
- One thing I learned

This serves three purposes: real-time status for the team, a paper trail for the final report, and an honesty-keeping mechanism for me.

---

## What we do next, before code

Three things I want pinned before I touch a keyboard for Phase 1:

1. **Repo location.** SU GitHub Enterprise, SU BitBucket, or a personal GitHub repo until SU is ready. *Default: personal GitHub private repo through Week 6, then migrate.*
2. **Project name.** Currently using `confluence_mcp` as a Python package name. Service-side name for documentation: candidates include "SU Answers KB Service," "Otto" (SU mascot), "Ask Otto," etc. *Default: stay descriptive — "SU Answers KB Service" in docs, `su_kb_mcp` as the Python package.*
3. **Communication cadence.** Weekly status doc in the repo plus async check-ins, or a standing weekly meeting with my supervisor? *Default: weekly written status, ad-hoc meetings as needed.*

Answer those three and Phase 1 starts.
