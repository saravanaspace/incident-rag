from __future__ import annotations

import json
import logging
import os
from collections.abc import Iterator
from pathlib import Path
import stat
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from unittest.mock import Mock

import incident_rag.cli as cli
import incident_rag.telemetry as telemetry
from incident_rag.pipeline import AccessDeniedError, AnswerResult
from pytest import CaptureFixture, MonkeyPatch
import pytest


@pytest.fixture(autouse=True)
def reset_telemetry() -> Iterator[None]:
    telemetry._reset_for_tests()
    yield
    telemetry._reset_for_tests()


def _configure(monkeypatch: MonkeyPatch, log_dir: Path, level: str = "INFO") -> None:
    monkeypatch.setenv("INCIDENT_RAG_TELEMETRY_ENABLED", "true")
    monkeypatch.setenv("INCIDENT_RAG_LOG_LEVEL", level)
    monkeypatch.setenv("INCIDENT_RAG_LOG_DIR", str(log_dir))


def _records(log_dir: Path) -> list[dict[str, Any]]:
    path = next(log_dir.glob("*.jsonl"))
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class _UnexpectedRuntimeError(RuntimeError):
    pass


def test_cli_question_emits_a_private_trace_without_changing_answer_output(
    monkeypatch: MonkeyPatch,
    tmp_path: Path,
    capsys: CaptureFixture[str],
) -> None:
    _configure(monkeypatch, tmp_path, "WARNING")
    result = AnswerResult(
        answer="A private answer [1].",
        citations=[],
        retrieved_chunks=[],
        abstained=False,
        total_tokens=None,
        cost_usd=None,
    )
    monkeypatch.setattr(cli, "answer_question", lambda *args, **kwargs: result)

    assert cli.main(["private question"]) == 0

    captured = capsys.readouterr()
    assert captured.out.startswith("Answer: A private answer")
    assert captured.out.count("Trace ID") == 0
    trace_id = captured.err.strip().removeprefix("Trace ID: ")
    assert trace_id and captured.err == f"Trace ID: {trace_id}\n"
    records = _records(tmp_path)
    assert [record["event"] for record in records] == [
        "operation.started",
        "operation.finished",
    ]
    assert {record["trace_id"] for record in records} == {trace_id}
    assert records[0]["parent_span_id"] is None
    assert records[1]["outcome"] == "success"
    assert records[1]["duration_ms"] >= 0
    assert records[0]["schema_version"] == telemetry.SCHEMA_VERSION
    assert records[0]["level"] == "INFO"
    assert records[0]["timestamp"].endswith("Z")
    assert "duration_ms" not in records[0]
    assert set(records[0]) == {
        "schema_version",
        "timestamp",
        "level",
        "event",
        "operation",
        "trace_id",
        "span_id",
        "parent_span_id",
        "attributes",
    }
    assert "private question" not in json.dumps(records)
    assert "A private answer" not in json.dumps(records)


@pytest.mark.parametrize("level", ["DEBUG", "INFO", "WARNING", "ERROR"])
def test_lifecycle_records_survive_every_diagnostic_level(
    monkeypatch: MonkeyPatch, tmp_path: Path, level: str
) -> None:
    _configure(monkeypatch, tmp_path, level)

    with telemetry.operation("threshold.question"):
        pass

    assert [record["event"] for record in _records(tmp_path)] == [
        "operation.started",
        "operation.finished",
    ]


@pytest.mark.parametrize(
    ("result", "error", "exit_code", "outcome", "level"),
    [
        (AnswerResult("abstained", [], [], True), None, 0, "abstained", "INFO"),
        (None, AccessDeniedError("Access denied."), 1, "denied", "INFO"),
        (None, RuntimeError("private provider failure"), 1, "error", "INFO"),
        (None, _UnexpectedRuntimeError("private provider failure"), 1, "error", "DEBUG"),
    ],
)
def test_cli_root_records_terminal_outcomes_without_error_payloads(
    monkeypatch: MonkeyPatch,
    tmp_path: Path,
    capsys: CaptureFixture[str],
    result: AnswerResult | None,
    error: Exception | None,
    exit_code: int,
    outcome: str,
    level: str,
) -> None:
    _configure(monkeypatch, tmp_path, level)
    if error is not None:
        error.__cause__ = ValueError("private chained failure")
    if error is not None:
        answer = Mock(side_effect=error)
    else:
        answer = Mock(return_value=result)
    monkeypatch.setattr(cli, "answer_question", answer)

    assert cli.main(["question sentinel"]) == exit_code

    captured = capsys.readouterr()
    trace_id = captured.err.splitlines()[0].removeprefix("Trace ID: ")
    assert trace_id
    records = _records(tmp_path)
    root_finish = next(
        record
        for record in records
        if record["event"] == "operation.finished" and record["operation"] == "cli.question"
    )
    assert root_finish["outcome"] == outcome
    assert "question sentinel" not in json.dumps(records)
    assert "private provider failure" not in json.dumps(records)
    assert "private chained failure" not in json.dumps(records)
    if error is not None:
        assert root_finish["attributes"]["error_type"] in {
            "AccessDeniedError",
            "RuntimeError",
            "unexpected_error",
        }
    if level == "DEBUG" and outcome == "error":
        frames = root_finish["attributes"]["diagnostic_frames"]
        assert frames
        assert all(frame["module"].startswith("incident_rag.") for frame in frames)


def test_nested_contexts_share_a_trace_and_only_the_cli_root_prints_an_id(
    monkeypatch: MonkeyPatch, tmp_path: Path, capsys: CaptureFixture[str]
) -> None:
    _configure(monkeypatch, tmp_path)

    with telemetry.operation("cli.root", expose_id=True) as root:
        with telemetry.operation("pipeline.child", expose_id=True):
            pass

    assert root.visible_trace_id is not None
    assert capsys.readouterr().err == f"Trace ID: {root.visible_trace_id}\n"
    records = _records(tmp_path)
    root_start = next(record for record in records if record["operation"] == "cli.root")
    child_start = next(
        record
        for record in records
        if record["operation"] == "pipeline.child" and record["event"] == "operation.started"
    )
    assert child_start["trace_id"] == root_start["trace_id"]
    assert child_start["parent_span_id"] == root_start["span_id"]


def test_handled_cancellation_records_cancelled_without_printing_an_id(
    monkeypatch: MonkeyPatch, tmp_path: Path, capsys: CaptureFixture[str]
) -> None:
    _configure(monkeypatch, tmp_path)

    with pytest.raises(KeyboardInterrupt):
        with telemetry.operation("direct.cancellable"):
            raise KeyboardInterrupt

    assert capsys.readouterr().err == ""
    records = _records(tmp_path)
    assert records[-1]["event"] == "operation.finished"
    assert records[-1]["outcome"] == "cancelled"


def test_cli_cancellation_finishes_root_trace_and_propagates(
    monkeypatch: MonkeyPatch, tmp_path: Path, capsys: CaptureFixture[str]
) -> None:
    _configure(monkeypatch, tmp_path)
    monkeypatch.setattr(cli, "answer_question", Mock(side_effect=KeyboardInterrupt))

    with pytest.raises(KeyboardInterrupt):
        cli.main(["question"])

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("Trace ID: ")
    records = _records(tmp_path)
    assert records[-1]["event"] == "operation.finished"
    assert records[-1]["outcome"] == "cancelled"


def test_disabled_telemetry_ignores_unused_settings_and_emits_nothing(
    monkeypatch: MonkeyPatch, tmp_path: Path, capsys: CaptureFixture[str]
) -> None:
    monkeypatch.setenv("INCIDENT_RAG_TELEMETRY_ENABLED", "false")
    monkeypatch.setenv("INCIDENT_RAG_LOG_LEVEL", "malformed")
    monkeypatch.setenv("INCIDENT_RAG_LOG_DIR", str(tmp_path / "not-created"))
    monkeypatch.setattr(cli, "answer_question", lambda *args, **kwargs: AnswerResult(
        "answer", [], [], False
    ))

    assert cli.main(["question"]) == 0

    assert "Trace ID" not in capsys.readouterr().err
    assert not (tmp_path / "not-created").exists()
    assert telemetry.recording_status() == "disabled"


def test_import_does_not_create_a_telemetry_stream(tmp_path: Path) -> None:
    log_dir = tmp_path / "import-only"
    environment = os.environ.copy()
    environment["INCIDENT_RAG_TELEMETRY_ENABLED"] = "true"
    environment["INCIDENT_RAG_LOG_DIR"] = str(log_dir)
    subprocess.run(
        [sys.executable, "-c", "import incident_rag.telemetry"],
        check=True,
        capture_output=True,
        cwd=Path(telemetry.__file__).resolve().parents[2],
        env=environment,
    )
    assert not log_dir.exists()


@pytest.mark.parametrize(
    ("setting", "value"),
    [
        ("INCIDENT_RAG_TELEMETRY_ENABLED", "True"),
        ("INCIDENT_RAG_LOG_LEVEL", "debug"),
        ("INCIDENT_RAG_LOG_DIR", ""),
    ],
)
def test_invalid_active_settings_fail_before_question_work(
    monkeypatch: MonkeyPatch,
    tmp_path: Path,
    capsys: CaptureFixture[str],
    setting: str,
    value: str,
) -> None:
    _configure(monkeypatch, tmp_path)
    monkeypatch.setenv(setting, value)
    answer = Mock()
    monkeypatch.setattr(cli, "answer_question", answer)

    assert cli.main(["question"]) == 1

    answer.assert_not_called()
    assert capsys.readouterr().err == "error: Telemetry configuration is invalid.\n"
    assert not list(tmp_path.iterdir())


def test_sink_open_failure_preserves_question_and_does_not_print_a_trace_id(
    monkeypatch: MonkeyPatch, tmp_path: Path, capsys: CaptureFixture[str]
) -> None:
    blocking_file = tmp_path / "not-a-directory"
    blocking_file.write_text("block", encoding="utf-8")
    _configure(monkeypatch, blocking_file / "telemetry")
    monkeypatch.setattr(
        cli,
        "answer_question",
        Mock(return_value=AnswerResult("still answered", [], [], False)),
    )

    assert cli.main(["question"]) == 0

    captured = capsys.readouterr()
    assert "Answer: still answered" in captured.out
    assert "Trace ID: " not in captured.err
    assert captured.err.count("warning: local telemetry recording unavailable") == 1
    assert telemetry.recording_status() == "unavailable"


def test_sink_write_failure_before_root_start_does_not_print_a_trace_id(
    monkeypatch: MonkeyPatch, tmp_path: Path, capsys: CaptureFixture[str]
) -> None:
    _configure(monkeypatch, tmp_path)
    monkeypatch.setattr(
        cli,
        "answer_question",
        Mock(return_value=AnswerResult("still answered", [], [], False)),
    )

    def fail_write(_handler: telemetry._JsonlHandler, _record: bytes) -> None:
        raise OSError("private sink details")

    monkeypatch.setattr(telemetry._JsonlHandler, "_write", fail_write)

    assert cli.main(["question"]) == 0

    captured = capsys.readouterr()
    assert "Answer: still answered" in captured.out
    assert "Trace ID: " not in captured.err
    assert captured.err.count("warning: local telemetry recording unavailable") == 1
    assert "private sink details" not in captured.err


def test_rotation_failure_preserves_question_and_warns_once(
    monkeypatch: MonkeyPatch, tmp_path: Path, capsys: CaptureFixture[str]
) -> None:
    _configure(monkeypatch, tmp_path)
    assert telemetry.initialize()
    assert telemetry._handler is not None
    telemetry._handler.max_bytes = 1
    monkeypatch.setattr(
        cli,
        "answer_question",
        Mock(return_value=AnswerResult("still answered", [], [], False)),
    )
    replace = Mock(side_effect=OSError("private rotation details"))
    monkeypatch.setattr(os, "replace", replace)

    assert cli.main(["question"]) == 0
    captured = capsys.readouterr()

    assert "Answer: still answered" in captured.out
    assert captured.err.count("Trace ID: ") == 1
    assert captured.err.count("warning: local telemetry recording unavailable") == 1
    assert "private rotation details" not in captured.err
    assert telemetry.recording_status() == "unavailable"
    assert replace.call_count == 1


def test_default_settings_are_fixed_after_first_initialization(
    monkeypatch: MonkeyPatch, tmp_path: Path
) -> None:
    root_logger = logging.getLogger()
    root_handlers = tuple(root_logger.handlers)
    root_level = root_logger.level
    monkeypatch.setattr(telemetry, "DATA_DIR", tmp_path)
    monkeypatch.delenv("INCIDENT_RAG_TELEMETRY_ENABLED", raising=False)
    monkeypatch.delenv("INCIDENT_RAG_LOG_LEVEL", raising=False)
    monkeypatch.delenv("INCIDENT_RAG_LOG_DIR", raising=False)

    assert telemetry.initialize() is True
    first_streams = list((tmp_path / "telemetry").glob("*.jsonl"))
    assert len(first_streams) == 1
    assert stat.S_IMODE(first_streams[0].stat().st_mode) == 0o600
    if os.name == "posix":
        assert stat.S_IMODE((tmp_path / "telemetry").stat().st_mode) == 0o700
    assert telemetry._configuration is not None
    assert telemetry._configuration.level == "INFO"
    assert tuple(root_logger.handlers) == root_handlers
    assert root_logger.level == root_level

    monkeypatch.setenv("INCIDENT_RAG_LOG_LEVEL", "invalid-after-start")
    monkeypatch.setenv("INCIDENT_RAG_LOG_DIR", str(tmp_path / "different"))
    with telemetry.operation("configuration.stable"):
        pass

    assert telemetry.recording_status() == "available"
    assert tuple(root_logger.handlers) == root_handlers
    assert root_logger.level == root_level
    assert len(list((tmp_path / "telemetry").glob("*.jsonl"))) == 1
    assert not (tmp_path / "different").exists()


def test_failed_sink_warns_once_and_preserves_question_error(
    monkeypatch: MonkeyPatch, tmp_path: Path, capsys: CaptureFixture[str]
) -> None:
    _configure(monkeypatch, tmp_path)
    failure = RuntimeError("application sentinel error")
    monkeypatch.setattr(cli, "answer_question", Mock(side_effect=failure))
    write = telemetry._JsonlHandler._write
    writes = 0

    def fail_finish(self: telemetry._JsonlHandler, record: bytes) -> None:
        nonlocal writes
        writes += 1
        if writes == 2:
            raise OSError("private sink details")
        write(self, record)

    monkeypatch.setattr(telemetry._JsonlHandler, "_write", fail_finish)

    assert cli.main(["question"]) == 1
    assert cli.main(["question"]) == 1

    captured = capsys.readouterr().err
    assert captured.count("warning: local telemetry recording unavailable") == 1
    assert captured.count("Trace ID: ") == 1
    assert "error: application sentinel error" in captured
    assert "private sink details" not in captured
    assert telemetry.recording_status() == "unavailable"


def test_record_bounds_and_rotation_keep_valid_jsonl(tmp_path: Path) -> None:
    handler = telemetry._JsonlHandler(tmp_path / "rotation.jsonl", max_bytes=400, backup_count=2)
    for index in range(12):
        record = logging.LogRecord("test", 20, "", 0, "test", (), None)
        setattr(
            record,
            "telemetry_payload",
            {
                "schema_version": 1,
                "timestamp": "2026-01-01T00:00:00Z",
                "level": "INFO",
                "event": "operation.started",
                "operation": "test.rotation",
                "trace_id": f"trace-{index}",
                "span_id": f"span-{index}",
                "parent_span_id": None,
            },
        )
        handler.emit(record)
        assert getattr(record, "telemetry_written") is True
    handler.close()

    streams = [tmp_path / "rotation.jsonl", *tmp_path.glob("rotation.jsonl.*")]
    assert len(streams) == 3
    lines = [line for path in streams for line in path.read_text().splitlines()]
    assert len(lines) < 12
    assert all(json.loads(line)["schema_version"] == 1 for line in lines)
    assert all(path.stat().st_size <= 400 for path in streams)

    payload: dict[str, object] = {
        "schema_version": 1,
        "timestamp": "2026-01-01T00:00:00Z",
        "level": "INFO",
        "event": "operation.finished",
        "operation": "test.frames",
        "trace_id": "opaque",
        "span_id": "opaque",
        "parent_span_id": None,
        "attributes": {
            "diagnostic_frames": [
                {"module": "incident_rag.pipeline", "function": f"frame{i}", "line": i}
                for i in range(1000)
            ]
        },
        "outcome": "error",
        "duration_ms": 1,
    }
    bounded = telemetry._serialize(payload)
    assert len(bounded) <= telemetry.MAX_RECORD_BYTES
    assert json.loads(bounded)["attributes"]["diagnostic_frames_truncated"] is True


def test_concurrent_operations_keep_independent_contexts(
    monkeypatch: MonkeyPatch, tmp_path: Path
) -> None:
    _configure(monkeypatch, tmp_path)
    barrier = threading.Barrier(4)

    def record_operation(ordinal: int) -> None:
        with telemetry.operation("concurrency.root", {"ordinal": ordinal}):
            barrier.wait()
            with telemetry.operation("concurrency.child", {"ordinal": ordinal}):
                pass

    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(record_operation, range(4)))

    records = _records(tmp_path)
    roots = [r for r in records if r["operation"] == "concurrency.root"]
    children = [r for r in records if r["operation"] == "concurrency.child"]
    assert len(roots) == len(children) == 8
    root_starts = {r["span_id"]: r["trace_id"] for r in roots if r["event"] == "operation.started"}
    assert len(root_starts) == 4
    for child in children:
        if child["event"] == "operation.started":
            assert child["parent_span_id"] in root_starts
            assert child["trace_id"] == root_starts[child["parent_span_id"]]


def test_separate_processes_write_distinct_streams(
    monkeypatch: MonkeyPatch, tmp_path: Path
) -> None:
    _configure(monkeypatch, tmp_path)
    with telemetry.operation("process.parent"):
        pass
    environment = os.environ.copy()
    environment["INCIDENT_RAG_TELEMETRY_ENABLED"] = "true"
    environment["INCIDENT_RAG_LOG_LEVEL"] = "INFO"
    environment["INCIDENT_RAG_LOG_DIR"] = str(tmp_path)
    subprocess.run(
        [
            sys.executable,
            "-c",
            "from incident_rag.telemetry import operation\n"
            "with operation('process.child'):\n    pass\n",
        ],
        check=True,
        capture_output=True,
        cwd=Path(telemetry.__file__).resolve().parents[2],
        env=environment,
    )

    streams = list(tmp_path.glob("*.jsonl"))
    assert len(streams) == 2
    assert len({path.name.split("-")[2] for path in streams}) == 2


def test_error_level_drops_diagnostics_but_keeps_lifecycle_and_skips(
    monkeypatch: MonkeyPatch, tmp_path: Path
) -> None:
    _configure(monkeypatch, tmp_path, "ERROR")
    telemetry._reset_for_tests()
    with telemetry.operation("pipeline.answer"):
        telemetry.event("operation.diagnostic", attributes={"reason": "drifted"})
        telemetry.event("operation.skipped", attributes={"reason": "not_applicable"})
    telemetry._reset_for_tests()
    events = [
        json.loads(line)["event"]
        for path in tmp_path.glob("*.jsonl*")
        for line in path.read_text().splitlines()
    ]
    assert "operation.diagnostic" not in events
    assert {"operation.started", "operation.skipped", "operation.finished"} <= set(events)


def test_trace_view_renders_nested_stages_events_and_lists_recent_traces(
    monkeypatch: MonkeyPatch, tmp_path: Path
) -> None:
    import incident_rag.trace_view as trace_view

    _configure(monkeypatch, tmp_path)
    with telemetry.operation("ui.question", {"user_present": True}, expose_id=True) as root:
        with telemetry.operation("pipeline.retrieval"):
            with telemetry.operation("pipeline.embedding", {"batch_size": 1}):
                pass
            telemetry.event(
                "operation.skipped",
                operation_name="pipeline.denial_classification",
                attributes={"reason": "not_applicable"},
            )
        try:
            with telemetry.operation("pipeline.generation"):
                raise ValueError("secret-sentinel")
        except ValueError:
            pass
    trace_id = root.visible_trace_id
    assert trace_id is not None
    with telemetry.operation("cli.question"):
        pass
    records = trace_view.load_records(tmp_path)

    text = trace_view.render_trace(records, trace_id)

    assert text is not None
    lines = text.splitlines()
    assert lines[0] == f"Trace {trace_id}"
    assert lines[1].startswith("ui.question  success")
    assert any(
        line.startswith("├ pipeline.retrieval") or line.startswith("  ├ pipeline.retrieval")
        for line in lines
    )
    assert any("pipeline.embedding  success" in line and "batch_size=1" in line for line in lines)
    assert any("skipped pipeline.denial_classification (not_applicable)" in line for line in lines)
    assert any("pipeline.generation  error" in line and "error_type=ValueError" in line for line in lines)
    assert "secret-sentinel" not in text
    listing = trace_view.render_list(trace_view.summarize(records))
    listed = [row for row in listing.splitlines()[1:]]
    assert ["cli.question" in listed[0], "ui.question" in listed[1]] == [True, True]
    assert trace_view.render_trace(records, "0" * 32) is None


def test_trace_view_cli_shows_latest_trace_and_skips_malformed_lines(
    monkeypatch: MonkeyPatch, tmp_path: Path, capsys: CaptureFixture[str]
) -> None:
    import incident_rag.trace_view as trace_view

    _configure(monkeypatch, tmp_path)
    with telemetry.operation("cli.question"):
        pass
    next(tmp_path.glob("*.jsonl")).open("a", encoding="utf-8").write("not json\n")

    assert trace_view.main(["--dir", str(tmp_path)]) == 0
    assert "cli.question  success" in capsys.readouterr().out
    assert trace_view.main(["--dir", str(tmp_path / "missing")]) == 1
    assert "No trace found" in capsys.readouterr().err


def test_trace_view_prefers_true_root_over_orphan_and_reads_backups_in_order(
    tmp_path: Path,
) -> None:
    import incident_rag.trace_view as trace_view

    def record(event: str, span: str, parent: str | None, stamp: str) -> str:
        return json.dumps(
            {
                "event": event,
                "operation": f"op.{span}",
                "trace_id": "t" * 32,
                "span_id": span,
                "parent_span_id": parent,
                "timestamp": stamp,
                "outcome": "success",
                "duration_ms": 1,
            }
        )

    (tmp_path / "incident-rag-1-a.jsonl.1").write_text(
        record("operation.started", "orphan", "gone", "2026-01-01T00:00:00Z") + "\n"
    )
    (tmp_path / "incident-rag-1-a.jsonl").write_text(
        record("operation.started", "root", None, "2026-01-01T00:00:01Z") + "\n"
    )
    records = trace_view.load_records(tmp_path)

    assert [r["span_id"] for r in records] == ["orphan", "root"]
    assert trace_view.summarize(records)[0].root_operation == "op.root"
