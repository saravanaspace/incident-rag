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
