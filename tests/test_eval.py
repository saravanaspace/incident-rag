import json
from collections import Counter
from pathlib import Path
from typing import Any

import incident_rag.eval as evalset
import pytest
from incident_rag.corpus import load_manifest

KNOWN = frozenset({"https://a.example/1", "https://a.example/2", "https://a.example/3"})


def _q(id_: str, category: str, sources: list[str]) -> dict[str, Any]:
    return {
        "id": id_,
        "question": f"Question {id_}?",
        "category": category,
        "expected_sources": sources,
    }


def _write(tmp_path: Path, questions: Any) -> Path:
    path = tmp_path / "eval_set.json"
    path.write_text(json.dumps({"questions": questions}), encoding="utf-8")
    return path


def _load(tmp_path: Path, questions: Any) -> list[evalset.EvalQuestion]:
    return evalset.load_eval_set(_write(tmp_path, questions), known_sources=KNOWN)


def test_valid_set_loads_each_category(tmp_path: Path) -> None:
    questions = _load(
        tmp_path,
        [
            _q("f1", "factual", ["https://a.example/1"]),
            _q("c1", "cross-document", ["https://a.example/1", "https://a.example/2"]),
            _q("u1", "unanswerable", []),
        ],
    )

    assert [q.id for q in questions] == ["f1", "c1", "u1"]
    assert questions[1].category is evalset.Category.CROSS_DOCUMENT
    assert questions[1].expected_sources == ("https://a.example/1", "https://a.example/2")


@pytest.mark.parametrize(
    ("questions", "message"),
    [
        (
            [_q("x", "factual", ["https://a.example/1"]), _q("x", "unanswerable", [])],
            "duplicate id 'x'",
        ),
        ([_q("x", "trivia", [])], "unknown category 'trivia'"),
        ([_q("x", "factual", ["https://nope.example/"])], "not in the manifest"),
        ([_q("x", "factual", [])], "needs at least 1 expected source"),
        ([_q("x", "cross-document", ["https://a.example/1"])], "needs at least 2 expected sources"),
        (
            [_q("x", "cross-document", ["https://a.example/1", "https://a.example/1"])],
            "needs at least 2 expected sources",
        ),
        ([_q("x", "unanswerable", ["https://a.example/1"])], "must have no expected sources"),
        ([{**_q("x", "factual", ["https://a.example/1"]), "question": "  "}], "empty question"),
        ([{"id": "x", "category": "factual"}], "missing"),
        (["not an object"], "must be an object"),
    ],
)
def test_malformed_questions_are_rejected_with_a_clear_message(
    tmp_path: Path, questions: list[Any], message: str
) -> None:
    with pytest.raises(evalset.EvalSetError, match=message):
        _load(tmp_path, questions)


def test_unreadable_or_malformed_file_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(evalset.EvalSetError, match="not found"):
        evalset.load_eval_set(tmp_path / "missing.json", known_sources=KNOWN)

    bad = tmp_path / "bad.json"
    bad.write_text("{oops", encoding="utf-8")
    with pytest.raises(evalset.EvalSetError, match="not valid JSON"):
        evalset.load_eval_set(bad, known_sources=KNOWN)

    with pytest.raises(evalset.EvalSetError, match="'questions' list"):
        evalset.load_eval_set(_write(tmp_path, {}), known_sources=KNOWN)


def test_main_reports_counts(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = _write(
        tmp_path,
        [_q("f1", "factual", ["https://a.example/1"]), _q("u1", "unanswerable", [])],
    )

    assert evalset.main(["--path", str(path)], known_sources=KNOWN) == 0
    out = capsys.readouterr().out
    assert "2 questions" in out
    assert "factual: 1" in out
    assert "unanswerable: 1" in out


def test_main_fails_with_the_validation_message(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _write(tmp_path, [_q("x", "factual", [])])

    assert evalset.main(["--path", str(path)], known_sources=KNOWN) == 1
    assert "needs at least 1 expected source" in capsys.readouterr().err


def test_committed_eval_set_is_valid_against_the_manifest() -> None:
    questions = evalset.load_eval_set(
        known_sources=frozenset(d.source_url for d in load_manifest())
    )

    counts = Counter(q.category for q in questions)
    assert 30 <= len(questions) <= 40
    assert counts[evalset.Category.FACTUAL] >= 12
    assert counts[evalset.Category.CROSS_DOCUMENT] >= 8
    assert counts[evalset.Category.UNANSWERABLE] >= 8
