"""Client tests — respx mocks httpx, no network involved."""
from __future__ import annotations

import httpx
import pytest
import respx

from su_kb_mcp.client import (
    ConfluenceAuthError,
    ConfluenceClient,
    ConfluenceNotFoundError,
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
    )
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


@pytest.mark.asyncio
@respx.mock
async def test_get_page_returns_json():
    settings = make_settings()
    route = respx.get(
        "https://example.atlassian.net/wiki/rest/api/content/123"
    ).mock(
        return_value=httpx.Response(
            200,
            json={"id": "123", "title": "Hi", "version": {"number": 1}},
        )
    )

    async with ConfluenceClient(settings) as client:
        page = await client.get_page("123")

    assert route.called
    assert page["title"] == "Hi"


@pytest.mark.asyncio
@respx.mock
async def test_401_raises_auth_error():
    settings = make_settings(http_max_retries=1)
    respx.get(
        "https://example.atlassian.net/wiki/rest/api/content/123"
    ).mock(return_value=httpx.Response(401, json={}))

    async with ConfluenceClient(settings) as client:
        with pytest.raises(ConfluenceAuthError):
            await client.get_page("123")


@pytest.mark.asyncio
@respx.mock
async def test_404_raises_not_found():
    settings = make_settings(http_max_retries=1)
    respx.get(
        "https://example.atlassian.net/wiki/rest/api/content/999"
    ).mock(return_value=httpx.Response(404, json={}))

    async with ConfluenceClient(settings) as client:
        with pytest.raises(ConfluenceNotFoundError):
            await client.get_page("999")


@pytest.mark.asyncio
@respx.mock
async def test_list_children_paginates():
    settings = make_settings()

    page_1 = {
        "results": [{"id": "a"}, {"id": "b"}],
        "size": 100,
    }
    page_2 = {
        "results": [{"id": "c"}],
        "size": 1,
    }

    respx.get(
        "https://example.atlassian.net/wiki/rest/api/content/root/child/page",
        params={"start": "0"},
    ).mock(return_value=httpx.Response(200, json=page_1))
    respx.get(
        "https://example.atlassian.net/wiki/rest/api/content/root/child/page",
        params={"start": "100"},
    ).mock(return_value=httpx.Response(200, json=page_2))

    async with ConfluenceClient(settings) as client:
        ids = [child["id"] async for child in client.list_children("root")]

    assert ids == ["a", "b", "c"]


@pytest.mark.asyncio
@respx.mock
async def test_verify_auth_returns_false_on_401():
    settings = make_settings(http_max_retries=1)
    respx.get(
        "https://example.atlassian.net/wiki/rest/api/space/TEST"
    ).mock(return_value=httpx.Response(401, json={}))

    async with ConfluenceClient(settings) as client:
        assert (await client.verify_auth()) is False
