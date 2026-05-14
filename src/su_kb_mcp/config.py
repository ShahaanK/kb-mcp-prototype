"""Configuration loaded from environment variables and .env."""
from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, HttpUrl, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """All runtime configuration for the SU KB MCP service."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Confluence auth ──────────────────────────────────────────────────────
    confluence_email: str = Field(...)
    confluence_api_token: SecretStr = Field(...)
    confluence_base_url: HttpUrl = Field(
        ...,
        description=(
            "Confluence REST API base URL. Use the api.atlassian.com gateway "
            "form per Atlassian RFC-35 (e.g., "
            "https://api.atlassian.com/ex/confluence/<cloud-id>/wiki). "
            "This is the URL used for all API calls; NOT for human-clickable "
            "links — see confluence_public_base_url for that."
        ),
    )
    confluence_public_base_url: HttpUrl = Field(
        default=HttpUrl("https://answers.atlassian.syr.edu/wiki"),
        description=(
            "Public-facing Confluence URL used to build source URLs that humans "
            "(and Claude clients) will click. Distinct from CONFLUENCE_BASE_URL "
            "which is the api.atlassian.com gateway used for REST calls. The "
            "gateway URL is correct for API operations (per RFC-35) but returns "
            "JSON when clicked in a browser, so it's not a useful citation URL."
        ),
    )
    # ── Sync scope ───────────────────────────────────────────────────────────
    confluence_spaces: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["ITSAI"],
    )
    confluence_skip_page_ids: Annotated[list[str], NoDecode] = Field(
        default_factory=list,
        description=(
            "Comma-separated Confluence page IDs to exclude from sync entirely. "
            "Useful for test pages or known-broken pages that shouldn't reach "
            "the index. Long-term we'd prefer a Confluence label like "
            "'do-not-index', but that requires author coordination — page ID "
            "filtering works today with no author action needed."
        ),
    )

    # ── I/O paths ────────────────────────────────────────────────────────────
    output_dir: Path = Field(default=Path("./output"))
    index_db_path: Path = Field(
        default=Path("./.su-kb/index.db"),
        description="SQLite database for the search index.",
    )

    # ── Classifier (Phase 2 — optional) ──────────────────────────────────────
    anthropic_api_key: SecretStr | None = Field(default=None)
    classifier_model: str = Field(default="claude-haiku-4-5-20251001")

    # ── MCP server transport (Phase 4) ───────────────────────────────────────
    mcp_transport: Literal["stdio", "http"] = Field(
        default="stdio",
        description="Stdio for local-machine clients; HTTP for remote pilot.",
    )
    mcp_http_host: str = Field(default="127.0.0.1")
    mcp_http_port: int = Field(default=8765, ge=1, le=65535)

    # ── MCP authentication (Phase 4) ─────────────────────────────────────────
    mcp_auth_mode: Literal["off", "jwt"] = Field(
        default="off",
        description=(
            "'off' = no auth, caller fully trusted (only safe over stdio). "
            "'jwt' = require Bearer JWT validated by JWTVerifier against the "
            "configured JWKS endpoint. Use 'jwt' for any HTTP transport."
        ),
    )
    mcp_jwks_url: str | None = Field(
        default=None,
        description=(
            "JWKS endpoint URL for the IdP that issues our access tokens. "
            "Examples: SU SSO (TBD); Entra: "
            "https://login.microsoftonline.com/<tenant>/discovery/v2.0/keys"
        ),
    )
    mcp_jwt_issuer: str | None = Field(
        default=None,
        description="Expected `iss` claim. Entra: https://login.microsoftonline.com/<tenant>/v2.0",
    )
    mcp_jwt_audience: str | None = Field(
        default=None,
        description=(
            "Expected `aud` claim. Entra format: api://<client-id>/.default"
        ),
    )

    # ── MCP role-to-audience mapping (Phase 4) ───────────────────────────────
    mcp_roles_claim: str = Field(
        default="groups",
        description=(
            "JWT claim name that carries group/role memberships. "
            "Entra: 'groups'. Shibboleth: typically 'eduPersonAffiliation'."
        ),
    )
    mcp_internal_its_groups: Annotated[list[str], NoDecode] = Field(
        default_factory=list,
        description=(
            "Comma-separated list of group IDs that grant 'internal-its' access. "
            "Typically a small list of ITS-staff groups."
        ),
    )
    mcp_staff_groups: Annotated[list[str], NoDecode] = Field(
        default_factory=list,
        description=(
            "Comma-separated list of group IDs that grant 'staff' + 'faculty' "
            "access (but not internal-its)."
        ),
    )

    # ── Dev JWT minting (Phase 4 — dev only) ─────────────────────────────────
    mcp_dev_jwt_secret: SecretStr | None = Field(
        default=None,
        description=(
            "Symmetric secret for HS256-signed dev JWTs. Only used by "
            "`su-kb mint-jwt`; never used by the production verifier. Setting "
            "this in production is a misconfiguration."
        ),
    )

    # ── Operational ──────────────────────────────────────────────────────────
    log_level: str = Field(default="INFO")
    http_concurrency: int = Field(default=5, ge=1, le=20)
    http_timeout_seconds: float = Field(default=30.0, gt=0)
    http_max_retries: int = Field(default=5, ge=0, le=10)

    # ── Validators ───────────────────────────────────────────────────────────

    @field_validator(
        "confluence_spaces", "confluence_skip_page_ids",
        "mcp_internal_its_groups", "mcp_staff_groups",
        mode="before",
    )
    @classmethod
    def _split_csv(cls, v: object) -> object:
        if isinstance(v, str):
            return [s.strip() for s in v.split(",") if s.strip()]
        return v

    @field_validator("confluence_base_url", "confluence_public_base_url")
    @classmethod
    def _no_trailing_slash(cls, v: HttpUrl) -> HttpUrl:
        return HttpUrl(str(v).rstrip("/"))

    @field_validator("log_level")
    @classmethod
    def _valid_log_level(cls, v: str) -> str:
        v = v.upper()
        if v not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError(f"Invalid LOG_LEVEL: {v}")
        return v

    # ── Convenience ──────────────────────────────────────────────────────────

    @property
    def api_root(self) -> str:
        return f"{str(self.confluence_base_url).rstrip('/')}/rest/api"

    def basic_auth(self) -> tuple[str, str]:
        return (self.confluence_email, self.confluence_api_token.get_secret_value())

    def has_anthropic_key(self) -> bool:
        return self.anthropic_api_key is not None and bool(
            self.anthropic_api_key.get_secret_value()
        )

    def validate_mcp_auth_consistency(self) -> list[str]:
        """Return a list of error messages if the MCP auth config is inconsistent.

        Examples of inconsistency:
        - HTTP transport with auth_mode=off (would expose tools without auth)
        - auth_mode=jwt without jwks_url, issuer, or audience
        - Both staff_groups and internal_its_groups empty (no users can see
          anything but student-tier content — possibly intended but worth a warning)
        """
        errors: list[str] = []
        if self.mcp_transport == "http" and self.mcp_auth_mode == "off":
            errors.append(
                "MCP_TRANSPORT=http with MCP_AUTH_MODE=off is unsafe — "
                "anyone on the network could call your tools. Set "
                "MCP_AUTH_MODE=jwt for HTTP."
            )
        if self.mcp_auth_mode == "jwt":
            missing = [
                name for name, value in [
                    ("MCP_JWKS_URL", self.mcp_jwks_url),
                    ("MCP_JWT_ISSUER", self.mcp_jwt_issuer),
                    ("MCP_JWT_AUDIENCE", self.mcp_jwt_audience),
                ]
                if not value
            ]
            if missing:
                errors.append(
                    f"MCP_AUTH_MODE=jwt requires: {', '.join(missing)}"
                )
        return errors


def load_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
