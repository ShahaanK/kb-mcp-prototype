"""Configuration loaded from environment variables and .env."""
from __future__ import annotations

from pathlib import Path
from typing import Annotated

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
    confluence_base_url: HttpUrl = Field(...)

    # ── Sync scope ───────────────────────────────────────────────────────────
    confluence_spaces: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["ITSAI"],
    )

    # ── I/O paths ────────────────────────────────────────────────────────────
    output_dir: Path = Field(default=Path("./output"))
    index_db_path: Path = Field(
        default=Path("./.su-kb/index.db"),
        description="SQLite database for the search index.",
    )

    # ── Classifier (Phase 2 — optional) ──────────────────────────────────────
    anthropic_api_key: SecretStr | None = Field(
        default=None,
        description="Anthropic API key for LLM classification. Get one at console.anthropic.com.",
    )
    classifier_model: str = Field(
        default="claude-haiku-4-5-20251001",
        description="Anthropic model name for classification.",
    )

    # ── Operational ──────────────────────────────────────────────────────────
    log_level: str = Field(default="INFO")
    http_concurrency: int = Field(default=5, ge=1, le=20)
    http_timeout_seconds: float = Field(default=30.0, gt=0)
    http_max_retries: int = Field(default=5, ge=0, le=10)

    # ── Validators ───────────────────────────────────────────────────────────

    @field_validator("confluence_spaces", mode="before")
    @classmethod
    def _split_spaces(cls, v: object) -> object:
        if isinstance(v, str):
            return [s.strip() for s in v.split(",") if s.strip()]
        return v

    @field_validator("confluence_base_url")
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


def load_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
