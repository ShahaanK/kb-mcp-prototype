# VISION.md

## Current Vision

### Project: SU AI Knowledge-Base MCP Service

**Primary Stakeholder:** Syracuse University Enterprise Claude users (every student, faculty, and staff member with an SU Enterprise Claude account) who ask SU-specific questions through their existing Claude client and need answers grounded in SU's actual documentation rather than generic training data.

**Secondary Stakeholders:**
- Information Technology Services (operational ownership, audit alignment, sustainability)
- Aaron Starr's team (existing Claude governance pipeline; our logs should integrate)
- Confluence content authors (their work becomes more discoverable without workflow change)
- The Clementine and Cowork programs (precedents we align with on trustee model and audit coverage)

**Problem Statement:**
Syracuse's Confluence instance (`answers.atlassian.syr.edu`) contains the canonical IT documentation for the university, but suffers from three frictions. Discovery is poor because native keyword search ranks badly. Hierarchy is idiosyncratic because each department authors independently with different conventions, and standardization isn't realistic. And students don't read documentation; they ask questions through SU Enterprise Claude. Today, those questions get answered from Claude's general training data, which is wrong, outdated, or generic for SU-specific topics like Claude Code access, FERPA-compliant tool use, and Cowork enablement.

**Solution:**
A read-only Model Context Protocol (MCP) server that any SU Enterprise Claude client can connect to. The server syncs SU's Confluence content to local Markdown, indexes it with SQLite FTS5 plus LLM-derived classification metadata (type, audience, tools, tags), and exposes three tools to Claude clients: `search_kb`, `get_page`, and `status`. Authentication is via JWT bearer tokens issued by SU's SSO identity provider; audience filtering is hard-enforced server-side from the authenticated user's role, so the language model can narrow access but never widen it. Every answer cites the source Confluence URL, driving traffic back to canonical docs while letting users verify currency.

Operating cost is projected under $50/month in steady state, with zero marginal cost per query because language-model inference happens inside the user's own Claude session billed against the existing SU Enterprise Claude contract.

---

## Version History

### Version 2.0 — Pivot to Multi-User MCP Service for SU Community (2026-05-09)

**Project: SU AI Knowledge-Base MCP Service**

**Primary Stakeholder:** Syracuse University Enterprise Claude users.

**Problem Statement (V2):** Confluence search is poor; SU students and staff already use Enterprise Claude for IT questions but get generic, non-SU-specific answers; routing Claude's answers through SU's own documentation with citations would dramatically improve quality without changing author workflows.

**Solution (V2):** Remote MCP service with JWT-authenticated access for all SU Enterprise Claude users, audience-filtered for internal-ITS content.

**Change Reason (2026-05-09):** After the Phase A prototype confirmed feasibility, became clear that:

1. The personal-Obsidian framing wasn't the right UX for the broader value the technology could deliver — every student installing Obsidian and syncing a 500MB+ vault wasn't viable
2. Claude reads Markdown source directly; Obsidian's rendering layer wasn't needed for the actual use case
3. SU Enterprise Claude is already deployed campus-wide; routing through MCP reaches the entire community with zero additional client install
4. Per-query marginal cost is zero from this project's perspective because the LLM inference is on the student's already-paid Enterprise Claude account
5. Confluence remains canonical for authoring; the MCP service is a read-only consumer that adapts to existing departmental chaos rather than imposing structure

The Obsidian-vault prototype is retained for personal use during content iteration but is explicitly not in the production architecture.

---

### Version 1.0 — Initial Vision (2026-04 approx.)

**Project: Personal Obsidian Vault for SU AI Documentation**

**Primary Stakeholder:** Shahaan Khan (the intern), who needed a personal second brain to learn SU's AI ecosystem during onboarding.

**Problem Statement (V1):** Reading SU's Confluence documentation about the AI tool stack (Claude, Copilot, Gemini, NotebookLM, mentorAI, Clementine) page-by-page in a browser was slow and disconnected. Wanted a unified searchable corpus where Claude Code could answer questions across the full content.

**Solution (V1):** Export 28 pages from the ITSAI Confluence space using an off-the-shelf tool (`confluence-markdown-exporter`), convert to Obsidian-flavored Markdown with frontmatter, store in a personal vault, and query via Claude Code.

**Change Reason (2026-05-09):** See V2.0 above. Personal-vault scope superseded by community-MCP scope after feasibility was proven.

---

### Pre-Vision Context

The project began as part of Shahaan's summer 2026 internship at SU's Blackstone LaunchPad, originally framed as "build a tool to help the intern team understand SU's AI deployment." The Obsidian-vault prototype was the first concrete artifact. The pivot to a multi-user MCP service emerged organically once the technical feasibility of Confluence-to-Markdown-to-Claude was confirmed and the team recognized the broader value to the SU community.
