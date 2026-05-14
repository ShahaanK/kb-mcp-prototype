"""Golden evaluation harness for the SU KB search.

Run a fixed set of queries against the current search index and score them
against expected page IDs. Used to defend "search is good enough for pilot"
and to catch regressions when we change the search ranking or classification.

Metrics:
- hit@k: fraction of queries where ANY expected page appears in the top k results
- MRR@k: Mean Reciprocal Rank — averages 1/rank of the first expected hit;
        0 if no expected page appears in the top k; rewards correct AND high-ranked
- Per-category breakdowns: scores by query category so we can see where to focus
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from su_kb_mcp.index import IndexStore

log = logging.getLogger(__name__)


# Query categories — one number reported per category in addition to overall.
QueryCategory = Literal[
    "keyword-exact",       # query terms appear verbatim in the page
    "paraphrase",          # query rephrases the page's content
    "acronym",             # query uses an acronym (FERPA, MFA, SSO, etc.)
    "negative",            # query should return zero results
    "audience-restricted", # query is for content the caller shouldn't see
]


@dataclass(frozen=True)
class EvalQuery:
    """One test query for the eval harness."""

    query: str
    category: QueryCategory
    # For positive queries: any of these page_ids appearing in top-k counts as a hit.
    # For negative queries: must be empty — we expect zero results.
    expected_page_ids: frozenset[str] = field(default_factory=frozenset)
    # Optional filters to apply to the search call
    filter_type: str | None = None
    filter_audience: str | None = None
    # Free-form note for humans reading the eval results
    note: str = ""


@dataclass
class QueryResult:
    """One query's outcome."""

    query: EvalQuery
    returned_page_ids: list[str]  # in rank order
    rank_of_first_hit: int | None  # 1-indexed; None if no hit in top-k
    is_hit_at_3: bool
    reciprocal_rank: float  # 1/rank or 0


@dataclass
class EvalReport:
    """Aggregate results across the whole golden set."""

    total: int = 0
    hits_at_3: int = 0
    mrr_at_10: float = 0.0
    by_category: dict[str, dict[str, float]] = field(default_factory=dict)
    failures: list[QueryResult] = field(default_factory=list)
    results: list[QueryResult] = field(default_factory=list)

    @property
    def hit_at_3_pct(self) -> float:
        return self.hits_at_3 / self.total if self.total else 0.0

    def to_json(self) -> str:
        return json.dumps(
            {
                "total_queries": self.total,
                "hit_at_3": round(self.hit_at_3_pct, 3),
                "mrr_at_10": round(self.mrr_at_10, 3),
                "by_category": {
                    cat: {k: round(v, 3) for k, v in scores.items()}
                    for cat, scores in self.by_category.items()
                },
                "failures": [
                    {
                        "query": r.query.query,
                        "category": r.query.category,
                        "expected": sorted(r.query.expected_page_ids),
                        "returned": r.returned_page_ids,
                        "note": r.query.note,
                    }
                    for r in self.failures
                ],
            },
            indent=2,
        )


# ─────────────────────────────────────────────────────────────────────────────
# Eval runner
# ─────────────────────────────────────────────────────────────────────────────


def run_eval(
    queries: list[EvalQuery],
    store: IndexStore,
    *,
    k: int = 10,
) -> EvalReport:
    """Run all queries against the index and compute scores.

    For each query:
    - Run search with k results (we ask for k so MRR can reach down that far)
    - Compute hit@3 (is any expected page in the top 3?)
    - Compute reciprocal rank (1/rank of first hit, or 0)

    Negative queries invert the logic: a "hit" means the search correctly
    returned nothing or returned no expected pages.
    """
    report = EvalReport(total=len(queries))
    category_buckets: dict[str, list[QueryResult]] = {}

    for q in queries:
        hits = store.search(
            q.query,
            limit=k,
            filter_type=q.filter_type,
            filter_audience=q.filter_audience,
        )
        returned_ids = [h.page_id for h in hits]
        result = _score_query(q, returned_ids)
        report.results.append(result)

        if q.category == "negative":
            # Negative queries score as "hit" when they return no expected ids
            # (since expected_page_ids is empty, any returned set is fine as
            # long as the search is bounded — we measure whether it returns
            # "too many" weakly-relevant hits)
            if not returned_ids:
                report.hits_at_3 += 1
            else:
                report.failures.append(result)
        else:
            if result.is_hit_at_3:
                report.hits_at_3 += 1
            else:
                report.failures.append(result)
            report.mrr_at_10 += result.reciprocal_rank

        category_buckets.setdefault(q.category, []).append(result)

    # Overall MRR is across positive queries only (negative queries don't have
    # a reciprocal rank by definition).
    positive_count = sum(1 for q in queries if q.category != "negative")
    report.mrr_at_10 = report.mrr_at_10 / positive_count if positive_count else 0.0

    # Per-category scoring
    for cat, results in category_buckets.items():
        total = len(results)
        if cat == "negative":
            hits = sum(1 for r in results if not r.returned_page_ids)
            report.by_category[cat] = {
                "total": float(total),
                "no_results_rate": hits / total if total else 0.0,
            }
        else:
            hits3 = sum(1 for r in results if r.is_hit_at_3)
            mrr = sum(r.reciprocal_rank for r in results) / total if total else 0.0
            report.by_category[cat] = {
                "total": float(total),
                "hit_at_3": hits3 / total if total else 0.0,
                "mrr_at_10": mrr,
            }

    return report


def _score_query(q: EvalQuery, returned_ids: list[str]) -> QueryResult:
    """Score one query's returned ids against its expected page_ids."""
    if q.category == "negative":
        # Negative queries score by absence
        return QueryResult(
            query=q,
            returned_page_ids=returned_ids,
            rank_of_first_hit=None,
            is_hit_at_3=not returned_ids,
            reciprocal_rank=0.0,
        )

    rank_of_first_hit: int | None = None
    for i, pid in enumerate(returned_ids, start=1):
        if pid in q.expected_page_ids:
            rank_of_first_hit = i
            break

    return QueryResult(
        query=q,
        returned_page_ids=returned_ids,
        rank_of_first_hit=rank_of_first_hit,
        is_hit_at_3=rank_of_first_hit is not None and rank_of_first_hit <= 3,
        reciprocal_rank=(1.0 / rank_of_first_hit) if rank_of_first_hit else 0.0,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Loader
# ─────────────────────────────────────────────────────────────────────────────


def load_queries_from_json(path: Path) -> list[EvalQuery]:
    """Load a JSON file of golden-set queries.

    Schema:
    [
      {
        "query": "how do I install claude code",
        "category": "keyword-exact",
        "expected_page_ids": ["986841103"],
        "filter_type": null,
        "filter_audience": null,
        "note": "Tests the canonical install path"
      },
      ...
    ]
    """
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    queries: list[EvalQuery] = []
    for entry in raw:
        queries.append(
            EvalQuery(
                query=entry["query"],
                category=entry["category"],
                expected_page_ids=frozenset(entry.get("expected_page_ids", [])),
                filter_type=entry.get("filter_type"),
                filter_audience=entry.get("filter_audience"),
                note=entry.get("note", ""),
            )
        )
    return queries
