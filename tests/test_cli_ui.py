from pathlib import Path
from unittest.mock import Mock

import incident_rag.cli as cli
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
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    answer = Mock(side_effect=[ANSWERED, ABSTAINED])
    monkeypatch.setattr(pipeline, "answer_question", answer)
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
