import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import Mock

import incident_rag.pipeline as pipeline
import pytest
from pytest import MonkeyPatch

RESTRICTED_URL = "https://restricted.example/postmortem"
RESTRICTED_TEXT = "ZX9 timeout classified recovery secret"
PUBLIC_URLS = {f"https://public.example/{i}" for i in range(6)}


def _entry(source_url: str, users: object) -> dict[str, Any]:
    return {
        "title": source_url,
        "company": "Example",
        "source_url": source_url,
        "format": "markdown",
        "language": "en",
        "retrieved_at": "2026-01-01T00:00:00+00:00",
        "content_sha256": "a" * 64,
        "allowed_users": users,
    }


@pytest.fixture
def access_index(tmp_path: Path, monkeypatch: MonkeyPatch) -> tuple[Path, Mock]:
    manifest = tmp_path / "manifest.json"
    entries = [_entry(RESTRICTED_URL, ["alice"])]
    entries.extend(_entry(url, ["alice", "bob"]) for url in sorted(PUBLIC_URLS))
    manifest.write_text(json.dumps({"candidates": entries}), encoding="utf-8")
    monkeypatch.setattr(pipeline, "MANIFEST_PATH", manifest, raising=False)
    monkeypatch.setattr(pipeline, "VECTOR_STORE_DIR", tmp_path / "chroma")
    monkeypatch.setattr(
        pipeline,
        "embed",
        lambda texts: [
            [0.0, 1.0] if "public" in text.lower() else [1.0, 0.0] for text in texts
        ],
    )
    collection = pipeline.open_collection(create=True)
    # More restricted best matches than either candidate pool or top-k.
    rows = [
        (f"secret-{i}", RESTRICTED_URL, RESTRICTED_TEXT, [1.0, 0.0])
        for i in range(pipeline.CANDIDATE_POOL + 1)
    ]
    rows.extend(
        (f"public-{i}", url, f"ZX9 public recovery procedure {i}", [0.8, 0.2 + i / 10])
        for i, url in enumerate(sorted(PUBLIC_URLS))
    )
    for id_, url, text, vector in rows:
        collection.add(
            ids=[id_],
            documents=[text],
            embeddings=cast(Any, [vector]),
            metadatas=[{"title": url, "company": "Example", "source_url": url}],
        )

    def generate(**kwargs: Any) -> SimpleNamespace:
        evidence = kwargs["messages"][1]["content"].split("Retrieved evidence:\n")[1]
        text = evidence.splitlines()[1]
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=f"{text} [1]."))]
        )

    client = Mock()
    client.chat.completions.create.side_effect = generate
    monkeypatch.setattr(pipeline, "OpenAI", Mock(return_value=client))
    return manifest, client


@pytest.mark.parametrize("mode", pipeline.RETRIEVAL_MODES)
@pytest.mark.parametrize("user", ["alice", "bob"])
def test_access_bounds_retrieved_chunks_citations_prompt_and_answer(
    access_index: tuple[Path, Mock], mode: str, user: str
) -> None:
    _, client = access_index

    question = "ZX9 timeout" if user == "alice" else "public recovery procedure"
    chunks = pipeline.retrieve(question, mode, user=user)
    result = pipeline.answer_question(question, mode, user=user)

    assert len(chunks) == len(result.retrieved_chunks) == pipeline.TOP_K
    assert not result.abstained
    prompt = client.chat.completions.create.call_args.kwargs["messages"][1]["content"]
    if user == "alice":
        assert chunks[0].citation.source_url == RESTRICTED_URL
        assert result.citations[0].source_url == RESTRICTED_URL
        assert RESTRICTED_TEXT in prompt
        assert RESTRICTED_TEXT in result.answer
    else:
        assert {chunk.citation.source_url for chunk in chunks} <= PUBLIC_URLS
        assert {chunk.citation.source_url for chunk in result.retrieved_chunks} <= PUBLIC_URLS
        assert {citation.source_url for citation in result.citations} <= PUBLIC_URLS
        for visible in (repr(chunks), repr(result), prompt):
            assert RESTRICTED_URL not in visible
            assert RESTRICTED_TEXT not in visible
        assert "public recovery" in result.answer


@pytest.mark.parametrize("mode", pipeline.RETRIEVAL_MODES)
def test_restricted_best_match_returns_generic_access_denial_without_generation(
    access_index: tuple[Path, Mock], mode: str, tmp_path: Path
) -> None:
    _, client = access_index

    with pytest.raises(pipeline.AccessDeniedError, match="Access denied") as error:
        pipeline.answer_question("ZX9 timeout", mode=mode, user="bob")

    assert RESTRICTED_URL not in str(error.value)
    assert RESTRICTED_TEXT not in str(error.value)
    client.chat.completions.create.assert_not_called()
    records = [
        json.loads(line)
        for line in next((tmp_path / "telemetry").glob("*.jsonl"))
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    rendered = json.dumps(records)
    for sentinel in ("bob", "ZX9 timeout", RESTRICTED_URL, RESTRICTED_TEXT):
        assert sentinel not in rendered
    root = next(
        record
        for record in records
        if record["event"] == "operation.finished" and record["operation"] == "pipeline.answer"
    )
    assert root["outcome"] == "denied"
    failures = [
        record
        for record in records
        if record["event"] == "operation.finished"
        and "error_type" in record.get("attributes", {})
    ]
    assert len(failures) == 1
    assert failures[0]["operation"] == "pipeline.denial_classification"
    assert failures[0]["attributes"]["error_type"] == "AccessDeniedError"
    assert {
        record["attributes"]["stage"]: record["attributes"]["reason"]
        for record in records
        if record["event"] == "operation.skipped"
    }["pipeline.generation"] == "access_denied"


@pytest.mark.parametrize("mode", pipeline.RETRIEVAL_MODES)
def test_index_open_failure_records_downstream_stages_as_skipped(
    access_index: tuple[Path, Mock],
    monkeypatch: MonkeyPatch,
    mode: str,
) -> None:
    manifest, client = access_index
    monkeypatch.setattr(
        pipeline,
        "open_collection",
        Mock(side_effect=pipeline.IndexNotReadyError("index unavailable")),
    )

    with pytest.raises(pipeline.IndexNotReadyError):
        pipeline.answer_question("ZX9 timeout", mode=mode, user="alice")

    records = [
        json.loads(line)
        for line in next((manifest.parent / "telemetry").glob("*.jsonl"))
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    skipped = {
        record["attributes"]["stage"]: record["attributes"]["reason"]
        for record in records
        if record["event"] == "operation.skipped"
    }
    assert skipped["pipeline.embedding"] == "upstream_failure"
    assert skipped["pipeline.vector_retrieval"] == "upstream_failure"
    assert skipped["pipeline.denial_classification"] == "not_applicable"
    assert skipped["pipeline.generation"] == "upstream_failure"
    assert skipped["pipeline.response_validation"] == "upstream_failure"
    keyword_reason = "upstream_failure" if mode == "hybrid" else "not_applicable"
    assert skipped["pipeline.keyword_search"] == keyword_reason
    assert skipped["pipeline.fusion"] == keyword_reason
    client.chat.completions.create.assert_not_called()


@pytest.mark.parametrize("mode", pipeline.RETRIEVAL_MODES)
def test_generation_failure_records_response_validation_as_skipped(
    access_index: tuple[Path, Mock], mode: str
) -> None:
    manifest, client = access_index
    client.chat.completions.create.side_effect = RuntimeError("provider sentinel")

    with pytest.raises(RuntimeError, match="provider sentinel"):
        pipeline.answer_question("ZX9 timeout", mode=mode, user="alice")

    records = [
        json.loads(line)
        for line in next((manifest.parent / "telemetry").glob("*.jsonl"))
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    assert {
        record["attributes"]["reason"]
        for record in records
        if record["event"] == "operation.skipped"
        and record["attributes"]["stage"] == "pipeline.response_validation"
    } == {"upstream_failure"}
    assert "pipeline.response_validation" not in {
        record["operation"]
        for record in records
        if record["event"] == "operation.started"
    }


def test_denied_vector_probe_requests_only_distances() -> None:
    collection = Mock()
    collection.query.return_value = {"distances": [[0.1]]}

    assert pipeline._best_denied_vector_score(collection, [1.0, 0.0], {RESTRICTED_URL}) == 0.9
    assert collection.query.call_args.kwargs["include"] == ["distances"]


@pytest.mark.parametrize("mode", pipeline.RETRIEVAL_MODES)
@pytest.mark.parametrize(
    "failure", ["missing", "json", "structure", "field-type", "acl-type", "acl-item"]
)
def test_invalid_access_manifest_fails_closed_even_after_a_successful_query(
    access_index: tuple[Path, Mock], mode: str, failure: str
) -> None:
    manifest, client = access_index
    assert pipeline.retrieve("ZX9 timeout", mode, user="alice")
    if failure == "missing":
        manifest.unlink()
    elif failure == "json":
        manifest.write_text(f'{{"candidates": "{RESTRICTED_TEXT}"', encoding="utf-8")
    elif failure == "structure":
        manifest.write_text('{"candidates": {}}', encoding="utf-8")
    else:
        entry = _entry(RESTRICTED_URL, ["alice"])
        if failure == "field-type":
            entry["source_url"] = 123
        else:
            entry["allowed_users"] = "alice" if failure == "acl-type" else ["alice", ""]
        manifest.write_text(json.dumps({"candidates": [entry]}), encoding="utf-8")

    with pytest.raises(pipeline.AccessManifestError, match="access manifest") as error:
        pipeline.answer_question("ZX9 timeout", mode, user="alice")

    with pytest.raises(pipeline.AccessManifestError, match="access manifest"):
        pipeline.retrieve("ZX9 timeout", mode)

    assert RESTRICTED_URL not in str(error.value)
    assert RESTRICTED_TEXT not in str(error.value)
    client.chat.completions.create.assert_not_called()
    records = [
        json.loads(line)
        for line in next((manifest.parent / "telemetry").glob("*.jsonl"))
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    rendered = json.dumps(records)
    assert RESTRICTED_URL not in rendered
    assert RESTRICTED_TEXT not in rendered
    manifest_errors = [
        record
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] == "pipeline.access_validation"
        and record.get("attributes", {}).get("error_type") == "AccessManifestError"
    ]
    assert len(manifest_errors) == 2


@pytest.mark.parametrize("mode", pipeline.RETRIEVAL_MODES)
@pytest.mark.parametrize("user", [None, "", "unknown", "Alice"])
def test_no_user_abstains_and_no_access_is_denied_without_embedding_or_generation(
    access_index: tuple[Path, Mock], monkeypatch: MonkeyPatch, mode: str, user: str | None
) -> None:
    _, client = access_index
    embedding = Mock(side_effect=AssertionError("embedding must not be called"))
    monkeypatch.setattr(pipeline, "embed", embedding)
    vector_store = Mock(side_effect=AssertionError("vector store must not be opened"))
    monkeypatch.setattr(pipeline, "PersistentClient", vector_store)

    if user in (None, ""):
        assert pipeline.retrieve("ZX9 timeout", mode, user=user) == []
        result = pipeline.answer_question("ZX9 timeout", mode, user=user)
        assert result.abstained
        assert result.answer == pipeline.ABSTENTION_MESSAGE
        assert result.citations == []
        assert result.retrieved_chunks == []
        assert result.cost_usd == result.generation_seconds == 0
    else:
        with pytest.raises(pipeline.AccessDeniedError, match="Access denied"):
            pipeline.retrieve("ZX9 timeout", mode, user=user)
        with pytest.raises(pipeline.AccessDeniedError, match="Access denied"):
            pipeline.answer_question("ZX9 timeout", mode, user=user)

    embedding.assert_not_called()
    vector_store.assert_not_called()
    client.chat.completions.create.assert_not_called()
    pipeline.OpenAI.assert_not_called()  # type: ignore[attr-defined]


@pytest.mark.parametrize("mode", pipeline.RETRIEVAL_MODES)
@pytest.mark.parametrize("acl", [None, [], "missing"])
def test_missing_null_or_empty_acl_denies_everyone(
    access_index: tuple[Path, Mock], mode: str, acl: object
) -> None:
    manifest, client = access_index
    entry = _entry(RESTRICTED_URL, acl)
    if acl == "missing":
        del entry["allowed_users"]
    manifest.write_text(json.dumps({"candidates": [entry]}), encoding="utf-8")

    with pytest.raises(pipeline.AccessDeniedError, match="Access denied"):
        pipeline.retrieve("ZX9 timeout", mode, user="alice")
    with pytest.raises(pipeline.AccessDeniedError, match="Access denied"):
        pipeline.answer_question("ZX9 timeout", mode, user="alice")
    client.chat.completions.create.assert_not_called()


@pytest.mark.parametrize("mode", pipeline.RETRIEVAL_MODES)
def test_acl_edits_grant_and_revoke_access_on_the_next_question_without_reingesting(
    access_index: tuple[Path, Mock], mode: str
) -> None:
    manifest, _ = access_index
    assert all(
        chunk.citation.source_url != RESTRICTED_URL
        for chunk in pipeline.retrieve("public recovery procedure", mode, user="bob")
    )
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["candidates"][0]["allowed_users"].append("bob")
    manifest.write_text(json.dumps(data), encoding="utf-8")

    granted = pipeline.answer_question("ZX9 timeout", mode, user="bob")

    assert granted.retrieved_chunks[0].citation.source_url == RESTRICTED_URL
    assert granted.citations[0].source_url == RESTRICTED_URL
    assert RESTRICTED_TEXT in granted.answer

    for entry in data["candidates"]:
        entry["allowed_users"] = []
    manifest.write_text(json.dumps(data), encoding="utf-8")

    with pytest.raises(pipeline.AccessDeniedError, match="Access denied"):
        pipeline.retrieve("ZX9 timeout", mode, user="bob")
    with pytest.raises(pipeline.AccessDeniedError, match="Access denied"):
        pipeline.answer_question("ZX9 timeout", mode, user="bob")


@pytest.mark.parametrize("mode", pipeline.RETRIEVAL_MODES)
@pytest.mark.parametrize("rejection", ["absent", "language", "hash", "duplicate"])
def test_non_manifest_or_rejected_sources_are_not_retrievable(
    access_index: tuple[Path, Mock], mode: str, rejection: str
) -> None:
    manifest, client = access_index
    data = json.loads(manifest.read_text(encoding="utf-8"))
    if rejection == "absent":
        del data["candidates"][0]
    elif rejection == "duplicate":
        data["candidates"].append(_entry(RESTRICTED_URL, ["alice", "bob"]))
    else:
        data["candidates"][0]["language" if rejection == "language" else "content_sha256"] = "bad"
    manifest.write_text(json.dumps(data), encoding="utf-8")

    chunks = pipeline.retrieve("ZX9 timeout", mode, user="alice")
    result = pipeline.answer_question("ZX9 timeout", mode, user="alice")

    assert len(chunks) == pipeline.TOP_K
    assert {chunk.citation.source_url for chunk in chunks} <= PUBLIC_URLS
    prompt = client.chat.completions.create.call_args.kwargs["messages"][1]["content"]
    for visible in (repr(chunks), repr(result), prompt):
        assert RESTRICTED_URL not in visible
        assert RESTRICTED_TEXT not in visible


@pytest.mark.parametrize("restricted_text", ["beta beta secret", "beta beta " + "secret " * 200])
def test_hybrid_keyword_statistics_depend_only_on_permitted_chunks(
    access_index: tuple[Path, Mock], monkeypatch: MonkeyPatch, restricted_text: str
) -> None:
    manifest, _ = access_index
    urls = sorted(PUBLIC_URLS)[:2]
    manifest.write_text(
        json.dumps({"candidates": [
            _entry(RESTRICTED_URL, ["alice"]),
            *[_entry(url, ["alice", "bob"]) for url in urls],
        ]}),
        encoding="utf-8",
    )
    collection = pipeline.open_collection()
    collection.delete(ids=[f"public-{i}" for i in range(6)])
    collection.add(
        ids=["a", "b"],
        documents=["alpha alpha alpha " + "filler " * 17, "beta beta filler"],
        embeddings=cast(Any, [[0.8, 0.2], [0.7, 0.3]]),
        metadatas=[
            {"title": url, "company": "Example", "source_url": url} for url in urls
        ],
    )
    restricted_ids = [f"secret-{i}" for i in range(pipeline.CANDIDATE_POOL + 1)]
    collection.update(
        ids=restricted_ids,
        documents=[restricted_text] * len(restricted_ids),
        embeddings=cast(Any, [[0.0, 1.0]] * len(restricted_ids)),
    )

    with_restricted = pipeline.retrieve("alpha beta", "hybrid", user="bob")
    collection.delete(ids=restricted_ids)
    without_restricted = pipeline.retrieve("alpha beta", "hybrid", user="bob")

    # Vector prefers a; permitted-only BM25 prefers b, producing a fusion tie.
    # Including restricted beta documents flips BM25 to a and changes both scores.
    assert [chunk.citation.source_url for chunk in with_restricted] == urls
    assert [chunk.score for chunk in with_restricted] == pytest.approx([1 / 61 + 1 / 62] * 2)
    assert with_restricted == without_restricted


@pytest.mark.parametrize("mode", pipeline.RETRIEVAL_MODES)
def test_answer_cache_never_leaks_restricted_answers_to_other_users(
    access_index: tuple[Path, Mock], mode: str
) -> None:
    _, client = access_index
    question = "ZX9 timeout"

    alice = pipeline.answer_question(question, mode, user="alice")
    alice_again = pipeline.answer_question(question, mode, user="alice")
    with pytest.raises(pipeline.AccessDeniedError):
        pipeline.answer_question(question, mode, user="bob")
    no_user = pipeline.answer_question(question, mode)

    assert client.chat.completions.create.call_count == 1
    assert RESTRICTED_TEXT in alice.answer and alice_again.cached
    assert no_user.abstained and not no_user.cached


def test_vector_and_hybrid_share_an_entry_only_when_evidence_is_identical(
    access_index: tuple[Path, Mock],
) -> None:
    _, client = access_index
    question = "ZX9 public recovery procedure"

    vector = pipeline.answer_question(question, "vector", user="alice")
    hybrid = pipeline.answer_question(question, "hybrid", user="alice")

    same_evidence = [c.text for c in vector.retrieved_chunks] == [
        c.text for c in hybrid.retrieved_chunks
    ]
    assert hybrid.cached is same_evidence
    assert client.chat.completions.create.call_count == (1 if same_evidence else 2)
