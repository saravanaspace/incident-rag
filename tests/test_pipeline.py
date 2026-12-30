import json
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import Any, cast
from types import SimpleNamespace
from unittest.mock import Mock

import httpx2
import incident_rag.cli as cli
import incident_rag.pipeline as pipeline
import incident_rag.telemetry as telemetry
import pytest
from chromadb.errors import NotFoundError
from incident_rag.corpus import CandidateDocument, ReuseTerms, SourceFormat, save_manifest
from openai import APIConnectionError, APITimeoutError, OpenAI, RateLimitError
from pytest import CaptureFixture, MonkeyPatch


def _client(
    answer: str = "The service recovered after a database failover [1].",
    usage: SimpleNamespace | None = None,
) -> Mock:
    client = Mock()
    client.chat.completions.create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=answer))], usage=usage
    )
    return client


def _collection() -> Mock:
    collection = Mock()
    collection.query.return_value = {
        "documents": [["The team failed over the database to restore service."]],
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


def _install_providers(monkeypatch: MonkeyPatch, client: Mock, collection: Mock) -> Mock:
    # Patch only the external provider and vector-store boundaries.
    embed = Mock(return_value=[[0.1, 0.2, 0.3]])
    monkeypatch.setattr(pipeline, "embed", embed)
    monkeypatch.setattr(pipeline, "OpenAI", Mock(return_value=client))
    monkeypatch.setattr(
        pipeline,
        "PersistentClient",
        Mock(return_value=SimpleNamespace(get_collection=Mock(return_value=collection))),
    )
    return embed


def _telemetry_records(tmp_path: Path) -> list[dict[str, Any]]:
    stream = next((tmp_path / "telemetry").glob("*.jsonl"))
    return [json.loads(line) for line in stream.read_text(encoding="utf-8").splitlines()]


def test_chunk_text_uses_fixed_size_and_overlap() -> None:
    text = "x" * 1_100

    chunks = pipeline.chunk_text(text)

    assert [len(chunk) for chunk in chunks] == [1_000, 300]
    assert chunks[0][-200:] == chunks[1][:200]
    assert "".join((chunks[0], chunks[1][200:])) == text


def test_answer_question_returns_citations_and_scored_retrieved_chunks(
    monkeypatch: MonkeyPatch,
) -> None:
    client = _client()
    collection = _collection()
    embed = _install_providers(monkeypatch, client, collection)

    result = pipeline.answer_question("How did the service recover?", user="alice")

    assert result.answer == "The service recovered after a database failover [1]."
    assert result.abstained is False
    assert result.citations == [
        pipeline.Citation(
            title="Database Outage",
            company="Example Co",
            source_url="https://example.com/postmortem",
            number=1,
        )
    ]
    assert result.retrieved_chunks == [
        pipeline.RetrievedChunk(
            text="The team failed over the database to restore service.",
            score=0.8,
            citation=result.citations[0],
        )
    ]
    assert collection.query.call_args.kwargs["n_results"] == pipeline.TOP_K
    embed.assert_called_once_with(["How did the service recover?"])
    assert pipeline.embedding_model() == "BAAI/bge-small-en-v1.5"
    assert client.chat.completions.create.call_args.kwargs["model"] == "openai/gpt-oss-120b"
    prompt = "\n".join(
        message["content"]
        for message in client.chat.completions.create.call_args.kwargs["messages"]
    )
    assert "only" in prompt.lower()
    assert "abstain" in prompt.lower()
    assert "The team failed over the database to restore service." in prompt


@pytest.mark.parametrize("level", ["DEBUG", "INFO", "WARNING", "ERROR"])
def test_answer_question_records_correlated_stages_without_payloads(
    monkeypatch: MonkeyPatch, tmp_path: Path, level: str
) -> None:
    monkeypatch.setenv("INCIDENT_RAG_LOG_LEVEL", level)
    usage = SimpleNamespace(
        prompt_tokens=2_000_000,
        completion_tokens=500_000,
        total_tokens=2_500_000,
    )
    _install_providers(monkeypatch, _client(usage=usage), _collection())

    result = pipeline.answer_question(
        "question-secret: how did the service recover?", mode="vector", user="alice"
    )

    assert not result.abstained
    records = _telemetry_records(tmp_path)
    rendered = json.dumps(records)
    assert "question-secret" not in rendered
    assert "alice" not in rendered
    assert "example.com/postmortem" not in rendered

    starts = [record for record in records if record["event"] == "operation.started"]
    finishes = [record for record in records if record["event"] == "operation.finished"]
    skipped = [record for record in records if record["event"] == "operation.skipped"]
    root = next(record for record in starts if record["operation"] == "pipeline.answer")
    root_finish = next(
        record for record in finishes if record["span_id"] == root["span_id"]
    )
    retrieval = next(record for record in starts if record["operation"] == "pipeline.retrieval")
    assert root["parent_span_id"] is None
    assert retrieval["parent_span_id"] == root["span_id"]
    assert {record["trace_id"] for record in starts} == {root["trace_id"]}
    assert {record["span_id"] for record in starts} == {
        record["span_id"] for record in finishes
    }
    assert root_finish["outcome"] == "success"
    assert root_finish["attributes"]["retrieval_mode"] == "vector"
    assert root_finish["attributes"]["answer_tokens"] == 2_500_000
    assert root_finish["attributes"]["answer_cost_usd"] == pytest.approx(0.6)
    assert {
        record["operation"]
        for record in starts
    } >= {
        "pipeline.access_validation",
        "pipeline.index_open",
        "pipeline.embedding",
        "pipeline.vector_retrieval",
        "pipeline.generation",
        "pipeline.response_validation",
    }
    assert {
        record["attributes"]["stage"]: record["attributes"]["reason"] for record in skipped
    } == {
        "pipeline.denial_classification": "not_applicable",
        "pipeline.keyword_search": "not_applicable",
        "pipeline.fusion": "not_applicable",
    }


def test_no_user_abstention_records_skips_without_opening_index_or_calling_providers(
    monkeypatch: MonkeyPatch, tmp_path: Path
) -> None:
    client = _client()
    collection = _collection()
    embedding = _install_providers(monkeypatch, client, collection)

    result = pipeline.answer_question("no-user question sentinel", mode="vector")

    assert result.abstained
    assert result.cost_usd == 0.0
    embedding.assert_not_called()
    pipeline.PersistentClient.assert_not_called()  # type: ignore[attr-defined]
    client.chat.completions.create.assert_not_called()
    records = _telemetry_records(tmp_path)
    rendered = json.dumps(records)
    assert "no-user question sentinel" not in rendered
    assert "operation.started" in rendered
    starts = [record for record in records if record["event"] == "operation.started"]
    finishes = [record for record in records if record["event"] == "operation.finished"]
    root = next(record for record in finishes if record["operation"] == "pipeline.answer")
    assert root["outcome"] == "abstained"
    assert root["attributes"]["answer_cost_usd"] == 0.0
    assert root["attributes"]["answer_tokens"] == 0
    assert "pipeline.index_open" not in {record["operation"] for record in starts}
    assert "pipeline.embedding" not in {record["operation"] for record in starts}
    assert "pipeline.generation" not in {record["operation"] for record in starts}
    assert {
        record["attributes"]["stage"]: record["attributes"]["reason"]
        for record in records
        if record["event"] == "operation.skipped"
    } == {
        "pipeline.index_open": "no_permitted_sources",
        "pipeline.embedding": "no_permitted_sources",
        "pipeline.vector_retrieval": "no_permitted_sources",
        "pipeline.denial_classification": "no_permitted_sources",
        "pipeline.keyword_search": "not_applicable",
        "pipeline.fusion": "not_applicable",
        "pipeline.generation": "no_retrieved_chunks",
        "pipeline.response_validation": "no_retrieved_chunks",
    }


def test_answer_question_reports_model_abstention(
    monkeypatch: MonkeyPatch, tmp_path: Path
) -> None:
    client = _client("INSUFFICIENT_EVIDENCE")
    collection = _collection()
    _install_providers(monkeypatch, client, collection)

    result = pipeline.answer_question("What color was the server room?", user="alice")

    assert result.abstained is True
    assert result.answer == pipeline.ABSTENTION_MESSAGE
    assert result.citations == []
    assert result.retrieved_chunks
    records = _telemetry_records(tmp_path)
    root = next(
        record
        for record in records
        if record["event"] == "operation.finished" and record["operation"] == "pipeline.answer"
    )
    validation = next(
        record
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] == "pipeline.response_validation"
    )
    generation = next(
        record
        for record in records
        if record["event"] == "operation.finished" and record["operation"] == "pipeline.generation"
    )
    assert root["outcome"] == validation["outcome"] == "abstained"
    assert generation["outcome"] == "success"
    assert root["attributes"]["answer_tokens"] is None
    assert root["attributes"]["answer_cost_usd"] is None
    assert generation["attributes"]["generation_tokens"] is None
    assert generation["attributes"]["cost_usd"] is None


def test_answer_question_uses_configured_models(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("EMBEDDING_MODEL", "embedding-test")
    monkeypatch.setenv("OPENAI_GENERATION_MODEL", "generation-test")
    client = _client()
    collection = _collection()
    _install_providers(monkeypatch, client, collection)

    pipeline.answer_question("How did the service recover?", user="alice")

    assert pipeline.embedding_model() == "embedding-test"
    assert client.chat.completions.create.call_args.kwargs["model"] == "generation-test"


def test_clients_are_reused_across_questions(monkeypatch: MonkeyPatch) -> None:
    _install_providers(monkeypatch, _client(), _collection())

    pipeline.answer_question("How did the service recover?", user="alice")
    pipeline.answer_question("What failed first?", user="alice")

    assert pipeline.OpenAI.call_count == 1  # type: ignore[attr-defined]
    assert pipeline.PersistentClient.call_count == 1  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    ("base_url", "expected_url"),
    [
        (None, "https://api.groq.com/openai/v1/chat/completions"),
        ("https://generation.example/v1", "https://generation.example/v1/chat/completions"),
    ],
)
def test_answer_question_uses_default_or_configured_generation_endpoint(
    monkeypatch: MonkeyPatch, base_url: str | None, expected_url: str
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    if base_url is None:
        monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    else:
        monkeypatch.setenv("OPENAI_BASE_URL", base_url)
    _install_providers(monkeypatch, _client(), _collection())
    transport = Mock(
        return_value=httpx2.Response(
            200, json={"choices": [{"message": {"content": "Failover restored service [1]."}}]}
        )
    )

    with httpx2.Client(transport=httpx2.MockTransport(transport)) as http_client:
        monkeypatch.setattr(pipeline, "OpenAI", partial(OpenAI, http_client=http_client))

        result = pipeline.answer_question("How did the service recover?", user="alice")

    assert result.answer == "Failover restored service [1]."
    transport.assert_called_once()
    assert str(transport.call_args.args[0].url) == expected_url


def test_answer_question_abstains_without_calling_generation_when_nothing_is_retrieved(
    monkeypatch: MonkeyPatch, tmp_path: Path
) -> None:
    client = _client()
    collection = _collection()
    collection.query.return_value = {
        "documents": [[]],
        "metadatas": [[]],
        "distances": [[]],
    }
    _install_providers(monkeypatch, client, collection)

    result = pipeline.answer_question("What color was the server room?", user="alice")

    assert result.abstained is True
    assert result.answer == pipeline.ABSTENTION_MESSAGE
    assert result.citations == []
    assert result.retrieved_chunks == []
    client.chat.completions.create.assert_not_called()
    records = _telemetry_records(tmp_path)
    root = next(
        record
        for record in records
        if record["event"] == "operation.finished" and record["operation"] == "pipeline.answer"
    )
    assert root["outcome"] == "abstained"
    assert {
        record["attributes"]["stage"]: record["attributes"]["reason"]
        for record in records
        if record["event"] == "operation.skipped"
    }["pipeline.generation"] == "no_retrieved_chunks"
    assert "pipeline.generation" not in {
        record["operation"]
        for record in records
        if record["event"] == "operation.started"
    }


def test_answer_question_abstains_when_answer_cites_no_retrieved_source(
    monkeypatch: MonkeyPatch,
) -> None:
    client = _client("The service recovered after a database failover.")
    _install_providers(monkeypatch, client, _collection())

    result = pipeline.answer_question("How did the service recover?", user="alice")

    assert result.abstained is True
    assert result.citations == []
    assert result.retrieved_chunks


def test_abstention_token_with_extra_text_or_citation_still_abstains(
    monkeypatch: MonkeyPatch,
) -> None:
    client = _client("INSUFFICIENT_EVIDENCE [1]")
    _install_providers(monkeypatch, client, _collection())

    result = pipeline.answer_question("What color was the server room?", user="alice")

    assert result.abstained is True
    assert result.citations == []


def _two_source_collection() -> Mock:
    collection = _collection()
    collection.query.return_value = {
        "documents": [["First excerpt.", "Second excerpt.", "Third excerpt."]],
        "metadatas": [
            [
                {"title": "A", "company": "Co A", "source_url": "https://a.example"},
                {"title": "B", "company": "Co B", "source_url": "https://b.example"},
                {"title": "A", "company": "Co A", "source_url": "https://a.example"},
            ]
        ],
        "distances": [[0.1, 0.2, 0.3]],
    }
    return collection


@pytest.mark.parametrize(
    ("answer", "numbers"),
    [("Both fit [1][2].", [1, 2]), ("Both fit [1, 2].", [1, 2]), ("Both fit [1-2].", [1, 2]),
     ("Only B fits [2].", [2]), ("Fits 【1†L1-L4】.", [1]),
     ("Both fit 【1†L1-L4】【2†L3】.", [1, 2])],
)
def test_citations_are_numbered_by_source_and_parse_grouped_references(
    monkeypatch: MonkeyPatch, answer: str, numbers: list[int]
) -> None:
    client = _client(answer)
    _install_providers(monkeypatch, client, _two_source_collection())

    result = pipeline.answer_question("Which incidents match?", user="alice")

    assert [citation.number for citation in result.citations] == numbers
    prompt = client.chat.completions.create.call_args.kwargs["messages"][1]["content"]
    assert "[1] A — Co A (https://a.example)\nFirst excerpt." in prompt
    assert "[2] B — Co B (https://b.example)\nSecond excerpt." in prompt
    assert "[1] A — Co A (https://a.example)\nThird excerpt." in prompt


def test_missing_index_fails_before_calling_providers(
    monkeypatch: MonkeyPatch, tmp_path: Path
) -> None:
    client = _client()
    embed = Mock()
    monkeypatch.setattr(pipeline, "embed", embed)
    monkeypatch.setattr(pipeline, "OpenAI", Mock(return_value=client))
    monkeypatch.setattr(
        pipeline,
        "PersistentClient",
        Mock(return_value=SimpleNamespace(get_collection=Mock(side_effect=NotFoundError("x")))),
    )

    with pytest.raises(pipeline.IndexNotReadyError, match="make ingest"):
        pipeline.answer_question("Anything?", user="alice")

    embed.assert_not_called()
    records = _telemetry_records(tmp_path)
    failed_index = next(
        record
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] == "pipeline.index_open"
    )
    assert failed_index["outcome"] == "error"
    assert failed_index["attributes"]["error_type"] == "IndexNotReadyError"
    assert "Anything?" not in json.dumps(records)


def test_empty_index_fails_before_calling_providers(
    monkeypatch: MonkeyPatch, tmp_path: Path
) -> None:
    client = _client()
    collection = _collection()
    collection.count.return_value = 0
    embed = _install_providers(monkeypatch, client, collection)

    with pytest.raises(pipeline.IndexNotReadyError, match="empty"):
        pipeline.answer_question("Anything?", user="alice")

    embed.assert_not_called()
    records = _telemetry_records(tmp_path)
    failed_index = next(
        record
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] == "pipeline.index_open"
    )
    assert failed_index["outcome"] == "error"
    assert failed_index["attributes"]["error_type"] == "IndexNotReadyError"


def test_index_built_with_another_embedding_model_is_rejected(
    monkeypatch: MonkeyPatch, tmp_path: Path
) -> None:
    client = _client()
    collection = _collection()
    collection.metadata = {pipeline.EMBEDDING_MODEL_KEY: "some-other-model"}
    embed = _install_providers(monkeypatch, client, collection)

    with pytest.raises(pipeline.IndexNotReadyError, match="some-other-model"):
        pipeline.answer_question("Anything?", user="alice")

    embed.assert_not_called()
    records = _telemetry_records(tmp_path)
    failed_index = next(
        record
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] == "pipeline.index_open"
    )
    assert failed_index["outcome"] == "error"
    assert failed_index["attributes"]["error_type"] == "IndexNotReadyError"
    assert "some-other-model" not in json.dumps(records)


@pytest.mark.parametrize("failure", ["no_choices", "null_content", "empty_content"])
def test_malformed_provider_responses_fail_in_response_validation(
    monkeypatch: MonkeyPatch, tmp_path: Path, failure: str
) -> None:
    client = _client()
    content = None if failure == "null_content" else ""
    choices = [] if failure == "no_choices" else [
        SimpleNamespace(message=SimpleNamespace(content=content))
    ]
    client.chat.completions.create.return_value = SimpleNamespace(choices=choices, usage=None)
    _install_providers(monkeypatch, client, _collection())

    with pytest.raises(RuntimeError):
        pipeline.answer_question("malformed-response question", user="alice")

    records = _telemetry_records(tmp_path)
    validation = next(
        record
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] == "pipeline.response_validation"
    )
    generation = next(
        record
        for record in records
        if record["event"] == "operation.finished" and record["operation"] == "pipeline.generation"
    )
    root = next(
        record
        for record in records
        if record["event"] == "operation.finished" and record["operation"] == "pipeline.answer"
    )
    assert validation["outcome"] == "error"
    assert validation["attributes"]["error_type"] == "RuntimeError"
    assert generation["outcome"] == "success"
    assert root["outcome"] == "error"
    errors = [
        record
        for record in records
        if record["event"] == "operation.finished"
        and "error_type" in record.get("attributes", {})
    ]
    assert len(errors) == 1
    assert errors[0]["operation"] == "pipeline.response_validation"
    assert "malformed-response question" not in json.dumps(records)
    assert client.chat.completions.create.call_count == 1


def _provider_failure_cases() -> list[tuple[BaseException, str, int | None]]:
    request = httpx2.Request("POST", "https://provider.example/v1/chat/completions")
    response = httpx2.Response(
        429,
        request=request,
        json={"error": "private provider body sentinel"},
    )
    return [
        (
            RateLimitError(
                "private rate-limit body sentinel",
                response=response,
                body={"secret": "private provider secret sentinel"},
            ),
            "provider_rate_limit",
            429,
        ),
        (APITimeoutError(request=request), "provider_timeout", None),
        (APIConnectionError(request=request), "provider_connection", None),
    ]


class _UnexpectedProviderError(RuntimeError):
    pass


@pytest.mark.parametrize(
    ("error", "error_code", "http_status"), _provider_failure_cases()
)
def test_provider_failures_are_safe_and_recorded_once_at_generation_stage(
    monkeypatch: MonkeyPatch,
    tmp_path: Path,
    error: BaseException,
    error_code: str,
    http_status: int | None,
) -> None:
    error.__cause__ = RuntimeError("private chained provider sentinel")
    client = _client()
    client.chat.completions.create.side_effect = error
    _install_providers(monkeypatch, client, _collection())

    with pytest.raises(type(error)):
        pipeline.answer_question("provider-failure question sentinel", user="alice")

    records = _telemetry_records(tmp_path)
    rendered = json.dumps(records)
    for sentinel in (
        "provider-failure question sentinel",
        "private rate-limit body sentinel",
        "private provider body sentinel",
        "private provider secret sentinel",
        "private chained provider sentinel",
    ):
        assert sentinel not in rendered
    errors = [
        record
        for record in records
        if record["event"] == "operation.finished"
        and "error_type" in record.get("attributes", {})
    ]
    assert len(errors) == 1
    assert errors[0]["operation"] == "pipeline.generation"
    assert errors[0]["attributes"]["error_code"] == error_code
    assert errors[0]["attributes"].get("http_status") == http_status
    client.chat.completions.create.assert_called_once()


def test_debug_provider_failure_contains_only_allowlisted_application_frames(
    monkeypatch: MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("INCIDENT_RAG_LOG_LEVEL", "DEBUG")
    failure = _UnexpectedProviderError("private debug provider sentinel")
    failure.__cause__ = ValueError("private debug chain sentinel")
    client = _client()
    client.chat.completions.create.side_effect = failure
    _install_providers(monkeypatch, client, _collection())

    with pytest.raises(_UnexpectedProviderError):
        pipeline.answer_question("private debug question sentinel", user="alice")

    records = _telemetry_records(tmp_path)
    rendered = json.dumps(records)
    for sentinel in (
        "private debug provider sentinel",
        "private debug chain sentinel",
        "private debug question sentinel",
        str(tmp_path),
        "alice",
    ):
        assert sentinel not in rendered
    error = next(
        record
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] == "pipeline.generation"
    )
    assert error["attributes"]["error_code"] == "unexpected_error"
    assert error["attributes"]["error_type"] == "unexpected_error"
    frames = error["attributes"]["diagnostic_frames"]
    assert frames
    assert all(
        set(frame) == {"module", "function", "line"}
        and frame["module"].startswith("incident_rag.")
        for frame in frames
    )


def test_cli_ancestors_keep_failure_outcome_without_copying_stage_error_details(
    monkeypatch: MonkeyPatch, tmp_path: Path, capsys: CaptureFixture[str]
) -> None:
    failure = RuntimeError("private provider failure sentinel")
    failure.__cause__ = ValueError("private chained failure sentinel")
    client = _client()
    client.chat.completions.create.side_effect = failure
    _install_providers(monkeypatch, client, _collection())

    assert cli.main(["private question sentinel", "--user", "alice"]) == 1

    captured = capsys.readouterr()
    assert captured.err.count("Trace ID: ") == 1
    assert "error: private provider failure sentinel" in captured.err
    records = _telemetry_records(tmp_path)
    rendered = json.dumps(records)
    for sentinel in (
        "private provider failure sentinel",
        "private chained failure sentinel",
        "private question sentinel",
        "alice",
    ):
        assert sentinel not in rendered
    errors = [
        record
        for record in records
        if record["event"] == "operation.finished"
        and "error_type" in record.get("attributes", {})
    ]
    assert len(errors) == 1
    assert errors[0]["operation"] == "pipeline.generation"
    assert {
        record["operation"]: record["outcome"]
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] in {"cli.question", "pipeline.answer"}
    } == {"cli.question": "error", "pipeline.answer": "error"}


def test_concurrent_questions_have_independent_correlated_traces(
    monkeypatch: MonkeyPatch, tmp_path: Path
) -> None:
    client = _client()
    collection = _collection()
    barrier = threading.Barrier(2)

    def synchronized_embed(_texts: list[str]) -> list[list[float]]:
        barrier.wait(timeout=10)
        return [[0.1, 0.2, 0.3]]

    _install_providers(monkeypatch, client, collection)
    monkeypatch.setattr(pipeline, "embed", Mock(side_effect=synchronized_embed))

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                lambda question: pipeline.answer_question(question, mode="vector", user="alice"),
                ("question-secret-one", "question-secret-two"),
            )
        )

    assert all(not result.abstained for result in results)
    records = _telemetry_records(tmp_path)
    starts = [record for record in records if record["event"] == "operation.started"]
    finishes = [record for record in records if record["event"] == "operation.finished"]
    roots = [
        record
        for record in starts
        if record["operation"] == "pipeline.answer" and record["parent_span_id"] is None
    ]
    assert len(roots) == 2
    assert len({record["trace_id"] for record in roots}) == 2
    assert {record["span_id"] for record in starts} == {
        record["span_id"] for record in finishes
    }
    spans = {record["span_id"]: record for record in starts}
    for record in starts:
        if record["parent_span_id"] is not None:
            parent = spans[record["parent_span_id"]]
            assert record["trace_id"] == parent["trace_id"]
    rendered = json.dumps(records)
    assert "question-secret-one" not in rendered
    assert "question-secret-two" not in rendered


def test_nested_pipeline_restores_parent_context_after_cancellation(
    monkeypatch: MonkeyPatch, tmp_path: Path
) -> None:
    client = _client()
    client.chat.completions.create.side_effect = KeyboardInterrupt
    _install_providers(monkeypatch, client, _collection())

    with telemetry.operation("test.question_batch") as batch:
        with pytest.raises(KeyboardInterrupt):
            pipeline.answer_question("cancellation question sentinel", user="alice")
        with telemetry.operation("test.next_question") as next_question:
            pass

    records = _telemetry_records(tmp_path)
    starts = [record for record in records if record["event"] == "operation.started"]
    finishes = [record for record in records if record["event"] == "operation.finished"]
    batch_start = next(record for record in starts if record["operation"] == "test.question_batch")
    answer_start = next(record for record in starts if record["operation"] == "pipeline.answer")
    next_start = next(record for record in starts if record["operation"] == "test.next_question")
    generation_finish = next(
        record
        for record in finishes
        if record["operation"] == "pipeline.generation"
    )
    answer_finish = next(
        record
        for record in finishes
        if record["span_id"] == answer_start["span_id"]
    )
    assert batch.parent_span_id is None
    assert next_question.parent_span_id == batch.span_id
    assert answer_start["parent_span_id"] == batch_start["span_id"]
    assert next_start["parent_span_id"] == batch_start["span_id"]
    assert generation_finish["outcome"] == answer_finish["outcome"] == "cancelled"
    assert "cancellation question sentinel" not in json.dumps(records)


def _usage(prompt: int = 2_000_000, completion: int = 500_000) -> SimpleNamespace:
    return SimpleNamespace(prompt_tokens=prompt, completion_tokens=completion)


@pytest.fixture(autouse=True)
def _clean_price_env(monkeypatch: MonkeyPatch) -> None:
    for name in (
        "OPENAI_GENERATION_MODEL",
        "OPENAI_INPUT_PRICE_PER_M",
        "OPENAI_OUTPUT_PRICE_PER_M",
    ):
        monkeypatch.delenv(name, raising=False)
    # These tests drive a mocked vector collection; the default-mode test unsets this itself.
    monkeypatch.setenv("RETRIEVAL_MODE", "vector")


@pytest.fixture(autouse=True)
def _authorized_manifest(monkeypatch: MonkeyPatch, tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.json"
    urls = [
        "https://example.com/postmortem", "https://a.example", "https://b.example",
        *[f"https://{name}.example/pm" for name in ("a", "b", "c", "d", "e", "k", "replacement")],
        "https://example.com/0", "https://example.com/1",
    ]
    save_manifest([
        CandidateDocument(
            title=url, company="Example", source_url=url, reuse_terms=ReuseTerms(),
            format=SourceFormat.MARKDOWN, language="en",
            retrieved_at="2026-01-01T00:00:00+00:00", content_sha256="a" * 64,
            allowed_users=("alice",),
        )
        for url in urls
    ], manifest)
    monkeypatch.setattr(pipeline, "MANIFEST_PATH", manifest)


def test_cost_is_computed_from_reported_usage_and_configured_prices(
    monkeypatch: MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_INPUT_PRICE_PER_M", "2")
    monkeypatch.setenv("OPENAI_OUTPUT_PRICE_PER_M", "10")
    _install_providers(monkeypatch, _client(usage=_usage()), _collection())

    result = pipeline.answer_question("How did the service recover?", user="alice")

    assert result.cost_usd == pytest.approx(9.0)  # 2M * $2/M + 0.5M * $10/M


def test_default_prices_apply_to_the_default_generation_model(
    monkeypatch: MonkeyPatch,
) -> None:
    _install_providers(monkeypatch, _client(usage=_usage()), _collection())

    result = pipeline.answer_question("How did the service recover?", user="alice")

    assert result.cost_usd == pytest.approx(0.60)  # 2M * $0.15/M + 0.5M * $0.60/M


def test_cost_is_unavailable_when_usage_is_missing(monkeypatch: MonkeyPatch) -> None:
    _install_providers(monkeypatch, _client(usage=None), _collection())

    assert pipeline.answer_question("How did the service recover?", user="alice").cost_usd is None


def test_cost_is_unavailable_for_a_custom_model_without_configured_prices(
    monkeypatch: MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_GENERATION_MODEL", "other/model")
    _install_providers(monkeypatch, _client(usage=_usage()), _collection())

    assert pipeline.answer_question("How did the service recover?", user="alice").cost_usd is None


def test_invalid_price_makes_cost_unavailable(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_INPUT_PRICE_PER_M", "free")
    _install_providers(monkeypatch, _client(usage=_usage()), _collection())

    assert pipeline.answer_question("How did the service recover?", user="alice").cost_usd is None


def test_latency_reports_retrieval_and_generation_separately(
    monkeypatch: MonkeyPatch,
) -> None:
    clock = iter([10.0, 10.5, 12.0])  # start, retrieval done, generation done
    monkeypatch.setattr("time.perf_counter", lambda: next(clock))
    _install_providers(monkeypatch, _client(usage=_usage()), _collection())

    result = pipeline.answer_question("How did the service recover?", user="alice")

    assert result.retrieval_seconds == pytest.approx(0.5)
    assert result.generation_seconds == pytest.approx(1.5)
    assert result.latency_seconds == pytest.approx(2.0)


def test_abstention_without_generation_has_zero_cost_and_cautious_wording(
    monkeypatch: MonkeyPatch,
) -> None:
    collection = _collection()
    collection.query.return_value = {"documents": [[]], "metadatas": [[]], "distances": [[]]}
    _install_providers(monkeypatch, _client(), collection)

    result = pipeline.answer_question("What color was the server room?", user="alice")

    assert result.cost_usd == 0.0
    assert result.generation_seconds == 0.0
    assert "I couldn't find this in the corpus" in result.answer
    assert "retrieved postmortems do not support an answer" in result.answer


def _retrying_answer(
    monkeypatch: MonkeyPatch, responses: list[httpx2.Response], retries: str | None
) -> Mock:
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    if retries is None:
        monkeypatch.delenv("OPENAI_MAX_RETRIES", raising=False)
    else:
        monkeypatch.setenv("OPENAI_MAX_RETRIES", retries)
    _install_providers(monkeypatch, _client(), _collection())
    transport = Mock(side_effect=responses)
    http_client = httpx2.Client(transport=httpx2.MockTransport(transport))
    monkeypatch.setattr(pipeline, "OpenAI", partial(OpenAI, http_client=http_client))
    return transport


def _throttled() -> httpx2.Response:
    return httpx2.Response(429, headers={"retry-after": "0"}, json={"error": {"message": "slow"}})


def test_generation_retries_429_then_succeeds(monkeypatch: MonkeyPatch) -> None:
    ok = httpx2.Response(
        200, json={"choices": [{"message": {"content": "Failover restored service [1]."}}]}
    )
    transport = _retrying_answer(monkeypatch, [_throttled()] * 3 + [ok], None)

    result = pipeline.answer_question("How did the service recover?", user="alice")

    assert not result.abstained
    assert transport.call_count == 4


def test_generation_gives_up_after_the_configured_retries(monkeypatch: MonkeyPatch) -> None:
    transport = _retrying_answer(monkeypatch, [_throttled()] * 10, "1")

    with pytest.raises(Exception, match="429|Rate|slow"):
        pipeline.answer_question("How did the service recover?", user="alice")

    assert transport.call_count == 2  # first attempt plus one retry


# --- hybrid retrieval ------------------------------------------------------

_HYBRID_VECTORS = {
    "unseen words": [1.0, 0.0],
    "zx9 timeout": [1.0, 0.0],
}


def _hybrid_index(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setattr(pipeline, "VECTOR_STORE_DIR", tmp_path / "chroma")
    monkeypatch.setattr(pipeline, "_BM25_CACHE", {})
    monkeypatch.setattr(pipeline, "embed", lambda texts: [_HYBRID_VECTORS[t] for t in texts])
    collection = pipeline.open_collection(create=True)
    rows = [  # six distinct sources so the vector top five cannot reach the last one
        ("a", "database failover notes", [1.0, 0.0]),
        ("b", "network failover notes", [0.99, 0.1]),
        ("c", "storage failover notes", [0.98, 0.2]),
        ("d", "cache failover notes", [0.97, 0.3]),
        ("e", "queue failover notes", [0.96, 0.4]),
        ("k", "error code ZX9 means the upstream timeout fired", [0.0, 1.0]),
    ]
    for name, text, vector in rows:
        collection.add(
            ids=[name],
            documents=[text],
            embeddings=cast(Any, [vector]),
            metadatas=[
                {"title": name, "company": name, "source_url": f"https://{name}.example/pm"}
            ],
        )


def test_hybrid_finds_an_exact_keyword_the_vector_ranking_misses(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    _hybrid_index(tmp_path, monkeypatch)

    vector = pipeline.retrieve("zx9 timeout", "vector", user="alice")
    hybrid = pipeline.retrieve("zx9 timeout", "hybrid", user="alice")

    assert len(vector) == len(hybrid) == pipeline.TOP_K
    assert "https://k.example/pm" not in [c.citation.source_url for c in vector]
    assert "https://k.example/pm" in [c.citation.source_url for c in hybrid]
    records = _telemetry_records(tmp_path)
    roots = [
        record
        for record in records
        if record["event"] == "operation.started"
        and record["operation"] == "pipeline.retrieval"
        and record["parent_span_id"] is None
    ]
    assert len(roots) == 2
    vector_trace, hybrid_trace = (record["trace_id"] for record in roots)
    assert vector_trace != hybrid_trace
    hybrid_stages = {
        record["operation"]
        for record in records
        if record["event"] == "operation.started" and record["trace_id"] == hybrid_trace
    }
    assert {"pipeline.keyword_search", "pipeline.fusion"} <= hybrid_stages
    vector_skips = {
        record["attributes"]["stage"]: record["attributes"]["reason"]
        for record in records
        if record["event"] == "operation.skipped" and record["trace_id"] == vector_trace
    }
    assert vector_skips["pipeline.keyword_search"] == "not_applicable"
    assert vector_skips["pipeline.fusion"] == "not_applicable"
    assert "zx9 timeout" not in json.dumps(records)


def test_hybrid_finds_a_source_by_company_metadata(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    monkeypatch.setattr(pipeline, "VECTOR_STORE_DIR", tmp_path / "chroma")
    monkeypatch.setattr(pipeline, "_BM25_CACHE", {})
    monkeypatch.setattr(pipeline, "CANDIDATE_POOL", 6)
    monkeypatch.setattr(pipeline, "embed", lambda texts: [[1.0, 0.0] for _ in texts])
    collection = pipeline.open_collection(create=True)
    documents = [
        ("a", "Which postmortem mentions about this service?", [1.0, 0.0]),
        ("b", "Which postmortem mentions about this service?", [1.0, 0.0]),
        ("c", "Which postmortem mentions about this service?", [1.0, 0.0]),
        ("d", "Which postmortem mentions about this service?", [1.0, 0.0]),
        ("e", "Which postmortem mentions about this service?", [1.0, 0.0]),
        ("k", "operational incident " * 500, [0.0, 1.0]),
    ]
    collection.add(
        ids=[name for name, _, _ in documents],
        documents=[text for _, text, _ in documents],
        embeddings=cast(Any, [vector for _, _, vector in documents]),
        metadatas=[
            {
                "title": "Bulletin" if name == "k" else f"Incident {name}",
                "company": "Zerodha" if name == "k" else f"Company {name}",
                "source_url": f"https://{name}.example/pm",
            }
            for name, _, _ in documents
        ],
    )

    question = "which postmortem mentions about zerodha"
    vector = pipeline.retrieve(question, "vector", user="alice")
    hybrid = pipeline.retrieve(question, "hybrid", user="alice")

    source_url = "https://k.example/pm"
    assert source_url not in [chunk.citation.source_url for chunk in vector]
    assert source_url in [chunk.citation.source_url for chunk in hybrid]
    matched = next(chunk for chunk in hybrid if chunk.citation.source_url == source_url)
    assert matched.citation.company == "Zerodha"


@pytest.mark.parametrize("replace_id", [False, True])
def test_hybrid_refreshes_changed_chunks_without_a_count_change(
    tmp_path: Path, monkeypatch: MonkeyPatch, replace_id: bool
) -> None:
    _hybrid_index(tmp_path, monkeypatch)
    assert pipeline.retrieve("zx9 timeout", "hybrid", user="alice")[0].citation.title == "k"
    collection = pipeline.open_collection()
    if replace_id:
        collection.delete(ids=["k"])
    collection.upsert(
        ids=["new" if replace_id else "k"],
        documents=["restarting the replacement service restores operation"],
        embeddings=cast(Any, [[0.0, 1.0]]),
        metadatas=[{
            "title": "replacement",
            "company": "replacement",
            "source_url": "https://replacement.example/pm",
        }],
    )

    chunks = pipeline.retrieve("zx9 timeout", "hybrid", user="alice")

    vector = pipeline.retrieve("zx9 timeout", "vector", user="alice")
    assert [c.citation for c in chunks] == [c.citation for c in vector]
    assert all(c.citation.source_url != "https://k.example/pm" for c in chunks)


def test_hybrid_ranking_is_repeatable_across_hash_seeds(tmp_path: Path) -> None:
    script = """
import json
import os
from pathlib import Path
from unittest.mock import patch
import incident_rag.pipeline as pipeline

def main():
    pipeline.VECTOR_STORE_DIR = Path(os.environ["TEST_CHROMA_DIR"])
    pipeline.MANIFEST_PATH = Path(os.environ["TEST_MANIFEST_PATH"])
    pipeline.embed = lambda texts: [[1.0, 0.0] for text in texts]
    collection = pipeline.open_collection(create=True)
    counts = [(1, 1, 2), (2, 1, 1)]
    for i, frequencies in enumerate(counts):
        text = " ".join(word for word, count in zip(("alpha", "beta", "gamma"), frequencies)
                        for _ in range(count))
        collection.add(
            ids=[str(i)], documents=[text], embeddings=[[1.0, 0.0]],
            metadatas=[{"title": str(i), "company": "example",
                        "source_url": f"https://example.com/{i}"}],
        )
    # Hold vector retrieval fixed so only keyword ordering can change.
    with patch.object(type(collection), "query", return_value={
        "ids": [[]], "documents": [[]], "metadatas": [[]], "distances": [[]],
    }):
        chunks = pipeline.retrieve("alpha beta gamma", "hybrid", user="alice")
    print(json.dumps([(c.citation.source_url, c.score) for c in chunks]))

main()
"""
    outputs = [
        subprocess.run(
            [sys.executable, "-c", script],
            env={
                **os.environ, "PYTHONHASHSEED": seed,
                "TEST_CHROMA_DIR": str(tmp_path / f"chroma-{seed}"),
                "TEST_MANIFEST_PATH": str(tmp_path / "manifest.json"),
            },
            capture_output=True, text=True, check=True,
        ).stdout
        for seed in ("1", "2", "3", "11")
    ]
    assert all(output == outputs[0] for output in outputs)


def test_hybrid_scores_are_fused_rank_scores_and_numbering_follows_retrieval_order(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    _hybrid_index(tmp_path, monkeypatch)

    chunks = pipeline.retrieve("zx9 timeout", "hybrid", user="alice")

    # a: vector rank 1 only; k: vector rank 6 and BM25 rank 1.
    expected = {"a": 1 / 61, "k": 1 / 66 + 1 / 61}
    scores = {c.citation.title: c.score for c in chunks}
    assert scores["a"] == pytest.approx(expected["a"])
    assert scores["k"] == pytest.approx(expected["k"])
    assert [c.score for c in chunks] == sorted((c.score for c in chunks), reverse=True)
    assert [c.citation.number for c in chunks] == [1, 2, 3, 4, 5]
    assert chunks[0].citation.title == "k"


def test_hybrid_without_a_keyword_match_keeps_the_vector_order(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    _hybrid_index(tmp_path, monkeypatch)

    hybrid = pipeline.retrieve("unseen words", "hybrid", user="alice")
    vector = pipeline.retrieve("unseen words", "vector", user="alice")

    assert [c.citation.title for c in hybrid] == [c.citation.title for c in vector]
    assert hybrid[0].score == pytest.approx(1 / 61)


def test_answer_question_passes_the_mode_to_retrieval_and_marks_the_result(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    _hybrid_index(tmp_path, monkeypatch)
    monkeypatch.setattr(pipeline, "OpenAI", Mock(return_value=_client("Found [1].")))

    result = pipeline.answer_question("zx9 timeout", mode="hybrid", user="alice")

    assert result.retrieval_mode == "hybrid"
    assert result.citations[0].title == "k"


def test_unknown_mode_is_rejected_and_the_default_comes_from_the_environment(
    monkeypatch: MonkeyPatch,
) -> None:
    with pytest.raises(ValueError, match="retrieval mode"):
        pipeline.retrieve("q", "bm25")
    monkeypatch.delenv("RETRIEVAL_MODE", raising=False)
    assert pipeline.retrieval_mode() == "hybrid"
    monkeypatch.setenv("RETRIEVAL_MODE", "vector")
    assert pipeline.retrieval_mode() == "vector"
    monkeypatch.setenv("RETRIEVAL_MODE", "nope")
    with pytest.raises(ValueError, match="RETRIEVAL_MODE"):
        pipeline.retrieval_mode()
