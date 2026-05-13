# SU Answers Knowledge Base Service — Team Alignment

**Author:** Shahaan Khan, ITS Data & AI Intern
**Date:** May 2026
**Status:** Draft for team review
**Decision needed by:** _________

---

## TL;DR

A read-only service that lets every SU Enterprise Claude user ask natural-language questions and get answers grounded in SU's existing Confluence documentation, with citations linking back to the original page. The service is a **remote MCP server** that any SU Claude client (web, Desktop, Code) connects to. ITS authors continue working in Confluence exactly as they do today — no workflow change.

**What we need alignment on from the team:**

1. Access policy (who can use it)
2. Cost model and budget owner
3. Technical decisions on auth, hosting, and sync cadence

Approval is **not** blocking — prototype work continues in parallel.

---

## The problem

Syracuse's Confluence instance (`answers.atlassian.syr.edu`) contains the canonical IT documentation for SU. Three frictions today:

- **Discovery is poor.** Confluence's native search is keyword-only and ranks badly. Students often can't find an article even when it exists.
- **Hierarchy is idiosyncratic.** Each department authors independently — folder structures, naming conventions, and depth vary widely. There's no realistic path to standardizing this without major org change.
- **Students don't read documentation; they ask questions.** SU Enterprise Claude is already deployed; students are already using it for IT questions. Right now Claude answers from its general training data, which is wrong, outdated, or generic for SU-specific topics.

The opportunity: route Claude's answers through SU's own documentation, with citations.

---

## What we're proposing

```
SU student / staff (any SU Enterprise Claude client)
        │
        │  HTTPS, MCP protocol
        ▼
┌──────────────────────────────────────────────────────────┐
│   SU KB MCP server (hosted by ITS)                       │
│                                                          │
│   Tools available to Claude:                             │
│     • search_kb(query) → top results with snippets       │
│     • get_page(page_id) → full article                   │
│                                                          │
│   Backed by:                                             │
│     • Markdown copies of Confluence pages                │
│     • SQLite full-text search index                      │
│     • LLM-derived classification (type, audience, tags)  │
└─────────────────────────┬────────────────────────────────┘
                          │
                          │  scheduled sync (every 1–6 hours)
                          ▼
            Confluence Cloud — read-only service account
            answers.atlassian.syr.edu
```

**Key properties:**

- **Read-only.** The service never writes to Confluence. Authors and admins keep full control.
- **No author workflow change.** ITS staff continue writing in Confluence. Department-specific hierarchies stay intact. The service adapts to existing chaos rather than imposing order.
- **No LLM cost on our side.** The MCP server only searches and retrieves. The LLM (Claude) is on the student's side, billed to SU's existing Enterprise Claude contract.
- **Citations always.** Every answer references the source Confluence page by link. Students can verify, and the link drives traffic back to canonical docs.

---

## How content gets classified (the chaos problem)

Departments author in their own way. We can't enforce structure. Instead:

| At ingestion of each page, we auto-derive: | How |
|---|---|
| `type` (how-to, reference, faq, concept, policy) | Heuristic on title + LLM classification |
| `audience` (student, staff, faculty, internal-its) | LLM classification + Confluence space inheritance |
| `tools` (claude, copilot, gemini, m365, etc.) | Keyword match + LLM |
| `tags` (free-form topical tags) | LLM extraction |
| `last_reviewed`, `version` | Pulled directly from Confluence metadata |

Classification cost: roughly $0.001 per page using a small model. One-time bulk classification of the full SU Confluence (~1,000–2,000 pages, estimate) is **<$5 total**. Re-classification on page changes is rounding error.

Classification is stored in markdown frontmatter alongside each page. Human review for top-100 most-queried pages; default-trust for the long tail.

---

## Access policy — decision needed

**Recommendation: Tier A.** Matches SU Enterprise Claude's existing access model.

| Tier | Who has access | Notes |
|---|---|---|
| **A. All SU Enterprise Claude users** ✅ | Every student, faculty, staff member with an SU Enterprise Claude account | Matches Claude rollout; widest impact; assumes Confluence content is appropriate for the full audience |
| B. Staff + faculty only | Faculty/staff with SU Enterprise Claude | More conservative; excludes the largest user group (students) |
| C. Phased — staff first | Open to staff/faculty for 4–6 weeks, then expand to students | Lower-risk pilot, but doubles project timeline |

**Important:** Access is determined by SU Enterprise Claude account ownership, **not** by Claude client type. The select group with Claude Code access will use the service via Claude Code; everyone else uses it via Claude web/Desktop. Same backend, same content, same auth.

**Audience filtering still applies inside Tier A.** A student asking via Claude won't see articles classified `audience: internal-its` — the search filters those out automatically based on the requesting user's role (derived from NetID/SSO group).

### Open question for the team

**Does "SU Enterprise Claude users" map cleanly to a single SSO group we can check?** If yes, auth is simple — verify membership at request time. If membership is fragmented across multiple groups (e.g., active students vs. paid faculty), we need to enumerate the allowed groups for the audience filter.

---

## Costs — decision needed

| Category | Estimate | Notes |
|---|---|---|
| **Hosting (compute)** | $10–30/month, or $0 if on SU infrastructure | Small VM (2 vCPU, 4 GB RAM) is sufficient. Linode/DO/Hetzner viable as prototype. Long-term should move to SU-managed infra. |
| **Storage** | <$1/month | ~1 GB markdown + ~200 MB search index for the full SU Confluence. |
| **One-time LLM classification (bulk)** | <$5 | Classifying every existing page once at startup. |
| **Ongoing LLM classification (deltas)** | <$1/month | Only changed pages get re-classified. |
| **LLM for student queries** | **$0** on this project | The student's own Enterprise Claude account pays. SU already has the contract. |
| **Atlassian API usage** | $0 | Free for personal API tokens / service accounts within published rate limits. |
| **Engineering time** | Intern hours (Shahaan, this summer) | Build + initial pilot. Maintenance afterward TBD — see "Open questions." |

**Total operating cost in steady state: <$50/month.** Likely closer to $0 if hosted on SU infrastructure.

The model is unusual in that **per-query marginal cost is zero from this project's perspective.** Every additional student using the service costs SU nothing extra beyond what they're already paying for Enterprise Claude.

### Open questions for the team

1. **Whose budget owns the hosting line item?** ITS operating, an existing AI/innovation budget, or my internship's discretionary?
2. **Long-term ownership of hosting** — when I roll off in August, who runs the server? See "Sustainability."
3. **Are we comfortable with a one-time $5 LLM classification spend** on an external API (Anthropic), or does that need procurement review?

---

## Staleness and content quality

Articles are never auto-archived. Confluence remains the authoring system; whatever's published there is searchable, regardless of age.

**For students** (in search results):
- Articles appear normally based on relevance
- Each result links to the source Confluence page
- **No staleness signals shown to students** — they're not asked to evaluate document age; they get the best available answer with a link to verify

**For ITS staff** (internal dashboard, future):
- Articles with `last_reviewed > 12 months ago` are flagged
- Weekly digest to article owners listing their stale articles
- Quarterly KB audit driven by usage data
- **Decision on retention/archival policy deferred to ITS** — we surface the signal; ITS sets the rule

---

## Implementation timeline

| Weeks | Milestone | Decision gate |
|---|---|---|
| 0–1 | This report; auth and infra alignment | Access tier; budget owner |
| 1–2 | Phase A complete: prototype on ITSAI subset (28 pages, working) — already largely done | Show-and-tell to ITS team |
| 3–5 | Phase B build: server-side store, FTS search, classification pipeline, HTTPS MCP, auth | Pilot user list |
| 6–8 | Pilot with 5–10 ITS staff via Enterprise Claude; iterate on quality | Expand to faculty? Expand to students? |
| 9–10 | Wider rollout or scope down, depending on pilot | Go / no-go for student access |
| 11–12 | Final report, knowledge transfer, sustainability plan | Hand-off owner |

The biggest risk to this timeline is **scope creep** into perfect classification, comprehensive RBAC, or complex sync. Holding the line on "pilot-quality by August" is the right posture; production hardening is a fall semester project.

---

## Other risks and mitigations

| Risk | Mitigation |
|---|---|
| Classification quality is uneven across departments | Tunable per-space rules; human spot-check on top-queried pages; system improves with usage data |
| Confluence service account credentials leak | Stored in cloud secret manager (AWS Parameter Store, Azure Key Vault, or SU equivalent); never in code; rotated 90-day default |
| Restricted content gets indexed | Service account permissions mirror "what's safe to surface"; audience filter checks at query time |
| Anthropic changes MCP protocol | Backwards compatibility has been good; we pin SDK version |
| Confluence custom-domain (`answers.atlassian.syr.edu`) needs SDK workarounds | Already identified in prototype build; using direct REST API with HTTP Basic auth on `/wiki/` path |
| When Shahaan rolls off in August, project dies | See "Sustainability" below |

---

## Sustainability after the intern rolls off

This is the question that matters most for long-term value, and it's not technical:

1. **Code:** Open-sourced internally on SU GitHub or BitBucket. Documented enough that another ITS engineer can run it.
2. **Operations:** Sync worker is set-and-forget; mean failure mode is "Confluence API throws 5xx for an hour, retry succeeds." Should require <2 hours/month of operational attention in steady state.
3. **Content quality:** Owned by ITS staff who already own Confluence content. The KB is a *view* on their work, not an additional workstream.
4. **Successor:** Ideal next-summer intern continuation if the pilot proves out. Specific items for handoff (classification quality improvement, RBAC hardening, UI for staff dashboard).

**My ask: identify a named ITS owner for the service before I roll off**, even if they're hands-off. Someone who can decide when to revoke access, rotate creds, or sunset the service.

---

## What we need from this meeting

In priority order:

1. **Sign-off on Tier A access policy** (all SU Enterprise Claude users), or counter-proposal
2. **Budget owner for hosting** (or commitment to SU-managed infra)
3. **Named ITS owner for service sustainability** (post-August)
4. **Confirmation that one-time ~$5 LLM classification spend is OK** without procurement involvement
5. **Verification that "all SU Enterprise Claude users" maps to a single, queryable SSO group** (otherwise we list groups)

Everything else (sync cadence, search ranking, classification thresholds, etc.) is engineering detail I'll handle and report on in the show-and-tell.

---

## Appendix: technical specifics

For ITS engineering folks who want detail:

- **Language/framework:** Python 3.12, FastMCP for MCP server, httpx for Confluence API, SQLite FTS5 for search, BeautifulSoup + markdownify for storage→Markdown conversion
- **Transport:** HTTPS / SSE (Server-Sent Events) MCP. Stdio version exists for local dev.
- **Auth flow:** Atlassian: service account with read-only access to in-scope spaces, HTTP Basic with API token. Student-facing: identity headers from SU Enterprise Claude verifying NetID/group membership.
- **Hosting target:** Linux container, ~200 MB image, no GPU, no persistent connections. Trivially deployable.
- **Observability:** Structured logs to stdout (token-redacted); /health and /metrics endpoints; query log to SQLite for usage analytics.
- **Failure modes:** Confluence unreachable → serve stale cache, log; service account revoked → return clear error to MCP clients; index corruption → rebuild from markdown source.

A separate technical document covers what's been built in the prototype (Phase A) and details the auth quirks of SU's custom-domain Confluence Cloud.
