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
from incident_rag import eval_progress, judge as judge_mod, pacing, pipeline
from incident_rag.paths import DATA_DIR, PROJECT_ROOT

EVAL_SET_PATH = PROJECT_ROOT / "eval" / "eval_set.json"
RESULTS_PATH = DATA_DIR / "eval-latest.json"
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
    pairs = sorted((d.source_url, d.content_sha256) for d in load_manifest())
    return hashlib.sha256(json.dumps(pairs).encode("utf-8")).hexdigest()


def _text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run_configuration(eval_path: Path, mode: str) -> dict[str, Any]:
    generation = pipeline.generation_model()
    judge_name = judge_mod.judge_model()
    return {
        "eval_set": hashlib.sha256(eval_path.read_bytes()).hexdigest(),
        "manifest": _manifest_hash(),
        "index": pipeline.index_identity(),
        "modes": [mode],
        "settings": {
            "top_k": pipeline.TOP_K,
            "chunk_size": pipeline.CHUNK_SIZE,
            "chunk_overlap": pipeline.CHUNK_OVERLAP,
        },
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


def _plan_load(
    questions: Sequence[EvalQuestion],
    retrieved: dict[str, Sequence[pipeline.RetrievedChunk]],
    store: eval_progress.ProgressStore,
    mode: str,
    pacer: pacing.Pacer,
    judge_pacer: pacing.Pacer,
) -> list[str]:
    """Describe the worst-case remaining load before any provider call is made."""
    answer_calls = judge_calls = answer_tokens = judge_tokens = 0
    for question in questions:
        chunks = list(retrieved.get(question.question, ()))
        evidence = pipeline._format_evidence(chunks)
        saved = store.get(mode, "answers", question.id)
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


def run_answer_eval(
    questions: Sequence[EvalQuestion],
    *,
    eval_path: Path = EVAL_SET_PATH,
    results_path: Path | None = None,
    progress_path: Path | None = None,
    fresh: bool = False,
    mode: str = pipeline.DEFAULT_RETRIEVAL_MODE,
    retrieve: Callable[[str, str], Sequence[pipeline.RetrievedChunk]] = pipeline.retrieve,
    answer: Callable[[str], pipeline.AnswerResult] | None = None,
    judge: Callable[..., judge_mod.JudgeResult] | None = None,
    pacer: pacing.Pacer | None = None,
    judge_pacer: pacing.Pacer | None = None,
    announce: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Run retrieval scoring, answer every question, then judge non-abstained answers.

    Completed stages are saved per question; a rerun with the same configuration fingerprint
    reuses them instead of repeating provider calls.
    """
    answer = answer or pipeline.answer_question
    judge = judge or judge_mod.judge_answer
    configuration = _run_configuration(eval_path, mode)
    models = configuration["models"]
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

    retrieved: dict[str, Sequence[pipeline.RetrievedChunk]] = {}

    def recording_retrieve(text: str, retrieval_mode: str) -> Sequence[pipeline.RetrievedChunk]:
        saved = store.get(retrieval_mode, "retrieval", text)
        if saved is not None:
            retrieved[text] = [eval_progress.chunk_from_dict(c) for c in saved["chunks"]]
        else:
            retrieved[text] = retrieve(text, retrieval_mode)
            store.put(
                retrieval_mode,
                "retrieval",
                text,
                {"chunks": [eval_progress.chunk_to_dict(c) for c in retrieved[text]]},
            )
        return retrieved[text]

    results = run_retrieval_eval(
        questions, eval_path=eval_path, mode=mode, retrieve=recording_retrieve
    )
    if announce:
        for line in _plan_load(questions, retrieved, store, mode, pacer, judge_pacer):
            announce(line)

    def spend(p: pacing.Pacer, model: str, before: int, tokens: int | None) -> None:
        p.record(tokens)
        store.add_tokens(model, p.tokens_used - before)

    rows: list[dict[str, Any]] = []
    judge_rows: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    judge_failures: list[dict[str, str]] = []
    not_run: list[dict[str, str]] = []
    judge_not_run: list[dict[str, str]] = []
    stop_reason: str | None = None
    judge_stop_reason: str | None = None
    non_abstained = answers_reused = judgements_reused = 0
    for question in questions:
        base = {"id": question.id, "category": question.category.value}
        evidence = pipeline._format_evidence(list(retrieved.get(question.question, ())))
        saved_answer = store.get(mode, "answers", question.id)
        if saved_answer is not None:
            result = eval_progress.answer_from_dict(saved_answer)
            answers_reused += 1
        else:
            if stop_reason:
                not_run.append(base)
                continue
            estimate = pacing.estimate_tokens(pipeline.SYSTEM_PROMPT, question.question, evidence)
            if pacer.budget_reached(estimate):
                stop_reason = "daily token budget reached"
                not_run.append(base)
                continue
            pacer.wait_for(estimate)
            before = pacer.tokens_used
            try:
                result = answer(question.question)
            except Exception as error:  # a provider failure must not abort the run
                spend(pacer, models["generation"], before, None)
                failures.append(
                    {**base, "stage": "answer", "error": f"{type(error).__name__}: {error}"}
                )
                rows.append({**base, "status": "failed"})
                continue
            spend(pacer, models["generation"], before, result.total_tokens)
            store.put(mode, "answers", question.id, eval_progress.answer_to_dict(result))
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
        if result.abstained:
            continue
        non_abstained += 1

        saved_judgement = store.get(mode, "judgements", question.id)
        if saved_judgement is not None:
            scores = saved_judgement
            judgements_reused += 1
        else:
            if judge_stop_reason:
                judge_not_run.append(base)
                continue
            estimate = pacing.estimate_tokens(
                judge_mod.JUDGE_PROMPT, question.question, result.answer, evidence
            )
            if judge_pacer.budget_reached(estimate):
                judge_stop_reason = "daily token budget reached"
                judge_not_run.append(base)
                continue
            judge_pacer.wait_for(estimate)
            before = judge_pacer.tokens_used
            try:
                judged = judge(
                    question.question,
                    result.answer,
                    question.expected_sources,
                    result.retrieved_chunks,
                )
            except Exception as error:  # a failed or invalid judgement excludes only judge metrics
                spend(judge_pacer, models["judge"], before, getattr(error, "tokens", None))
                judge_failures.append(
                    {**base, "stage": "judge", "error": f"{type(error).__name__}: {error}"}
                )
                judge_rows.append({**base, "status": "failed"})
                continue
            spend(judge_pacer, models["judge"], before, judged.tokens)
            scores = {
                "correctness": judged.correctness,
                "faithfulness": judged.faithfulness,
                "cost_usd": judged.cost_usd,
                "tokens": judged.tokens,
            }
            store.put(mode, "judgements", question.id, scores)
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

    incomplete = bool(failures or not_run or judge_failures or judge_not_run)
    results["kind"] = "answer-level"
    results["status"] = "incomplete" if incomplete else "complete"
    results["models"] = models
    results["prompt_versions"] = configuration["prompts"]
    results["schema_version"] = RESULT_SCHEMA_VERSION
    results["resume"] = {
        "resumed": store.resumed,
        "answers_reused": answers_reused,
        "judgements_reused": judgements_reused,
    }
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
    results["judge"] = {
        "label": "approximate",
        "model": models["judge"],
        "metrics": _judge_metrics(judge_rows, len(judge_failures), non_abstained),
        "questions": judge_rows,
        "failures": judge_failures,
        "not_run": judge_not_run,
        "stop_reason": judge_stop_reason,
        "message": DAILY_BUDGET_MESSAGE if judge_stop_reason else None,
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
    judge = results["judge"]
    jm = judge["metrics"]
    lines += [
        "",
        f"Judge ({judge['model']}; approximate, not ground truth):",
        f"  Correctness mean 0-2 (approximate): {_pct(jm['correctness_mean'])} "
        f"(n={jm['judged']} of {jm['non_abstained']} non-abstained)",
        f"  Faithfulness mean 0-2 (approximate): {_pct(jm['faithfulness_mean'])} "
        f"(n={jm['judged']} of {jm['non_abstained']} non-abstained)",
        f"  Judge cost: ${jm['cost_usd']['total']:.6f} "
        f"({jm['cost_usd']['unknown']} without a price); judge tokens: {jm['tokens']}",
        f"Judge failures: {jm['failed']}",
    ]
    lines += [f"  {f['id']} ({f['stage']}): {f['error']}" for f in judge["failures"]]
    if judge["not_run"]:
        lines.append(f"Judge not run: {', '.join(q['id'] for q in judge['not_run'])}")
    if judge["message"]:
        lines.append(judge["message"])
    resume = results["resume"]
    if resume["resumed"]:
        lines.append(
            f"Resumed saved progress: {resume['answers_reused']} answers and "
            f"{resume['judgements_reused']} judgements reused."
        )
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
    parser.add_argument(
        "--fresh", action="store_true", help="discard saved eval progress before running"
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
        results = run_answer_eval(
            questions,
            eval_path=args.path,
            results_path=RESULTS_PATH,
            progress_path=PROGRESS_PATH,
            fresh=args.fresh,
            announce=print,
        )
    except pipeline.IndexNotReadyError as error:
        print(error, file=sys.stderr)
        return 1
    print(format_answer_report(results))
    print(f"Results written to {RESULTS_PATH}")
    return 0 if results["status"] == "complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
