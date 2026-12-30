"""Load and validate the eval set of questions with known expected source postmortems."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from collections import Counter
from collections.abc import Callable, Collection, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial
from enum import Enum
from pathlib import Path
from typing import Any

from incident_rag.corpus import load_manifest
from incident_rag import answer_cache, eval_progress, eval_results, judge as judge_mod, pacing, pipeline
from incident_rag import telemetry
from incident_rag.paths import DATA_DIR, PROJECT_ROOT

EVAL_SET_PATH = PROJECT_ROOT / "eval" / "eval_set.json"
RESULTS_PATH = eval_results.RESULTS_PATH
PROGRESS_PATH = DATA_DIR / "eval-progress.json"
RESULT_SCHEMA_VERSION = 2
# Rough allowances for output and the judged answer, which the characters/4 estimate omits.
ANSWER_OUTPUT_ALLOWANCE = 400
JUDGE_ANSWER_ALLOWANCE = 100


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


def inaccessible_question_ids(questions: Sequence[EvalQuestion], user: str) -> list[str]:
    """IDs of questions whose expected sources the user cannot see; never titles or content."""
    permitted = pipeline.permitted_source_urls(user)
    return [q.id for q in questions if any(s not in permitted for s in q.expected_sources)]


def format_summary(questions: Sequence[EvalQuestion]) -> str:
    counts = Counter(q.category for q in questions)
    lines = [f"Eval set: {len(questions)} questions"]
    lines += [f"  {c.value}: {counts[c]}" for c in Category]
    return "\n".join(lines)


def _distinct_sources(chunks: Sequence[pipeline.RetrievedChunk]) -> list[str]:
    return list(dict.fromkeys(c.citation.source_url for c in chunks))


def _retrieve_for_eval(
    retrieve: Callable[[str, str], Sequence[pipeline.RetrievedChunk]],
    question: str,
    mode: str,
) -> list[pipeline.RetrievedChunk]:
    """Treat explicit access denial as an empty result in retrieval metrics."""
    try:
        return list(retrieve(question, mode))
    except pipeline.AccessDeniedError:
        telemetry.event(
            "operation.diagnostic",
            operation_name="evaluation.retrieval",
            attributes={"reason": "access_denied"},
        )
        return []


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


def _require_scoring_user(user: str | None) -> str:
    if user is None or not user.strip():
        raise ValueError(
            "A scoring run needs an explicit user; pass user=... "
            "(no user would score an empty view)."
        )
    return user


def _settings() -> dict[str, Any]:
    return {
        "top_k": pipeline.TOP_K,
        "chunk_size": pipeline.CHUNK_SIZE,
        "chunk_overlap": pipeline.CHUNK_OVERLAP,
        "candidate_pool": pipeline.CANDIDATE_POOL,
        "rrf_k": pipeline.RRF_K,
    }


@telemetry.traced("evaluation.retrieval_run")
def run_retrieval_eval(
    questions: Sequence[EvalQuestion],
    *,
    eval_path: Path = EVAL_SET_PATH,
    results_path: Path | None = None,
    mode: str = pipeline.DEFAULT_RETRIEVAL_MODE,
    user: str | None = None,
    retrieve: Callable[[str, str], Sequence[pipeline.RetrievedChunk]] | None = None,
    within_answer_run: bool = False,
) -> dict[str, Any]:
    """Score the Retrieval step only, as `user`; generation is never invoked."""
    telemetry.set_current_attributes(
        {
            "question_count": len(questions),
            "mode_count": 1,
            "retrieval_mode": mode,
            "user_present": bool(user),
        }
    )
    user = _require_scoring_user(user)
    retrieve = retrieve or partial(pipeline.retrieve, user=user)
    rows: list[dict[str, Any]] = []
    unanswerable: list[dict[str, Any]] = []
    with telemetry.operation(
        "evaluation.mode",
        {"retrieval_mode": mode, "question_count": len(questions)},
    ):
        if not within_answer_run:
            telemetry.event(
                "operation.skipped",
                operation_name="evaluation.answer",
                attributes={"reason": "not_applicable"},
            )
            telemetry.event(
                "operation.skipped",
                operation_name="evaluation.judge",
                attributes={"reason": "not_applicable"},
            )
        for ordinal, question in enumerate(questions, start=1):
            with telemetry.operation(
                "evaluation.question",
                {
                    "ordinal": ordinal,
                    "category": question.category.value,
                    "retrieval_mode": mode,
                },
            ):
                with telemetry.operation(
                    "evaluation.retrieval", {"retrieval_mode": mode}
                ):
                    sources = _distinct_sources(
                        _retrieve_for_eval(retrieve, question.question, mode)
                    )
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
        "user": user,
        "settings": _settings(),
        "metrics": metrics,
        "questions": rows,
        "unanswerable": unanswerable,
    }
    if not within_answer_run:
        _persist_results(results, results_path)
    return results


def _combine(per_mode: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Merge per-mode retrieval results into one record with a `modes` section."""
    shared = {
        k: v for k, v in per_mode[0].items() if k not in ("mode", "metrics", "questions", "unanswerable")
    }
    shared["modes"] = {
        r["mode"]: {k: r[k] for k in ("mode", "metrics", "questions", "unanswerable")}
        for r in per_mode
    }
    return shared


@telemetry.traced("evaluation.run")
def run_retrieval_comparison(
    questions: Sequence[EvalQuestion],
    *,
    eval_path: Path = EVAL_SET_PATH,
    results_path: Path | None = None,
    modes: Sequence[str] = pipeline.RETRIEVAL_MODES,
    user: str | None = None,
    retrieve: Callable[[str, str], Sequence[pipeline.RetrievedChunk]] | None = None,
) -> dict[str, Any]:
    """Score the Retrieval step of every mode over the same questions; generation never runs."""
    telemetry.set_current_attributes(
        {
            "question_count": len(questions),
            "mode_count": len(modes),
            "user_present": bool(user),
        }
    )
    user = _require_scoring_user(user)
    results = _combine(
        [
            run_retrieval_eval(questions, eval_path=eval_path, mode=m, user=user, retrieve=retrieve)
            for m in modes
        ]
    )
    _persist_results(results, results_path)
    return results


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.3f}"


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


def _judge_metrics(
    rows: Sequence[dict[str, Any]], failed: int, non_abstained: int
) -> dict[str, Any]:
    judged = [r for r in rows if r["status"] == "ok"]
    costs = [r["cost_usd"] for r in judged if r["cost_usd"] is not None]
    return {
        "approximate": True,
        "correctness_mean": _mean_or_none([r["correctness"] for r in judged]),
        "faithfulness_mean": _mean_or_none([r["faithfulness"] for r in judged]),
        "judged": len(judged),
        "failed": failed,
        "non_abstained": non_abstained,
        "cost_usd": {"total": sum(costs), "known": len(costs), "unknown": len(judged) - len(costs)},
        "tokens": sum(r["tokens"] for r in judged if r["tokens"] is not None),
    }


def _manifest_hash() -> str:
    pairs = sorted(
        (d.source_url, d.content_sha256, sorted(d.allowed_users)) for d in load_manifest()
    )
    return hashlib.sha256(json.dumps(pairs).encode("utf-8")).hexdigest()


def _text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run_configuration(eval_path: Path, modes: Sequence[str], user: str) -> dict[str, Any]:
    generation = pipeline.generation_model()
    judge_name = judge_mod.judge_model()
    return {
        "eval_set": hashlib.sha256(eval_path.read_bytes()).hexdigest(),
        "manifest": _manifest_hash(),
        "user": user,
        "index": pipeline.index_identity(),
        "modes": list(modes),
        "settings": _settings(),
        "models": {"generation": generation, "judge": judge_name},
        "prompts": {
            "generation": _text_hash(pipeline.SYSTEM_PROMPT),
            "judge": _text_hash(judge_mod.JUDGE_PROMPT),
        },
        "prices": {
            "generation": [
                pipeline._price_per_m(
                    "OPENAI_INPUT_PRICE_PER_M", pipeline.DEFAULT_INPUT_PRICE_PER_M, generation
                ),
                pipeline._price_per_m(
                    "OPENAI_OUTPUT_PRICE_PER_M", pipeline.DEFAULT_OUTPUT_PRICE_PER_M, generation
                ),
            ],
            "judge": list(judge_mod.judge_prices(judge_name)),
        },
        "schema_version": RESULT_SCHEMA_VERSION,
    }


def _same_retrieval(
    a: Sequence[pipeline.RetrievedChunk], b: Sequence[pipeline.RetrievedChunk]
) -> bool:
    """Same chunks in the same order; scores differ by mode and do not matter here."""
    return [(c.text, c.citation.source_url) for c in a] == [
        (c.text, c.citation.source_url) for c in b
    ]


Retrieved = dict[tuple[str, str], Sequence[pipeline.RetrievedChunk]]


def _shared_with(retrieved: Retrieved, earlier: Sequence[str], mode: str, text: str) -> str | None:
    """The earlier mode that retrieved exactly the same chunks for this question, if any."""
    return next(
        (e for e in earlier if _same_retrieval(retrieved[e, text], retrieved[mode, text])), None
    )


def _plan_load(
    questions: Sequence[EvalQuestion],
    retrieved: Retrieved,
    store: eval_progress.ProgressStore,
    modes: Sequence[str],
    pacer: pacing.Pacer,
    judge_pacer: pacing.Pacer,
) -> list[str]:
    """Describe the worst-case remaining load before any provider call is made."""
    answer_calls = judge_calls = answer_tokens = judge_tokens = 0
    for index, mode in enumerate(modes):
        for question in questions:
            saved = store.get(mode, "answers", question.id)
            shared = _shared_with(retrieved, modes[:index], mode, question.question)
            if shared and (saved is None or saved == store.get(shared, "answers", question.id)):
                continue  # an earlier mode's answer and judgement are reused
            chunks = list(retrieved.get((mode, question.question), ()))
            evidence = pipeline._format_evidence(chunks)
            if saved is None:
                answer_calls += 1
                answer_tokens += pacing.estimate_tokens(
                    pipeline.SYSTEM_PROMPT, question.question, evidence
                ) + ANSWER_OUTPUT_ALLOWANCE
            if (saved is None or not saved["abstained"]) and not store.get(
                mode, "judgements", question.id
            ):
                judge_calls += 1
                judge_tokens += pacing.estimate_tokens(
                    judge_mod.JUDGE_PROMPT, question.question, evidence
                ) + ANSWER_OUTPUT_ALLOWANCE + JUDGE_ANSWER_ALLOWANCE
    calls, tokens = answer_calls + judge_calls, answer_tokens + judge_tokens
    minutes = max(calls / pacer.requests_per_minute, tokens / pacer.tokens_per_minute)
    lines = [
        f"Planned load: up to {calls} provider calls ({answer_calls} answer, {judge_calls} judge); "
        f"estimated {tokens} tokens, about {minutes:.0f} min at the configured limits."
    ]
    for label, needed, p in (("answer", answer_tokens, pacer), ("judge", judge_tokens, judge_pacer)):
        left = max(p.daily_token_budget - p.tokens_used, 0)
        if needed > left:
            lines.append(
                f"WARNING: the estimated {label} tokens ({needed}) exceed the daily budget left "
                f"({left}); the run will stop at the budget and can be resumed later."
            )
    return lines


@dataclass
class _Usage:
    """Provider usage newly incurred by executed calls; unknown values keep the total null."""

    calls: int = 0
    tokens: int = 0
    cost: float = 0.0
    tokens_known: bool = True
    cost_known: bool = True

    def add(self, tokens: int | None, cost: float | None) -> None:
        self.calls += 1
        if tokens is None:
            self.tokens_known = False
        else:
            self.tokens += tokens
        if cost is None:
            self.cost_known = False
        else:
            self.cost += cost

    def attributes(self, prefix: str) -> dict[str, object]:
        return {
            f"{prefix}_tokens": self.tokens if self.tokens_known else None,
            f"{prefix}_cost_usd": self.cost if self.cost_known else None,
        }


@telemetry.traced("evaluation.run")
def run_answer_eval(
    questions: Sequence[EvalQuestion],
    *,
    eval_path: Path = EVAL_SET_PATH,
    results_path: Path | None = None,
    progress_path: Path | None = None,
    fresh: bool = False,
    modes: Sequence[str] = (pipeline.DEFAULT_RETRIEVAL_MODE,),
    user: str | None = None,
    retrieve: Callable[[str, str], Sequence[pipeline.RetrievedChunk]] | None = None,
    answer: Callable[[str, str], pipeline.AnswerResult] | None = None,
    cached_probe: Callable[[str, list[pipeline.RetrievedChunk]], bool] | None = None,
    judge: Callable[..., judge_mod.JudgeResult] | None = None,
    pacer: pacing.Pacer | None = None,
    judge_pacer: pacing.Pacer | None = None,
    announce: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Run retrieval scoring, answer every question, then judge non-abstained answers, per mode.

    Completed stages are saved per question; a rerun with the same configuration fingerprint
    reuses them instead of repeating provider calls. When a later mode retrieves the same
    chunks in the same order as an earlier one, that answer and judgement are reused.
    """
    user = _require_scoring_user(user)
    telemetry.set_current_attributes(
        {"question_count": len(questions), "mode_count": len(modes), "user_present": True}
    )
    retrieve = retrieve or partial(pipeline.retrieve, user=user)
    answer = answer or (lambda text, mode: pipeline.answer_question(text, mode=mode, user=user))
    judge = judge or judge_mod.judge_answer
    cache_enabled = answer_cache.enabled()
    cached_probe = cached_probe or pipeline.answer_is_cached
    configuration = _run_configuration(eval_path, modes, user)
    models = configuration["models"]
    if progress_path is None:
        store = eval_progress.ProgressStore(
            progress_path, eval_progress.fingerprint(configuration), fresh=fresh
        )
    else:
        with telemetry.operation("evaluation.progress_persist"):
            store = eval_progress.ProgressStore(
                progress_path, eval_progress.fingerprint(configuration), fresh=fresh
            )
    pacer = pacer or pacing.Pacer.from_env()
    pacer.add_used(store.tokens_used_today(models["generation"]))
    if models["judge"] == models["generation"]:
        judge_pacer = pacer
    else:
        judge_pacer = judge_pacer or pacing.Pacer.from_env()
        judge_pacer.add_used(store.tokens_used_today(models["judge"]))

    retrieved: Retrieved = {}
    answer_usage, judge_usage = _Usage(), _Usage()
    retrieval_reused = 0
    executed_retrievals: set[tuple[str, str]] = set()

    def save(mode: str, stage: str, question_id: str, payload: dict[str, Any]) -> None:
        if not store.persistent:
            store.put(mode, stage, question_id, payload)
            return
        with telemetry.operation("evaluation.progress_persist"):
            store.put(mode, stage, question_id, payload)

    def recording_retrieve(text: str, retrieval_mode: str) -> Sequence[pipeline.RetrievedChunk]:
        nonlocal retrieval_reused
        saved = store.get(retrieval_mode, "retrieval", text)
        if saved is not None:
            chunks = [eval_progress.chunk_from_dict(c) for c in saved["chunks"]]
            if (retrieval_mode, text) not in executed_retrievals:
                retrieval_reused += 1
                telemetry.event(
                    "operation.reused",
                    operation_name="evaluation.retrieval",
                    attributes={"origin": "saved_progress"},
                )
        else:
            chunks = _retrieve_for_eval(retrieve, text, retrieval_mode)
            executed_retrievals.add((retrieval_mode, text))
            save(
                retrieval_mode,
                "retrieval",
                text,
                {"chunks": [eval_progress.chunk_to_dict(c) for c in chunks]},
            )
        retrieved[retrieval_mode, text] = chunks
        return chunks

    retrieval_results = [
        run_retrieval_eval(
            questions,
            eval_path=eval_path,
            mode=m,
            user=user,
            retrieve=recording_retrieve,
            within_answer_run=True,
        )
        for m in modes
    ]
    if announce:
        for line in _plan_load(questions, retrieved, store, modes, pacer, judge_pacer):
            announce(line)

    def spend(p: pacing.Pacer, model: str, before: int, tokens: int | None) -> None:
        p.record(tokens)
        store.add_tokens(model, p.tokens_used - before)

    reused = {"answers": 0, "judgements": 0, "shared_answers": 0, "shared_judgements": 0}

    def reuse_event(stage: str, ordinal: int, origin: str) -> None:
        telemetry.event(
            "operation.reused",
            operation_name=stage,
            attributes={"ordinal": ordinal, "origin": origin},
        )

    def skip_for_budget(stage: str, ordinal: int, question_span: telemetry.Span) -> None:
        # An unrun answer also means its Judge call cannot run.
        for skipped in (
            ("evaluation.answer", "evaluation.judge")
            if stage == "evaluation.answer"
            else (stage,)
        ):
            telemetry.event(
                "operation.skipped",
                operation_name=skipped,
                attributes={"ordinal": ordinal, "reason": "budget_reached"},
            )
        question_span.set_outcome("partial")

    def run_mode(mode: str, earlier: Sequence[str]) -> dict[str, Any]:
        rows: list[dict[str, Any]] = []
        judge_rows: list[dict[str, Any]] = []
        failures: list[dict[str, str]] = []
        judge_failures: list[dict[str, str]] = []
        not_run: list[dict[str, str]] = []
        judge_not_run: list[dict[str, str]] = []
        stop_reason: str | None = None
        judge_stop_reason: str | None = None
        non_abstained = 0

        def run_question(ordinal: int, question: EvalQuestion, question_span: telemetry.Span) -> None:
            nonlocal stop_reason, judge_stop_reason, non_abstained
            base = {"id": question.id, "category": question.category.value}
            evidence = pipeline._format_evidence(list(retrieved[mode, question.question]))
            shared = _shared_with(retrieved, earlier, mode, question.question)
            saved_answer = store.get(mode, "answers", question.id)
            if saved_answer is None and shared:
                saved_answer = store.get(shared, "answers", question.id)
                if saved_answer is not None:
                    save(mode, "answers", question.id, saved_answer)
                    reused["shared_answers"] += 1
                    reuse_event("evaluation.answer", ordinal, "earlier_mode")
            elif saved_answer is not None:
                reused["answers"] += 1
                reuse_event("evaluation.answer", ordinal, "saved_progress")
            answer_shared = (
                saved_answer is not None
                and shared is not None
                and saved_answer == store.get(shared, "answers", question.id)
            )
            if saved_answer is not None:
                result = eval_progress.answer_from_dict(saved_answer)
            else:
                # A cache hit makes no provider call, so it never waits for or spends budget.
                will_hit = cache_enabled and cached_probe(
                    question.question, list(retrieved[mode, question.question])
                )
                if stop_reason and not will_hit:
                    skip_for_budget("evaluation.answer", ordinal, question_span)
                    not_run.append(base)
                    return
                estimate = pacing.estimate_tokens(
                    pipeline.SYSTEM_PROMPT, question.question, evidence
                )
                if not will_hit and pacer.budget_reached(estimate):
                    stop_reason = "daily token budget reached"
                    skip_for_budget("evaluation.answer", ordinal, question_span)
                    not_run.append(base)
                    return
                if not will_hit:
                    with telemetry.operation(
                        "evaluation.pacing_wait", {"stage": "evaluation.answer"}
                    ):
                        pacer.wait_for(estimate)
                before = pacer.tokens_used
                failure: Exception | None = None
                with telemetry.operation(
                    "evaluation.answer", {"ordinal": ordinal, "retrieval_mode": mode}
                ) as answer_span:
                    try:
                        result = answer(question.question, mode)
                    except Exception as error:  # a provider failure must not abort the run
                        answer_span.set_outcome("error")
                        answer_span.set_error(error)
                        failure = error
                    else:
                        answer_span.set_attributes(
                            {
                                "answer_tokens": result.total_tokens,
                                "answer_cost_usd": result.cost_usd,
                            }
                        )
                        if result.abstained:
                            answer_span.set_outcome("abstained")
                if failure is not None:
                    spend(pacer, models["generation"], before, None)
                    answer_usage.add(None, None)
                    failures.append(
                        {**base, "stage": "answer", "error": f"{type(failure).__name__}: {failure}"}
                    )
                    rows.append({**base, "status": "failed"})
                    question_span.set_outcome("error")
                    telemetry.event(
                        "operation.skipped",
                        operation_name="evaluation.judge",
                        attributes={"ordinal": ordinal, "reason": "upstream_failure"},
                    )
                    return
                if not result.cached:
                    spend(pacer, models["generation"], before, result.total_tokens)
                    answer_usage.add(result.total_tokens, result.cost_usd)
                save(mode, "answers", question.id, eval_progress.answer_to_dict(result))
            rows.append(
                {
                    **base,
                    "status": "ok",
                    "abstained": result.abstained,
                    "latency_seconds": result.latency_seconds,
                    "cost_usd": result.cost_usd,
                    "tokens": result.total_tokens,
                    "cached": result.cached,
                }
            )
            if result.abstained:
                telemetry.event(
                    "operation.skipped",
                    operation_name="evaluation.judge",
                    attributes={"ordinal": ordinal, "reason": "abstained"},
                )
                return
            non_abstained += 1

            saved_judgement = store.get(mode, "judgements", question.id)
            if saved_judgement is None and shared and answer_shared:
                saved_judgement = store.get(shared, "judgements", question.id)
                if saved_judgement is not None:
                    save(mode, "judgements", question.id, saved_judgement)
                    reused["shared_judgements"] += 1
                    reuse_event("evaluation.judge", ordinal, "earlier_mode")
            elif saved_judgement is not None:
                reused["judgements"] += 1
                reuse_event("evaluation.judge", ordinal, "saved_progress")
            if saved_judgement is not None:
                scores = saved_judgement
            else:
                if judge_stop_reason:
                    skip_for_budget("evaluation.judge", ordinal, question_span)
                    judge_not_run.append(base)
                    return
                estimate = pacing.estimate_tokens(
                    judge_mod.JUDGE_PROMPT, question.question, result.answer, evidence
                )
                if judge_pacer.budget_reached(estimate):
                    judge_stop_reason = "daily token budget reached"
                    skip_for_budget("evaluation.judge", ordinal, question_span)
                    judge_not_run.append(base)
                    return
                with telemetry.operation(
                    "evaluation.pacing_wait", {"stage": "evaluation.judge"}
                ):
                    judge_pacer.wait_for(estimate)
                before = judge_pacer.tokens_used
                judge_failure: Exception | None = None
                with telemetry.operation(
                    "evaluation.judge", {"ordinal": ordinal, "retrieval_mode": mode}
                ) as judge_span:
                    try:
                        judged = judge(
                            question.question,
                            result.answer,
                            question.expected_sources,
                            result.retrieved_chunks,
                        )
                    except Exception as error:  # a failed judgement excludes only judge metrics
                        judge_span.set_outcome("error")
                        judge_span.set_error(error)
                        judge_span.set_attributes(
                            {"judge_tokens": getattr(error, "tokens", None), "judge_cost_usd": None}
                        )
                        judge_failure = error
                    else:
                        judge_span.set_attributes(
                            {"judge_tokens": judged.tokens, "judge_cost_usd": judged.cost_usd}
                        )
                if judge_failure is not None:
                    tokens = getattr(judge_failure, "tokens", None)
                    spend(judge_pacer, models["judge"], before, tokens)
                    judge_usage.add(tokens, None)
                    judge_failures.append(
                        {
                            **base,
                            "stage": "judge",
                            "error": f"{type(judge_failure).__name__}: {judge_failure}",
                        }
                    )
                    judge_rows.append({**base, "status": "failed"})
                    question_span.set_outcome("error")
                    return
                spend(judge_pacer, models["judge"], before, judged.tokens)
                judge_usage.add(judged.tokens, judged.cost_usd)
                scores = {
                    "correctness": judged.correctness,
                    "faithfulness": judged.faithfulness,
                    "cost_usd": judged.cost_usd,
                    "tokens": judged.tokens,
                }
                save(mode, "judgements", question.id, scores)
            judge_rows.append(
                {
                    **base,
                    "status": "ok",
                    **scores,
                    # An answer to an unanswerable question cannot be correct.
                    "correctness": 0
                    if question.category is Category.UNANSWERABLE
                    else scores["correctness"],
                }
            )

        for ordinal, question in enumerate(questions, start=1):
            with telemetry.operation(
                "evaluation.question",
                {
                    "ordinal": ordinal,
                    "category": question.category.value,
                    "retrieval_mode": mode,
                },
            ) as question_span:
                run_question(ordinal, question, question_span)
        return {
            "answers": {
                "metrics": _answer_metrics(rows, len(failures)),
                "questions": rows,
                "failures": failures,
                "not_run": not_run,
                "cached_count": sum(1 for r in rows if r.get("cached")),
                "stop_reason": stop_reason,
                "message": DAILY_BUDGET_MESSAGE if stop_reason else None,
                "limits": {
                    "requests_per_minute": pacer.requests_per_minute,
                    "tokens_per_minute": pacer.tokens_per_minute,
                    "daily_token_budget": pacer.daily_token_budget,
                },
            },
            "judge": {
                "label": "approximate",
                "model": models["judge"],
                "metrics": _judge_metrics(judge_rows, len(judge_failures), non_abstained),
                "questions": judge_rows,
                "failures": judge_failures,
                "not_run": judge_not_run,
                "stop_reason": judge_stop_reason,
                "message": DAILY_BUDGET_MESSAGE if judge_stop_reason else None,
            },
        }

    results = _combine(retrieval_results)
    try:
        for index, mode in enumerate(modes):
            with telemetry.operation(
                "evaluation.mode",
                {"retrieval_mode": mode, "question_count": len(questions)},
            ) as mode_span:
                body = run_mode(mode, modes[:index])
                if any(
                    body[s][k] for s in ("answers", "judge") for k in ("failures", "not_run")
                ):
                    mode_span.set_outcome("partial")
            results["modes"][mode].update(body)
    finally:
        # Recorded even when a persistence failure unwinds the run.
        telemetry.set_current_attributes(
            {
                "answer_count": answer_usage.calls,
                "judge_count": judge_usage.calls,
                "answer_reuse_count": reused["answers"] + reused["shared_answers"],
                "judge_reuse_count": reused["judgements"] + reused["shared_judgements"],
                "retrieval_reuse_count": retrieval_reused,
                **answer_usage.attributes("answer"),
                **judge_usage.attributes("judge"),
            }
        )
    incomplete = any(
        body[section][key]
        for body in results["modes"].values()
        for section in ("answers", "judge")
        for key in ("failures", "not_run")
    )
    results["kind"] = "answer-level"
    results["status"] = "incomplete" if incomplete else "complete"
    results["answer_cache_enabled"] = cache_enabled
    results["models"] = models
    results["prompt_versions"] = configuration["prompts"]
    results["schema_version"] = RESULT_SCHEMA_VERSION
    results["resume"] = {
        "resumed": store.resumed,
        "answers_reused": reused["answers"],
        "judgements_reused": reused["judgements"],
        "answers_shared_across_modes": reused["shared_answers"],
        "judgements_shared_across_modes": reused["shared_judgements"],
    }
    telemetry.set_current_attributes(
        {
            "failure_count": sum(
                len(body[s]["failures"])
                for body in results["modes"].values()
                for s in ("answers", "judge")
            ),
            "not_run_count": sum(
                len(body[s]["not_run"])
                for body in results["modes"].values()
                for s in ("answers", "judge")
            ),
        }
    )
    _persist_results(results, results_path)
    return results


def _write(results: dict[str, Any], path: Path | None) -> None:
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


def _persist_results(results: dict[str, Any], path: Path | None) -> None:
    if path is None:
        telemetry.event(
            "operation.skipped",
            operation_name="evaluation.results_persist",
            attributes={"reason": "not_applicable"},
        )
        return
    mode_results = results.get("modes")
    mode_count = len(mode_results) if isinstance(mode_results, dict) else 1
    with telemetry.operation(
        "evaluation.results_persist",
        {
            "question_count": results["eval_set"]["size"],
            "mode_count": mode_count,
        },
    ):
        _write(results, path)


def _table(rows: Sequence[dict[str, str]]) -> list[str]:
    if not rows:
        return []
    columns = list(rows[0])
    widths = [max(len(r[c]) for r in [{c: c for c in columns}, *rows]) for c in columns]
    return [
        "  " + "  ".join(r[c].ljust(w) for c, w in zip(columns, widths)).rstrip()
        for r in [{c: c for c in columns}, *rows]
    ]


def format_comparison_report(results: dict[str, Any]) -> str:
    """Modes side by side in the terminal; the Eval results tab shows the same rows."""
    loaded = eval_results.parse_results(results)
    lines = [
        f"Eval ({', '.join(loaded.modes)}; top {results['settings']['top_k']}; "
        f"{results['eval_set']['size']} questions)"
    ]
    if results["status"] != "complete":
        lines.append("Status: INCOMPLETE — do not read these results as a full run.")
    lines += _table(eval_results.comparison_rows(loaded))
    if "hybrid" in loaded.modes:
        lines.append("Hybrid chunk scores are fused rank scores, not cosine similarities.")
    for mode, body in results["modes"].items():
        for section, label in (("answers", "Failed calls"), ("judge", "Judge failures")):
            failed = body.get(section, {}).get("failures", [])
            lines.append(f"[{mode}] {label}: {len(failed)}")
            lines += [f"  {f['id']} ({f['stage']}): {f['error']}" for f in failed]
            for key, text in (("not_run", "not run"),):
                missed = body.get(section, {}).get(key, [])
                if missed:
                    lines.append(f"  {section} {text}: {', '.join(q['id'] for q in missed)}")
            if body.get(section, {}).get("message"):
                lines.append(f"  {body[section]['message']}")
    lines.append("Per question (rank of first expected source):")
    lines += _table(eval_results.question_rows(loaded))
    resume = results.get("resume")
    if results.get("answer_cache_enabled") is False:
        lines.append("Answer cache: disabled for this run (answers restored from saved progress are not "
            "regenerated; add --fresh to force every answer fresh).")
    else:
        cached_total = sum(
            body.get("answers", {}).get("cached_count", 0) for body in results["modes"].values()
        )
        if cached_total:
            lines.append(
                f"Answer cache: {cached_total} answers came from the cache (cost and tokens "
                "count only newly generated answers); latency is not a fresh-run figure."
            )
    if resume and resume["resumed"]:
        lines.append(
            f"Resumed saved progress: {resume['answers_reused']} answers and "
            f"{resume['judgements_reused']} judgements reused."
        )
    if resume and resume.get("answers_shared_across_modes"):
        lines.append(
            f"Identical retrievals shared across modes: {resume['answers_shared_across_modes']} "
            f"answers, {resume['judgements_shared_across_modes']} judgements. Shared answers count "
            "in every mode's cost and token totals."
        )
    return "\n".join(lines)


@contextmanager
def _answer_cache_disabled(disabled: bool) -> Iterator[None]:
    """Turn the answer cache off for one run, restoring the caller's setting afterwards."""
    if not disabled:
        yield
        return
    previous = os.environ.get("ANSWER_CACHE")
    os.environ["ANSWER_CACHE"] = "off"
    try:
        yield
    finally:
        if previous is None:
            del os.environ["ANSWER_CACHE"]
        else:
            os.environ["ANSWER_CACHE"] = previous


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
    parser.add_argument(
        "--fresh", action="store_true", help="discard saved eval progress before running"
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="generate every answer fresh, ignoring the answer cache (this run only)",
    )
    parser.add_argument(
        "--modes",
        nargs="+",
        choices=pipeline.RETRIEVAL_MODES,
        default=list(pipeline.RETRIEVAL_MODES),
        help="retrieval modes to compare (default: all)",
    )
    parser.add_argument(
        "--user",
        default=os.getenv("INCIDENT_RAG_USER") or None,
        help="user to run as (default: $INCIDENT_RAG_USER); required for scoring runs",
    )
    args = parser.parse_args(argv)
    modes = list(dict.fromkeys(args.modes))
    if not args.validate_only:
        try:
            telemetry.initialize()
        except telemetry.TelemetryConfigurationError:
            print("error: Telemetry configuration is invalid.", file=sys.stderr)
            return 1
        root_name = "cli.retrieval_evaluation" if args.retrieval_only else "cli.evaluation"
        with telemetry.operation(root_name, expose_id=True) as span:
            span.set_attributes(
                {"mode_count": len(modes), "user_present": bool(args.user)}
            )
            try:
                questions = load_eval_set(args.path, known_sources)
                span.set_attributes({"question_count": len(questions)})
                print(format_summary(questions))
                retrieval_user = args.user
                if not retrieval_user:
                    message = (
                        "a scoring run needs a user; pass --user or set INCIDENT_RAG_USER "
                        "(no user would score an empty view)"
                    )
                    span.set_outcome("error")
                    span.set_error(ValueError(message))
                    print(f"error: {message}", file=sys.stderr)
                    return 1
                blocked = inaccessible_question_ids(questions, retrieval_user)
                if blocked:
                    print(
                        f"warning: user {retrieval_user!r} cannot access the expected sources of "
                        f"{len(blocked)} question(s); their scores reflect the restriction, "
                        f"not retrieval quality: {', '.join(blocked)}",
                        file=sys.stderr,
                    )
                if args.retrieval_only:
                    results = run_retrieval_comparison(
                        questions,
                        eval_path=args.path,
                        results_path=RESULTS_PATH,
                        modes=modes,
                        user=retrieval_user,
                    )
                else:
                    with _answer_cache_disabled(args.no_cache):
                        results = run_answer_eval(
                            questions,
                            eval_path=args.path,
                            results_path=RESULTS_PATH,
                            progress_path=PROGRESS_PATH,
                            fresh=args.fresh,
                            modes=modes,
                            user=retrieval_user,
                            announce=print,
                        )
            except EvalSetError as error:
                span.set_outcome("error")
                span.set_error(error)
                print(f"Invalid eval set: {error}", file=sys.stderr)
                return 1
            except (pipeline.IndexNotReadyError, pipeline.AccessManifestError) as error:
                span.set_outcome("error")
                span.set_error(error)
                print(error, file=sys.stderr)
                return 1
            print(format_comparison_report(results))
            print(f"Results written to {RESULTS_PATH}")
            if args.retrieval_only or results["status"] == "complete":
                return 0
            span.set_outcome("partial")
            return 2
    try:
        questions = load_eval_set(args.path, known_sources)
    except EvalSetError as error:
        print(f"Invalid eval set: {error}", file=sys.stderr)
        return 1
    print(format_summary(questions))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
