"""Centralized logging configuration.

Key invariants:
- All logs go to stderr (never stdout — that's reserved for MCP JSON-RPC).
- The API token never appears in any log line, even at DEBUG level.
- Format is consistent and machine-parseable.
"""
from __future__ import annotations

import logging
import re
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from su_kb_mcp.config import Settings


class TokenRedactingFilter(logging.Filter):
    """Strip anything that looks like an Atlassian API token from log records.

    Atlassian classic tokens start with `ATATT3` and are ~192 chars of base64-ish.
    We also defensively redact anything passed as the password in a Basic auth
    string (`Basic <b64>`).
    """

    _PATTERNS = [
        re.compile(r"ATATT3[A-Za-z0-9_\-]{20,}={0,2}"),
        re.compile(r"Basic\s+[A-Za-z0-9+/=]{20,}"),
    ]

    def filter(self, record: logging.LogRecord) -> bool:  # noqa: D401
        msg = record.getMessage()
        for pat in self._PATTERNS:
            msg = pat.sub("[REDACTED]", msg)
        record.msg = msg
        record.args = ()
        return True


def configure_logging(settings: Settings | None = None) -> None:
    """Set up root logger. Call once at startup.

    Idempotent — safe to call from CLI entry points and tests.
    """
    level_name = settings.log_level if settings else "INFO"
    level = getattr(logging, level_name)

    root = logging.getLogger()
    root.setLevel(level)

    # Remove any existing handlers (e.g. from a previous configure)
    for h in list(root.handlers):
        root.removeHandler(h)

    handler = logging.StreamHandler(stream=sys.stderr)
    handler.setLevel(level)
    handler.setFormatter(
        logging.Formatter(
            fmt="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S",
        )
    )
    handler.addFilter(TokenRedactingFilter())
    root.addHandler(handler)

    # Tame httpx's noisy INFO logs
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
