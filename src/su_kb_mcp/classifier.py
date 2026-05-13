"""LLM-based page classification.

Strategy:
1. Fan out all LLM calls in parallel (semaphore-limited).
2. Collect all results in memory.
3. Write them to SQLite in one transaction at the end.

This avoids the "concurrent SQLite writers → corruption" failure mode that
async DB writes inside asyncio.gather() hit on Windows.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from anthropic import AsyncAnthropic

from su_kb_mcp.config import Settings
from su_kb_mcp.index import IndexStore

log = logging.getLogger(__name__)


CLASSIFICATION_TOOL = {
    "name": "classify_kb_page",
    "description": (
        "Record the classification of a Syracuse University IT knowledge-base page."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "type": {
                "type": "string",
                "enum": ["how-to", "reference", "faq", "concept", "policy"],
                "description": (
                    "The kind of document. how-to = step-by-step instructions; "
                    "reference = factual lookup material; faq = Q&A; "
                    "concept = explainer of an idea; policy = rules/governance."
                ),
            },
            "audience": {
                "type": "array",
                "items": {
                    "type": "string",
                    "enum": ["student", "staff", "faculty", "internal-its"],
                },
                "minItems": 1,
                "description": (
                    "Who this page is written for. May be multiple. "
                    "Use 'internal-its' only for content clearly aimed at IT staff."
                ),
            },
            "tools": {
                "type": "array",
                "items": {"type": "string"},
                "description": (
                    "Specific tools or products mentioned. Use canonical short names: "
                    "claude, copilot, gemini, mentor-ai, clementine, m365, notebook-lm. "
                    "Empty list if the page is tool-agnostic."
                ),
            },
            "tags": {
                "type": "array",
                "items": {"type": "string"},
                "minItems": 1,
                "maxItems": 8,
                "description": (
                    "3-7 topical tags, lowercase with hyphens-between-words. "
                    "Examples: getting-started, installation, data-privacy, ferpa, billing."
                ),
            },
            "confidence": {
                "type": "number",
                "minimum": 0.0,
                "maximum": 1.0,
                "description": (
                    "Your confidence that this classification is correct, 0-1. "
                    "Below 0.7 flags the page for human review."
                ),
            },
        },
        "required": ["type", "audience", "tools", "tags", "confidence"],
    },
}


SYSTEM_PROMPT = (
    "You classify pages from Syracuse University's IT knowledge base. "
    "You are precise, conservative, and use canonical tool names. "
    "When uncertain about audience, prefer ['student', 'staff', 'faculty'] over guessing. "
    "Call the classify_kb_page tool with your classification."
)


@dataclass
class Classification:
    type: str
    audience: list[str]
    tools: list[str]
    tags: list[str]
    confidence: float
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class ClassifyReport:
    classified: int = 0
    skipped: int = 0
    failed: int = 0
    low_confidence: int = 0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    failures: list[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.failures is None:
            self.failures = []


class Classifier:
    def __init__(self, settings: Settings, *, max_concurrency: int = 3) -> None:
        if not settings.has_anthropic_key():
            raise RuntimeError(
                "ANTHROPIC_API_KEY not set. Get a key at "
                "https://console.anthropic.com and add it to .env."
            )
        self._settings = settings
        self._client = AsyncAnthropic(
            api_key=settings.anthropic_api_key.get_secret_value()  # type: ignore[union-attr]
        )
        self._model = settings.classifier_model
        self._sem = asyncio.Semaphore(max_concurrency)

    async def classify_one(
        self,
        *,
        title: str,
        ancestors: str,
        labels: str,
        body: str,
    ) -> Classification:
        prompt = self._format_prompt(
            title=title, ancestors=ancestors, labels=labels, body=body
        )

        async with self._sem:
            resp = await self._client.messages.create(
                model=self._model,
                max_tokens=1024,
                system=SYSTEM_PROMPT,
                tools=[CLASSIFICATION_TOOL],  # type: ignore[arg-type]
                tool_choice={"type": "tool", "name": "classify_kb_page"},
                messages=[{"role": "user", "content": prompt}],
            )

        for block in resp.content:
            if getattr(block, "type", None) == "tool_use" and block.name == "classify_kb_page":
                args = block.input
                return Classification(
                    type=str(args["type"]),
                    audience=[str(a) for a in args["audience"]],
                    tools=[str(t) for t in args.get("tools", [])],
                    tags=[str(t) for t in args["tags"]],
                    confidence=float(args["confidence"]),
                    input_tokens=resp.usage.input_tokens,
                    output_tokens=resp.usage.output_tokens,
                )

        raise RuntimeError("Model did not call classify_kb_page tool")

    async def classify_all_pending(self, *, force: bool = False) -> ClassifyReport:
        """Classify all pending pages. Parallel LLM calls, batched DB write."""
        store = IndexStore(self._settings.index_db_path)
        pending = store.list_pages_for_classification(force=force)
        report = ClassifyReport()

        if not pending:
            log.info("No pages need classification (use --force to re-do)")
            return report

        log.info("Classifying %d page(s) with %s", len(pending), self._model)

        # Phase 1: classify all pages concurrently — collect results in memory
        async def _classify(row: dict) -> tuple[str, int, str, Classification | None, Exception | None]:
            page_id = str(row["page_id"])
            try:
                title = str(row.get("title") or "")
                body = (str(row.get("body") or ""))[:1500]
                ancestors = " > ".join(
                    p for p in str(row.get("ancestors") or "").split("|") if p
                )
                labels = ", ".join(
                    p for p in str(row.get("labels") or "").split("|") if p
                ) or "none"
                version = int(row.get("version") or 0)

                result = await self.classify_one(
                    title=title, ancestors=ancestors, labels=labels, body=body
                )
                log.info(
                    "Classified %s: type=%s audience=%s confidence=%.2f",
                    title[:60], result.type,
                    ",".join(result.audience), result.confidence,
                )
                return (page_id, version, title, result, None)
            except Exception as e:
                log.error("LLM call failed for %s: %s", page_id, e)
                return (page_id, 0, "", None, e)

        results = await asyncio.gather(*[_classify(r) for r in pending])

        # Phase 2: write all successful results to DB in one transaction
        batch: list[dict] = []
        for page_id, version, title, result, error in results:
            if error is not None or result is None:
                report.failed += 1
                report.failures.append(f"{page_id}: {error}")
                continue

            batch.append({
                "page_id": page_id,
                "type": result.type,
                "audience": result.audience,
                "tools": result.tools,
                "tags": result.tags,
                "confidence": result.confidence,
                "at_version": version,
            })
            report.classified += 1
            report.total_input_tokens += result.input_tokens
            report.total_output_tokens += result.output_tokens
            if result.confidence < 0.7:
                report.low_confidence += 1

        if batch:
            try:
                store.set_classifications_batch(batch)
            except Exception as e:
                log.exception("Batch DB write failed: %s", e)
                # The whole batch failed atomically; mark them all as failed
                report.classified = 0
                report.failed = len(batch)
                report.failures.append(f"DB batch write failed: {e}")

        return report

    def _format_prompt(
        self, *, title: str, ancestors: str, labels: str, body: str
    ) -> str:
        return (
            f"Title: {title}\n"
            f"Hierarchy: {ancestors or '(top level)'}\n"
            f"Existing Confluence labels: {labels or 'none'}\n\n"
            f"Page content (first ~1500 chars):\n---\n{body}\n---\n\n"
            "Classify this page using the classify_kb_page tool."
        )


def estimate_cost_usd(input_tokens: int, output_tokens: int) -> float:
    """Rough USD estimate for Haiku 4.5 usage."""
    input_per_million = 1.00
    output_per_million = 5.00
    return (input_tokens / 1_000_000) * input_per_million + (
        output_tokens / 1_000_000
    ) * output_per_million
