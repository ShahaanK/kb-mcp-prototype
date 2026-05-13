"""Page-tree discovery.

Phase 1 strategy: given a space key, find every page in it. Confluence Cloud
mixes pages and folders as separate content types, so walking child/page only
misses pages under folders. The reliable approach is the flat space listing,
which returns every page with its ancestor chain attached.

For ITSAI scope this returns ~30 pages. For larger spaces it scales to thousands
of pages, paginated transparently by ConfluenceClient.list_pages_in_space.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import AsyncIterator

from su_kb_mcp.client import ConfluenceClient, ConfluenceNotFoundError

log = logging.getLogger(__name__)


@dataclass
class DiscoveredPage:
    """Minimal page identity from a tree walk."""

    page_id: str
    title: str
    ancestors: list[str]  # titles from root to direct parent
    parent_id: str | None


class Walker:
    """Discovers pages in Confluence spaces."""

    def __init__(self, client: ConfluenceClient) -> None:
        self._client = client

    async def walk_space(self, space_key: str) -> AsyncIterator[DiscoveredPage]:
        """Yield every page in the given space.

        Uses the flat space-content listing rather than tree traversal. This is
        reliable on Confluence Cloud regardless of how pages are arranged under
        folders. Each page comes back with its full ancestor chain.
        """
        log.info("Listing pages in space %s", space_key)
        count = 0
        async for page in self._client.list_pages_in_space(space_key):
            ancestor_titles = [
                a.get("title", "") for a in page.get("ancestors", []) if a.get("title")
            ]
            count += 1
            yield DiscoveredPage(
                page_id=page["id"],
                title=page["title"],
                ancestors=ancestor_titles,
                parent_id=None,  # Phase 2 may compute this if needed
            )
        log.info("Space %s: %d pages discovered", space_key, count)

    async def walk_subtree(self, root_page_id: str) -> AsyncIterator[DiscoveredPage]:
        """Yield the root page and all of its descendants.

        Used when you want to sync a subtree rather than a whole space. Walks
        child pages recursively; folders under the root are handled by also
        descending through them.
        """
        async for page in self._walk_subtree(root_page_id, ancestors=[]):
            yield page

    async def _walk_subtree(
        self,
        root_id: str,
        *,
        ancestors: list[str],
    ) -> AsyncIterator[DiscoveredPage]:
        """Recursive walk; handles both page and folder children."""
        try:
            root = await self._client.get_page(root_id, expand="version,space")
        except ConfluenceNotFoundError:
            log.warning("Page %s not found during walk; skipping", root_id)
            return

        yield DiscoveredPage(
            page_id=root["id"],
            title=root["title"],
            ancestors=list(ancestors),
            parent_id=ancestors[-1] if ancestors else None,
        )

        new_ancestors = ancestors + [root["title"]]

        # Walk child pages directly
        async for child in self._client.list_children(root["id"], of_type="page"):
            async for descendant in self._walk_subtree(child["id"], ancestors=new_ancestors):
                yield descendant

        # Also walk child folders — their pages are reachable via recursion
        try:
            async for child in self._client.list_children(root["id"], of_type="folder"):
                async for descendant in self._walk_subtree(
                    child["id"], ancestors=new_ancestors
                ):
                    yield descendant
        except ConfluenceNotFoundError:
            # Some pages have no folder children; that's fine
            pass