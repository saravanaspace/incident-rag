"""Read the latest eval results file for display; tolerant of extra and missing fields."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from incident_rag.paths import DATA_DIR

APPROXIMATE = "approximate"
RESULTS_PATH = DATA_DIR / "eval-latest.json"


class ResultsMissingError(Exception):
    """No results file exists yet."""


class ResultsUnreadableError(Exception):
    """The results file exists but cannot be used."""


@dataclass(frozen=True)
class EvalResults:
    status: str
    timestamp: str | None
    kind: str | None
    models: dict[str, str]
    eval_set_size: int | None
    modes: dict[str, dict[str, Any]] = field(default_factory=dict)
    user: str | None = None

    @property
    def complete(self) -> bool:
        return self.status == "complete"


def load_results(path: Path | None = None) -> EvalResults:
    path = path or RESULTS_PATH
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ResultsMissingError(str(path)) from None
    except (OSError, UnicodeDecodeError) as error:
        raise ResultsUnreadableError(f"Cannot read {path}: {error}") from None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise ResultsUnreadableError(f"{path} is not valid JSON: {error}") from None
    return parse_results(data, str(path))


def parse_results(data: object, source: str = "results") -> EvalResults:
    if not isinstance(data, dict):
        raise ResultsUnreadableError(f"{source} must contain a JSON object")

    raw_modes = data.get("modes")
    if raw_modes is None:
        raw_modes = {str(data.get("mode") or "vector"): data}
    if not isinstance(raw_modes, dict) or not all(isinstance(b, dict) for b in raw_modes.values()):
        raise ResultsUnreadableError(f"{source} has a malformed 'modes' section")
    modes = {str(name): _normalise(body) for name, body in raw_modes.items()}

    models = data.get("models")
    eval_set = data.get("eval_set")
    return EvalResults(
        status=str(data.get("status") or "unknown"),
        timestamp=_text(data.get("timestamp")),
        kind=_text(data.get("kind")),
        models={str(k): str(v) for k, v in models.items()} if isinstance(models, dict) else {},
        eval_set_size=eval_set.get("size") if isinstance(eval_set, dict) else None,
        modes=modes,
        user=_text(data.get("user")),
    )


def _text(value: object) -> str | None:
    return None if value is None else str(value)


def _normalise(body: dict[str, Any]) -> dict[str, Any]:
    metrics = body.get("metrics")
    questions = body.get("questions")
    failures = body.get("failures")
    answers, judge = body.get("answers"), body.get("judge")
    return {
        "metrics": metrics if isinstance(metrics, dict) else {},
        "answers": _section(answers),
        "judge": _section(judge),
        "questions": [q for q in questions if isinstance(q, dict)]
        if isinstance(questions, list)
        else [],
        "failures": _failure_count(failures, answers, judge),
    }


def _section(section: object) -> dict[str, Any]:
    metrics = section.get("metrics") if isinstance(section, dict) else None
    return metrics if isinstance(metrics, dict) else {}


def _failure_count(*sources: object) -> int:
    total = 0
    for source in sources:
        failures = source.get("failures") if isinstance(source, dict) else source
        total += len(failures) if isinstance(failures, list) else 0
    return total


def flatten_metrics(metrics: dict[str, Any], prefix: str = "") -> dict[str, str]:
    """Flatten nested scalar metrics to display strings; judge numbers get the approximate label."""
    rows: dict[str, str] = {}
    for key, value in metrics.items():
        label = f"{prefix}{key}"
        if isinstance(value, dict):
            rows.update(flatten_metrics(value, f"{label}."))
        elif isinstance(value, list):
            continue
        else:
            if value is None:
                shown = "n/a"
            elif isinstance(value, float) and "cost" in label.lower():
                shown = f"${value:.6f}"
            elif isinstance(value, float):
                shown = f"{value:.3f}"
            else:
                shown = str(value)
            if "judge" in label.lower():
                label += f" ({APPROXIMATE})"
            rows[label] = shown
    return rows


def question_result(question: dict[str, Any]) -> str:
    if question.get("hit") is False:
        return "MISS"
    rank = question.get("rank")
    if question.get("hit") is True:
        return f"hit (rank {rank})" if rank else "hit"
    return "—"


def question_rows(results: EvalResults) -> list[dict[str, str]]:
    """Per-question comparison shared by the terminal and UI."""
    by_id: dict[str, dict[str, str]] = {}
    for mode, body in results.modes.items():
        for question in body["questions"]:
            id_ = str(question.get("id", "?"))
            row = by_id.setdefault(
                id_,
                {
                    "id": id_,
                    "category": str(question.get("category", "")),
                    **{name: "—" for name in results.modes},
                },
            )
            row[mode] = question_result(question)
    return list(by_id.values())


def _judge_rows(judge: dict[str, Any]) -> dict[str, str]:
    """Judge numbers with the approximate label and the denominators behind them."""
    rows: dict[str, str] = {}
    denominator = f"n={judge.get('judged')} of {judge.get('non_abstained')} non-abstained"
    for key, value in flatten_metrics(
        {k: v for k, v in judge.items() if k != "approximate"}, "judge."
    ).items():
        rows[key] = f"{value} ({denominator})" if "_mean" in key else value
    return rows


def comparison_rows(results: EvalResults) -> list[dict[str, str]]:
    """One row per metric with a column per retrieval mode, so modes read side by side."""
    per_mode = {
        mode: {
            **flatten_metrics(body["metrics"]),
            **flatten_metrics(body["answers"], "answers."),
            **_judge_rows(body["judge"]),
        }
        for mode, body in results.modes.items()
    }
    names = list(dict.fromkeys(name for rows in per_mode.values() for name in rows))
    return [
        {"metric": name, **{mode: rows.get(name, "n/a") for mode, rows in per_mode.items()}}
        for name in names
    ]
