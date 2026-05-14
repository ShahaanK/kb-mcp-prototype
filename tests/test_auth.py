"""Tests for the auth module — pure policy logic, no JWT validation here."""
from __future__ import annotations

import pytest

from su_kb_mcp.auth import (
    UserContext,
    context_from_jwt_claims,
    dev_mode_context,
)
from su_kb_mcp.config import Settings


def make_settings(**overrides) -> Settings:
    """Build a Settings instance bypassing .env discovery."""
    defaults = dict(
        confluence_email="test@example.edu",
        confluence_api_token="dummy-token",
        confluence_base_url="https://example.atlassian.net/wiki",
        confluence_spaces=["TEST"],
        log_level="WARNING",
        mcp_roles_claim="groups",
        mcp_internal_its_groups=["its-staff", "its-engineers"],
        mcp_staff_groups=["faculty", "staff-general"],
    )
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


# ── dev_mode_context ────────────────────────────────────────────────────────


def test_dev_mode_gives_student_only():
    ctx = dev_mode_context()
    assert ctx.effective_audience == frozenset({"student"})
    assert ctx.is_authenticated is False
    assert ctx.netid == "dev-local"


# ── context_from_jwt_claims ─────────────────────────────────────────────────


def test_no_groups_gives_student_baseline():
    s = make_settings()
    ctx = context_from_jwt_claims({"sub": "alice"}, s)
    assert ctx.netid == "alice"
    assert ctx.effective_audience == frozenset({"student"})
    assert ctx.is_authenticated is True


def test_staff_group_grants_staff_and_faculty():
    s = make_settings()
    ctx = context_from_jwt_claims(
        {"sub": "bob", "groups": ["faculty"]}, s
    )
    assert ctx.effective_audience == frozenset({"student", "staff", "faculty"})
    assert "internal-its" not in ctx.effective_audience


def test_its_group_grants_full_access():
    s = make_settings()
    ctx = context_from_jwt_claims(
        {"sub": "carol", "groups": ["its-engineers"]}, s
    )
    assert ctx.effective_audience == frozenset({
        "student", "staff", "faculty", "internal-its"
    })


def test_preferred_username_fallback():
    """If `sub` is missing, fall back to preferred_username."""
    s = make_settings()
    ctx = context_from_jwt_claims(
        {"preferred_username": "dave"}, s
    )
    assert ctx.netid == "dave"


def test_string_groups_claim_normalized_to_list():
    """Some IdPs return groups as a single string, not a list."""
    s = make_settings()
    ctx = context_from_jwt_claims(
        {"sub": "eve", "groups": "its-staff"}, s
    )
    assert "internal-its" in ctx.effective_audience


def test_unknown_groups_ignored():
    """Groups not in either staff or its lists give only student access."""
    s = make_settings()
    ctx = context_from_jwt_claims(
        {"sub": "frank", "groups": ["random-club", "alumni"]}, s
    )
    assert ctx.effective_audience == frozenset({"student"})


def test_custom_roles_claim():
    """Shibboleth might use 'eduPersonAffiliation' instead of 'groups'."""
    s = make_settings(mcp_roles_claim="eduPersonAffiliation")
    ctx = context_from_jwt_claims(
        {"sub": "grace", "eduPersonAffiliation": ["faculty"]}, s
    )
    assert "faculty" in ctx.effective_audience


# ── narrow_to ────────────────────────────────────────────────────────────────


def test_narrow_to_none_returns_full_set():
    user = UserContext(
        netid="x",
        effective_audience=frozenset({"student", "staff", "faculty"}),
        is_authenticated=True,
    )
    assert user.narrow_to(None) == frozenset({"student", "staff", "faculty"})


def test_narrow_to_subset_works():
    user = UserContext(
        netid="x",
        effective_audience=frozenset({"student", "staff", "faculty"}),
        is_authenticated=True,
    )
    assert user.narrow_to(frozenset({"student"})) == frozenset({"student"})


def test_narrow_cannot_widen():
    """The LLM asking for internal-its when the user is a student gets empty."""
    user = UserContext(
        netid="student-user",
        effective_audience=frozenset({"student"}),
        is_authenticated=True,
    )
    # LLM asks for internal-its — user is a student — result is empty
    assert user.narrow_to(frozenset({"internal-its"})) == frozenset()


def test_narrow_with_partial_overlap():
    user = UserContext(
        netid="x",
        effective_audience=frozenset({"student", "staff"}),
        is_authenticated=True,
    )
    requested = frozenset({"staff", "internal-its"})
    assert user.narrow_to(requested) == frozenset({"staff"})


# ── validate_mcp_auth_consistency ────────────────────────────────────────────


def test_http_without_auth_is_rejected():
    s = make_settings(mcp_transport="http", mcp_auth_mode="off")
    errors = s.validate_mcp_auth_consistency()
    assert any("unsafe" in e for e in errors)


def test_jwt_without_jwks_is_rejected():
    s = make_settings(mcp_auth_mode="jwt")  # no JWKS/issuer/audience
    errors = s.validate_mcp_auth_consistency()
    assert any("MCP_JWKS_URL" in e for e in errors)


def test_stdio_with_off_is_fine():
    s = make_settings(mcp_transport="stdio", mcp_auth_mode="off")
    assert s.validate_mcp_auth_consistency() == []


def test_http_with_full_jwt_config_is_fine():
    s = make_settings(
        mcp_transport="http",
        mcp_auth_mode="jwt",
        mcp_jwks_url="https://example.com/.well-known/jwks.json",
        mcp_jwt_issuer="https://example.com/",
        mcp_jwt_audience="api://example/.default",
    )
    assert s.validate_mcp_auth_consistency() == []
