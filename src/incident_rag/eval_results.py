"""Read the latest eval results file for display; tolerant of extra and missing fields."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from incident_rag.eval import RESULTS_PATH

APPROXIMATE = "approximate"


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
    if not isinstance(data, dict):
        raise ResultsUnreadableError(f"{path} must contain a JSON object")

    raw_modes = data.get("modes")
    if raw_modes is None:
        raw_modes = {str(data.get("mode") or "vector"): data}
    if not isinstance(raw_modes, dict) or not all(isinstance(b, dict) for b in raw_modes.values()):
        raise ResultsUnreadableError(f"{path} has a malformed 'modes' section")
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
    )


def _text(value: object) -> str | None:
    return None if value is None else str(value)


def _normalise(body: dict[str, Any]) -> dict[str, Any]:
    metrics = body.get("metrics")
    questions = body.get("questions")
    failures = body.get("failures")
    return {
        "metrics": metrics if isinstance(metrics, dict) else {},
        "questions": [q for q in questions if isinstance(q, dict)]
        if isinstance(questions, list)
        else [],
        "failures": len(failures) if isinstance(failures, list) else 0,
    }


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
            shown = (
                "n/a"
                if value is None
                else f"{value:.3f}"
                if isinstance(value, float)
                else str(value)
            )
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
