"""MCP server exposing the SU KB to Claude clients.

Phase 4 scope: stdio + HTTP transports, off + JWT auth modes. Audience filter
is hard-enforced from the authenticated user's effective audience set,
regardless of what the LLM passes.

Modes (set via env):
- MCP_TRANSPORT=stdio + MCP_AUTH_MODE=off  → local dev. Default.
- MCP_TRANSPORT=http  + MCP_AUTH_MODE=jwt  → pilot. Required for remote.

Other combinations are validated and rejected at startup with a clear error.

Three tools exposed (unchanged from Phase 3):
- search_kb(query, limit, filter_type, filter_audience) → ranked hits
- get_page(page_id) → full markdown content
- status() → service health

Usage:
    # Local dev (current behavior, unchanged):
    uv run su-kb-mcp-server

    # Remote pilot (requires MCP_AUTH_MODE=jwt and JWT settings):
    MCP_TRANSPORT=http MCP_AUTH_MODE=jwt uv run su-kb-mcp-server
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Literal

from fastmcp import Context, FastMCP

from su_kb_mcp.auth import UserContext, context_from_jwt_claims, dev_mode_context
from su_kb_mcp.config import load_settings
from su_kb_mcp.index import IndexStore
from su_kb_mcp.logging_setup import configure_logging

log = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# Startup
# ─────────────────────────────────────────────────────────────────────────────


_settings = load_settings()
configure_logging(_settings)

# Validate the auth/transport combination before we register tools.
_config_errors = _settings.validate_mcp_auth_consistency()
if _config_errors:
    for err in _config_errors:
        log.error("Config error: %s", err)
    log.error("Refusing to start with inconsistent MCP auth config.")
    sys.exit(2)


def _build_server() -> FastMCP:
    """Construct the FastMCP instance with auth wired up if applicable."""
    server_kwargs: dict = {}

    if _settings.mcp_auth_mode == "jwt":
        try:
            from fastmcp.server.auth import JWTVerifier, RemoteAuthProvider
        except ImportError as e:
            log.error(
                "JWT auth mode requires fastmcp>=3.0 with auth extras: %s", e
            )
            sys.exit(2)

        verifier = JWTVerifier(
            jwks_uri=_settings.mcp_jwks_url,
            issuer=_settings.mcp_jwt_issuer,
            audience=_settings.mcp_jwt_audience,
        )
        server_kwargs["auth"] = RemoteAuthProvider(token_verifier=verifier)
        log.info(
            "JWT auth enabled (jwks=%s issuer=%s)",
            _settings.mcp_jwks_url,
            _settings.mcp_jwt_issuer,
        )
    else:
        log.warning(
            "MCP_AUTH_MODE=off — server is unauthenticated. "
            "Only safe over stdio on a trusted machine."
        )

    return FastMCP("su-kb", **server_kwargs)


mcp = _build_server()


# ─────────────────────────────────────────────────────────────────────────────
# User-context resolution
# ─────────────────────────────────────────────────────────────────────────────


async def _user_for(ctx: Context | None) -> UserContext:
    """Get the calling user's effective audience.

    With JWT auth on, we extract claims from the access token via the FastMCP
    Context. With auth off (stdio dev), we fall back to dev_mode_context()
    which gives student-tier access.
    """
    if _settings.mcp_auth_mode != "jwt" or ctx is None:
        return dev_mode_context()

    try:
        token = ctx.get_access_token()
        if token is None:
            log.warning("JWT mode but no access token on request")
            return dev_mode_context()
        # FastMCP's access token exposes decoded claims via `.claims`
        claims = getattr(token, "claims", None) or {}
        if not claims:
            log.warning("Access token had no decoded claims")
            return dev_mode_context()
        return context_from_jwt_claims(claims, _settings)
    except Exception as e:
        log.exception("Failed to extract user context: %s", e)
        return dev_mode_context()


# ─────────────────────────────────────────────────────────────────────────────
# search_kb
# ─────────────────────────────────────────────────────────────────────────────


@mcp.tool()
async def search_kb(
    query: str,
    limit: int = 5,
    filter_type: Literal["how-to", "reference", "faq", "concept", "policy"] | None = None,
    filter_audience: Literal["student", "staff", "faculty", "internal-its"] | None = None,
    ctx: Context | None = None,
) -> dict:
    """Search Syracuse University's IT knowledge base.

    Returns ranked results from SU's Confluence documentation about Claude,
    Copilot, Gemini, NotebookLM, mentorAI, Clementine, and other AI tools at SU.
    Each result has a title, snippet, source URL, and classified metadata.

    Use this tool whenever the user asks an SU-specific question about AI tools,
    data policies, getting access, or how-to instructions. Even if you think you
    know the answer from training data, search first — SU's policies and
    procedures may differ from generic answers.

    IMPORTANT: When you use information from a result, cite the source_url in
    your answer. Users need to verify against the canonical Confluence page.

    Args:
        query: Natural-language search query. Examples: "claude code setup",
            "FERPA compliance", "how do I get the Claude API".
        limit: Maximum results to return. Default 5; max useful is ~10.
        filter_type: Restrict to a single document type.
        filter_audience: Restrict to content for a specific audience. NOTE:
            this can only narrow the user's allowed audience set — it cannot
            grant access to content the user isn't authorized to read.

    Returns:
        Dict with 'query', 'count', and 'results'. Each result has page_id,
        title, snippet (matches in «»), source_url, type, audience, tools.
    """
    user = await _user_for(ctx)

    # Hard filter: intersect what the user is allowed to see with what the
    # LLM asked for. If the LLM asked for nothing specific, use the full
    # allowed set. If the LLM asked for something outside the allowed set,
    # the intersection is empty and we'll return zero results.
    requested: frozenset[str] | None = None
    if filter_audience:
        requested = frozenset({filter_audience})

    effective = user.narrow_to(requested)

    log.info(
        "search_kb netid=%s query=%r limit=%d filter_type=%s "
        "requested_audience=%s allowed_audience=%s effective=%s",
        user.netid, query, limit, filter_type,
        list(requested) if requested else None,
        sorted(user.effective_audience),
        sorted(effective),
    )

    if not effective:
        return {"query": query, "count": 0, "results": []}

    store = IndexStore(_settings.index_db_path)
    hits = store.search(
        query,
        limit=min(limit, 20),
        filter_type=filter_type,
        filter_audience=effective,
    )

    return {
        "query": query,
        "count": len(hits),
        "results": [
            {
                "page_id": h.page_id,
                "title": h.title,
                "snippet": h.snippet,
                "source_url": h.source_url,
                "type": h.type,
                "audience": h.audience,
                "tools": h.tools,
            }
            for h in hits
        ],
    }


# ─────────────────────────────────────────────────────────────────────────────
# get_page
# ─────────────────────────────────────────────────────────────────────────────


@mcp.tool()
async def get_page(page_id: str, ctx: Context | None = None) -> dict:
    """Fetch the full Markdown content of a knowledge-base page by ID.

    Use this after `search_kb` returns a relevant result and you need the
    full page content. The search snippets are truncated; this tool gives
    you the complete article.

    IMPORTANT: When you use information from this page, cite the source_url
    in your answer.

    Args:
        page_id: The numeric Confluence page ID, as returned by search_kb.

    Returns:
        Dict with title, full markdown, source_url, and classification metadata.
        If the page_id doesn't exist OR the calling user is not authorized to
        see it, returns {'error': 'page_not_found', 'page_id': '<id>'}. We
        deliberately conflate the two cases so the existence of restricted
        pages doesn't leak via the error response.
    """
    user = await _user_for(ctx)

    store = IndexStore(_settings.index_db_path)
    with store.connect() as conn:
        row = conn.execute(
            """
            SELECT page_id, title, source_url, local_path, space, version,
                   classified_type, classified_audience, classified_tools,
                   classified_tags
            FROM pages WHERE page_id = ?
            """,
            (page_id,),
        ).fetchone()

    if not row:
        return {"error": "page_not_found", "page_id": page_id}

    # Audience enforcement: the page's classified_audience must intersect the
    # user's effective audience. If not, treat as if the page doesn't exist
    # (don't leak the page's existence to unauthorized users).
    page_audience = frozenset(
        a for a in (row["classified_audience"] or "").split("|") if a
    )
    if page_audience and not (page_audience & user.effective_audience):
        log.info(
            "get_page DENIED netid=%s page=%s page_aud=%s user_aud=%s",
            user.netid, page_id,
            sorted(page_audience), sorted(user.effective_audience),
        )
        return {"error": "page_not_found", "page_id": page_id}

    md_path = Path(_settings.output_dir) / row["local_path"]
    try:
        markdown = md_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        log.warning("Markdown file missing for page %s: %s", page_id, md_path)
        return {
            "error": "file_missing",
            "page_id": page_id,
            "expected_path": str(md_path),
        }

    log.info("get_page netid=%s page=%s", user.netid, page_id)

    return {
        "page_id": row["page_id"],
        "title": row["title"],
        "source_url": row["source_url"],
        "space": row["space"],
        "version": row["version"],
        "type": row["classified_type"],
        "audience": _split_pipe(row["classified_audience"]),
        "tools": _split_pipe(row["classified_tools"]),
        "tags": _split_pipe(row["classified_tags"]),
        "markdown": markdown,
    }


# ─────────────────────────────────────────────────────────────────────────────
# status
# ─────────────────────────────────────────────────────────────────────────────


@mcp.tool()
async def status(ctx: Context | None = None) -> dict:
    """Report the health of the SU KB service.

    Returns counts of indexed and classified pages and configuration summary.
    Use this if the user asks "is the knowledge base working" or to verify
    the service is reachable.
    """
    user = await _user_for(ctx)

    if not _settings.index_db_path.exists():
        return {
            "service": "su-kb",
            "ready": False,
            "reason": "index_not_built",
            "hint": "Run `su-kb sync` then `su-kb index` to populate.",
        }

    store = IndexStore(_settings.index_db_path)
    stats = store.stats()
    return {
        "service": "su-kb",
        "ready": stats["total_pages"] > 0,
        "indexed_pages": stats["total_pages"],
        "classified_pages": stats["classified_pages"],
        "unclassified_pages": stats["unclassified_pages"],
        "db_size_bytes": stats["db_size_bytes"],
        "spaces": _settings.confluence_spaces,
        "confluence_base_url": str(_settings.confluence_base_url),
        "auth_mode": _settings.mcp_auth_mode,
        "transport": _settings.mcp_transport,
        # User-context echo helps debug "why am I not seeing internal-its content"
        "your_netid": user.netid,
        "your_audience": sorted(user.effective_audience),
        "your_authenticated": user.is_authenticated,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Helpers + entry point
# ─────────────────────────────────────────────────────────────────────────────


def _split_pipe(value: str | None) -> list[str]:
    if not value:
        return []
    return [p for p in value.split("|") if p]


def main() -> int:
    """Entry point for `su-kb-mcp-server`."""
    log.info(
        "Starting SU KB MCP server (transport=%s, auth=%s)",
        _settings.mcp_transport, _settings.mcp_auth_mode,
    )
    log.info("Index: %s", _settings.index_db_path)
    log.info("Tools: search_kb, get_page, status")

    try:
        if _settings.mcp_transport == "http":
            log.info(
                "HTTP transport: binding to %s:%d",
                _settings.mcp_http_host, _settings.mcp_http_port,
            )
            mcp.run(
                transport="http",
                host=_settings.mcp_http_host,
                port=_settings.mcp_http_port,
            )
        else:
            mcp.run()  # stdio (default)
    except KeyboardInterrupt:
        log.info("Shutting down")
        return 0
    except Exception as e:
        log.exception("MCP server crashed: %s", e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
