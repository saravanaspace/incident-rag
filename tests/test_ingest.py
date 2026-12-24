import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import incident_rag.ingest as ingest
import incident_rag.pipeline as pipeline
import pytest
from chromadb import Collection
from incident_rag import paths
from incident_rag.corpus import (
    CandidateDocument, ReuseTerms, SourceFormat, content_hash, save_manifest,
)
from incident_rag.discover import html_to_markdown

TEXT = "Database failover restored service. " * 60  # Several overlapping chunks.


def _document(name: str = "a", text: str = TEXT, **changes: object) -> CandidateDocument:
    document = CandidateDocument(
        title=f"Outage {name}",
        company=f"Co {name}",
        source_url=f"https://{name}.example/postmortem",
        reuse_terms=ReuseTerms(),
        format=SourceFormat.HTML,
        language="en",
        retrieved_at="2026-01-01T00:00:00+00:00",
        content_sha256=content_hash(text),
        discovery_url="https://github.com/danluu/post-mortems",
    )
    return replace(document, **changes)  # type: ignore[arg-type]


@pytest.fixture(autouse=True)
def embed(monkeypatch: pytest.MonkeyPatch) -> Mock:
    mock = Mock(side_effect=lambda texts: [[1.0, 0.0] for _ in texts])
    monkeypatch.setattr(pipeline, "embed", mock)
    return mock


def _client() -> Mock:
    return Mock()


@pytest.fixture
def collection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Collection:
    monkeypatch.setattr(pipeline, "VECTOR_STORE_DIR", tmp_path / "chroma")
    monkeypatch.setattr(paths, "SOURCE_CACHE_DIR", tmp_path / "cache")
    return pipeline.open_collection(create=True)


def _loader(texts: dict[str, str]) -> Callable[[CandidateDocument], str]:
    return lambda document: texts[document.source_url]


@pytest.mark.parametrize("level", ["INFO", "DEBUG"])
def test_rerunning_ingestion_does_not_duplicate_unchanged_documents(
    collection: Collection,
    embed: Mock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    level: str,
) -> None:
    monkeypatch.setenv("INCIDENT_RAG_LOG_LEVEL", level)
    documents = [_document("alpha-sentinel"), _document("beta-sentinel")]
    load = _loader({d.source_url: TEXT for d in documents})

    first = ingest.ingest(documents, collection=collection, load=load)
    count = collection.count()
    calls = embed.call_count
    second = ingest.ingest(documents, collection=collection, load=load)

    assert (first.added, first.unchanged) == (2, 0)
    assert (second.added, second.unchanged) == (0, 2)
    assert count == first.chunks_added > 2
    assert collection.count() == count
    assert embed.call_count == calls
    records = [
        json.loads(line)
        for path in (tmp_path / "telemetry").glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    roots = [
        record
        for record in records
        if record["event"] == "operation.started"
        and record["operation"] == "ingestion.run"
        and record["parent_span_id"] is None
    ]
    assert len(roots) == 2
    first_trace, second_trace = (root["trace_id"] for root in roots)
    first_finished = next(
        record
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] == "ingestion.run"
        and record["trace_id"] == first_trace
    )
    second_finished = next(
        record
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] == "ingestion.run"
        and record["trace_id"] == second_trace
    )
    assert first_finished["attributes"]["added_count"] == 2
    assert first_finished["attributes"]["unchanged_count"] == 0
    assert first_finished["attributes"]["added_chunk_count"] == first.chunks_added
    assert second_finished["attributes"]["added_count"] == 0
    assert second_finished["attributes"]["unchanged_count"] == 2
    assert second_finished["attributes"]["added_chunk_count"] == 0
    second_events = [record for record in records if record["trace_id"] == second_trace]
    assert any(
        record["event"] == "operation.skipped"
        and record["attributes"]["stage"] == "ingestion.embedding"
        and record["attributes"]["reason"] == "unchanged"
        for record in second_events
    )
    assert any(
        record["event"] == "operation.skipped"
        and record["attributes"]["stage"] == "ingestion.index_add"
        and record["attributes"]["reason"] == "unchanged"
        for record in second_events
    )
    rendered = json.dumps(records)
    assert "alpha-sentinel" not in rendered
    assert "beta-sentinel" not in rendered


def test_chunks_keep_source_metadata_without_null_values(collection: Collection) -> None:
    licensed = _document(
        "a",
        reuse_terms=ReuseTerms("Apache-2.0", "https://example.com/LICENSE", True),
        format=SourceFormat.MARKDOWN,
        fetch_url="https://raw.example/a.md",
    )
    unlicensed = _document("b")
    ingest.ingest(
        [licensed, unlicensed],
        collection=collection,
        load=_loader({licensed.source_url: TEXT, unlicensed.source_url: TEXT}),
    )

    stored = collection.get(include=["metadatas"])
    by_url = {m["source_url"]: m for m in stored["metadatas"] or []}
    assert by_url[licensed.source_url] == {
        "title": "Outage a",
        "company": "Co a",
        "source_url": licensed.source_url,
        "format": "markdown",
        "license": "Apache-2.0",
        "license_url": "https://example.com/LICENSE",
        "fetch_url": "https://raw.example/a.md",
        "discovery_url": "https://github.com/danluu/post-mortems",
        "content_sha256": content_hash(TEXT),
        "chunk_index": by_url[licensed.source_url]["chunk_index"],
    }
    assert "license" not in by_url[unlicensed.source_url]
    assert by_url[unlicensed.source_url]["discovery_url"] == "https://github.com/danluu/post-mortems"


def test_changed_text_replaces_chunks_and_removed_documents_are_deleted(
    collection: Collection, tmp_path: Path
) -> None:
    a, b = _document("a"), _document("b")
    ingest.ingest([a, b], collection=collection, load=_loader({a.source_url: TEXT, b.source_url: TEXT}))

    new_text = "A completely different postmortem. " * 40
    summary = ingest.ingest(
        [a], collection=collection, load=_loader({a.source_url: new_text})
    )

    assert (summary.added, summary.removed) == (1, 1)
    stored = collection.get(include=["documents", "metadatas"])
    assert {m["source_url"] for m in stored["metadatas"] or []} == {a.source_url}
    assert all("completely different" in d or "postmortem" in d for d in stored["documents"] or [])
    assert summary.drifted == (a.source_url,)
    records = [
        json.loads(line)
        for path in (tmp_path / "telemetry").glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    latest_trace = [
        record["trace_id"]
        for record in records
        if record["event"] == "operation.started"
        and record["operation"] == "ingestion.run"
    ][-1]
    latest_records = [record for record in records if record["trace_id"] == latest_trace]
    summary_record = next(
        record
        for record in latest_records
        if record["event"] == "operation.finished"
        and record["operation"] == "ingestion.run"
    )
    assert summary_record["attributes"]["added_count"] == 1
    assert summary_record["attributes"]["unchanged_count"] == 0
    assert summary_record["attributes"]["removed_count"] == 1
    assert summary_record["attributes"]["drifted_count"] == 1
    assert summary_record["attributes"]["added_chunk_count"] == summary.chunks_added
    assert sum(
        record["event"] == "operation.started"
        and record["operation"] == "ingestion.index_delete"
        for record in latest_records
    ) == 2
    assert any(
        record["event"] == "operation.started"
        and record["operation"] == "ingestion.index_add"
        for record in latest_records
    )
    rendered = json.dumps(latest_records)
    assert a.source_url not in rendered
    assert b.source_url not in rendered
    assert a.content_sha256 not in rendered


def test_embedding_failure_keeps_existing_chunks_and_marks_failed_stage(
    collection: Collection,
    embed: Mock,
    tmp_path: Path,
) -> None:
    document = _document("embedding-sentinel")
    ingest.ingest(
        [document], collection=collection, load=_loader({document.source_url: TEXT})
    )
    existing = collection.get(
        where={"source_url": document.source_url}, include=["documents"]
    )["documents"]
    embed.side_effect = RuntimeError("embedding-error-sentinel")

    with pytest.raises(RuntimeError, match="embedding-error-sentinel"):
        ingest.ingest(
            [document],
            collection=collection,
            load=_loader({document.source_url: "changed document content " * 100}),
        )

    assert collection.get(
        where={"source_url": document.source_url}, include=["documents"]
    )["documents"] == existing
    records = [
        json.loads(line)
        for path in (tmp_path / "telemetry").glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    failed_trace = [
        record["trace_id"]
        for record in records
        if record["event"] == "operation.started"
        and record["operation"] == "ingestion.run"
    ][-1]
    trace_records = [record for record in records if record["trace_id"] == failed_trace]
    embedding_error = next(
        record
        for record in trace_records
        if record["event"] == "operation.finished"
        and record["operation"] == "ingestion.embedding"
    )
    assert embedding_error["outcome"] == "error"
    assert not any(
        record["event"] == "operation.started"
        and record["operation"] == "ingestion.index_delete"
        for record in trace_records
    )
    rendered = json.dumps(trace_records)
    assert "embedding-error-sentinel" not in rendered
    assert "embedding-sentinel" not in rendered
    assert document.source_url not in rendered


def test_index_add_failure_is_attached_to_the_failed_write(
    collection: Collection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = _document("index-write-sentinel")
    monkeypatch.setattr(
        collection,
        "add",
        Mock(side_effect=RuntimeError("index-write-error-sentinel")),
    )

    with pytest.raises(RuntimeError, match="index-write-error-sentinel"):
        ingest.ingest(
            [document], collection=collection, load=_loader({document.source_url: TEXT})
        )

    records = [
        json.loads(line)
        for path in (tmp_path / "telemetry").glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    write_error = next(
        record
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] == "ingestion.index_add"
    )
    assert write_error["outcome"] == "error"
    rendered = json.dumps(records)
    assert "index-write-error-sentinel" not in rendered
    assert "index-write-sentinel" not in rendered
    assert document.source_url not in rendered


def test_load_text_converts_html_caches_and_uses_fetch_url(
    collection: Collection,
) -> None:
    document = _document("a", fetch_url="https://web.archive.org/web/1/https://a.example/postmortem")
    fetch = Mock(
        return_value=SimpleNamespace(
            text="<html><body><article><h1>T</h1><p>Body text</p></article></body></html>"
        )
    )

    first = ingest.load_text(document, fetch)
    second = ingest.load_text(document, fetch)

    assert "Body text" in first and "<p>" not in first
    assert second == first
    fetch.assert_called_once_with(document.fetch_url)
    assert ingest.cache_path(document).read_text(encoding="utf-8") == first


def test_load_text_keeps_markdown_sources_unconverted(collection: Collection) -> None:
    document = _document("a", format=SourceFormat.MARKDOWN)
    fetch = Mock(return_value=SimpleNamespace(text="# Title\r\n\r\n<b>kept</b>"))

    first = ingest.load_text(document, fetch)

    assert first == "# Title\r\n\r\n<b>kept</b>"
    assert ingest.load_text(document, fetch) == first  # Cached text keeps its hash.
    fetch.assert_called_once_with(document.source_url)


def test_ingestion_traces_cache_fetch_and_conversion_without_source_metadata(
    collection: Collection, tmp_path: Path
) -> None:
    html = f"<article><h1>Cache Title</h1><p>{TEXT}</p></article>"
    markdown = html_to_markdown(html)[1]
    document = _document("cache-sentinel", markdown)
    fetch = Mock(return_value=SimpleNamespace(text=html))
    load = lambda candidate: ingest.load_text(candidate, fetch)

    first = ingest.ingest([document], collection=collection, load=load)
    second = ingest.ingest([document], collection=collection, load=load)

    assert first.added == 1
    assert second.unchanged == 1
    fetch.assert_called_once_with(document.source_url)
    records = [
        json.loads(line)
        for path in (tmp_path / "telemetry").glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    operations = {
        record["operation"]
        for record in records
        if record["event"] == "operation.started"
    }
    assert {
        "ingestion.fetch",
        "ingestion.conversion",
        "ingestion.cache_write",
        "ingestion.cache_read",
    } <= operations
    assert any(
        record["event"] == "operation.skipped"
        and record["attributes"]["stage"] == "ingestion.cache_read"
        and record["attributes"]["reason"] == "cache_miss"
        for record in records
    )
    assert any(
        record["event"] == "operation.reused"
        and record["attributes"]["stage"] == "ingestion.cache_read"
        and record["attributes"]["reason"] == "cache_hit"
        for record in records
    )
    rendered = json.dumps(records)
    assert "cache-sentinel" not in rendered
    assert document.source_url not in rendered
    assert document.content_sha256 not in rendered
    assert "Cache Title" not in rendered
    assert TEXT not in rendered


@pytest.mark.parametrize("level", ["INFO", "DEBUG"])
def test_fetch_failure_is_attached_to_the_fetch_stage_without_payloads(
    collection: Collection,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    level: str,
) -> None:
    monkeypatch.setenv("INCIDENT_RAG_LOG_LEVEL", level)
    document = _document("fetch-sentinel")

    def fail_fetch(_url: str) -> SimpleNamespace:
        raise OSError("fetch-error-sentinel")

    load = lambda candidate: ingest.load_text(candidate, fail_fetch)
    with pytest.raises(OSError, match="fetch-error-sentinel"):
        ingest.ingest([document], collection=collection, load=load)

    records = [
        json.loads(line)
        for path in (tmp_path / "telemetry").glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    fetch_error = next(
        record
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] == "ingestion.fetch"
    )
    root_error = next(
        record
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] == "ingestion.run"
    )
    assert fetch_error["outcome"] == "error"
    assert root_error["outcome"] == "error"
    rendered = json.dumps(records)
    assert "fetch-error-sentinel" not in rendered
    assert "fetch-sentinel" not in rendered
    assert document.source_url not in rendered


def test_cache_write_failure_is_attached_to_cache_stage(
    collection: Collection,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache_blocker = tmp_path / "cache-blocker"
    cache_blocker.write_text("not a directory", encoding="utf-8")
    monkeypatch.setattr(paths, "SOURCE_CACHE_DIR", cache_blocker)
    document = _document("cache-failure-sentinel")
    html = f"<article><p>{TEXT}</p></article>"
    load = lambda candidate: ingest.load_text(
        candidate, Mock(return_value=SimpleNamespace(text=html))
    )

    with pytest.raises(OSError):
        ingest.ingest([document], collection=collection, load=load)

    records = [
        json.loads(line)
        for path in (tmp_path / "telemetry").glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    cache_error = next(
        record
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] == "ingestion.cache_write"
    )
    assert cache_error["outcome"] == "error"
    assert "cache-failure-sentinel" not in json.dumps(records)
    assert document.source_url not in json.dumps(records)


def test_cache_lookup_failure_is_attached_to_cache_stage(
    collection: Collection,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    document = _document("cache-lookup-failure-sentinel")
    cache_file = ingest.cache_path(document)
    original_exists = Path.exists

    def fail_cache_lookup(path: Path) -> bool:
        if path == cache_file:
            raise OSError("cache-lookup-exception-sentinel")
        return original_exists(path)

    monkeypatch.setattr(Path, "exists", fail_cache_lookup)

    with pytest.raises(OSError, match="cache-lookup-exception-sentinel"):
        ingest.ingest(
            [document],
            collection=collection,
            load=lambda candidate: ingest.load_text(candidate, Mock()),
        )

    records = [
        json.loads(line)
        for path in (tmp_path / "telemetry").glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    cache_error = next(
        record
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] == "ingestion.cache_lookup"
    )
    assert cache_error["outcome"] == "error"
    rendered = json.dumps(records)
    assert "cache-lookup-failure-sentinel" not in rendered
    assert "cache-lookup-exception-sentinel" not in rendered
    assert document.source_url not in rendered


def test_main_refuses_to_ingest_when_gate_is_closed(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(
        ingest,
        "require_ingestion_enabled",
        Mock(side_effect=RuntimeError("Approved 2 of 20 required documents")),
    )

    assert ingest.main() == 1
    captured = capsys.readouterr().err
    assert "Approved 2 of 20" in captured
    assert captured.count("Trace ID: ") == 1
    records = [
        json.loads(line)
        for path in (tmp_path / "telemetry").glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    root = next(
        record
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] == "cli.ingestion"
    )
    assert root["outcome"] == "error"
    assert not any(
        record["event"] == "operation.started"
        and record["operation"] == "ingestion.index_open"
        for record in records
    )


def test_ingestion_cli_exposes_one_root_id_and_preserves_summary(
    collection: Collection,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    document = _document("cli-sentinel")
    run_ingest = ingest.ingest
    monkeypatch.setattr(ingest, "require_ingestion_enabled", lambda: (document,))
    monkeypatch.setattr(ingest, "open_collection", lambda *, create: collection)
    monkeypatch.setattr(
        ingest,
        "ingest",
        lambda documents, *, collection: run_ingest(
            documents,
            collection=collection,
            load=_loader({document.source_url: TEXT}),
        ),
    )

    assert ingest.main() == 0

    captured = capsys.readouterr()
    assert "Indexed 1 documents" in captured.out
    assert captured.err.count("Trace ID: ") == 1
    records = [
        json.loads(line)
        for path in (tmp_path / "telemetry").glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    roots = [
        record
        for record in records
        if record["event"] == "operation.started"
        and record["parent_span_id"] is None
    ]
    assert [record["operation"] for record in roots] == ["cli.ingestion"]
    assert any(
        record["event"] == "operation.finished"
        and record["operation"] == "ingestion.run"
        and record["attributes"]["added_count"] == 1
        for record in records
    )
    assert "cli-sentinel" not in json.dumps(records)


@pytest.mark.parametrize("telemetry_mode", ["disabled", "unavailable"])
def test_telemetry_failure_preserves_ingestion_result_and_work(
    collection: Collection,
    embed: Mock,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    telemetry_mode: str,
) -> None:
    if telemetry_mode == "disabled":
        monkeypatch.setenv("INCIDENT_RAG_TELEMETRY_ENABLED", "false")
        monkeypatch.setenv("INCIDENT_RAG_LOG_LEVEL", "invalid")
        monkeypatch.setenv("INCIDENT_RAG_LOG_DIR", "")
    else:
        sink_blocker = tmp_path / "sink-blocker"
        sink_blocker.write_text("not a directory", encoding="utf-8")
        monkeypatch.setenv("INCIDENT_RAG_LOG_DIR", str(sink_blocker))
    document = _document("disabled-sentinel")
    load = Mock(return_value=TEXT)

    summary = ingest.ingest([document], collection=collection, load=load)

    assert (summary.added, summary.unchanged, summary.chunks_added) == (
        1,
        0,
        collection.count(),
    )
    assert load.call_count == 1
    assert embed.call_count == 1
    assert not (tmp_path / "telemetry").exists()
    captured = capsys.readouterr()
    if telemetry_mode == "disabled":
        assert captured.err == ""
    else:
        assert captured.err.count("warning: local telemetry recording unavailable") == 1


def test_ingested_chunks_are_retrievable_with_citations(
    collection: Collection, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    document = _document("a", allowed_users=("alice",))
    manifest = tmp_path / "manifest.json"
    save_manifest([document], manifest)
    monkeypatch.setattr(pipeline, "MANIFEST_PATH", manifest)
    client = _client()
    ingest.ingest([document], collection=collection, load=_loader({document.source_url: TEXT}))
    client.chat.completions.create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="Failover restored service [1]."))]
    )
    monkeypatch.setattr(pipeline, "OpenAI", Mock(return_value=client))

    result = pipeline.answer_question("What restored service?", mode="vector", user="alice")

    assert result.abstained is False
    assert [(c.title, c.company, c.source_url) for c in result.citations] == [
        ("Outage a", "Co a", document.source_url)
    ]
    assert 0 < len(result.retrieved_chunks) <= pipeline.TOP_K
    assert result.retrieved_chunks[0].score == pytest.approx(1.0)
