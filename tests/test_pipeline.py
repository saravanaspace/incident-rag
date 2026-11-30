from types import SimpleNamespace
from unittest.mock import Mock

import incident_rag.pipeline as pipeline
import pytest
from chromadb.errors import NotFoundError
from pytest import MonkeyPatch


def _client(answer: str = "The service recovered after a database failover [1].") -> Mock:
    client = Mock()
    client.embeddings.create.return_value = SimpleNamespace(
        data=[SimpleNamespace(embedding=[0.1, 0.2, 0.3])]
    )
    client.chat.completions.create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=answer))]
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


def _install_providers(monkeypatch: MonkeyPatch, client: Mock, collection: Mock) -> None:
    # Patch only the external provider and vector-store boundaries.
    monkeypatch.setattr(pipeline, "OpenAI", Mock(return_value=client))
    monkeypatch.setattr(
        pipeline,
        "PersistentClient",
        Mock(return_value=SimpleNamespace(get_collection=Mock(return_value=collection))),
    )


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
    _install_providers(monkeypatch, client, collection)

    result = pipeline.answer_question("How did the service recover?")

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
    assert client.embeddings.create.call_args.kwargs["model"] == "text-embedding-3-small"
    assert client.embeddings.create.call_args.kwargs["input"] == (
        "How did the service recover?"
    )
    assert client.chat.completions.create.call_args.kwargs["model"] == "gpt-6-luna"
    prompt = "\n".join(
        message["content"]
        for message in client.chat.completions.create.call_args.kwargs["messages"]
    )
    assert "only" in prompt.lower()
    assert "abstain" in prompt.lower()
    assert "The team failed over the database to restore service." in prompt


def test_answer_question_reports_model_abstention(monkeypatch: MonkeyPatch) -> None:
    client = _client("INSUFFICIENT_EVIDENCE")
    collection = _collection()
    _install_providers(monkeypatch, client, collection)

    result = pipeline.answer_question("What color was the server room?")

    assert result.abstained is True
    assert result.answer == pipeline.ABSTENTION_MESSAGE
    assert result.citations == []
    assert result.retrieved_chunks


def test_answer_question_uses_configured_models(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_EMBEDDING_MODEL", "embedding-test")
    monkeypatch.setenv("OPENAI_GENERATION_MODEL", "generation-test")
    client = _client()
    collection = _collection()
    _install_providers(monkeypatch, client, collection)

    pipeline.answer_question("How did the service recover?")

    assert client.embeddings.create.call_args.kwargs["model"] == "embedding-test"
    assert client.chat.completions.create.call_args.kwargs["model"] == "generation-test"


def test_answer_question_abstains_without_calling_generation_when_nothing_is_retrieved(
    monkeypatch: MonkeyPatch,
) -> None:
    client = _client()
    collection = _collection()
    collection.query.return_value = {
        "documents": [[]],
        "metadatas": [[]],
        "distances": [[]],
    }
    _install_providers(monkeypatch, client, collection)

    result = pipeline.answer_question("What color was the server room?")

    assert result.abstained is True
    assert result.answer == pipeline.ABSTENTION_MESSAGE
    assert result.citations == []
    assert result.retrieved_chunks == []
    client.chat.completions.create.assert_not_called()


def test_answer_question_abstains_when_answer_cites_no_retrieved_source(
    monkeypatch: MonkeyPatch,
) -> None:
    client = _client("The service recovered after a database failover.")
    _install_providers(monkeypatch, client, _collection())

    result = pipeline.answer_question("How did the service recover?")

    assert result.abstained is True
    assert result.citations == []
    assert result.retrieved_chunks


def test_abstention_token_with_extra_text_or_citation_still_abstains(
    monkeypatch: MonkeyPatch,
) -> None:
    client = _client("INSUFFICIENT_EVIDENCE [1]")
    _install_providers(monkeypatch, client, _collection())

    result = pipeline.answer_question("What color was the server room?")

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
     ("Only B fits [2].", [2])],
)
def test_citations_are_numbered_by_source_and_parse_grouped_references(
    monkeypatch: MonkeyPatch, answer: str, numbers: list[int]
) -> None:
    client = _client(answer)
    _install_providers(monkeypatch, client, _two_source_collection())

    result = pipeline.answer_question("Which incidents match?")

    assert [citation.number for citation in result.citations] == numbers
    prompt = client.chat.completions.create.call_args.kwargs["messages"][1]["content"]
    assert "[1] A — Co A (https://a.example)\nFirst excerpt." in prompt
    assert "[2] B — Co B (https://b.example)\nSecond excerpt." in prompt
    assert "[1] A — Co A (https://a.example)\nThird excerpt." in prompt


def test_missing_index_fails_before_calling_providers(monkeypatch: MonkeyPatch) -> None:
    client = _client()
    monkeypatch.setattr(pipeline, "OpenAI", Mock(return_value=client))
    monkeypatch.setattr(
        pipeline,
        "PersistentClient",
        Mock(return_value=SimpleNamespace(get_collection=Mock(side_effect=NotFoundError("x")))),
    )

    with pytest.raises(pipeline.IndexNotReadyError, match="make ingest"):
        pipeline.answer_question("Anything?")

    client.embeddings.create.assert_not_called()


def test_empty_index_fails_before_calling_providers(monkeypatch: MonkeyPatch) -> None:
    client = _client()
    collection = _collection()
    collection.count.return_value = 0
    _install_providers(monkeypatch, client, collection)

    with pytest.raises(pipeline.IndexNotReadyError, match="empty"):
        pipeline.answer_question("Anything?")

    client.embeddings.create.assert_not_called()


def test_index_built_with_another_embedding_model_is_rejected(
    monkeypatch: MonkeyPatch,
) -> None:
    client = _client()
    collection = _collection()
    collection.metadata = {pipeline.EMBEDDING_MODEL_KEY: "some-other-model"}
    _install_providers(monkeypatch, client, collection)

    with pytest.raises(pipeline.IndexNotReadyError, match="some-other-model"):
        pipeline.answer_question("Anything?")

    client.embeddings.create.assert_not_called()
