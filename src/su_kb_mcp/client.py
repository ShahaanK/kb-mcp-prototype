"""Confluence Cloud REST client.

Phase 1 endpoints we care about:
- GET /rest/api/content/{id}            — fetch a page with body + metadata
- GET /rest/api/content/{id}/child/page — list direct children of a page/folder
- GET /rest/api/content                 — list pages in a space (flat, paginated)
- GET /rest/api/space/{key}             — verify a space exists / sanity check

Design notes:
- Async httpx for concurrent fetches with a semaphore cap (config.http_concurrency).
- Tenacity retries on transient failures (5xx, network errors) with exponential backoff.
- 429 Too Many Requests honors the Retry-After header (Atlassian uses token-bucket).
- 401/403 fail fast — these aren't transient and shouldn't be retried.
- Never logs the token (the logging filter would catch it, but we don't even try).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, AsyncIterator

import httpx
from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from su_kb_mcp.config import Settings

log = logging.getLogger(__name__)

USER_AGENT = "su-kb-mcp/0.1 (Syracuse ITS)"


class ConfluenceAuthError(Exception):
    """401/403 from Confluence — token invalid or no permission."""


class ConfluenceNotFoundError(Exception):
    """404 from Confluence."""


class ConfluenceRateLimitError(Exception):
    """429 with no Retry-After we could honor, or repeated 429s."""


class ConfluenceClient:
    """Thin async wrapper around the Confluence Cloud REST API.

    Use as an async context manager:

        async with ConfluenceClient(settings) as client:
            page = await client.get_page("488210484")
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._semaphore = asyncio.Semaphore(settings.http_concurrency)
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> ConfluenceClient:
        self._client = httpx.AsyncClient(
            auth=settings_basic_auth(self._settings),
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            timeout=self._settings.http_timeout_seconds,
            follow_redirects=True,
        )
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    # ── Public API ───────────────────────────────────────────────────────────

    async def get_page(
        self,
        page_id: str,
        *,
        expand: str = "body.storage,version,space,ancestors,metadata.labels",
    ) -> dict[str, Any]:
        """Fetch a single page by ID, with body and metadata expanded."""
        return await self._get(f"/content/{page_id}", params={"expand": expand})

    async def list_children(
        self,
        parent_id: str,
        *,
        of_type: str = "page",
        expand: str = "version,space",
    ) -> AsyncIterator[dict[str, Any]]:
        """Yield direct children of a page or folder, paginated."""
        start, limit = 0, 100
        while True:
            data = await self._get(
                f"/content/{parent_id}/child/{of_type}",
                params={"start": start, "limit": limit, "expand": expand},
            )
            results = data.get("results", [])
            for r in results:
                yield r
            if data.get("size", 0) < limit:
                return
            start += limit

    async def list_pages_in_space(
        self,
        space_key: str,
        *,
        expand: str = "version,space,ancestors,metadata.labels",
    ) -> AsyncIterator[dict[str, Any]]:
        """Yield every page in a space, regardless of folder/page tree structure.

        This is the reliable way to enumerate a space's content on Confluence
        Cloud, which mixes pages and folders as separate content types. Walking
        the tree by 'child/page' alone misses pages that live under folders.

        Each yielded page includes an `ancestors` list (oldest first) so the
        hierarchy is preserved without depending on traversal.
        """
        start, limit = 0, 100
        while True:
            data = await self._get(
                "/content",
                params={
                    "spaceKey": space_key,
                    "type": "page",
                    "start": start,
                    "limit": limit,
                    "expand": expand,
                },
            )
            results = data.get("results", [])
            for r in results:
                yield r
            if data.get("size", 0) < limit:
                return
            start += limit

    async def get_space(self, space_key: str) -> dict[str, Any]:
        """Sanity check that a space exists and we can read it."""
        return await self._get(f"/space/{space_key}")

    async def verify_auth(self) -> bool:
        """Cheap auth check — used by `su-kb status` and at sync startup."""
        try:
            # /space/<first configured space> is the canonical Cloud probe
            first_space = self._settings.confluence_spaces[0]
            await self.get_space(first_space)
            return True
        except ConfluenceAuthError:
            return False
        except ConfluenceNotFoundError:
            log.warning(
                "Space %s not found — auth probably OK but space key wrong",
                first_space,
            )
            return True  # auth succeeded; misconfig is a separate concern

    # ── Internals ────────────────────────────────────────────────────────────

    async def _get(self, path: str, *, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """GET with retries, rate-limit handling, and consistent error mapping."""
        if self._client is None:
            raise RuntimeError("ConfluenceClient must be used as an async context manager")

        url = f"{self._settings.api_root}{path}"

        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(self._settings.http_max_retries),
            wait=wait_exponential(multiplier=1, min=1, max=30),
            retry=retry_if_exception_type((httpx.HTTPError, ConfluenceRateLimitError)),
            reraise=True,
        ):
            with attempt:
                async with self._semaphore:
                    log.debug("GET %s params=%s", path, params)
                    resp = await self._client.get(url, params=params)

                if resp.status_code == 429:
                    retry_after = _parse_retry_after(resp)
                    log.warning("429 from Confluence; sleeping %.1fs", retry_after)
                    await asyncio.sleep(retry_after)
                    raise ConfluenceRateLimitError(f"429 on {path}")

                if resp.status_code in (401, 403):
                    raise ConfluenceAuthError(
                        f"{resp.status_code} on {path}: "
                        f"check CONFLUENCE_EMAIL and CONFLUENCE_API_TOKEN"
                    )

                if resp.status_code == 404:
                    raise ConfluenceNotFoundError(f"404 on {path}")

                resp.raise_for_status()
                return resp.json()

        raise RuntimeError("unreachable")  # tenacity reraise=True covers this


def settings_basic_auth(s: Settings) -> tuple[str, str]:
    """Adapter so the client doesn't reach into SecretStr directly in __aenter__."""
    return s.basic_auth()


def _parse_retry_after(resp: httpx.Response) -> float:
    """Honor Retry-After header; fall back to a sensible default."""
    raw = resp.headers.get("Retry-After")
    if not raw:
        return 5.0
    try:
        return max(0.5, float(raw))
    except ValueError:
        # Could be an HTTP-date format; we just sleep a default rather than parse it
        return 10.0