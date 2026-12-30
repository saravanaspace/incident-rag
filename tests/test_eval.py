import hashlib
import json
import os
from collections import Counter
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any, cast
from unittest.mock import Mock

import incident_rag.eval as evalset
import incident_rag.judge as judge_mod
import incident_rag.eval_progress as progress_module
import incident_rag.pipeline as pipeline
import pytest
from incident_rag.corpus import (
    CandidateDocument, ReuseTerms, SourceFormat, load_manifest, save_manifest,
)
from incident_rag.pipeline import retrieve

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


@pytest.mark.parametrize(
    "run",
    [
        evalset.run_retrieval_eval,
        evalset.run_retrieval_comparison,
        evalset.run_answer_eval,
    ],
)
@pytest.mark.parametrize("user", ["omitted", None, ""])
def test_scoring_runs_reject_missing_user_before_accessing_index(
    run: Any,
    user: str | None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def reject_access(*args: Any, **kwargs: Any) -> Any:
        pytest.fail("scoring started before the user was validated")

    monkeypatch.setattr(pipeline, "index_identity", reject_access)
    monkeypatch.setattr(pipeline, "generation_model", reject_access)
    kwargs: dict[str, Any] = {"eval_path": tmp_path / "unused.json"}
    if user != "omitted":
        kwargs["user"] = user

    with pytest.raises(ValueError, match="explicit user"):
        run([], **kwargs)


def test_committed_eval_set_is_valid_against_the_manifest() -> None:
    questions = evalset.load_eval_set(
        known_sources=frozenset(d.source_url for d in load_manifest())
    )

    counts = Counter(q.category for q in questions)
    assert len(questions) == 50
    assert counts == {
        evalset.Category.FACTUAL: 27,
        evalset.Category.CROSS_DOCUMENT: 14,
        evalset.Category.UNANSWERABLE: 9,
    }


def test_historical_eval_results_keep_the_original_question_set() -> None:
    historical_path = Path(__file__).resolve().parents[1] / "eval" / "eval_set_original_35.json"
    historical = evalset.load_eval_set(historical_path)
    historical_hash = hashlib.sha256(historical_path.read_bytes()).hexdigest()

    assert len(historical) == 35
    for name in ("vector-baseline.json", "comparison-retrieval-only.json"):
        record_path = historical_path.parent / "baselines" / name
        record = json.loads(record_path.read_text(encoding="utf-8"))
        assert record["eval_set"] == {"sha256": historical_hash, "size": 35}


def test_expanded_eval_set_covers_new_manifest_sources() -> None:
    sources = {document.source_url for document in load_manifest()}
    questions = evalset.load_eval_set(known_sources=sources)
    by_id = {question.id: question for question in questions}
    new_factual_ids = {f"f{number}" for number in range(16, 28)}
    reclassified_sources = {
        "f16": "https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/",
        "f17": "https://www.crowdstrike.com/falcon-content-update-remediation-and-guidance-hub/",
        "f18": "https://www.fastly.com/blog/summary-of-june-8-outage",
        "f19": "https://blog.github.com/2018-10-30-oct21-post-incident-analysis/",
    }

    assert new_factual_ids <= by_id.keys()
    assert all(by_id[id_].category is evalset.Category.FACTUAL for id_ in new_factual_ids)
    assert all(url in sources for url in reclassified_sources.values())
    assert all(
        by_id[id_].expected_sources == (url,)
        for id_, url in reclassified_sources.items()
    )
    assert not ({"u01", "u02", "u03", "u04"} & by_id.keys())
    assert {f"x{number}" for number in range(11, 15)} <= by_id.keys()


def test_expanded_retrieval_record_measures_new_ingestions() -> None:
    root = Path(__file__).resolve().parents[1]
    eval_path = root / "eval" / "eval_set.json"
    record_path = root / "eval" / "baselines" / "corpus-expanded-retrieval-only.json"
    record = json.loads(record_path.read_text(encoding="utf-8"))
    expected_hash = hashlib.sha256(eval_path.read_bytes()).hexdigest()

    assert record["kind"] == "retrieval-only"
    assert record["status"] == "complete"
    assert record["eval_set"] == {"sha256": expected_hash, "size": 50}
    assert record["index"]["chunks"] > 503
    for mode in ("vector", "hybrid"):
        results = record["modes"][mode]
        questions = {row["id"]: row for row in results["questions"]}
        assert all(questions[f"f{i}"]["hit"] for i in range(16, 28))
        for id_ in ("x11", "x12", "x13", "x14"):
            question = questions[id_]
            assert set(question["expected_sources"]) <= set(question["retrieved_sources"])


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

    manifest = tmp_path / "manifest.json"
    save_manifest([
        CandidateDocument(
            title=name, company=name, source_url=url, reuse_terms=ReuseTerms(),
            format=SourceFormat.MARKDOWN, language="en",
            retrieved_at="2026-01-01T00:00:00+00:00", content_sha256="a" * 64,
            allowed_users=("alice",),
        )
        for name, url in SRC.items()
    ], manifest)
    monkeypatch.setattr(pipeline, "MANIFEST_PATH", manifest)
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
        mode="vector",
        user="alice",
        retrieve=partial(retrieve, user="alice"),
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


@pytest.mark.parametrize("level", ["INFO", "DEBUG"])
def test_main_retrieval_only_runs_without_generation_key(
    tmp_path: Path,
    index: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    level: str,
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("INCIDENT_RAG_LOG_LEVEL", level)
    monkeypatch.setattr(evalset, "RESULTS_PATH", tmp_path / "latest.json")
    monkeypatch.setattr(pipeline, "OpenAI", pytest.fail)
    monkeypatch.setattr(judge_mod, "judge_answer", pytest.fail)

    code = evalset.main(
        ["--retrieval-only", "--user", "alice", "--path", str(_synthetic_set(tmp_path))],
        known_sources=set(SRC.values()),
    )

    captured = capsys.readouterr()
    out = captured.out
    assert code == 0
    assert "overall.hit_rate" in out and "overall.mrr" in out
    assert "vector" in out and "hybrid" in out and "answers." not in out
    assert "Trace ID:" not in out
    assert captured.err.count("Trace ID: ") == 1
    saved = json.loads((tmp_path / "latest.json").read_text(encoding="utf-8"))
    assert list(saved["modes"]) == ["vector", "hybrid"]
    records = [
        json.loads(line)
        for path in (tmp_path / "telemetry").glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    trace_ids = {
        record["trace_id"]
        for record in records
        if record["operation"] == "cli.retrieval_evaluation"
    }
    assert len(trace_ids) == 1
    trace_id = next(iter(trace_ids))
    trace_records = [record for record in records if record["trace_id"] == trace_id]
    roots = [
        record
        for record in trace_records
        if record["event"] == "operation.started"
        and record["parent_span_id"] is None
    ]
    assert [record["operation"] for record in roots] == ["cli.retrieval_evaluation"]
    started_span_ids = {
        record["span_id"]
        for record in trace_records
        if record["event"] == "operation.started"
    }
    assert all(
        record["parent_span_id"] in started_span_ids
        for record in trace_records
        if record["parent_span_id"] is not None
    )
    questions = [
        record
        for record in trace_records
        if record["event"] == "operation.started"
        and record["operation"] == "evaluation.question"
    ]
    ordinals_by_mode = {
        mode: [
            record["attributes"]["ordinal"]
            for record in questions
            if record["attributes"]["retrieval_mode"] == mode
        ]
        for mode in ("vector", "hybrid")
    }
    assert ordinals_by_mode == {"vector": [1, 2, 3, 4, 5], "hybrid": [1, 2, 3, 4, 5]}
    assert {record["attributes"]["category"] for record in questions} == {
        "factual",
        "cross-document",
        "unanswerable",
    }
    assert any(
        record["event"] == "operation.finished"
        and record["operation"] == "evaluation.results_persist"
        for record in trace_records
    )
    assert any(
        record["event"] == "operation.started"
        and record["operation"] == "pipeline.vector_retrieval"
        for record in trace_records
    )
    for skipped_stage in ("evaluation.answer", "evaluation.judge"):
        assert any(
            record["event"] == "operation.skipped"
            and record["attributes"]["stage"] == skipped_stage
            and record["attributes"]["reason"] == "not_applicable"
            for record in trace_records
        )
    assert not any(
        record["event"] == "operation.started"
        and record["operation"] in {"pipeline.generation", "evaluation.judge"}
        for record in trace_records
    )
    assert "near a" not in json.dumps(trace_records)
    assert "alice" not in json.dumps(trace_records)
    assert not any(url in json.dumps(trace_records) for url in SRC.values())


def test_retrieval_denial_keeps_zero_score_and_records_safe_reason(
    tmp_path: Path, index: None
) -> None:
    question_path = _write(
        tmp_path, [_q("private-id-sentinel", "factual", [SRC["a"]])]
    )
    questions = evalset.load_eval_set(question_path, known_sources=set(SRC.values()))
    retrieve = Mock(side_effect=pipeline.AccessDeniedError("denial-error-sentinel"))

    results = evalset.run_retrieval_eval(
        questions,
        eval_path=question_path,
        mode="vector",
        user="private-user-sentinel",
        retrieve=retrieve,
    )

    assert results["metrics"]["overall"] == {"hit_rate": 0.0, "mrr": 0.0}
    retrieve.assert_called_once_with(questions[0].question, "vector")
    records = [
        json.loads(line)
        for path in (tmp_path / "telemetry").glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    assert any(
        record["event"] == "operation.diagnostic"
        and record["operation"] == "evaluation.retrieval"
        and record["attributes"]["reason"] == "access_denied"
        for record in records
    )
    rendered = json.dumps(records)
    for sentinel in (
        "private-id-sentinel",
        "private-user-sentinel",
        "denial-error-sentinel",
        questions[0].question,
        SRC["a"],
    ):
        assert sentinel not in rendered


@pytest.mark.parametrize("level", ["INFO", "DEBUG"])
def test_retrieval_results_write_failure_is_traced_and_propagated(
    tmp_path: Path,
    index: None,
    monkeypatch: pytest.MonkeyPatch,
    level: str,
) -> None:
    monkeypatch.setenv("INCIDENT_RAG_LOG_LEVEL", level)
    question_path = _write(tmp_path, [_q("f1", "factual", [SRC["a"]])])
    blocker = tmp_path / "write-path-sentinel"
    blocker.write_text("not a directory", encoding="utf-8")
    results_path = blocker / "results.json"

    with pytest.raises(OSError):
        evalset.run_retrieval_comparison(
            evalset.load_eval_set(question_path, known_sources=set(SRC.values())),
            eval_path=question_path,
            results_path=results_path,
            modes=("vector",),
            user="alice",
            retrieve=lambda _question, _mode: [],
        )

    records = [
        json.loads(line)
        for path in (tmp_path / "telemetry").glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    persist_error = next(
        record
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] == "evaluation.results_persist"
    )
    root_error = next(
        record
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] == "evaluation.run"
        and record["parent_span_id"] is None
    )
    assert persist_error["outcome"] == "error"
    assert root_error["outcome"] == "error"
    assert "write-path-sentinel" not in json.dumps(records)


def test_missing_index_keeps_cli_error_and_marks_root_failed(
    tmp_path: Path,
    index: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(evalset, "RESULTS_PATH", tmp_path / "latest.json")

    def fail_open_collection(*, create: bool = False) -> Any:
        raise pipeline.IndexNotReadyError("missing-index-sentinel")

    monkeypatch.setattr(pipeline, "open_collection", fail_open_collection)

    code = evalset.main(
        ["--retrieval-only", "--user", "alice", "--path", str(_synthetic_set(tmp_path))],
        known_sources=set(SRC.values()),
    )

    captured = capsys.readouterr()
    assert code == 1
    assert "missing-index-sentinel" in captured.err
    assert captured.err.count("Trace ID: ") == 1
    assert not (tmp_path / "latest.json").exists()
    records = [
        json.loads(line)
        for path in (tmp_path / "telemetry").glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    root = next(
        record
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] == "cli.retrieval_evaluation"
    )
    assert root["outcome"] == "error"
    assert any(
        record["event"] == "operation.finished"
        and record["operation"] == "pipeline.index_open"
        and record["outcome"] == "error"
        for record in records
    )
    assert "missing-index-sentinel" not in json.dumps(records)
    assert "alice" not in json.dumps(records)


def test_invalid_manifest_is_reported_on_the_evaluation_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        evalset,
        "inaccessible_question_ids",
        Mock(side_effect=pipeline.AccessManifestError("manifest-error-sentinel")),
    )

    code = evalset.main(
        ["--retrieval-only", "--user", "alice", "--path", str(_synthetic_set(tmp_path))],
        known_sources=set(SRC.values()),
    )

    captured = capsys.readouterr()
    assert code == 1
    assert "manifest-error-sentinel" in captured.err
    assert captured.err.count("Trace ID: ") == 1
    records = [
        json.loads(line)
        for path in (tmp_path / "telemetry").glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    root = next(
        record
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] == "cli.retrieval_evaluation"
    )
    assert root["outcome"] == "error"
    assert "manifest-error-sentinel" not in json.dumps(records)
    assert "alice" not in json.dumps(records)


@pytest.mark.parametrize("level", ["INFO", "DEBUG"])
def test_invalid_eval_set_is_traced_without_recording_its_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    level: str,
) -> None:
    monkeypatch.setenv("INCIDENT_RAG_LOG_LEVEL", level)
    invalid_path = tmp_path / "eval-path-sentinel.json"
    invalid_path.write_text("{", encoding="utf-8")

    code = evalset.main(
        ["--retrieval-only", "--user", "alice", "--path", str(invalid_path)],
        known_sources=set(SRC.values()),
    )

    captured = capsys.readouterr()
    assert code == 1
    assert "Invalid eval set" in captured.err
    assert captured.err.count("Trace ID: ") == 1
    records = [
        json.loads(line)
        for path in (tmp_path / "telemetry").glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    root = next(
        record
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] == "cli.retrieval_evaluation"
    )
    assert root["outcome"] == "error"
    assert str(invalid_path) not in json.dumps(records)
    assert "alice" not in json.dumps(records)


@pytest.mark.parametrize("telemetry_mode", ["disabled", "unavailable"])
def test_telemetry_modes_do_not_change_retrieval_work(
    telemetry_mode: str,
    tmp_path: Path,
    index: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    question_path = _write(tmp_path, [_q("f1", "factual", [SRC["a"]])])
    questions = evalset.load_eval_set(question_path, known_sources=set(SRC.values()))
    retrieve = Mock(return_value=[])
    if telemetry_mode == "disabled":
        monkeypatch.setenv("INCIDENT_RAG_TELEMETRY_ENABLED", "false")
        monkeypatch.setenv("INCIDENT_RAG_LOG_LEVEL", "invalid")
        monkeypatch.setenv("INCIDENT_RAG_LOG_DIR", "")
    else:
        blocker = tmp_path / "sink-blocker"
        blocker.write_text("not a directory", encoding="utf-8")
        monkeypatch.setenv("INCIDENT_RAG_LOG_DIR", str(blocker))

    results = evalset.run_retrieval_eval(
        questions,
        eval_path=question_path,
        mode="vector",
        user="alice",
        retrieve=retrieve,
    )

    assert results["metrics"]["overall"] == {"hit_rate": 0.0, "mrr": 0.0}
    retrieve.assert_called_once_with(questions[0].question, "vector")
    assert not (tmp_path / "telemetry").exists()
    captured = capsys.readouterr()
    if telemetry_mode == "disabled":
        assert captured.err == ""
    else:
        assert captured.err.count("warning: local telemetry recording unavailable") == 1


# --- answer-level eval ---------------------------------------------------


def _answer(
    abstained: bool,
    tokens: int | None = 1000,
    cost: float | None = 0.001,
    cached: bool = False,
) -> Any:
    import incident_rag.pipeline as pipeline

    return pipeline.AnswerResult(
        answer="x",
        citations=[],
        retrieved_chunks=[],
        abstained=abstained,
        latency_seconds=2.0,
        cost_usd=cost,
        total_tokens=tokens,
        cached=cached,
    )


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def _judged(correctness: int = 2, faithfulness: int = 2, cost: float | None = 0.0005) -> Any:
    from incident_rag.judge import JudgeResult

    return JudgeResult(correctness, faithfulness, tokens=400, cost_usd=cost)


def _run(
    tmp_path: Path,
    behaviour: dict[str, Any],
    *,
    rpm: int = 20,
    tpm: int = 60_000,
    budget: int = 150_000,
    judge_budget: int | None = None,
    judge_behaviour: dict[str, Any] | None = None,
    judge_calls: list[str] | None = None,
    progress: bool = False,
    fresh: bool = False,
    announce: Any = None,
    modes: tuple[str, ...] = ("vector",),
    eval_path: Path | None = None,
    mode_calls: list[tuple[str, str]] | None = None,
    progress_path: Path | None = None,
    cached_probe: Any = None,
    use_cache: bool = True,
) -> tuple[dict[str, Any], list[str], _Clock]:
    from incident_rag.pacing import Pacer

    eval_path = eval_path or _synthetic_set(tmp_path)
    clock = _Clock()
    calls: list[str] = []
    judge_behaviour = judge_behaviour or {}
    judged_questions = judge_calls if judge_calls is not None else []

    def judge(question: str, answer: str, sources: Any, chunks: Any) -> Any:
        judged_questions.append(question)
        outcome = judge_behaviour.get(question, _judged())
        if isinstance(outcome, Exception):
            raise type(outcome)(*outcome.args)  # a fresh exception per call
        return outcome

    def answer(question: str, mode: str) -> Any:
        calls.append(question)
        if mode_calls is not None:
            mode_calls.append((question, mode))
        outcome = behaviour.get(question, _answer(False))
        if isinstance(outcome, Exception):
            raise type(outcome)(*outcome.args)
        return outcome

    results = evalset.run_answer_eval(
        evalset.load_eval_set(eval_path, known_sources=set(SRC.values())),
        eval_path=eval_path,
        results_path=tmp_path / "latest.json",
        answer=answer,
        cached_probe=cached_probe,
        user="alice",
        retrieve=partial(retrieve, user="alice"),
        judge=judge,
        pacer=Pacer(rpm, tpm, budget, clock=clock, sleep=clock.sleep),
        judge_pacer=Pacer(
            rpm, tpm, budget if judge_budget is None else judge_budget,
            clock=clock, sleep=clock.sleep,
        ),
        progress_path=progress_path or (tmp_path / "progress.json" if progress else None),
        fresh=fresh,
        announce=announce,
        modes=modes,
        use_cache=use_cache,
    )
    if len(modes) == 1:  # single-mode tests read the mode's sections at the top level
        results = {**results, **results["modes"][modes[0]]}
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
    assert saved["modes"] == results["modes"] and saved["status"] == "complete"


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


def _cached() -> Any:
    return _answer(False, tokens=0, cost=0.0, cached=True)


def test_cached_answers_skip_pacing_and_budget_but_are_still_judged(
    tmp_path: Path, index: None
) -> None:
    judged: list[str] = []

    results, calls, _ = _run(
        tmp_path,
        {"near a": _cached(), "near c": _cached()},
        budget=500,
        judge_budget=1_000_000,
        cached_probe=lambda question, chunks: True,
        judge_calls=judged,
    )

    assert len(calls) == 5  # a 500-token budget would stop fresh answers after one
    assert results["status"] == "complete"
    assert results["answers"]["cached_count"] == 5
    assert results["answers"]["metrics"]["tokens"] == 0
    assert [r["cached"] for r in results["answers"]["questions"]] == [True] * 5
    assert len(judged) == 5  # every non-abstained answer is judged
    assert results["answer_cache_enabled"] is True


def test_uncached_answers_are_still_paced_and_budgeted_next_to_cached_ones(
    tmp_path: Path, index: None
) -> None:
    results, calls, _ = _run(
        tmp_path,
        {"near a": _cached()},
        budget=1000,
        cached_probe=lambda question, chunks: question == "near a",
    )

    assert results["answers"]["cached_count"] == 3
    assert results["answers"]["stop_reason"] == "daily token budget reached"
    assert [q["id"] for q in results["answers"]["not_run"]] == ["u1"]  # f2 spent the budget


def test_disabled_cache_is_recorded_and_never_probed(
    tmp_path: Path, index: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANSWER_CACHE", "off")
    probe = Mock(return_value=True)

    results, calls, _ = _run(tmp_path, {}, budget=2000, cached_probe=probe)

    probe.assert_not_called()
    assert len(calls) == 2  # budget still applies to every fresh call
    assert results["answer_cache_enabled"] is False
    assert results["answers"]["cached_count"] == 0
    assert "Answer cache: disabled" in evalset.format_comparison_report(
        {**results, "modes": results["modes"]}
    )


def test_cached_flag_survives_resume_and_the_fingerprint_ignores_the_cache(
    tmp_path: Path, index: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    behaviour = {"near a": _cached(), "near c": _cached()}
    first, _, _ = _run(tmp_path, behaviour, progress=True, cached_probe=lambda q, c: True)
    monkeypatch.setenv("ANSWER_CACHE", "off")

    second, calls, _ = _run(tmp_path, behaviour, progress=True)

    assert calls == [] and second["resume"]["resumed"] is True
    assert second["answers"]["cached_count"] == first["answers"]["cached_count"] == 5


def test_use_cache_false_disables_the_cache_without_touching_the_environment(
    tmp_path: Path, index: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANSWER_CACHE", raising=False)
    probe = Mock(return_value=True)

    results, _, _ = _run(tmp_path, {}, cached_probe=probe, use_cache=False)

    probe.assert_not_called()
    assert results["answer_cache_enabled"] is False
    assert "ANSWER_CACHE" not in os.environ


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

    report = evalset.format_comparison_report(results)

    assert "INCOMPLETE" in report and "Failed calls: 2" in report and "f2" in report
    assert "answers.unanswerable.abstention_rate" in report
    assert "answers.answerable.false_abstention_rate" in report


def test_plain_main_runs_the_answer_level_pass_and_exits_nonzero_when_incomplete(
    tmp_path: Path, index: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import incident_rag.pipeline as pipeline

    def answer(
        question: str, mode: str = "vector", user: str | None = None, use_cache: bool = True
    ) -> Any:
        if question == "near c":
            raise RuntimeError("provider down")
        return _answer(False)

    monkeypatch.setattr(pipeline, "answer_question", answer)
    monkeypatch.setattr(
        "incident_rag.judge.judge_answer", lambda *args, **kwargs: _judged()
    )
    monkeypatch.setattr(evalset, "RESULTS_PATH", tmp_path / "latest.json")
    monkeypatch.setattr(evalset, "PROGRESS_PATH", tmp_path / "progress.json")

    code = evalset.main(
        ["--user", "alice", "--path", str(_synthetic_set(tmp_path))],
        known_sources=set(SRC.values()),
    )

    out = capsys.readouterr().out
    assert code == 2
    assert "answers.unanswerable.abstention_rate" in out and "Failed calls: 2" in out


# --- judge pass and resumable runs ---------------------------------------


def test_judge_scores_are_means_over_judged_non_abstained_answers_and_cost_is_separate(
    tmp_path: Path, index: None
) -> None:
    # f2 and u1 abstain (not judged); u1 is unanswerable. f1 scores 2/1, f3 0/0, x1 1/2.
    judge_behaviour = {"near a": _judged(2, 1)}
    judge_calls: list[str] = []

    results, _, _ = _run(
        tmp_path,
        {"near c": _answer(True)},
        judge_behaviour=judge_behaviour,
        judge_calls=judge_calls,
    )

    assert judge_calls == ["near a", "near a", "near a"]
    judge = results["judge"]
    assert judge["label"] == "approximate"
    assert judge["metrics"]["judged"] == 3 and judge["metrics"]["failed"] == 0
    assert judge["metrics"]["correctness_mean"] == 2.0 and judge["metrics"]["faithfulness_mean"] == 1.0
    assert judge["metrics"]["cost_usd"]["total"] == pytest.approx(0.0015)
    assert results["answers"]["metrics"]["cost_usd"]["total"] == pytest.approx(0.005)
    assert "judge" not in json.dumps(results["metrics"])  # retrieval metrics untouched
    assert results["status"] == "complete"


def test_non_abstained_answer_to_unanswerable_question_gets_correctness_zero(
    tmp_path: Path, index: None
) -> None:
    results, _, _ = _run(tmp_path, {})  # u1 does not abstain; the fake judge says 2/2

    by_id = {q["id"]: q for q in results["judge"]["questions"]}
    assert by_id["u1"]["correctness"] == 0 and by_id["u1"]["faithfulness"] == 2
    assert by_id["f1"]["correctness"] == 2
    assert results["judge"]["metrics"]["correctness_mean"] == pytest.approx(8 / 5)
    assert results["judge"]["metrics"]["faithfulness_mean"] == 2.0


def test_failed_judge_call_is_recorded_and_excluded_only_from_judge_metrics(
    tmp_path: Path, index: None
) -> None:
    results, calls, _ = _run(tmp_path, {}, judge_behaviour={"near c": RuntimeError("bad judge")})

    assert len(calls) == 5
    failures = results["answers"]["failures"]
    assert failures == []
    judge_failures = results["judge"]["failures"]
    assert [(f["id"], f["stage"]) for f in judge_failures] == [("f2", "judge"), ("u1", "judge")]
    assert results["judge"]["metrics"]["judged"] == 3
    assert results["judge"]["metrics"]["failed"] == 2
    assert results["answers"]["metrics"]["answerable"]["count"] == 4
    assert results["status"] == "incomplete"
    assert results["metrics"]["overall"]["hit_rate"] == 0.75
    assert "Judge failures: 2" in evalset.format_comparison_report(results)


def test_resume_reuses_completed_stages_and_retries_only_failures(
    tmp_path: Path, index: None
) -> None:
    first, calls1, _ = _run(
        tmp_path, {"near c": RuntimeError("down")}, progress=True
    )
    assert len(calls1) == 5 and first["status"] == "incomplete"

    judge_calls: list[str] = []
    second, calls2, _ = _run(tmp_path, {}, progress=True, judge_calls=judge_calls)

    assert calls2 == ["near c", "near c"]  # only the two failed answers repeat
    assert judge_calls == ["near c", "near c"]  # earlier judgements are reused
    assert second["status"] == "complete"
    assert second["resume"]["resumed"] is True
    assert second["resume"]["answers_reused"] == 3 and second["resume"]["judgements_reused"] == 3
    assert second["judge"]["metrics"]["judged"] == 5


def test_changed_configuration_starts_a_new_run_and_preserves_old_progress(
    tmp_path: Path, index: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run(tmp_path, {}, progress=True)
    monkeypatch.setenv("JUDGE_INPUT_PRICE_PER_M", "9")

    results, calls, _ = _run(tmp_path, {}, progress=True)

    assert len(calls) == 5 and results["resume"]["resumed"] is False
    saved = json.loads((tmp_path / "progress.json").read_text(encoding="utf-8"))
    assert len(saved["runs"]) == 2

    monkeypatch.delenv("JUDGE_INPUT_PRICE_PER_M")
    _, calls_back, _ = _run(tmp_path, {}, progress=True)
    assert calls_back == []  # the first run's progress was kept and matches again


def test_fresh_discards_saved_progress(tmp_path: Path, index: None) -> None:
    _run(tmp_path, {}, progress=True)

    _, calls, _ = _run(tmp_path, {}, progress=True, fresh=True)

    assert len(calls) == 5
    saved = json.loads((tmp_path / "progress.json").read_text(encoding="utf-8"))
    assert len(saved["runs"]) == 1


def test_daily_budget_counts_tokens_spent_by_earlier_runs(tmp_path: Path, index: None) -> None:
    first, calls1, _ = _run(tmp_path, {}, budget=2000, progress=True)
    assert len(calls1) == 2 and first["answers"]["stop_reason"]

    second, calls2, _ = _run(tmp_path, {}, budget=2000, progress=True)

    assert calls2 == []  # 2000 tokens were already spent today
    assert [q["id"] for q in second["answers"]["not_run"]] == ["f3", "x1", "u1"]


def test_run_announces_maximum_calls_and_warns_when_over_budget(
    tmp_path: Path, index: None
) -> None:
    lines: list[str] = []

    _run(tmp_path, {}, budget=100, announce=lines.append)

    text = "\n".join(lines)
    assert "up to 10 provider calls" in text
    assert "WARNING" in text and "daily" in text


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


# --- two-mode comparison ---------------------------------------------------

SRC["k"] = "https://k.example/pm"


@pytest.fixture
def keyword_index(index: None, monkeypatch: pytest.MonkeyPatch) -> None:
    import incident_rag.pipeline as pipeline

    # Five closer chunks fill the vector top five, so the keyword chunk is only found by BM25.
    monkeypatch.setitem(VECTORS, "zx9", [1.0, 0.0, 0.0])
    monkeypatch.setattr(pipeline, "_BM25_CACHE", {})
    collection = pipeline.open_collection(create=True)
    extra = [(f"a{n}", "a", f"filler {n}", [1.0, 0.01 * n, 0.0]) for n in range(3, 6)]
    extra.append(("k1", "k", "error code ZX9 is the upstream timeout", [0.0, 1.0, 0.0]))
    for id_, name, text, vector in extra:
        collection.add(
            ids=[id_],
            documents=[text],
            embeddings=cast(Any, [vector]),
            metadatas=[{"title": name, "company": name, "source_url": SRC[name]}],
        )


def _keyword_set(tmp_path: Path) -> Path:
    return _write(
        tmp_path,
        [
            {"id": "kw", "question": "zx9", "category": "factual", "expected_sources": [SRC["k"]]},
            {"id": "f2", "question": "near a", "category": "factual", "expected_sources": [SRC["a"]]},
        ],
    )


def test_hybrid_scores_strictly_higher_than_vector_on_an_exact_keyword_question(
    tmp_path: Path, keyword_index: None
) -> None:
    eval_path = _keyword_set(tmp_path)

    results = evalset.run_retrieval_comparison(
        evalset.load_eval_set(eval_path, known_sources=set(SRC.values())),
        eval_path=eval_path,
        results_path=tmp_path / "latest.json",
        user="alice",
        retrieve=partial(retrieve, user="alice"),
    )

    modes = results["modes"]
    assert list(modes) == ["vector", "hybrid"]
    assert modes["vector"]["metrics"]["overall"] == {"hit_rate": 0.5, "mrr": 0.5}
    assert modes["hybrid"]["metrics"]["overall"]["hit_rate"] == 1.0
    assert modes["hybrid"]["metrics"]["overall"]["mrr"] > modes["vector"]["metrics"]["overall"]["mrr"]
    assert json.loads((tmp_path / "latest.json").read_text(encoding="utf-8")) == results


def test_two_mode_run_reuses_answers_and_judgements_for_identical_retrieval(
    tmp_path: Path, keyword_index: None
) -> None:
    mode_calls: list[tuple[str, str]] = []
    judge_calls: list[str] = []

    results, _, _ = _run(
        tmp_path,
        {},
        modes=("vector", "hybrid"),
        eval_path=_keyword_set(tmp_path),
        mode_calls=mode_calls,
        judge_calls=judge_calls,
    )

    # "near a" retrieves the same chunks in both modes; "zx9" differs.
    assert mode_calls == [("zx9", "vector"), ("near a", "vector"), ("zx9", "hybrid")]
    assert judge_calls == ["zx9", "near a", "zx9"]
    assert results["status"] == "complete"
    for mode in ("vector", "hybrid"):
        assert results["modes"][mode]["answers"]["metrics"]["answerable"]["count"] == 2
        assert results["modes"][mode]["judge"]["metrics"]["judged"] == 2
    assert results["resume"]["answers_shared_across_modes"] == 1
    assert results["resume"]["judgements_shared_across_modes"] == 1
    assert results["modes"]["hybrid"]["metrics"]["overall"]["hit_rate"] == 1.0


def test_two_mode_plan_counts_shared_questions_once_and_report_lists_both_modes(
    tmp_path: Path, keyword_index: None
) -> None:
    lines: list[str] = []

    results, _, _ = _run(
        tmp_path, {}, modes=("vector", "hybrid"), eval_path=_keyword_set(tmp_path), announce=lines.append
    )

    assert "up to 6 provider calls (3 answer, 3 judge)" in lines[0]
    report = evalset.format_comparison_report(results)
    assert "vector" in report and "hybrid" in report
    assert "fused rank scores" in report and "shared across modes" in report
    assert "judge.correctness_mean (approximate)" in report


def test_two_mode_run_resumes_per_mode_and_a_new_mode_list_is_a_new_run(
    tmp_path: Path, keyword_index: None
) -> None:
    both = ("vector", "hybrid")
    path = _keyword_set(tmp_path)
    _run(tmp_path, {}, modes=both, eval_path=path, progress=True)

    _, calls, _ = _run(tmp_path, {}, modes=both, eval_path=path, progress=True)
    assert calls == []

    _, calls_vector, _ = _run(tmp_path, {}, eval_path=path, progress=True)
    assert len(calls_vector) == 2  # vector alone is a different configuration


@pytest.mark.parametrize("interruption", ["budget", "failure", "independent-answer"])
def test_resume_judges_a_saved_shared_answer_only_once(
    tmp_path: Path, keyword_index: None, interruption: str
) -> None:
    path = _write(tmp_path, [{
        "id": "f2", "question": "near a", "category": "factual",
        "expected_sources": [SRC["a"]],
    }])
    first, calls, _ = _run(
        tmp_path, {}, modes=("vector", "hybrid"), eval_path=path, progress=True,
        judge_budget=1 if interruption == "budget" else None,
        judge_behaviour={"near a": RuntimeError("judge unavailable")}
        if interruption != "budget" else None,
    )
    assert first["status"] == "incomplete"
    assert calls == ["near a"]
    if interruption == "independent-answer":
        progress_path = tmp_path / "progress.json"
        progress = json.loads(progress_path.read_text(encoding="utf-8"))
        run = next(iter(progress["runs"].values()))
        run["modes"]["hybrid"]["answers"]["f2"]["answer"] = "A different saved answer"
        progress_path.write_text(json.dumps(progress), encoding="utf-8")
    judge_calls: list[str] = []
    lines: list[str] = []

    results, calls, _ = _run(
        tmp_path, {}, modes=("vector", "hybrid"), eval_path=path, progress=True,
        judge_calls=judge_calls, announce=lines.append,
    )

    assert calls == []
    count = 2 if interruption == "independent-answer" else 1
    assert judge_calls == ["near a"] * count
    assert f"up to {count} provider calls (0 answer, {count} judge)" in lines[0]
    assert results["status"] == "complete"
    assert results["modes"]["vector"]["judge"] == results["modes"]["hybrid"]["judge"]


def test_question_comparison_normalises_missing_mode_results(tmp_path: Path) -> None:
    from incident_rag import eval_results

    results = {
        "status": "incomplete",
        "settings": {"top_k": 5},
        "eval_set": {"size": 2},
        "modes": {
            "vector": {"questions": [
                {"id": 1, "category": "factual", "hit": False},
                {"id": 2, "category": "unanswerable"},
            ]},
            "hybrid": {"questions": [
                {"id": "1", "category": "factual", "hit": True, "rank": 1},
            ]},
        },
    }
    assert eval_results.question_rows(eval_results.parse_results(results)) == [
        {"id": "1", "category": "factual", "vector": "MISS", "hybrid": "hit (rank 1)"},
        {"id": "2", "category": "unanswerable", "vector": "—", "hybrid": "—"},
    ]
    report = evalset.format_comparison_report(results)
    assert "factual" in report and "unanswerable" in report


# --- user argument -------------------------------------------------------


def test_main_rejects_a_scoring_run_without_a_user_but_validates_without_one(
    tmp_path: Path, index: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("INCIDENT_RAG_USER", raising=False)
    monkeypatch.setattr(evalset, "RESULTS_PATH", tmp_path / "latest.json")
    path = str(_synthetic_set(tmp_path))
    known = set(SRC.values())

    for extra in ([], ["--retrieval-only"]):
        assert evalset.main(["--path", path, *extra], known_sources=known) == 1
        assert "--user" in capsys.readouterr().err
    assert not (tmp_path / "latest.json").exists()
    assert evalset.main(["--path", path, "--validate-only"], known_sources=known) == 0


def test_retrieval_only_records_the_user_from_option_or_environment(
    tmp_path: Path, index: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(evalset, "RESULTS_PATH", tmp_path / "latest.json")
    path = str(_synthetic_set(tmp_path))
    known = set(SRC.values())

    monkeypatch.setenv("INCIDENT_RAG_USER", "alice")
    assert evalset.main(["--retrieval-only", "--path", path], known_sources=known) == 0
    assert json.loads((tmp_path / "latest.json").read_text())["user"] == "alice"
    assert evalset.main(["--retrieval-only", "--user", "bob", "--path", path], known_sources=known) == 0
    saved = json.loads((tmp_path / "latest.json").read_text())
    assert saved["user"] == "bob"
    assert all(not r["hit"] for m in saved["modes"].values() for r in m["questions"])


def test_run_user_is_recorded_and_separates_resumable_progress(tmp_path: Path, index: None) -> None:
    results, calls, _ = _run(tmp_path, {}, progress=True)
    assert results["user"] == "alice" and len(calls) == 5

    assert _run(tmp_path, {}, progress=True)[1] == []
    other = evalset._run_configuration(_synthetic_set(tmp_path), ("vector",), "bob")
    same = evalset._run_configuration(_synthetic_set(tmp_path), ("vector",), "alice")
    from incident_rag.eval_progress import fingerprint
    assert fingerprint(other) != fingerprint(same)


def test_permission_edit_changes_the_run_fingerprint(
    tmp_path: Path, index: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = evalset._manifest_hash()
    edited = [replace(d, allowed_users=("zed",)) for d in load_manifest()]
    monkeypatch.setattr(evalset, "load_manifest", lambda: edited)
    assert evalset._manifest_hash() != before


def test_main_warns_with_ids_only_when_the_user_cannot_see_expected_sources(
    tmp_path: Path, index: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(evalset, "RESULTS_PATH", tmp_path / "latest.json")
    evalset.main(
        ["--retrieval-only", "--user", "bob", "--path", str(_synthetic_set(tmp_path))],
        known_sources=set(SRC.values()),
    )
    err = capsys.readouterr().err
    assert "f1" in err and "cannot access" in err
    assert not any(url in err for url in SRC.values())


# --- answer-level tracing -------------------------------------------------


def _records(tmp_path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for path in (tmp_path / "telemetry").glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]


def _started(records: list[dict[str, Any]], operation: str) -> list[dict[str, Any]]:
    return [
        r for r in records if r["event"] == "operation.started" and r["operation"] == operation
    ]


def _finished(records: list[dict[str, Any]], operation: str) -> list[dict[str, Any]]:
    return [
        r for r in records if r["event"] == "operation.finished" and r["operation"] == operation
    ]


def _events(records: list[dict[str, Any]], event: str, stage: str) -> list[dict[str, Any]]:
    return [
        r
        for r in records
        if r["event"] == event and r.get("attributes", {}).get("stage") == stage
    ]


def _run_roots(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [r for r in _finished(records, "evaluation.run") if r["parent_span_id"] is None]


@pytest.mark.parametrize("level", ["INFO", "DEBUG"])
def test_answer_eval_trace_matches_executed_work_and_stays_payload_free(
    tmp_path: Path, index: None, monkeypatch: pytest.MonkeyPatch, level: str
) -> None:
    monkeypatch.setenv("INCIDENT_RAG_LOG_LEVEL", level)
    sentinel = replace(_answer(False), answer="answer-sentinel")
    behaviour = {"near a": sentinel, "near c": _answer(True, cost=None)}

    results, calls, _ = _run(tmp_path, behaviour, tpm=2500)

    records = _records(tmp_path)
    assert results["status"] == "complete"
    assert len(_started(records, "evaluation.answer")) == len(calls) == 5
    assert len(_started(records, "evaluation.judge")) == 3
    assert len(_started(records, "evaluation.pacing_wait")) == 8
    assert len(_events(records, "operation.skipped", "evaluation.judge")) == 2  # abstained
    span_ids = {r["span_id"]: r for r in _started(records, "evaluation.question")}
    assert all(
        r["parent_span_id"] in span_ids for r in _started(records, "evaluation.answer")
    )
    (root,) = _run_roots(records)
    attributes = root["attributes"]
    assert (attributes["answer_count"], attributes["judge_count"]) == (5, 3)
    assert attributes["answer_tokens"] == 5000 and attributes["judge_tokens"] == 1200
    assert attributes["answer_cost_usd"] is None  # abstained answers had unknown cost
    assert attributes["judge_cost_usd"] == pytest.approx(0.0015)
    assert root["outcome"] == "success"
    rendered = json.dumps(records)
    assert "answer-sentinel" not in rendered and "alice" not in rendered
    assert SRC["a"] not in rendered


def test_resumed_answer_eval_has_a_fresh_trace_and_reports_reuse_not_execution(
    tmp_path: Path, index: None
) -> None:
    _run(tmp_path, {}, progress=True)
    results, calls, _ = _run(tmp_path, {}, progress=True)

    records = _records(tmp_path)
    first, second = sorted(_run_roots(records), key=lambda r: r["timestamp"])
    assert calls == [] and results["resume"]["resumed"] is True
    assert first["trace_id"] != second["trace_id"]
    second_records = [r for r in records if r["trace_id"] == second["trace_id"]]
    assert _started(second_records, "evaluation.answer") == []
    assert _started(second_records, "evaluation.judge") == []
    answer_reuse = _events(second_records, "operation.reused", "evaluation.answer")
    judge_reuse = _events(second_records, "operation.reused", "evaluation.judge")
    assert {r["attributes"]["origin"] for r in answer_reuse + judge_reuse} == {"saved_progress"}
    attributes = second["attributes"]
    assert (attributes["answer_count"], attributes["judge_count"]) == (0, 0)
    assert (attributes["answer_reuse_count"], attributes["judge_reuse_count"]) == (5, 5)
    assert attributes["retrieval_reuse_count"] == 5
    assert attributes["answer_tokens"] == 0 and attributes["answer_cost_usd"] == 0
    assert first["attributes"]["answer_count"] == 5
    assert first["attributes"]["retrieval_reuse_count"] == 0


def test_cross_mode_sharing_is_reused_not_charged_again(
    tmp_path: Path, keyword_index: None
) -> None:
    results, _, _ = _run(
        tmp_path, {}, modes=("vector", "hybrid"), eval_path=_keyword_set(tmp_path)
    )

    records = _records(tmp_path)
    (root,) = _run_roots(records)
    assert results["resume"]["answers_shared_across_modes"] == 1
    assert [r["attributes"]["origin"] for r in _events(records, "operation.reused", "evaluation.answer")] == [
        "earlier_mode"
    ]
    assert [r["attributes"]["origin"] for r in _events(records, "operation.reused", "evaluation.judge")] == [
        "earlier_mode"
    ]
    attributes = root["attributes"]
    assert (attributes["answer_count"], attributes["judge_count"]) == (3, 3)
    assert attributes["answer_tokens"] == 3000
    assert (attributes["answer_reuse_count"], attributes["judge_reuse_count"]) == (1, 1)


def test_budget_stop_is_a_partial_trace_with_skipped_work(tmp_path: Path, index: None) -> None:
    results, calls, _ = _run(tmp_path, {}, budget=2000)

    records = _records(tmp_path)
    (root,) = _run_roots(records)
    assert len(calls) == 2 and results["status"] == "incomplete"
    skipped = _events(records, "operation.skipped", "evaluation.answer")
    assert [r["attributes"]["reason"] for r in skipped] == ["budget_reached"] * 3
    judge_skipped = _events(records, "operation.skipped", "evaluation.judge")
    assert [r["attributes"]["reason"] for r in judge_skipped][:3] == ["budget_reached"] * 3
    assert root["outcome"] == "partial"
    assert root["attributes"]["answer_count"] == 2
    assert root["attributes"]["not_run_count"] == sum(
        len(results["modes"]["vector"][section]["not_run"]) for section in ("answers", "judge")
    )


@pytest.mark.parametrize("level", ["INFO", "DEBUG"])
def test_answer_and_judge_failures_are_attributed_to_their_stage_without_payloads(
    tmp_path: Path, index: None, monkeypatch: pytest.MonkeyPatch, level: str
) -> None:
    monkeypatch.setenv("INCIDENT_RAG_LOG_LEVEL", level)
    behaviour = {"near c": RuntimeError("answer-secret-sentinel")}
    judge_behaviour = {"near a": RuntimeError("judge-secret-sentinel")}

    results, _, _ = _run(tmp_path, behaviour, judge_behaviour=judge_behaviour)

    records = _records(tmp_path)
    (root,) = _run_roots(records)
    assert results["status"] == "incomplete"
    assert "answer-secret-sentinel" in results["modes"]["vector"]["answers"]["failures"][0]["error"]
    assert [r["outcome"] for r in _finished(records, "evaluation.answer")].count("error") == 2
    assert [r["outcome"] for r in _finished(records, "evaluation.judge")].count("error") == 3
    assert all(
        r["attributes"]["error_type"] == "RuntimeError"
        for r in _finished(records, "evaluation.answer")
        if r["outcome"] == "error"
    )
    assert len(_events(records, "operation.skipped", "evaluation.judge")) == 2  # upstream failure
    assert root["outcome"] == "partial" and root["attributes"]["failure_count"] == 5
    rendered = json.dumps(records)
    assert "secret-sentinel" not in rendered


def test_progress_write_failure_is_attributed_to_the_persistence_stage(
    tmp_path: Path, index: None
) -> None:
    blocker = tmp_path / "progress-path-sentinel"
    blocker.write_text("not a directory", encoding="utf-8")

    with pytest.raises(OSError):
        _run(tmp_path, {}, progress_path=blocker / "progress.json")

    records = _records(tmp_path)
    (root,) = _run_roots(records)
    (persist,) = _finished(records, "evaluation.progress_persist")
    assert persist["outcome"] == "error" and root["outcome"] == "error"
    assert _started(records, "evaluation.answer") == []
    assert "progress-path-sentinel" not in json.dumps(records)


def test_progress_failure_after_a_call_keeps_run_usage(
    tmp_path: Path, index: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = progress_module.ProgressStore.put

    def failing_put(self: Any, mode: str, stage: str, *args: Any, **kwargs: Any) -> None:
        if stage == "answers":
            raise OSError("disk full")
        original(self, mode, stage, *args, **kwargs)

    monkeypatch.setattr(progress_module.ProgressStore, "put", failing_put)

    with pytest.raises(OSError):
        _run(tmp_path, {})

    (root,) = _run_roots(_records(tmp_path))
    assert root["outcome"] == "error"
    assert root["attributes"]["answer_count"] == 1


def test_answer_eval_results_write_failure_is_traced_and_propagated(
    tmp_path: Path, index: None
) -> None:
    blocker = tmp_path / "latest.json"
    blocker.mkdir()

    with pytest.raises(OSError):
        _run(tmp_path, {})

    records = _records(tmp_path)
    (persist,) = _finished(records, "evaluation.results_persist")
    assert persist["outcome"] == "error"
    assert _run_roots(records)[0]["outcome"] == "error"


def test_telemetry_modes_do_not_change_answer_eval_work(
    tmp_path: Path, index: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    enabled, enabled_calls, _ = _run(tmp_path, {"near c": _answer(True)})
    monkeypatch.setenv("INCIDENT_RAG_TELEMETRY_ENABLED", "false")
    disabled_path = tmp_path / "disabled"
    disabled_path.mkdir()
    disabled, disabled_calls, _ = _run(disabled_path, {"near c": _answer(True)})

    assert enabled_calls == disabled_calls
    assert enabled["modes"] == disabled["modes"] and enabled["status"] == disabled["status"]
    assert not (disabled_path / "telemetry").exists()


def test_answer_cli_prints_one_trace_id_and_a_partial_root(
    tmp_path: Path, index: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def answer(
        question: str, mode: str = "vector", user: str | None = None, use_cache: bool = True
    ) -> Any:
        if question == "near c":
            raise RuntimeError("provider down")
        return _answer(False)

    monkeypatch.setattr(pipeline, "answer_question", answer)
    monkeypatch.setattr(judge_mod, "judge_answer", lambda *args, **kwargs: _judged())
    monkeypatch.setattr(evalset, "RESULTS_PATH", tmp_path / "latest.json")
    monkeypatch.setattr(evalset, "PROGRESS_PATH", tmp_path / "progress.json")

    code = evalset.main(
        ["--user", "alice", "--path", str(_synthetic_set(tmp_path))],
        known_sources=set(SRC.values()),
    )

    captured = capsys.readouterr()
    records = _records(tmp_path)
    (cli_root,) = _finished(records, "cli.evaluation")
    assert code == 2 and captured.err.count("Trace ID: ") == 1
    assert cli_root["outcome"] == "partial"
    assert f"Trace ID: {cli_root['trace_id']}" in captured.err
    assert {r["trace_id"] for r in records} == {cli_root["trace_id"]}
