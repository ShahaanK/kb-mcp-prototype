"""JWT user-context extraction and audience computation.

This module is the policy layer for "given a validated JWT, what is this
user allowed to see?" It does NOT validate the JWT itself — that's
FastMCP's JWTVerifier. By the time we get here, the token is already
trusted; we just translate its claims into the audience set that gets
hard-filtered into search queries.

Key principle (per Julian's F2): audience filtering is a SQL hard filter
on a server-derived value. The MCP tool's `filter_audience` parameter,
if the LLM passes one, can only NARROW the user's allowed audience —
never widen it. A student asking the LLM to "include internal-its results"
is not honored because we intersect the LLM's request with the user's role.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from su_kb_mcp.config import Settings

log = logging.getLogger(__name__)


# Universe of audience values that classification produces.
ALL_AUDIENCES = frozenset({"student", "staff", "faculty", "internal-its"})


@dataclass(frozen=True)
class UserContext:
    """Who is making this request, and what are they allowed to see?

    - `netid`: the user's Syracuse NetID, taken from the JWT `sub` claim.
      Used in logs and rate-limiting.
    - `groups`: raw group identifiers from the JWT (e.g., Entra group names
      or AD group strings). Used to compute `effective_audience`.
    - `effective_audience`: the audience tiers this user is allowed to query.
      Set on construction; never mutated.
    - `is_authenticated`: True if this context came from a validated JWT;
      False for unauthenticated/local-dev mode (where the user gets the
      "student-only" default audience).
    """

    netid: str
    groups: frozenset[str] = field(default_factory=frozenset)
    effective_audience: frozenset[str] = field(default_factory=frozenset)
    is_authenticated: bool = False

    def narrow_to(self, requested: frozenset[str] | set[str] | None) -> frozenset[str]:
        """Intersect the user's allowed audience with what the LLM requested.

        If `requested` is None or empty, returns the user's full allowed set.
        Otherwise returns the intersection — the LLM can narrow but never widen.
        """
        if not requested:
            return self.effective_audience
        return self.effective_audience & frozenset(requested)


# ── Construction ────────────────────────────────────────────────────────────


def context_from_jwt_claims(claims: dict, settings: Settings) -> UserContext:
    """Build a UserContext from validated JWT claims.

    `claims` is the decoded JWT body (`sub`, `groups`, `roles`, etc.). The
    JWT itself was validated by FastMCP's JWTVerifier before this is called.

    Audience computation:
      - Always at least 'student' (every authenticated SU user is at least
        a student-tier reader)
      - If the user is in the configured staff groups: also 'staff' and 'faculty'
      - If the user is in the configured internal-its groups: also 'internal-its'
    """
    netid = str(claims.get("sub") or claims.get("preferred_username") or "unknown")

    raw_groups = claims.get(settings.mcp_roles_claim) or []
    if isinstance(raw_groups, str):
        raw_groups = [raw_groups]
    groups = frozenset(str(g) for g in raw_groups)

    internal_its_groups = frozenset(settings.mcp_internal_its_groups)
    staff_groups = frozenset(settings.mcp_staff_groups)

    audience: set[str] = {"student"}  # baseline: every authenticated user
    if groups & staff_groups:
        audience |= {"staff", "faculty"}
    if groups & internal_its_groups:
        audience |= {"staff", "faculty", "internal-its"}

    return UserContext(
        netid=netid,
        groups=groups,
        effective_audience=frozenset(audience),
        is_authenticated=True,
    )


def dev_mode_context() -> UserContext:
    """Default context when auth is off (local stdio dev).

    Treats the caller as student-tier so we don't accidentally surface
    internal content during development. To test broader access in dev,
    set `MCP_AUTH_MODE=jwt` and mint a dev token via `su-kb mint-jwt`.
    """
    return UserContext(
        netid="dev-local",
        groups=frozenset(),
        effective_audience=frozenset({"student"}),
        is_authenticated=False,
    )


# ── Audience-string adapter ─────────────────────────────────────────────────


def audience_set_to_db_pattern(audience: frozenset[str]) -> list[str]:
    """Convert an audience set to the LIKE patterns used by IndexStore.search.

    The current IndexStore.search takes a single `filter_audience` string that
    becomes `LIKE %value%`. For an audience SET we need to OR multiple LIKEs,
    which the current search interface doesn't support directly. This helper
    returns the list of patterns; the calling code is responsible for stitching
    them into the right SQL (or for upgrading IndexStore.search to accept a list).

    Returned strings have NO % wildcards added — callers add them as needed.
    """
    return sorted(audience)
