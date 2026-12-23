from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

import json
from typing import Any

import incident_rag.cli as cli
import incident_rag.corpus as corpus
import incident_rag.eval_results as eval_results
import incident_rag.pipeline as pipeline
import incident_rag.telemetry as telemetry
import pytest
from streamlit.testing.v1 import AppTest

CITATION = pipeline.Citation("Database Outage", "Example Co", "https://example.com/pm", 1)
CHUNK = pipeline.RetrievedChunk("The team failed over the database.", 0.8, CITATION)
ANSWERED = pipeline.AnswerResult(
    "Failover restored service [1].", [CITATION], [CHUNK], False, 2.0, 0.5, 1.5, 0.0006
)
ABSTAINED = pipeline.AnswerResult(pipeline.ABSTENTION_MESSAGE, [], [CHUNK], True, 1.0, 1.0, 0.0, 0.0)
NO_COST = pipeline.AnswerResult("Failover restored service [1].", [CITATION], [CHUNK], False, 2.0, 0.5, 1.5, None)


def _telemetry_records(directory: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for path in directory.glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]


def test_cli_prints_answer_and_numbered_citations(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    answer = Mock(return_value=ANSWERED)
    monkeypatch.setattr(cli, "answer_question", answer)

    assert cli.main(["How did it recover?"]) == 0

    answer.assert_called_once_with("How did it recover?", mode="hybrid", user=None)
    out = capsys.readouterr().out
    assert "Answer: Failover restored service [1]." in out
    assert "[1] Database Outage — Example Co (https://example.com/pm)" in out
    assert "Latency: 2.00 s (retrieval 0.50 s, generation 1.50 s)" in out
    assert "Estimated cost: $0.000600" in out


def test_cli_selects_the_retrieval_mode_by_option_or_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answer = Mock(return_value=ANSWERED)
    monkeypatch.setattr(cli, "answer_question", answer)
    monkeypatch.delenv("RETRIEVAL_MODE", raising=False)
    monkeypatch.delenv("INCIDENT_RAG_USER", raising=False)

    assert cli.main(["Q?", "--retrieval-mode", "hybrid"]) == 0
    answer.assert_called_with("Q?", mode="hybrid", user=None)

    assert cli.main(["Q?"]) == 0
    answer.assert_called_with("Q?", mode="hybrid", user=None)
    monkeypatch.setenv("RETRIEVAL_MODE", "vector")
    assert cli.main(["Q?"]) == 0
    answer.assert_called_with("Q?", mode="vector", user=None)
    assert cli.main(["Q?", "--retrieval-mode", "vector"]) == 0
    answer.assert_called_with("Q?", mode="vector", user=None)


def test_cli_forwards_the_user_by_option_or_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answer = Mock(return_value=ANSWERED)
    monkeypatch.setattr(cli, "answer_question", answer)
    monkeypatch.delenv("RETRIEVAL_MODE", raising=False)
    monkeypatch.setenv("INCIDENT_RAG_USER", "alice")

    assert cli.main(["Q?"]) == 0
    assert answer.call_args.kwargs["user"] == "alice"
    assert cli.main(["Q?", "--user", "bob"]) == 0
    assert answer.call_args.kwargs["user"] == "bob"
    monkeypatch.delenv("INCIDENT_RAG_USER")
    assert cli.main(["Q?"]) == 0
    assert answer.call_args.kwargs["user"] is None


def test_cli_rejects_an_unknown_retrieval_mode(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        cli.main(["Q?", "--retrieval-mode", "bm25"])
    assert "invalid choice" in capsys.readouterr().err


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


def test_cli_reports_generic_access_denial_without_document_details(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "load_manifest_users", Mock(return_value=["alice", "bob"]))
    monkeypatch.setattr(
        cli,
        "answer_question",
        Mock(side_effect=pipeline.AccessDeniedError(pipeline.ACCESS_DENIED_MESSAGE)),
    )

    assert cli.main(["Cloudflare question", "--user", "bob"]) == 1

    error = capsys.readouterr().err
    assert error.splitlines()[-1] == "error: Access denied."
    assert error.splitlines()[0].startswith("Trace ID: ")
    assert "Cloudflare" not in error
    assert "restricted.example" not in error


@pytest.mark.parametrize(
    ("environment_user", "selected"),
    [(None, None), ("alice", "alice"), ("unknown", None), ("Alice", None)],
)
def test_ui_user_selector_uses_manifest_and_environment_with_simulation_caveat(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
    environment_user: str | None, selected: str | None,
) -> None:
    document = corpus.load_manifest()[0]
    monkeypatch.setattr(corpus, "load_manifest", Mock(return_value=[
        replace(document, allowed_users=("zoe", "alice")),
        replace(document, allowed_users=("alice", "bob")),
        replace(document, allowed_users=()),
    ]))
    if environment_user is None:
        monkeypatch.delenv("INCIDENT_RAG_USER", raising=False)
    else:
        monkeypatch.setenv("INCIDENT_RAG_USER", environment_user)
    app = _eval_app(monkeypatch, tmp_path / "missing.json")

    assert not app.exception
    selector = next(s for s in app.selectbox if s.label == "Act as user")
    assert selector.options == ["(no user)", "alice", "bob", "zoe"]
    assert selector.value == selected
    assert any(
        "test simulation" in c.value.lower()
        and "not authentication" in c.value.lower()
        and "production security boundary" in c.value.lower()
        for c in app.caption
    )


def test_ui_reports_an_invalid_manifest_without_showing_user_choices(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    document = corpus.load_manifest()[0]
    monkeypatch.setattr(
        corpus,
        "load_manifest",
        Mock(return_value=[replace(document, allowed_users=("alice", 3))]),  # type: ignore[arg-type]
    )
    app = _eval_app(monkeypatch, tmp_path / "missing.json")

    assert not app.exception
    assert app.error[0].value == "The user selector could not load a valid corpus manifest."
    assert not any(selector.label == "Act as user" for selector in app.selectbox)


def test_ui_shows_answer_citations_chunks_and_answers_questions_independently(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("INCIDENT_RAG_USER", raising=False)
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
    assert "Fused rank score 0.8000" in app.caption[-1].value
    assert any("Latency: 2.00 s" in c.value and "Estimated cost: $0.000600" in c.value for c in app.caption)
    roots = [
        record
        for record in _telemetry_records(tmp_path / "telemetry")
        if record["event"] == "operation.started"
        and record["operation"] == "ui.question"
        and record["parent_span_id"] is None
    ]
    assert len(roots) == 1
    first_trace_id = roots[0]["trace_id"]
    assert any(f"Trace ID: {first_trace_id}" in c.value for c in app.caption)

    app.run()
    assert answer.call_count == 1
    assert len(
        [
            record
            for record in _telemetry_records(tmp_path / "telemetry")
            if record["event"] == "operation.started"
            and record["operation"] == "ui.question"
            and record["parent_span_id"] is None
        ]
    ) == 1

    app.chat_input[0].set_value("Unrelated?").run()
    assert [call.args for call in answer.call_args_list] == [
        ("How did it recover?",),
        ("Unrelated?",),
    ]
    assert [call.kwargs for call in answer.call_args_list] == [
        {"mode": "hybrid", "user": None}
    ] * 2
    assert [w.value for w in app.warning] == [pipeline.ABSTENTION_MESSAGE]
    assert len(app.expander) == 2
    assert any("Latency: 1.00 s" in c.value and "Estimated cost: $0.000000" in c.value for c in app.caption)
    traces = {
        record["trace_id"]
        for record in _telemetry_records(tmp_path / "telemetry")
        if record["event"] == "operation.started"
        and record["operation"] == "ui.question"
        and record["parent_span_id"] is None
    }
    assert len(traces) == 2 and first_trace_id in traces


@pytest.mark.parametrize(("first_user", "next_user"), [("alice", "bob"), ("alice", None), (None, "alice")])
def test_ui_switching_users_clears_display_history_and_forwards_only_current_question(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
    first_user: str | None, next_user: str | None,
) -> None:
    monkeypatch.delenv("INCIDENT_RAG_USER", raising=False)
    answer = Mock(side_effect=[ANSWERED, ABSTAINED])
    monkeypatch.setattr(pipeline, "answer_question", answer)
    app = _eval_app(monkeypatch, tmp_path / "missing.json")
    selector = next(s for s in app.selectbox if s.label == "Act as user")
    selector.set_value(first_user).run()
    app.chat_input[0].set_value("How did it recover?").run()
    assert not app.exception
    assert len(app.chat_message) == 2
    answer.assert_called_once_with("How did it recover?", mode="hybrid", user=first_user)

    next(s for s in app.selectbox if s.label == "Act as user").set_value(next_user).run()
    assert not app.exception
    assert not app.chat_message
    assert not app.expander
    assert not any(c.value.startswith("Trace ID:") for c in app.caption)
    assert "Failover restored service [1]." not in [m.value for m in app.markdown]
    answer.assert_called_once()

    app.chat_input[0].set_value("Unrelated?").run()
    answer.assert_called_with("Unrelated?", mode="hybrid", user=next_user)
    assert len(app.chat_message) == 2
    assert [w.value for w in app.warning] == [pipeline.ABSTENTION_MESSAGE]
    next(s for s in app.selectbox if s.label == "Act as user").set_value(first_user).run()
    assert not app.chat_message
    assert not app.expander


def test_ui_displays_generic_access_denial_without_document_details(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("INCIDENT_RAG_USER", raising=False)
    monkeypatch.setattr(
        pipeline,
        "answer_question",
        Mock(side_effect=pipeline.AccessDeniedError(pipeline.ACCESS_DENIED_MESSAGE)),
    )
    app = _eval_app(monkeypatch, tmp_path / "missing.json")
    next(s for s in app.selectbox if s.label == "Act as user").set_value("bob").run()
    app.chat_input[0].set_value("Cloudflare question").run()

    assert not app.exception
    assert app.error[0].value == pipeline.ACCESS_DENIED_MESSAGE
    assert "Cloudflare" not in app.error[0].value
    assert "restricted.example" not in app.error[0].value


def test_ui_persists_error_trace_association_across_reruns(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("INCIDENT_RAG_USER", raising=False)
    answer = Mock(side_effect=pipeline.AccessDeniedError(pipeline.ACCESS_DENIED_MESSAGE))
    monkeypatch.setattr(pipeline, "answer_question", answer)
    app = _eval_app(monkeypatch, tmp_path / "missing.json")
    app.chat_input[0].set_value("Cloudflare question").run()

    assert not app.exception
    assert app.error[0].value == pipeline.ACCESS_DENIED_MESSAGE
    trace_caption = next(c.value for c in app.caption if c.value.startswith("Trace ID:"))
    trace_id = trace_caption.removeprefix("Trace ID:").strip()
    assert trace_id

    app.run()

    assert answer.call_count == 1
    assert app.error[0].value == pipeline.ACCESS_DENIED_MESSAGE
    assert trace_caption in [c.value for c in app.caption]
    roots = [
        record
        for record in _telemetry_records(tmp_path / "telemetry")
        if record["event"] == "operation.started"
        and record["operation"] == "ui.question"
        and record["parent_span_id"] is None
    ]
    assert len(roots) == 1
    assert roots[0]["trace_id"] == trace_id


def test_ui_disabled_telemetry_shows_no_trace_id_or_recording_warning(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("INCIDENT_RAG_TELEMETRY_ENABLED", "false")
    monkeypatch.setenv("INCIDENT_RAG_LOG_LEVEL", "invalid-but-unused")
    invalid_log_path = tmp_path / "not-a-directory"
    invalid_log_path.write_text("not a directory")
    monkeypatch.setenv("INCIDENT_RAG_LOG_DIR", str(invalid_log_path))
    answer = Mock(return_value=ANSWERED)
    monkeypatch.setattr(pipeline, "answer_question", answer)
    app = _eval_app(monkeypatch, tmp_path / "missing.json")

    app.chat_input[0].set_value("How did it recover?").run()

    assert not app.exception
    answer.assert_called_once()
    assert not any(c.value.startswith("Trace ID:") for c in app.caption)
    assert not any("recording unavailable" in w.value.lower() for w in app.warning)
    assert not (tmp_path / "telemetry").exists()


def test_ui_invalid_telemetry_settings_prevent_question_side_effects(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("INCIDENT_RAG_LOG_LEVEL", "invalid")
    answer = Mock(return_value=ANSWERED)
    monkeypatch.setattr(pipeline, "answer_question", answer)
    app = _eval_app(monkeypatch, tmp_path / "missing.json")

    app.chat_input[0].set_value("How did it recover?").run()

    answer.assert_not_called()
    assert any("Telemetry configuration is invalid." == e.value for e in app.error)
    assert not any(c.value.startswith("Trace ID:") for c in app.caption)
    assert not (tmp_path / "telemetry").exists()


def test_ui_keeps_initial_sink_unavailability_visible_across_reruns(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    invalid_log_path = tmp_path / "not-a-directory"
    invalid_log_path.write_text("not a directory")
    monkeypatch.setenv("INCIDENT_RAG_LOG_DIR", str(invalid_log_path))
    answer = Mock(return_value=ANSWERED)
    monkeypatch.setattr(pipeline, "answer_question", answer)
    app = _eval_app(monkeypatch, tmp_path / "missing.json")
    first_warnings = capsys.readouterr().err.count(
        "warning: local telemetry recording unavailable"
    )

    app.chat_input[0].set_value("How did it recover?").run()
    assert any("Local telemetry recording is unavailable" in w.value for w in app.warning)
    assert not any(c.value.startswith("Trace ID:") for c in app.caption)
    app.run()
    second_warnings = capsys.readouterr().err.count(
        "warning: local telemetry recording unavailable"
    )

    assert first_warnings == 1
    assert second_warnings == 0
    assert answer.call_count == 1
    assert any("recording was unavailable" in w.value.lower() for w in app.warning)


def test_ui_marks_trace_incomplete_when_sink_fails_after_root_start(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    results = tmp_path / "results.json"
    results.write_text(json.dumps({"status": "complete", "modes": {"vector": _body(True)}}))
    answer = Mock(return_value=ANSWERED)
    monkeypatch.setattr(pipeline, "answer_question", answer)
    original_write = telemetry._JsonlHandler._write
    write_count = 0

    def fail_question_finish(handler: telemetry._JsonlHandler, record: bytes) -> None:
        nonlocal write_count
        write_count += 1
        if write_count == 4:
            raise OSError("sink failure sentinel")
        original_write(handler, record)

    monkeypatch.setattr(telemetry._JsonlHandler, "_write", fail_question_finish)
    app = _eval_app(monkeypatch, results)
    app.chat_input[0].set_value("How did it recover?").run()

    trace_caption = next(c.value for c in app.caption if c.value.startswith("Trace ID:"))
    assert any("may be incomplete" in w.value for w in app.warning)
    app.run()
    assert trace_caption in [c.value for c in app.caption]
    assert any("may be incomplete" in w.value for w in app.warning)
    assert answer.call_count == 1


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
    assert any(
        record["event"] == "operation.diagnostic"
        and record["operation"] == "ui.eval_results_load"
        and record["attributes"]["reason"] == "results_missing"
        for record in _telemetry_records(tmp_path / "telemetry")
    )


def test_ui_eval_tab_reports_malformed_file_without_crashing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bad = tmp_path / "r.json"
    bad.write_text("unreadable-results-sentinel")
    app = _eval_app(monkeypatch, bad)
    assert not app.exception
    assert "could not be used" in app.error[0].value
    records = _telemetry_records(tmp_path / "telemetry")
    results_root = next(
        record
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] == "ui.eval_results_load"
    )
    assert results_root["outcome"] == "error"
    assert any(
        record["event"] == "operation.diagnostic"
        and record["attributes"]["reason"] == "results_unreadable"
        for record in records
    )
    assert "unreadable-results-sentinel" not in json.dumps(records)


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
    assert [s.value for s in app.subheader] == ["Metrics by retrieval mode", "Per question"]
    tables = [t.value.to_dict("records") for t in app.table]
    assert {
        "metric": "judge.correctness (approximate)", "vector": "1.500", "hybrid": "1.500"
    } in tables[0]
    assert tables[-1] == [{"id": "q1", "category": "factual", "vector": "MISS", "hybrid": "hit (rank 1)"}]


def test_ui_eval_tab_shows_the_recorded_run_user_only_when_present(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    results = tmp_path / "r.json"
    results.write_text(json.dumps({"status": "complete", "user": "alice", "modes": {"vector": _body(True)}}))
    assert any("alice" in c.value for c in _eval_app(monkeypatch, results).caption)

    results.write_text(json.dumps({"status": "complete", "modes": {"vector": _body(True)}}))
    assert not any("Run as user" in c.value for c in _eval_app(monkeypatch, results).caption)


def _mode_body(hit_rate: float, abstention: float, correctness: float) -> dict[str, object]:
    return {
        "metrics": {
            "answerable": 4,
            "category_counts": {"factual": 3, "cross-document": 1},
            "overall": {"hit_rate": hit_rate, "mrr": 0.5},
        },
        "answers": {
            "metrics": {
                "unanswerable": {"count": 2, "abstention_rate": abstention},
                "latency_seconds": {"mean": 1.25},
                "cost_usd": {"total": 0.01},
                "tokens": 1000,
            },
            "failures": [{"id": "f1"}],
        },
        "judge": {
            "metrics": {
                "approximate": True,
                "correctness_mean": correctness,
                "judged": 3,
                "non_abstained": 4,
                "cost_usd": {"total": 0.002},
            },
            "failures": [],
        },
        "questions": [],
    }


def test_ui_eval_tab_shows_answer_and_judge_metrics_side_by_side_with_denominators(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    results = tmp_path / "r.json"
    results.write_text(
        json.dumps(
            {
                "status": "complete",
                "eval_set": {"size": 6},
                "modes": {"vector": _mode_body(0.5, 0.9, 1.5), "hybrid": _mode_body(0.75, 1.0, 1.75)},
            }
        )
    )
    app = _eval_app(monkeypatch, results)

    assert not app.exception
    rows = {r["metric"]: r for r in app.table[0].value.to_dict("records")}
    assert rows["answerable"] == {"metric": "answerable", "vector": "4", "hybrid": "4"}
    assert rows["category_counts.factual"]["vector"] == "3"
    assert rows["overall.hit_rate"]["vector"] == "0.500" and rows["overall.hit_rate"]["hybrid"] == "0.750"
    assert rows["answers.unanswerable.abstention_rate"]["hybrid"] == "1.000"
    assert rows["answers.latency_seconds.mean"]["vector"] == "1.250"
    assert rows["answers.tokens"]["vector"] == "1000"
    assert rows["judge.correctness_mean (approximate)"]["hybrid"] == "1.750 (n=3 of 4 non-abstained)"
    assert "judge.cost_usd.total (approximate)" in rows
    assert not any("judge.approximate" in name for name in rows)
    assert [w.value for w in app.warning] == [
        "1 recorded failure(s) in mode vector.",
        "1 recorded failure(s) in mode hybrid.",
    ]


def test_ui_eval_tab_renders_the_committed_single_mode_baseline_with_answer_and_judge_rows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    baseline = Path(__file__).resolve().parents[1] / "eval" / "baselines" / "vector-baseline.json"
    app = _eval_app(monkeypatch, baseline)

    assert not app.exception
    rows = {r["metric"]: r for r in app.table[0].value.to_dict("records")}
    assert list(app.table[0].value.columns) == ["metric", "vector"]
    assert rows["answers.unanswerable.abstention_rate"]["vector"] == "0.900"
    assert rows["answers.cost_usd.total"]["vector"] == "$0.013881"
    assert rows["judge.correctness_mean (approximate)"]["vector"] == "1.565 (n=23 of 23 non-abstained)"
    assert rows["judge.cost_usd.total (approximate)"]["vector"] == "$0.005229"
