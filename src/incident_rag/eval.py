"""Load and validate the eval set of questions with known expected source postmortems."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from collections import Counter
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from incident_rag.corpus import load_manifest
from incident_rag import pacing, pipeline
from incident_rag.paths import DATA_DIR, PROJECT_ROOT

EVAL_SET_PATH = PROJECT_ROOT / "eval" / "eval_set.json"
RESULTS_PATH = DATA_DIR / "eval-latest.json"


class EvalSetError(ValueError):
    """The eval set is malformed or inconsistent with the manifest."""


class Category(str, Enum):
    FACTUAL = "factual"
    CROSS_DOCUMENT = "cross-document"
    UNANSWERABLE = "unanswerable"


# Minimum and maximum number of distinct expected sources per category.
_SOURCE_BOUNDS = {
    Category.FACTUAL: (1, None),
    Category.CROSS_DOCUMENT: (2, None),
    Category.UNANSWERABLE: (0, 0),
}


@dataclass(frozen=True)
class EvalQuestion:
    id: str
    question: str
    category: Category
    expected_sources: tuple[str, ...]


def _parse_question(raw: object, index: int, known_sources: Collection[str]) -> EvalQuestion:
    where = f"question #{index + 1}"
    if not isinstance(raw, dict):
        raise EvalSetError(f"{where} must be an object")
    missing = [f for f in ("id", "question", "category", "expected_sources") if f not in raw]
    if missing:
        raise EvalSetError(f"{where} is missing {', '.join(missing)}")

    id_, text, category_raw, sources_raw = (
        raw["id"],
        raw["question"],
        raw["category"],
        raw["expected_sources"],
    )
    if not isinstance(id_, str) or not id_.strip():
        raise EvalSetError(f"{where} has an empty id")
    where = f"question '{id_}'"
    if not isinstance(text, str) or not text.strip():
        raise EvalSetError(f"{where} has an empty question")
    try:
        category = Category(category_raw)
    except ValueError:
        allowed = ", ".join(c.value for c in Category)
        raise EvalSetError(
            f"{where} has unknown category {category_raw!r} (expected one of: {allowed})"
        ) from None
    if not isinstance(sources_raw, list) or not all(isinstance(s, str) for s in sources_raw):
        raise EvalSetError(f"{where} expected_sources must be a list of URLs")

    unknown = [s for s in sources_raw if s not in known_sources]
    if unknown:
        raise EvalSetError(f"{where} expects a source not in the manifest: {unknown[0]}")

    sources = tuple(dict.fromkeys(sources_raw))
    low, high = _SOURCE_BOUNDS[category]
    if high == 0 and sources:
        raise EvalSetError(f"{where} is {category.value} and must have no expected sources")
    if len(sources) < low:
        noun = "source" if low == 1 else "sources"
        raise EvalSetError(
            f"{where} is {category.value} and needs at least {low} expected {noun}"
        )
    return EvalQuestion(id_.strip(), text.strip(), category, sources)


def load_eval_set(
    path: Path = EVAL_SET_PATH, known_sources: Collection[str] | None = None
) -> list[EvalQuestion]:
    if known_sources is None:
        known_sources = frozenset(d.source_url for d in load_manifest())
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise EvalSetError(f"eval set not found: {path}") from None
    except json.JSONDecodeError as error:
        raise EvalSetError(f"eval set {path} is not valid JSON: {error}") from None
    if not isinstance(data, dict) or not isinstance(data.get("questions"), list):
        raise EvalSetError(f"eval set {path} must be an object with a 'questions' list")

    questions: list[EvalQuestion] = []
    seen: set[str] = set()
    for index, raw in enumerate(data["questions"]):
        question = _parse_question(raw, index, known_sources)
        if question.id in seen:
            raise EvalSetError(f"duplicate id '{question.id}'")
        seen.add(question.id)
        questions.append(question)
    return questions


def format_summary(questions: Sequence[EvalQuestion]) -> str:
    counts = Counter(q.category for q in questions)
    lines = [f"Eval set: {len(questions)} questions"]
    lines += [f"  {c.value}: {counts[c]}" for c in Category]
    return "\n".join(lines)


def _distinct_sources(chunks: Sequence[pipeline.RetrievedChunk]) -> list[str]:
    return list(dict.fromkeys(c.citation.source_url for c in chunks))


def _mean(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _category_metrics(rows: Sequence[dict[str, Any]], coverage: bool = False) -> dict[str, Any]:
    metrics: dict[str, Any] = {
        "hit_rate": _mean([float(r["hit"]) for r in rows]),
        "mrr": _mean([1 / r["rank"] if r["rank"] else 0.0 for r in rows]),
    }
    if coverage:
        metrics["source_coverage"] = _mean([r["coverage"] for r in rows])
    return metrics


def run_retrieval_eval(
    questions: Sequence[EvalQuestion],
    *,
    eval_path: Path = EVAL_SET_PATH,
    results_path: Path | None = None,
    mode: str = pipeline.DEFAULT_RETRIEVAL_MODE,
    retrieve: Callable[[str, str], Sequence[pipeline.RetrievedChunk]] = pipeline.retrieve,
) -> dict[str, Any]:
    """Score the Retrieval step only; generation is never invoked."""
    rows: list[dict[str, Any]] = []
    unanswerable: list[dict[str, Any]] = []
    for question in questions:
        sources = _distinct_sources(retrieve(question.question, mode))
        if question.category is Category.UNANSWERABLE:
            unanswerable.append({"id": question.id, "retrieved_sources": sources})
            continue
        found = [sources.index(s) + 1 for s in question.expected_sources if s in sources]
        rows.append(
            {
                "id": question.id,
                "category": question.category.value,
                "rank": min(found) if found else None,
                "hit": bool(found),
                "coverage": len(found) / len(question.expected_sources),
                "expected_sources": list(question.expected_sources),
                "retrieved_sources": sources,
            }
        )

    by_category = {
        c: [r for r in rows if r["category"] == c.value]
        for c in (Category.FACTUAL, Category.CROSS_DOCUMENT)
    }
    metrics: dict[str, Any] = {
        "answerable": len(rows),
        "category_counts": {c.value: len(r) for c, r in by_category.items()},
        "overall": _category_metrics(rows),
        Category.FACTUAL.value: _category_metrics(by_category[Category.FACTUAL]),
        Category.CROSS_DOCUMENT.value: _category_metrics(
            by_category[Category.CROSS_DOCUMENT], coverage=True
        ),
        "unanswerable": len(unanswerable),
    }
    results: dict[str, Any] = {
        "kind": "retrieval-only",
        "status": "complete",
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "eval_set": {
            "sha256": hashlib.sha256(eval_path.read_bytes()).hexdigest(),
            "size": len(questions),
        },
        "index": pipeline.index_identity(),
        "mode": mode,
        "settings": {
            "top_k": pipeline.TOP_K,
            "chunk_size": pipeline.CHUNK_SIZE,
            "chunk_overlap": pipeline.CHUNK_OVERLAP,
        },
        "metrics": metrics,
        "questions": rows,
        "unanswerable": unanswerable,
    }
    if results_path is not None:
        results_path.parent.mkdir(parents=True, exist_ok=True)
        results_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    return results


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.3f}"


def format_retrieval_report(results: dict[str, Any]) -> str:
    metrics = results["metrics"]
    counts = metrics["category_counts"]
    lines = [
        f"Retrieval-only eval (mode: {results['mode']}, top {results['settings']['top_k']})",
        f"Answerable: {metrics['answerable']} "
        + ", ".join(f"{k}: {v}" for k, v in counts.items())
        + f"; unanswerable (excluded): {metrics['unanswerable']}",
    ]
    for label, key in (("overall", "overall"), ("factual", "factual"),
                       ("cross-document", "cross-document")):
        m = metrics[key]
        line = f"  {label}: hit rate {_pct(m['hit_rate'])}, MRR {_pct(m['mrr'])}"
        if "source_coverage" in m:
            line += f", source coverage {_pct(m['source_coverage'])}"
        lines.append(line)
    lines.append("Per question (rank of first expected source):")
    for r in results["questions"]:
        rank = f"rank {r['rank']}" if r["hit"] else "MISS"
        lines.append(f"  {r['id']}: {rank}")
        lines += [f"      {s}" for s in r["retrieved_sources"]]
    return "\n".join(lines)


DAILY_BUDGET_MESSAGE = (
    "Daily token budget reached; progress and results so far were written. "
    "Rerun later (the provider's daily allowance resets) to cover the remaining questions."
)


def _mean_or_none(values: Sequence[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _answer_metrics(rows: Sequence[dict[str, Any]], failed: int) -> dict[str, Any]:
    done = [r for r in rows if r["status"] == "ok"]
    unanswerable = [r for r in done if r["category"] == Category.UNANSWERABLE.value]
    answerable = [r for r in done if r["category"] != Category.UNANSWERABLE.value]
    abstained_u = sum(r["abstained"] for r in unanswerable)
    abstained_a = sum(r["abstained"] for r in answerable)
    latencies = [r["latency_seconds"] for r in done]
    costs = [r["cost_usd"] for r in done if r["cost_usd"] is not None]
    return {
        "unanswerable": {
            "count": len(unanswerable),
            "abstained": abstained_u,
            "abstention_rate": abstained_u / len(unanswerable) if unanswerable else None,
        },
        "answerable": {
            "count": len(answerable),
            "abstained": abstained_a,
            "false_abstention_rate": abstained_a / len(answerable) if answerable else None,
        },
        "latency_seconds": {"mean": _mean_or_none(latencies), "max": max(latencies, default=None)},
        "cost_usd": {"total": sum(costs), "known": len(costs), "unknown": len(done) - len(costs)},
        "tokens": sum(r["tokens"] for r in done if r["tokens"] is not None),
        "failed": failed,
    }


def run_answer_eval(
    questions: Sequence[EvalQuestion],
    *,
    eval_path: Path = EVAL_SET_PATH,
    results_path: Path | None = None,
    mode: str = pipeline.DEFAULT_RETRIEVAL_MODE,
    retrieve: Callable[[str, str], Sequence[pipeline.RetrievedChunk]] = pipeline.retrieve,
    answer: Callable[[str], pipeline.AnswerResult] | None = None,
    pacer: pacing.Pacer | None = None,
) -> dict[str, Any]:
    """Run retrieval scoring, then every question through the shared answer function."""
    pacer = pacer or pacing.Pacer.from_env()
    answer = answer or pipeline.answer_question
    retrieved: dict[str, Sequence[pipeline.RetrievedChunk]] = {}

    def recording_retrieve(text: str, retrieval_mode: str) -> Sequence[pipeline.RetrievedChunk]:
        retrieved[text] = retrieve(text, retrieval_mode)
        return retrieved[text]

    results = run_retrieval_eval(
        questions, eval_path=eval_path, mode=mode, retrieve=recording_retrieve
    )
    rows: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    not_run: list[dict[str, str]] = []
    stop_reason: str | None = None
    for question in questions:
        base = {"id": question.id, "category": question.category.value}
        if stop_reason:
            not_run.append(base)
            continue
        estimate = pacing.estimate_tokens(
            pipeline.SYSTEM_PROMPT,
            question.question,
            pipeline._format_evidence(list(retrieved.get(question.question, ()))),
        )
        if pacer.budget_reached(estimate):
            stop_reason = "daily token budget reached"
            not_run.append(base)
            continue
        pacer.wait_for(estimate)
        try:
            result = answer(question.question)
        except Exception as error:  # a provider failure must not abort the run
            pacer.record(None)
            failures.append({**base, "stage": "answer", "error": f"{type(error).__name__}: {error}"})
            rows.append({**base, "status": "failed"})
            continue
        pacer.record(result.total_tokens)
        rows.append(
            {
                **base,
                "status": "ok",
                "abstained": result.abstained,
                "latency_seconds": result.latency_seconds,
                "cost_usd": result.cost_usd,
                "tokens": result.total_tokens,
            }
        )

    incomplete = bool(failures or not_run)
    results["kind"] = "answer-level"
    results["status"] = "incomplete" if incomplete else "complete"
    results["answers"] = {
        "metrics": _answer_metrics(rows, len(failures)),
        "questions": rows,
        "failures": failures,
        "not_run": not_run,
        "stop_reason": stop_reason,
        "message": DAILY_BUDGET_MESSAGE if stop_reason else None,
        "limits": {
            "requests_per_minute": pacer.requests_per_minute,
            "tokens_per_minute": pacer.tokens_per_minute,
            "daily_token_budget": pacer.daily_token_budget,
        },
    }
    if results_path is not None:
        results_path.parent.mkdir(parents=True, exist_ok=True)
        results_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    return results


def format_answer_report(results: dict[str, Any]) -> str:
    answers = results["answers"]
    m = answers["metrics"]
    latency, cost = m["latency_seconds"], m["cost_usd"]
    lines = [format_retrieval_report(results), ""]
    if results["status"] != "complete":
        lines.append("Status: INCOMPLETE — do not read these results as a full run.")
    lines += [
        "Answer-level eval:",
        f"  Abstention rate (unanswerable, n={m['unanswerable']['count']}): "
        f"{_pct(m['unanswerable']['abstention_rate'])}",
        f"  False-abstention rate (answerable, n={m['answerable']['count']}): "
        f"{_pct(m['answerable']['false_abstention_rate'])}",
        f"  Latency: mean {_pct(latency['mean'])} s, max {_pct(latency['max'])} s",
        f"  Estimated cost: ${cost['total']:.6f} ({cost['unknown']} answers without a price)",
        f"  Tokens used: {m['tokens']}",
        f"Failed calls: {m['failed']}",
    ]
    lines += [f"  {f['id']} ({f['stage']}): {f['error']}" for f in answers["failures"]]
    if answers["not_run"]:
        lines.append(f"Not run: {', '.join(q['id'] for q in answers['not_run'])}")
    if answers["message"]:
        lines.append(answers["message"])
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None, known_sources: Collection[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate the eval set and score retrieval and answers.")
    parser.add_argument("--path", type=Path, default=EVAL_SET_PATH, help="eval set JSON file")
    parser.add_argument(
        "--validate-only", action="store_true", help="validate the eval set and stop"
    )
    parser.add_argument(
        "--retrieval-only",
        action="store_true",
        help="score retrieval (hit rate, MRR) without generation",
    )
    args = parser.parse_args(argv)
    try:
        questions = load_eval_set(args.path, known_sources)
    except EvalSetError as error:
        print(f"Invalid eval set: {error}", file=sys.stderr)
        return 1
    print(format_summary(questions))
    if args.validate_only:
        return 0
    if args.retrieval_only:
        try:
            results = run_retrieval_eval(
                questions, eval_path=args.path, results_path=RESULTS_PATH
            )
        except pipeline.IndexNotReadyError as error:
            print(error, file=sys.stderr)
            return 1
        print(format_retrieval_report(results))
        print(f"Results written to {RESULTS_PATH}")
        return 0
    try:
        results = run_answer_eval(questions, eval_path=args.path, results_path=RESULTS_PATH)
    except pipeline.IndexNotReadyError as error:
        print(error, file=sys.stderr)
        return 1
    print(format_answer_report(results))
    print(f"Results written to {RESULTS_PATH}")
    return 0 if results["status"] == "complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
