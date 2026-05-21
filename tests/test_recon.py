"""Smoke tests for the recon module helpers (no network required)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from su_kb_mcp.recon import (
    ALL_EXPANSIONS_V1,
    aggregate_distributions,
    all_expansions_string,
    classify_expansions,
    walk_corpus_metadata,
)


def test_expansion_list_is_nonempty_and_unique() -> None:
    assert len(ALL_EXPANSIONS_V1) > 0
    assert len(set(ALL_EXPANSIONS_V1)) == len(ALL_EXPANSIONS_V1), (
        "duplicates in ALL_EXPANSIONS_V1"
    )


def test_expansion_list_omits_attachments() -> None:
    """Attachments are deliberately out of scope per M13 decision."""
    for path in ALL_EXPANSIONS_V1:
        assert "attachment" not in path, f"unexpected attachment expansion: {path}"


def test_expansion_list_includes_restrictions() -> None:
    """Restrictions are the critical signal for the admin tier — must be pulled."""
    assert "restrictions.read" in ALL_EXPANSIONS_V1
    assert "restrictions.read.restrictions.user" in ALL_EXPANSIONS_V1
    assert "restrictions.read.restrictions.group" in ALL_EXPANSIONS_V1


def test_all_expansions_string_format() -> None:
    s = all_expansions_string()
    assert isinstance(s, str)
    assert "," in s
    assert s.count(",") == len(ALL_EXPANSIONS_V1) - 1
    assert " " not in s, "no whitespace in expand string"


def test_classify_expansions_with_populated_fields() -> None:
    fake_page = {
        "id": "123",
        "title": "Test",
        "space": {"key": "ITSAI"},
        "version": {"number": 1, "when": "2026-01-01T00:00:00Z"},
        "ancestors": [{"title": "Parent"}],
    }
    populated, empty = classify_expansions(
        fake_page,
        expansions=("ancestors", "space", "version", "restrictions.read"),
    )
    assert "ancestors" in populated
    assert "space" in populated
    assert "version" in populated
    assert "restrictions.read" in empty


def test_classify_expansions_treats_empty_pagination_wrapper_as_empty() -> None:
    """Confluence returns {results: [], start, limit, size} for empty collections."""
    fake_page = {
        "metadata": {
            "labels": {"results": [], "start": 0, "limit": 200, "size": 0},
        },
    }
    populated, empty = classify_expansions(
        fake_page, expansions=("metadata.labels",),
    )
    assert "metadata.labels" in empty
    assert "metadata.labels" not in populated


def test_classify_expansions_treats_populated_pagination_wrapper_as_populated() -> None:
    fake_page = {
        "metadata": {
            "labels": {
                "results": [{"name": "claude"}, {"name": "faq"}],
                "start": 0,
                "limit": 200,
                "size": 2,
            },
        },
    }
    populated, empty = classify_expansions(
        fake_page, expansions=("metadata.labels",),
    )
    assert "metadata.labels" in populated
    assert "metadata.labels" not in empty


def test_classify_expansions_missing_field_is_empty() -> None:
    populated, empty = classify_expansions({}, expansions=("ancestors", "space"))
    assert populated == []
    assert set(empty) == {"ancestors", "space"}


def test_classify_expansions_handles_nested_dotted_paths() -> None:
    fake_page = {
        "restrictions": {
            "read": {
                "operation": "read",
                "restrictions": {
                    "user": {"results": [{"accountId": "abc"}], "size": 1},
                    "group": {"results": [], "size": 0},
                },
            },
        },
    }
    populated, empty = classify_expansions(
        fake_page,
        expansions=(
            "restrictions.read",
            "restrictions.read.restrictions.user",
            "restrictions.read.restrictions.group",
            "restrictions.update",
        ),
    )
    assert "restrictions.read" in populated
    assert "restrictions.read.restrictions.user" in populated
    assert "restrictions.read.restrictions.group" in empty
    assert "restrictions.update" in empty


# =============================================================================
# M13.T4 additions: walk_corpus_metadata + aggregate_distributions
# =============================================================================


# -----------------------------------------------------------------------------
# Fake ConfluenceClient for walker tests
# -----------------------------------------------------------------------------

class _FakeClient:
    """Minimal stand-in for ConfluenceClient. Records every call so tests can
    assert on traffic patterns (e.g. version-only vs full expansion fetches)."""

    def __init__(self, pages_in_space, page_payloads):
        """
        pages_in_space: list of {"id": str, "title": str} yielded by list_pages_in_space
        page_payloads:  dict[page_id] -> full page payload returned by get_page
                        when called with all_expansions_string()
        """
        self._pages_in_space = pages_in_space
        self._page_payloads = page_payloads
        self.list_calls = []
        self.get_calls = []  # list of (page_id, expand)

    async def list_pages_in_space(self, space_key):
        self.list_calls.append(space_key)
        for page in self._pages_in_space:
            yield page

    async def get_page(self, page_id, expand=None):
        self.get_calls.append((page_id, expand))
        payload = self._page_payloads.get(page_id)
        if payload is None:
            raise RuntimeError(f"no canned payload for page {page_id}")
        if expand == "version":
            return {"version": payload.get("version", {})}
        return payload


def _make_payload(page_id: str, *, version_number: int, title: str, labels=None):
    """Build a minimal but realistic page payload that dump_page_metadata
    would write. Includes the fields the walker and aggregator read."""
    return {
        "id": page_id,
        "title": title,
        "type": "page",
        "version": {"number": version_number, "by": {"displayName": "Test User"}},
        "ancestors": [{"id": "1", "title": "Root", "type": "page"}],
        "operations": [{"operation": "read", "targetType": "page"}],
        "metadata": {
            "labels": {
                "results": [{"name": label} for label in (labels or [])],
                "size": len(labels or []),
            }
        },
        "history": {
            "contributors": {
                "publishers": {
                    "users": [
                        {"displayName": "Aaron Starr", "email": "acstarr@syr.edu"}
                    ]
                }
            }
        },
        "space": {"type": "knowledge_base", "key": "ITSAI"},
        "childTypes": {
            "page": {"value": False},
            "comment": {"value": False},
        },
    }


# -----------------------------------------------------------------------------
# walk_corpus_metadata
# -----------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_walk_skips_when_cached_version_matches_live(tmp_path: Path):
    """Walker must not refetch full metadata when the cached version equals
    the live version. It is allowed to make the cheap version-only call."""
    payload = _make_payload("100", version_number=5, title="Page A")
    client = _FakeClient(
        pages_in_space=[{"id": "100", "title": "Page A"}],
        page_payloads={"100": payload},
    )

    (tmp_path / "100.json").write_text(json.dumps(payload), encoding="utf-8")

    result = await walk_corpus_metadata(client, "ITSAI", tmp_path)

    assert len(result["skipped"]) == 1
    assert result["skipped"][0]["page_id"] == "100"
    assert result["skipped"][0]["version"] == 5
    assert len(result["fetched"]) == 0
    assert len(result["errors"]) == 0

    assert ("100", "version") in client.get_calls
    full_fetches = [c for c in client.get_calls if c[1] != "version"]
    assert full_fetches == []


@pytest.mark.asyncio
async def test_walk_refetches_when_cached_version_is_stale(tmp_path: Path):
    """When live version > cached version, walker must do a full fetch."""
    stale_payload = _make_payload("100", version_number=4, title="Page A")
    fresh_payload = _make_payload("100", version_number=5, title="Page A")

    client = _FakeClient(
        pages_in_space=[{"id": "100", "title": "Page A"}],
        page_payloads={"100": fresh_payload},
    )

    (tmp_path / "100.json").write_text(json.dumps(stale_payload), encoding="utf-8")

    result = await walk_corpus_metadata(client, "ITSAI", tmp_path)

    assert len(result["fetched"]) == 1
    assert result["fetched"][0]["page_id"] == "100"
    assert result["fetched"][0]["version"] == 5
    assert len(result["skipped"]) == 0

    on_disk = json.loads((tmp_path / "100.json").read_text())
    assert on_disk["version"]["number"] == 5


@pytest.mark.asyncio
async def test_walk_fetches_when_no_cache_exists(tmp_path: Path):
    """First-run case: nothing on disk, walker must fetch everything."""
    payload = _make_payload("100", version_number=1, title="Page A")
    client = _FakeClient(
        pages_in_space=[{"id": "100", "title": "Page A"}],
        page_payloads={"100": payload},
    )

    result = await walk_corpus_metadata(client, "ITSAI", tmp_path)

    assert len(result["fetched"]) == 1
    assert (tmp_path / "100.json").exists()


@pytest.mark.asyncio
async def test_walk_force_refresh_ignores_cache(tmp_path: Path):
    """force_refresh=True must skip the version check and fetch every page."""
    payload = _make_payload("100", version_number=5, title="Page A")
    client = _FakeClient(
        pages_in_space=[{"id": "100", "title": "Page A"}],
        page_payloads={"100": payload},
    )
    (tmp_path / "100.json").write_text(json.dumps(payload), encoding="utf-8")

    result = await walk_corpus_metadata(
        client, "ITSAI", tmp_path, force_refresh=True
    )

    assert len(result["fetched"]) == 1
    assert len(result["skipped"]) == 0
    version_probes = [c for c in client.get_calls if c[1] == "version"]
    assert version_probes == []


@pytest.mark.asyncio
async def test_walk_records_per_page_errors_without_aborting(tmp_path: Path):
    """One failing page must not stop the rest of the walk."""

    class _PartialFailClient(_FakeClient):
        async def get_page(self, page_id, expand=None):
            if page_id == "bad":
                raise RuntimeError("simulated 500")
            return await super().get_page(page_id, expand=expand)

    good_payload = _make_payload("good", version_number=1, title="Good")
    client = _PartialFailClient(
        pages_in_space=[
            {"id": "good", "title": "Good"},
            {"id": "bad", "title": "Bad"},
        ],
        page_payloads={"good": good_payload},
    )

    result = await walk_corpus_metadata(client, "ITSAI", tmp_path)

    assert len(result["fetched"]) == 1
    assert len(result["errors"]) == 1
    assert result["errors"][0]["page_id"] == "bad"
    assert "simulated 500" in result["errors"][0]["error"]


# -----------------------------------------------------------------------------
# aggregate_distributions
# -----------------------------------------------------------------------------

def test_aggregate_basic_presence_and_label_collection(tmp_path: Path):
    """Two pages: one with labels, one without. Aggregate must report
    presence counts and collect distinct label values."""
    p1 = _make_payload("100", version_number=1, title="A", labels=["claude", "faq"])
    p2 = _make_payload("200", version_number=1, title="B", labels=[])
    (tmp_path / "100.json").write_text(json.dumps(p1), encoding="utf-8")
    (tmp_path / "200.json").write_text(json.dumps(p2), encoding="utf-8")

    dist = aggregate_distributions(tmp_path)

    assert dist["page_count"] == 2

    labels_rate = dist["presence_rates"]["metadata.labels"]
    assert labels_rate["count"] == 1
    assert labels_rate["percentage"] == 50.0

    assert dist["presence_rates"]["ancestors"]["count"] == 2
    assert dist["presence_rates"]["ancestors"]["percentage"] == 100.0

    label_samples = dist["value_samples"]["metadata.labels"]
    assert label_samples == {"claude": 1, "faq": 1}


def test_aggregate_skips_distributions_file_and_records_bad_json(tmp_path: Path):
    """Aggregator must ignore distributions.json itself and gracefully record
    files that fail to parse."""
    p1 = _make_payload("100", version_number=1, title="A")
    (tmp_path / "100.json").write_text(json.dumps(p1), encoding="utf-8")
    (tmp_path / "broken.json").write_text("{not valid json", encoding="utf-8")
    (tmp_path / "distributions.json").write_text("{}", encoding="utf-8")

    dist = aggregate_distributions(tmp_path)

    assert dist["page_count"] == 1
    assert len(dist["errors"]) == 1
    assert dist["errors"][0]["file"] == "broken.json"


def test_aggregate_collects_publishers_and_space_types(tmp_path: Path):
    """Confirm a couple of the other value-sample collectors work."""
    p1 = _make_payload("100", version_number=1, title="A")
    p2 = _make_payload("200", version_number=1, title="B")
    (tmp_path / "100.json").write_text(json.dumps(p1), encoding="utf-8")
    (tmp_path / "200.json").write_text(json.dumps(p2), encoding="utf-8")

    dist = aggregate_distributions(tmp_path)

    publishers = dist["value_samples"]["history.contributors.publishers.users"]
    assert publishers == {"Aaron Starr <acstarr@syr.edu>": 2}

    space_types = dist["value_samples"]["space.type"]
    assert space_types == {"knowledge_base": 2}

    child_pages = dist["value_samples"]["childTypes.page"]
    assert child_pages == {"no_pages": 2}
