"""Load and validate the eval set of questions with known expected source postmortems."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from incident_rag.corpus import load_manifest
from incident_rag.paths import PROJECT_ROOT

EVAL_SET_PATH = PROJECT_ROOT / "eval" / "eval_set.json"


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


def main(argv: Sequence[str] | None = None, known_sources: Collection[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate the eval set.")
    parser.add_argument("--path", type=Path, default=EVAL_SET_PATH, help="eval set JSON file")
    args = parser.parse_args(argv)
    try:
        questions = load_eval_set(args.path, known_sources)
    except EvalSetError as error:
        print(f"Invalid eval set: {error}", file=sys.stderr)
        return 1
    print(format_summary(questions))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
