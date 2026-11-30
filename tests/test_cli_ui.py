from pathlib import Path
from unittest.mock import Mock

import json

import incident_rag.cli as cli
import incident_rag.eval_results as eval_results
import incident_rag.pipeline as pipeline
import pytest
from streamlit.testing.v1 import AppTest

CITATION = pipeline.Citation("Database Outage", "Example Co", "https://example.com/pm", 1)
CHUNK = pipeline.RetrievedChunk("The team failed over the database.", 0.8, CITATION)
ANSWERED = pipeline.AnswerResult(
    "Failover restored service [1].", [CITATION], [CHUNK], False, 2.0, 0.5, 1.5, 0.0006
)
ABSTAINED = pipeline.AnswerResult(pipeline.ABSTENTION_MESSAGE, [], [CHUNK], True, 1.0, 1.0, 0.0, 0.0)
NO_COST = pipeline.AnswerResult("Failover restored service [1].", [CITATION], [CHUNK], False, 2.0, 0.5, 1.5, None)


def test_cli_prints_answer_and_numbered_citations(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    answer = Mock(return_value=ANSWERED)
    monkeypatch.setattr(cli, "answer_question", answer)

    assert cli.main(["How did it recover?"]) == 0

    answer.assert_called_once_with("How did it recover?")
    out = capsys.readouterr().out
    assert "Answer: Failover restored service [1]." in out
    assert "[1] Database Outage — Example Co (https://example.com/pm)" in out
    assert "Latency: 2.00 s (retrieval 0.50 s, generation 1.50 s)" in out
    assert "Estimated cost: $0.000600" in out


def test_cli_reports_abstention_explicitly(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "answer_question", Mock(return_value=ABSTAINED))

    assert cli.main(["Unrelated?"]) == 0

    out = capsys.readouterr().out
    assert out.startswith("Abstained:")
    assert "Sources:" not in out
    assert "Latency: 1.00 s (retrieval 1.00 s, generation 0.00 s)" in out
    assert "Estimated cost: $0.000000" in out


def test_cost_shows_unavailable_never_zero_when_it_cannot_be_computed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "answer_question", Mock(return_value=NO_COST))

    assert cli.main(["How did it recover?"]) == 0

    out = capsys.readouterr().out
    assert "Estimated cost: unavailable" in out
    assert "$0" not in out


def test_cli_reports_pipeline_errors_without_a_traceback(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    error = pipeline.IndexNotReadyError("No local index found; run `make ingest` first.")
    monkeypatch.setattr(cli, "answer_question", Mock(side_effect=error))

    assert cli.main(["Anything?"]) == 1
    assert "make ingest" in capsys.readouterr().err


def test_ui_shows_answer_citations_chunks_and_answers_questions_independently(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    answer = Mock(side_effect=[ANSWERED, ABSTAINED])
    monkeypatch.setattr(pipeline, "answer_question", answer)
    monkeypatch.setattr(eval_results, "RESULTS_PATH", tmp_path / "missing.json")
    app = AppTest.from_file(str(Path(pipeline.__file__).with_name("ui.py")))
    app.run()

    app.chat_input[0].set_value("How did it recover?").run()
    assert not app.exception
    assert "Failover restored service [1]." in [m.value for m in app.markdown]
    assert any("[Database Outage](https://example.com/pm)" in m.value for m in app.markdown)
    assert [e.label for e in app.expander] == ["Retrieved chunks"]
    assert "Score 0.800" in app.caption[-1].value
    assert any("Latency: 2.00 s" in c.value and "Estimated cost: $0.000600" in c.value for c in app.caption)

    app.chat_input[0].set_value("Unrelated?").run()
    assert [call.args for call in answer.call_args_list] == [
        ("How did it recover?",),
        ("Unrelated?",),
    ]
    assert [w.value for w in app.warning] == [pipeline.ABSTENTION_MESSAGE]
    assert len(app.expander) == 2
    assert any("Latency: 1.00 s" in c.value and "Estimated cost: $0.000000" in c.value for c in app.caption)


def _eval_app(monkeypatch: pytest.MonkeyPatch, path: Path) -> AppTest:
    monkeypatch.setattr(eval_results, "RESULTS_PATH", path)
    app = AppTest.from_file(str(Path(pipeline.__file__).with_name("ui.py")))
    app.run()
    return app


def _body(hit: bool) -> dict[str, object]:
    return {
        "metrics": {"overall": {"hit_rate": 0.5}, "judge": {"correctness": 1.5}, "cost": 0.01},
        "questions": [{"id": "q1", "category": "factual", "hit": hit, "rank": 1 if hit else None}],
    }


def test_ui_has_ask_and_eval_tabs_and_empty_state(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    app = _eval_app(monkeypatch, tmp_path / "missing.json")
    assert not app.exception
    assert [t.label for t in app.tabs] == ["Ask", "Eval results"]
    assert "make eval" in app.info[0].value


def test_ui_eval_tab_reports_malformed_file_without_crashing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bad = tmp_path / "r.json"
    bad.write_text("{not json")
    app = _eval_app(monkeypatch, bad)
    assert not app.exception
    assert "could not be used" in app.error[0].value


def test_ui_eval_tab_shows_both_modes_misses_partial_and_approximate_label(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    results = tmp_path / "r.json"
    results.write_text(
        json.dumps(
            {
                "status": "budget-stopped",
                "timestamp": "2026-01-01T00:00:00+00:00",
                "models": {"generation": "m1"},
                "extra": {"ignored": True},
                "modes": {"vector": _body(False), "hybrid": _body(True)},
            }
        )
    )
    app = _eval_app(monkeypatch, results)
    assert not app.exception
    assert any("Partial run" in w.value for w in app.warning)
    assert [s.value for s in app.subheader[:2]] == ["vector", "hybrid"]
    tables = [t.value.to_dict("records") for t in app.table]
    assert {"metric": "judge.correctness (approximate)", "value": "1.500"} in tables[0]
    assert tables[-1] == [{"id": "q1", "category": "factual", "vector": "MISS", "hybrid": "hit (rank 1)"}]
