"""Tests for the eval scoring math.

These tests don't touch the index — they construct an in-memory fake store
and verify the scoring logic. The index integration is exercised by
`su-kb eval` running against the real DB.
"""
from __future__ import annotations

from dataclasses import dataclass

from su_kb_mcp.eval import EvalQuery, _score_query, run_eval
from su_kb_mcp.index import SearchHit


# ── _score_query (the math) ──────────────────────────────────────────────────


def test_first_position_is_full_credit():
    q = EvalQuery(
        query="x", category="keyword-exact",
        expected_page_ids=frozenset({"P1"}),
    )
    r = _score_query(q, ["P1", "P2", "P3"])
    assert r.rank_of_first_hit == 1
    assert r.is_hit_at_3
    assert r.reciprocal_rank == 1.0


def test_third_position_is_one_third_credit():
    q = EvalQuery(
        query="x", category="keyword-exact",
        expected_page_ids=frozenset({"P3"}),
    )
    r = _score_query(q, ["P1", "P2", "P3"])
    assert r.rank_of_first_hit == 3
    assert r.is_hit_at_3
    assert r.reciprocal_rank == 1 / 3


def test_outside_top_3_is_not_hit_at_3():
    q = EvalQuery(
        query="x", category="keyword-exact",
        expected_page_ids=frozenset({"P5"}),
    )
    r = _score_query(q, ["P1", "P2", "P3", "P4", "P5"])
    assert r.rank_of_first_hit == 5
    assert not r.is_hit_at_3
    assert r.reciprocal_rank == 0.2


def test_no_hit_at_all_is_zero():
    q = EvalQuery(
        query="x", category="keyword-exact",
        expected_page_ids=frozenset({"P99"}),
    )
    r = _score_query(q, ["P1", "P2", "P3"])
    assert r.rank_of_first_hit is None
    assert not r.is_hit_at_3
    assert r.reciprocal_rank == 0.0


def test_multiple_expected_picks_earliest():
    """If several expected IDs are in the result, score by the earliest one."""
    q = EvalQuery(
        query="x", category="keyword-exact",
        expected_page_ids=frozenset({"P3", "P5"}),
    )
    r = _score_query(q, ["P1", "P2", "P3", "P4", "P5"])
    assert r.rank_of_first_hit == 3
    assert r.reciprocal_rank == 1 / 3


def test_negative_query_with_no_results_is_a_hit():
    q = EvalQuery(query="x", category="negative")
    r = _score_query(q, [])
    assert r.is_hit_at_3


def test_negative_query_with_results_is_a_miss():
    q = EvalQuery(query="x", category="negative")
    r = _score_query(q, ["unwanted"])
    assert not r.is_hit_at_3


# ── run_eval (aggregation) ──────────────────────────────────────────────────


@dataclass
class FakeStore:
    """Minimal in-memory IndexStore stand-in for testing run_eval()."""

    fixture: dict[str, list[str]]
    """Map from query string to ordered list of page_ids to return."""

    def search(self, query, *, limit=10, filter_type=None, filter_audience=None):
        ids = self.fixture.get(query, [])[:limit]
        return [
            SearchHit(
                page_id=pid,
                title=f"Title {pid}",
                snippet="",
                score=-1.0 * i,  # arbitrary
                source_url=f"https://example.com/{pid}",
                local_path="",
                type=None,
                audience=[],
                tools=[],
            )
            for i, pid in enumerate(ids)
        ]


def test_run_eval_aggregates_correctly():
    queries = [
        EvalQuery(
            query="q1", category="keyword-exact",
            expected_page_ids=frozenset({"P1"}),
        ),
        EvalQuery(
            query="q2", category="keyword-exact",
            expected_page_ids=frozenset({"P2"}),
        ),
        EvalQuery(
            query="q3", category="paraphrase",
            expected_page_ids=frozenset({"P3"}),
        ),
    ]
    store = FakeStore(fixture={
        "q1": ["P1", "Px", "Py"],          # hit at rank 1
        "q2": ["Pa", "Pb", "P2"],          # hit at rank 3
        "q3": ["Pa", "Pb", "Pc", "P3"],    # hit at rank 4 (not hit@3)
    })

    report = run_eval(queries, store, k=10)  # type: ignore[arg-type]

    assert report.total == 3
    assert report.hits_at_3 == 2  # q1 and q2 hit, q3 doesn't
    # MRR = (1/1 + 1/3 + 1/4) / 3
    assert round(report.mrr_at_10, 3) == round((1 + 1/3 + 1/4) / 3, 3)


def test_run_eval_handles_negative_queries():
    queries = [
        EvalQuery(query="negative_good", category="negative"),
        EvalQuery(query="negative_bad", category="negative"),
        EvalQuery(
            query="positive", category="keyword-exact",
            expected_page_ids=frozenset({"P1"}),
        ),
    ]
    store = FakeStore(fixture={
        "negative_good": [],          # correctly returns nothing
        "negative_bad": ["P99"],      # incorrectly returns something
        "positive": ["P1"],           # correctly returns expected
    })

    report = run_eval(queries, store, k=10)  # type: ignore[arg-type]

    assert report.total == 3
    assert report.hits_at_3 == 2  # negative_good + positive
    # MRR is computed over positive queries only (1 positive, hit at rank 1)
    assert report.mrr_at_10 == 1.0


def test_per_category_breakdown():
    queries = [
        EvalQuery(
            query="kw1", category="keyword-exact",
            expected_page_ids=frozenset({"P1"}),
        ),
        EvalQuery(
            query="kw2", category="keyword-exact",
            expected_page_ids=frozenset({"P2"}),
        ),
        EvalQuery(
            query="para1", category="paraphrase",
            expected_page_ids=frozenset({"P3"}),
        ),
    ]
    store = FakeStore(fixture={
        "kw1": ["P1"],
        "kw2": ["P2"],
        "para1": ["nope"],
    })

    report = run_eval(queries, store, k=10)  # type: ignore[arg-type]

    assert report.by_category["keyword-exact"]["hit_at_3"] == 1.0
    assert report.by_category["paraphrase"]["hit_at_3"] == 0.0
