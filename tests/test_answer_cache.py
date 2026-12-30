from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import incident_rag.answer_cache as answer_cache
import incident_rag.pipeline as pipeline
import pytest
from pytest import CaptureFixture, MonkeyPatch

ANSWER = "The service recovered after a database failover [1]."
USAGE = SimpleNamespace(prompt_tokens=100, completion_tokens=20, total_tokens=120)
QUESTION = "How did the service recover?"


def _response(content: str | None = ANSWER, usage: Any = USAGE, choices: bool = True) -> Any:
    message = SimpleNamespace(message=SimpleNamespace(content=content))
    return SimpleNamespace(choices=[message] if choices else [], usage=usage)


def _collection(text: str = "The team failed over the database to restore service.") -> Mock:
    collection = Mock()
    collection.query.return_value = {
        "documents": [[text]],
        "metadatas": [
            [
                {
                    "title": "Database Outage",
                    "company": "Example Co",
                    "source_url": "https://example.com/postmortem",
                }
            ]
        ],
        "distances": [[0.2]],
    }
    collection.count.return_value = 1
    collection.metadata = {pipeline.EMBEDDING_MODEL_KEY: pipeline.embedding_model()}
    return collection


def _install(
    monkeypatch: MonkeyPatch, *responses: Any, collection: Mock | None = None
) -> Mock:
    client = Mock()
    client.chat.completions.create.side_effect = list(responses) or [_response()] * 20
    monkeypatch.setattr(pipeline, "embed", Mock(return_value=[[0.1, 0.2, 0.3]]))
    monkeypatch.setattr(pipeline, "OpenAI", Mock(return_value=client))
    monkeypatch.setattr(
        pipeline,
        "PersistentClient",
        Mock(
            return_value=SimpleNamespace(
                get_collection=Mock(return_value=collection or _collection())
            )
        ),
    )
    monkeypatch.setattr(pipeline, "_generation_client", lambda *args: client)
    monkeypatch.setenv("RETRIEVAL_MODE", "vector")
    return client


def _entries() -> list[Path]:
    directory = answer_cache.CACHE_DIR
    return sorted(directory.glob("*.json")) if directory.exists() else []


def _records(tmp_path: Path) -> list[dict[str, Any]]:
    stream = next((tmp_path / "telemetry").glob("*.jsonl"))
    return [json.loads(line) for line in stream.read_text(encoding="utf-8").splitlines()]


def test_repeated_question_makes_one_provider_call_and_reports_cached_free_result(
    monkeypatch: MonkeyPatch,
) -> None:
    client = _install(monkeypatch)

    first = pipeline.answer_question(QUESTION, user="alice")
    second = pipeline.answer_question(QUESTION, user="alice")

    assert client.chat.completions.create.call_count == 1
    assert not first.cached
    assert first.total_tokens == 120
    assert second.cached
    assert second.cost_usd == 0.0
    assert second.total_tokens == 0
    assert (second.answer, second.citations, second.retrieved_chunks, second.abstained) == (
        first.answer,
        first.citations,
        first.retrieved_chunks,
        first.abstained,
    )
    assert "Cached (no provider call)" in pipeline.format_metrics(second)
    assert "Cached" not in pipeline.format_metrics(first)


def test_model_abstention_is_cached_and_revalidated(monkeypatch: MonkeyPatch) -> None:
    client = _install(monkeypatch, _response(pipeline.ABSTENTION_TOKEN))

    first = pipeline.answer_question(QUESTION, user="alice")
    second = pipeline.answer_question(QUESTION, user="alice")

    assert client.chat.completions.create.call_count == 1
    assert first.abstained and second.abstained and second.cached
    assert second.answer == pipeline.ABSTENTION_MESSAGE


@pytest.mark.parametrize(
    "bad",
    [RuntimeError("provider down"), _response(None), _response("  "), _response(choices=False)],
)
def test_failed_or_empty_generations_are_not_cached(
    monkeypatch: MonkeyPatch, bad: Any
) -> None:
    client = _install(monkeypatch, bad, _response())

    with pytest.raises(RuntimeError):
        pipeline.answer_question(QUESTION, user="alice")
    assert _entries() == []
    result = pipeline.answer_question(QUESTION, user="alice")

    assert client.chat.completions.create.call_count == 2
    assert not result.cached
    assert len(_entries()) == 1


@pytest.mark.parametrize(
    "change",
    ["question", "text", "title", "prompt", "model", "endpoint"],
)
def test_changed_request_inputs_miss_the_cache(monkeypatch: MonkeyPatch, change: str) -> None:
    _install(monkeypatch)
    pipeline.answer_question(QUESTION, user="alice")

    question = QUESTION
    if change == "question":
        question = "What failed first?"
    elif change == "text":
        _install(monkeypatch, collection=_collection("A different chunk of evidence."))
    elif change == "title":
        renamed = _collection()
        renamed.query.return_value["metadatas"][0][0]["title"] = "Renamed"
        _install(monkeypatch, collection=renamed)
    elif change == "prompt":
        monkeypatch.setattr(pipeline, "SYSTEM_PROMPT", pipeline.SYSTEM_PROMPT + "More.")
    elif change == "model":
        monkeypatch.setenv("OPENAI_GENERATION_MODEL", "other-model")
    else:
        monkeypatch.setenv("OPENAI_BASE_URL", "https://other.example/v1")
    result = pipeline.answer_question(question, user="alice")

    assert not result.cached


def test_api_key_and_question_never_appear_in_cache_files(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret-sentinel")
    _install(monkeypatch)

    pipeline.answer_question("question-sentinel-text", user="alice")

    (entry,) = _entries()
    text = entry.read_text(encoding="utf-8")
    assert "sk-secret-sentinel" not in text
    assert "question-sentinel-text" not in text
    assert "alice" not in text
    assert entry.name == f"{entry.stem}.json" and len(entry.stem) == 64
    assert sorted(json.loads(text)) == ["answer", "created_at", "model", "usage", "version"]
    if os.name == "posix":
        assert stat.S_IMODE(entry.stat().st_mode) == 0o600
        assert list(answer_cache.CACHE_DIR.glob("*.tmp")) == []


def test_no_user_and_denial_make_no_lookup_and_no_provider_call(
    monkeypatch: MonkeyPatch, tmp_path: Path
) -> None:
    client = _install(monkeypatch)

    result = pipeline.answer_question(QUESTION, mode="vector")

    assert result.abstained and not result.cached
    client.chat.completions.create.assert_not_called()
    assert not answer_cache.CACHE_DIR.exists()
    operations = {record["operation"] for record in _records(tmp_path)}
    assert "pipeline.cache_lookup" not in operations


def test_cache_off_never_reads_or_writes(monkeypatch: MonkeyPatch, tmp_path: Path) -> None:
    client = _install(monkeypatch)
    monkeypatch.setenv("ANSWER_CACHE", " OFF ")

    results = [pipeline.answer_question(QUESTION, user="alice") for _ in range(2)]

    assert client.chat.completions.create.call_count == 2
    assert not any(result.cached for result in results)
    assert not answer_cache.CACHE_DIR.exists()
    skipped = {
        record["attributes"]["stage"]: record["attributes"]["reason"]
        for record in _records(tmp_path)
        if record["event"] == "operation.skipped"
    }
    assert skipped["pipeline.cache_lookup"] == "not_applicable"
    assert skipped["pipeline.cache_write"] == "not_applicable"


@pytest.mark.parametrize("value", ["0", "false", "off", "Off"])
def test_off_values_disable_and_others_enable(monkeypatch: MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("ANSWER_CACHE", value)
    assert not answer_cache.enabled()
    monkeypatch.setenv("ANSWER_CACHE", "on")
    assert answer_cache.enabled()


@pytest.mark.parametrize("damage", ["corrupt", "version", "unreadable"])
def test_unusable_entries_fall_back_to_generation_with_one_sanitized_warning(
    monkeypatch: MonkeyPatch, tmp_path: Path, damage: str
) -> None:
    client = _install(monkeypatch)
    pipeline.answer_question(QUESTION, user="alice")
    (entry,) = _entries()
    if damage == "corrupt":
        entry.write_text("{not json", encoding="utf-8")
    elif damage == "version":
        entry.write_text(json.dumps({"version": 99}), encoding="utf-8")
    else:
        entry.unlink()
        entry.mkdir()  # reading a directory raises OSError

    result = pipeline.answer_question(QUESTION, user="alice")

    assert client.chat.completions.create.call_count == 2
    assert not result.cached
    records = _records(tmp_path)
    warnings = [r for r in records if r["event"] == "operation.diagnostic"]
    assert {w["attributes"]["reason"] for w in warnings} >= {"cache_unavailable"}
    rendered = json.dumps(records)
    assert QUESTION not in rendered and ANSWER not in rendered
    assert str(answer_cache.CACHE_DIR) not in rendered


def test_corrupt_entry_is_replaced_by_the_next_successful_generation(
    monkeypatch: MonkeyPatch,
) -> None:
    client = _install(monkeypatch)
    pipeline.answer_question(QUESTION, user="alice")
    (entry,) = _entries()
    entry.write_text("garbage", encoding="utf-8")

    pipeline.answer_question(QUESTION, user="alice")
    third = pipeline.answer_question(QUESTION, user="alice")

    assert third.cached
    assert client.chat.completions.create.call_count == 2


def test_unwritable_cache_never_changes_the_answer(
    monkeypatch: MonkeyPatch, tmp_path: Path, capsys: CaptureFixture[str]
) -> None:
    client = _install(monkeypatch)
    blocker = tmp_path / "blocked"
    blocker.write_text("a file, not a directory", encoding="utf-8")
    monkeypatch.setattr(answer_cache, "CACHE_DIR", blocker / "cache")

    first = pipeline.answer_question(QUESTION, user="alice")
    second = pipeline.answer_question(QUESTION, user="alice")

    assert first.answer == second.answer == ANSWER
    assert client.chat.completions.create.call_count == 2
    reasons = [
        r["attributes"]["reason"]
        for r in _records(tmp_path)
        if r["event"] == "operation.diagnostic"
    ]
    assert reasons == ["cache_unavailable"] * 2  # one warning per question, not per stage
    assert "blocked" not in capsys.readouterr().err


def test_hit_telemetry_shows_skipped_generation_and_zero_cost(
    monkeypatch: MonkeyPatch, tmp_path: Path
) -> None:
    _install(monkeypatch)
    pipeline.answer_question(QUESTION, user="alice")
    pipeline.answer_question(QUESTION, user="alice")

    records = _records(tmp_path)
    roots = [
        r
        for r in records
        if r["event"] == "operation.finished" and r["operation"] == "pipeline.answer"
    ]
    assert [r["attributes"]["answer_cached"] for r in roots] == [False, True]
    assert roots[1]["attributes"]["answer_cost_usd"] == 0.0
    assert roots[1]["attributes"]["answer_tokens"] == 0
    second_trace = roots[1]["trace_id"]
    in_trace = [r for r in records if r["trace_id"] == second_trace]
    skips = {
        r["attributes"]["stage"]: r["attributes"]["reason"]
        for r in in_trace
        if r["event"] == "operation.skipped"
    }
    assert skips["pipeline.generation"] == "cache_hit"
    started = {r["operation"] for r in in_trace if r["event"] == "operation.started"}
    assert {"pipeline.cache_lookup", "pipeline.response_validation"} <= started
    assert "pipeline.generation" not in started
    first_started = {
        r["operation"]
        for r in records
        if r["event"] == "operation.started" and r["trace_id"] != second_trace
    }
    assert {"pipeline.cache_lookup", "pipeline.cache_write"} <= first_started
    rendered = json.dumps(records)
    assert QUESTION not in rendered and "alice" not in rendered
    assert ANSWER not in rendered
    assert not any(entry.stem in rendered for entry in _entries())


def test_use_cache_false_makes_no_reads_or_writes(monkeypatch: MonkeyPatch) -> None:
    client = _install(monkeypatch)

    first = pipeline.answer_question(QUESTION, user="alice", use_cache=False)
    second = pipeline.answer_question(QUESTION, user="alice", use_cache=False)

    assert client.chat.completions.create.call_count == 2
    assert not first.cached and not second.cached
    assert _entries() == []


def test_unexpected_write_error_never_changes_the_answer(monkeypatch: MonkeyPatch) -> None:
    _install(monkeypatch)
    monkeypatch.setattr(answer_cache, "store", Mock(side_effect=RuntimeError("boom")))

    result = pipeline.answer_question(QUESTION, user="alice")

    assert result.answer == ANSWER
