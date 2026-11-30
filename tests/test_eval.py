import json
from collections import Counter
from pathlib import Path
from typing import Any, cast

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

    assert evalset.main(["--path", str(path), "--validate-only"], known_sources=KNOWN) == 0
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


# --- retrieval-only eval -------------------------------------------------

SRC = {n: f"https://{n}.example/pm" for n in "abce"}
VECTORS = {
    "chunk a1": [1.0, 0.0, 0.0],
    "chunk a2": [0.95, 0.05, 0.0],
    "chunk b1": [0.7, 0.7, 0.0],
    "chunk c1": [0.0, 0.0, 1.0],
    "near a": [1.0, 0.0, 0.0],
    "near c": [0.0, 0.0, 1.0],
}


@pytest.fixture
def index(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import incident_rag.pipeline as pipeline

    monkeypatch.setattr(pipeline, "VECTOR_STORE_DIR", tmp_path / "chroma")
    monkeypatch.setattr(pipeline, "embed", lambda texts: [VECTORS[t] for t in texts])
    collection = pipeline.open_collection(create=True)
    for chunk, name in [("a1", "a"), ("a2", "a"), ("b1", "b"), ("c1", "c")]:
        collection.add(
            ids=[chunk],
            documents=[f"chunk {chunk}"],
            embeddings=cast(Any, [VECTORS[f"chunk {chunk}"]]),
            metadatas=[{"title": name, "company": name, "source_url": SRC[name]}],
        )


def _synthetic_set(tmp_path: Path) -> Path:
    def q(id_: str, text: str, category: str, names: str) -> dict[str, Any]:
        return {
            "id": id_,
            "question": text,
            "category": category,
            "expected_sources": [SRC[n] for n in names],
        }

    return _write(
        tmp_path,
        [
            q("f1", "near a", "factual", "b"),  # a, a, b, c -> b at distinct rank 2
            q("f2", "near c", "factual", "c"),  # rank 1
            q("f3", "near a", "factual", "e"),  # source e is not indexed: miss
            q("x1", "near a", "cross-document", "be"),  # b at rank 2, covers 1 of 2
            q("u1", "near c", "unanswerable", ""),
        ],
    )


def test_retrieval_only_scores_distinct_sources_and_writes_latest_file(
    tmp_path: Path, index: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    import incident_rag.pipeline as pipeline

    monkeypatch.setattr(pipeline, "OpenAI", pytest.fail)  # generation must never run
    results_path = tmp_path / "latest.json"
    eval_path = _synthetic_set(tmp_path)

    results = evalset.run_retrieval_eval(
        evalset.load_eval_set(eval_path, known_sources=set(SRC.values())),
        eval_path=eval_path,
        results_path=results_path,
    )

    metrics = results["metrics"]
    assert metrics["answerable"] == 4
    assert metrics["category_counts"] == {"factual": 3, "cross-document": 1}
    assert metrics["overall"] == {"hit_rate": 0.75, "mrr": 0.5}
    assert metrics["factual"] == {"hit_rate": 2 / 3, "mrr": 0.5}
    assert metrics["cross-document"] == {"hit_rate": 1.0, "mrr": 0.5, "source_coverage": 0.5}
    by_id = {r["id"]: r for r in results["questions"]}
    assert by_id["f1"]["rank"] == 2 and by_id["f1"]["hit"] is True
    assert by_id["f1"]["retrieved_sources"] == [SRC["a"], SRC["b"], SRC["c"]]
    assert by_id["f3"]["rank"] is None and by_id["f3"]["hit"] is False
    assert results["unanswerable"] == [{"id": "u1", "retrieved_sources": [SRC["c"], SRC["a"], SRC["b"]]}]
    assert "u1" not in by_id

    saved = json.loads(results_path.read_text(encoding="utf-8"))
    assert saved == results
    assert saved["status"] == "complete"
    assert saved["mode"] == "vector" and saved["settings"]["top_k"] == 5
    assert saved["eval_set"]["size"] == 5 and len(saved["eval_set"]["sha256"]) == 64
    assert saved["index"]["chunks"] == 4 and saved["timestamp"]


def test_main_retrieval_only_runs_without_generation_key(
    tmp_path: Path, index: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(evalset, "RESULTS_PATH", tmp_path / "latest.json")

    code = evalset.main(
        ["--retrieval-only", "--path", str(_synthetic_set(tmp_path))],
        known_sources=set(SRC.values()),
    )

    out = capsys.readouterr().out
    assert code == 0
    assert "hit rate" in out and "MRR" in out
    assert (tmp_path / "latest.json").exists()


# --- answer-level eval ---------------------------------------------------


def _answer(abstained: bool, tokens: int | None = 1000, cost: float | None = 0.001) -> Any:
    import incident_rag.pipeline as pipeline

    return pipeline.AnswerResult(
        answer="x",
        citations=[],
        retrieved_chunks=[],
        abstained=abstained,
        latency_seconds=2.0,
        cost_usd=cost,
        total_tokens=tokens,
    )


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def _run(
    tmp_path: Path,
    behaviour: dict[str, Any],
    *,
    rpm: int = 20,
    tpm: int = 60_000,
    budget: int = 150_000,
) -> tuple[dict[str, Any], list[str], _Clock]:
    from incident_rag.pacing import Pacer

    eval_path = _synthetic_set(tmp_path)
    clock = _Clock()
    calls: list[str] = []

    def answer(question: str) -> Any:
        calls.append(question)
        outcome = behaviour.get(question, _answer(False))
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    results = evalset.run_answer_eval(
        evalset.load_eval_set(eval_path, known_sources=set(SRC.values())),
        eval_path=eval_path,
        results_path=tmp_path / "latest.json",
        answer=answer,
        pacer=Pacer(rpm, tpm, budget, clock=clock, sleep=clock.sleep),
    )
    return results, calls, clock


def test_answer_eval_calls_the_answer_function_once_per_question_and_reports_rates(
    tmp_path: Path, index: None
) -> None:
    # f1, f2, f3, x1 answerable; u1 unanswerable. "near a" is asked by f1, f3 and x1.
    behaviour = {"near c": _answer(True, cost=None)}  # f2 falsely abstains, u1 abstains

    results, calls, _ = _run(tmp_path, behaviour)

    assert calls == ["near a", "near c", "near a", "near a", "near c"]
    answers = results["answers"]["metrics"]
    assert answers["unanswerable"] == {"count": 1, "abstained": 1, "abstention_rate": 1.0}
    assert answers["answerable"] == {"count": 4, "abstained": 1, "false_abstention_rate": 0.25}
    assert answers["latency_seconds"] == {"mean": 2.0, "max": 2.0}
    assert answers["cost_usd"] == {"total": pytest.approx(0.003), "known": 3, "unknown": 2}
    assert results["status"] == "complete"
    assert results["metrics"]["overall"]["hit_rate"] == 0.75  # retrieval metrics retained
    saved = json.loads((tmp_path / "latest.json").read_text(encoding="utf-8"))
    assert saved == results


def test_answer_eval_waits_for_token_window_between_calls(tmp_path: Path, index: None) -> None:
    results, calls, clock = _run(tmp_path, {}, tpm=2500)  # each call reports 1000 tokens

    assert len(calls) == 5 and results["status"] == "complete"
    assert clock.now > 0  # paced: two calls fit a minute, the third had to wait


def test_answer_eval_stops_cleanly_at_the_daily_budget(tmp_path: Path, index: None) -> None:
    results, calls, _ = _run(tmp_path, {}, budget=2000)

    assert len(calls) == 2
    assert results["status"] == "incomplete"
    assert results["answers"]["stop_reason"] == "daily token budget reached"
    assert "Rerun later" in results["answers"]["message"]
    assert [q["id"] for q in results["answers"]["not_run"]] == ["f3", "x1", "u1"]
    assert results["metrics"]["answerable"] == 4  # retrieval results still written


def test_answer_eval_records_a_failed_call_and_continues(tmp_path: Path, index: None) -> None:
    behaviour = {"near c": RuntimeError("provider down")}

    results, calls, _ = _run(tmp_path, behaviour)

    assert len(calls) == 5
    assert results["status"] == "incomplete"
    failures = results["answers"]["failures"]
    assert [(f["id"], f["stage"]) for f in failures] == [("f2", "answer"), ("u1", "answer")]
    assert "provider down" in failures[0]["error"]
    answers = results["answers"]["metrics"]
    assert answers["failed"] == 2
    assert answers["answerable"] == {"count": 3, "abstained": 0, "false_abstention_rate": 0.0}
    assert answers["unanswerable"] == {"count": 0, "abstained": 0, "abstention_rate": None}
    assert results["metrics"]["overall"]["hit_rate"] == 0.75


def test_report_shows_failures_and_incomplete_status(tmp_path: Path, index: None) -> None:
    results, _, _ = _run(tmp_path, {"near c": RuntimeError("boom")}, budget=100_000)

    report = evalset.format_answer_report(results)

    assert "INCOMPLETE" in report and "Failed calls: 2" in report and "f2" in report
    assert "Abstention rate" in report and "False-abstention rate" in report


def test_plain_main_runs_the_answer_level_pass_and_exits_nonzero_when_incomplete(
    tmp_path: Path, index: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import incident_rag.pipeline as pipeline

    def answer(question: str) -> Any:
        if question == "near c":
            raise RuntimeError("provider down")
        return _answer(False)

    monkeypatch.setattr(pipeline, "answer_question", answer)
    monkeypatch.setattr(evalset, "RESULTS_PATH", tmp_path / "latest.json")

    code = evalset.main(["--path", str(_synthetic_set(tmp_path))], known_sources=set(SRC.values()))

    out = capsys.readouterr().out
    assert code == 2
    assert "Abstention rate" in out and "Failed calls: 2" in out


# --- results loader ---


def test_load_results_reads_single_mode_file_and_rejects_bad_files(tmp_path: Path) -> None:
    from incident_rag import eval_results as er

    with pytest.raises(er.ResultsMissingError):
        er.load_results(tmp_path / "none.json")
    bad = tmp_path / "bad.json"
    bad.write_text("[1]")
    with pytest.raises(er.ResultsUnreadableError):
        er.load_results(bad)
    good = tmp_path / "good.json"
    good.write_text(json.dumps({"mode": "vector", "status": "complete", "metrics": {"a": {"b": 1.0}}}))
    results = er.load_results(good)
    assert results.complete and list(results.modes) == ["vector"]
    assert er.flatten_metrics(results.modes["vector"]["metrics"]) == {"a.b": "1.000"}
