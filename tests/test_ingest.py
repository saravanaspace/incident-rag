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
from incident_rag.corpus import CandidateDocument, ReuseTerms, SourceFormat, content_hash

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


def _client() -> Mock:
    def create(*, model: str, input: str | list[str]) -> SimpleNamespace:
        texts = [input] if isinstance(input, str) else input
        return SimpleNamespace(
            data=[SimpleNamespace(index=i, embedding=[1.0, 0.0]) for i in range(len(texts))]
        )

    client = Mock()
    client.embeddings.create.side_effect = create
    return client


@pytest.fixture
def collection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Collection:
    monkeypatch.setattr(pipeline, "VECTOR_STORE_DIR", tmp_path / "chroma")
    monkeypatch.setattr(paths, "SOURCE_CACHE_DIR", tmp_path / "cache")
    return pipeline.open_collection(create=True)


def _loader(texts: dict[str, str]) -> Callable[[CandidateDocument], str]:
    return lambda document: texts[document.source_url]


def test_rerunning_ingestion_does_not_duplicate_unchanged_documents(
    collection: Collection,
) -> None:
    documents = [_document("a"), _document("b")]
    load = _loader({d.source_url: TEXT for d in documents})
    client = _client()

    first = ingest.ingest(documents, collection=collection, client=client, load=load)
    count = collection.count()
    calls = client.embeddings.create.call_count
    second = ingest.ingest(documents, collection=collection, client=client, load=load)

    assert (first.added, first.unchanged) == (2, 0)
    assert (second.added, second.unchanged) == (0, 2)
    assert count == first.chunks_added > 2
    assert collection.count() == count
    assert client.embeddings.create.call_count == calls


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
        client=_client(),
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
    collection: Collection,
) -> None:
    a, b = _document("a"), _document("b")
    client = _client()
    ingest.ingest([a, b], collection=collection, client=client, load=_loader({a.source_url: TEXT, b.source_url: TEXT}))

    new_text = "A completely different postmortem. " * 40
    summary = ingest.ingest(
        [a], collection=collection, client=client, load=_loader({a.source_url: new_text})
    )

    assert (summary.added, summary.removed) == (1, 1)
    stored = collection.get(include=["documents", "metadatas"])
    assert {m["source_url"] for m in stored["metadatas"] or []} == {a.source_url}
    assert all("completely different" in d or "postmortem" in d for d in stored["documents"] or [])
    assert summary.drifted == (a.source_url,)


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


def test_main_refuses_to_ingest_when_gate_is_closed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    openai = Mock()
    monkeypatch.setattr(ingest, "OpenAI", openai)
    monkeypatch.setattr(
        ingest,
        "require_ingestion_enabled",
        Mock(side_effect=RuntimeError("Approved 2 of 20 required documents")),
    )

    assert ingest.main() == 1
    assert "Approved 2 of 20" in capsys.readouterr().err
    openai.assert_not_called()


def test_ingested_chunks_are_retrievable_with_citations(
    collection: Collection, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = _document("a")
    client = _client()
    ingest.ingest([document], collection=collection, client=client, load=_loader({document.source_url: TEXT}))
    client.chat.completions.create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="Failover restored service [1]."))]
    )
    monkeypatch.setattr(pipeline, "OpenAI", Mock(return_value=client))

    result = pipeline.answer_question("What restored service?")

    assert result.abstained is False
    assert [(c.title, c.company, c.source_url) for c in result.citations] == [
        ("Outage a", "Co a", document.source_url)
    ]
    assert 0 < len(result.retrieved_chunks) <= pipeline.TOP_K
    assert result.retrieved_chunks[0].score == pytest.approx(1.0)
