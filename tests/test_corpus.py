import json
from dataclasses import replace
from pathlib import Path

import incident_rag.corpus as corpus
import pytest

LICENSED = corpus.CandidateDocument(
    title="Database Outage",
    company="Example Co",
    source_url="https://example.com/pm/0.md",
    reuse_terms=corpus.ReuseTerms(
        license="CC-BY-4.0",
        license_url="https://creativecommons.org/licenses/by/4.0/",
        covers_text=True,
    ),
    format=corpus.SourceFormat.MARKDOWN,
    language="en",
    retrieved_at="2026-01-01T00:00:00+00:00",
    content_sha256=corpus.content_hash("text"),
)

UNLICENSED = replace(
    LICENSED,
    title="Another Outage",
    source_url="https://another.example/postmortem",
    reuse_terms=corpus.ReuseTerms(),
    format=corpus.SourceFormat.HTML,
    discovery_url=corpus.DAN_LUU_DISCOVERY_URL,
)


def _many(count: int) -> list[corpus.CandidateDocument]:
    return [replace(LICENSED, source_url=f"https://example.com/pm/{i}.md") for i in range(count)]


def test_valid_candidate_has_no_problems() -> None:
    assert corpus.find_problems(LICENSED) == ()


@pytest.mark.parametrize("candidate", [UNLICENSED, replace(UNLICENSED, discovery_url=None)])
def test_unknown_reuse_terms_and_html_sources_are_allowed(
    candidate: corpus.CandidateDocument,
) -> None:
    assert corpus.find_problems(candidate) == ()


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"title": " "}, "missing title"),
        ({"reuse_terms": replace(LICENSED.reuse_terms, license_url=None)}, "missing license_url"),
        ({"reuse_terms": replace(LICENSED.reuse_terms, license=None)}, "missing license"),
        ({"source_url": "ftp://x/y"}, "source_url is not an http(s) URL"),
        ({"language": "fr"}, "document is not English"),
        ({"retrieved_at": "yesterday"}, "missing or invalid retrieved_at"),
        ({"content_sha256": "abc"}, "missing or invalid content_sha256"),
    ],
)
def test_invalid_candidates_report_reason(changes: dict[str, object], problem: str) -> None:
    assert problem in corpus.find_problems(replace(LICENSED, **changes))  # type: ignore[arg-type]


def test_gate_requires_twenty_approved_documents() -> None:
    assert not corpus.evaluate_corpus(_many(19)).ingestion_enabled
    assert corpus.evaluate_corpus(_many(20)).ingestion_enabled
    assert corpus.evaluate_corpus(_many(100)).ingestion_enabled


def test_gate_counts_unlicensed_documents_but_not_invalid_or_duplicates() -> None:
    candidates = _many(18) + [
        UNLICENSED,
        replace(LICENSED, content_sha256="bad", source_url="https://example.com/bad"),
        _many(1)[0],
    ]
    report = corpus.evaluate_corpus(candidates)
    assert (report.licensed_count, len(report.unlicensed)) == (18, 1)
    assert report.approved_count == 19
    assert len(report.rejected) == 2
    assert not report.ingestion_enabled
    assert corpus.evaluate_corpus(_many(19) + [UNLICENSED]).ingestion_enabled


def test_report_lists_counts_and_candidates() -> None:
    candidates = _many(1) + [UNLICENSED, replace(LICENSED, content_sha256="bad")]
    text = corpus.format_report(corpus.evaluate_corpus(candidates))
    assert "1 documents with a recorded license; 1 with unverified reuse terms." in text
    assert "Approved 2 documents; at least 20 required" in text
    assert "DISABLED" in text
    assert "rejected: Database Outage: missing or invalid content_sha256" in text
    assert "unlicensed: Example Co - Another Outage" in text
    assert "upstream html" in text


def _write(path: Path, candidates: list[corpus.CandidateDocument]) -> Path:
    corpus.save_manifest(candidates, path)
    return path


def test_require_ingestion_enabled_blocks_below_threshold(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="Approved 19 documents; at least 20 required"):
        corpus.require_ingestion_enabled(_write(tmp_path / "m.json", _many(19)))
    candidates = _many(19) + [UNLICENSED]
    approved = corpus.require_ingestion_enabled(_write(tmp_path / "n.json", candidates))
    assert approved == tuple(candidates)


def test_require_ingestion_enabled_has_no_upper_limit(tmp_path: Path) -> None:
    candidates = _many(100)
    assert corpus.require_ingestion_enabled(_write(tmp_path / "m.json", candidates)) == tuple(
        candidates
    )


def test_main_exit_code_reflects_gate(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert corpus.main([str(_write(tmp_path / "m.json", _many(20)))]) == 0
    assert corpus.main([str(_write(tmp_path / "n.json", _many(2)))]) == 1
    assert "Approved 2 documents; at least 20 required" in capsys.readouterr().out


def test_verify_corpus_records_safe_gate_counts_and_reason_codes(tmp_path: Path) -> None:
    rejected = replace(
        LICENSED,
        title="corpus-content-sentinel",
        source_url="https://private.example/corpus-sentinel",
        content_sha256="invalid-hash-sentinel",
    )
    manifest = _write(tmp_path / "manifest.json", _many(19) + [rejected])

    report = corpus.verify_corpus(manifest)

    assert not report.ingestion_enabled
    records = [
        json.loads(line)
        for path in (tmp_path / "telemetry").glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    verification = next(
        record
        for record in records
        if record["event"] == "operation.started"
        and record["operation"] == "corpus.verification"
    )
    gate = next(
        record
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] == "corpus.gate"
    )
    assert verification["parent_span_id"] is None
    assert gate["attributes"]["candidate_count"] == 20
    assert gate["attributes"]["source_count"] == 19
    assert gate["attributes"]["skipped_count"] == 1
    assert gate["attributes"]["ingestion_enabled"] is False
    assert any(
        record["event"] == "operation.diagnostic"
        and record["attributes"]["reason"] == "invalid_content_hash"
        for record in records
    )
    assert "corpus-content-sentinel" not in json.dumps(records)
    assert "private.example" not in json.dumps(records)
    assert "invalid-hash-sentinel" not in json.dumps(records)


def test_corpus_cli_exposes_one_trace_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    manifest = _write(tmp_path / "manifest.json", _many(20))

    assert corpus.main([str(manifest)]) == 0

    assert capsys.readouterr().err.count("Trace ID: ") == 1


def test_committed_manifest_passes_the_gate() -> None:
    report = corpus.evaluate_corpus(corpus.load_manifest())
    assert report.rejected == ()
    assert report.approved_count >= corpus.MIN_APPROVED_DOCUMENTS
    assert report.licensed
    assert report.unlicensed


def test_committed_manifest_omits_reviewed_non_postmortems() -> None:
    from incident_rag.discover import canonical_source_url, is_excluded

    rejected = [
        url
        for candidate in corpus.load_manifest()
        for url in (candidate.source_url, candidate.fetch_url)
        if url is not None and is_excluded(canonical_source_url(url))
    ]

    assert not rejected, f"Manifest includes reviewed non-postmortems: {rejected}"


def test_committed_github_sources_are_fetched_from_raw_urls() -> None:
    for candidate in corpus.load_manifest():
        if candidate.source_url.startswith("https://github.com/Chia-Network/"):
            assert candidate.fetch_url is not None
            assert candidate.fetch_url.startswith("https://raw.githubusercontent.com/")


def test_archive_url_is_fetch_metadata_not_canonical_source() -> None:
    archive = "https://web.archive.org/web/20200101/https://another.example/postmortem"
    assert corpus.find_problems(replace(UNLICENSED, fetch_url=archive)) == ()
    assert "source_url is not canonical; put the archive URL in fetch_url" in corpus.find_problems(
        replace(UNLICENSED, source_url=archive)
    )


def test_discovery_provenance_is_not_a_license() -> None:
    terms = replace(LICENSED.reuse_terms, license_url=corpus.DAN_LUU_DISCOVERY_URL)
    assert "discovery-list URL is not a license URL" in corpus.find_problems(
        replace(LICENSED, reuse_terms=terms)
    )


def test_manifest_round_trip_preserves_unknown_license_as_null(tmp_path: Path) -> None:
    path = _write(tmp_path / "manifest.json", [LICENSED, UNLICENSED])
    assert corpus.load_manifest(path) == [LICENSED, UNLICENSED]
    unlicensed = json.loads(path.read_text())["candidates"][1]
    assert unlicensed["license"] is None
    assert unlicensed["license_url"] is None
    assert unlicensed["discovery_url"] == corpus.DAN_LUU_DISCOVERY_URL
    assert unlicensed["format"] == "html"


def test_save_manifest_never_overwrites_existing_file(tmp_path: Path) -> None:
    path = _write(tmp_path / "manifest.json", [LICENSED])
    original = path.read_bytes()
    with pytest.raises(FileExistsError):
        corpus.save_manifest([UNLICENSED], path)
    assert path.read_bytes() == original


@pytest.mark.parametrize("data", [{"candidates": {}}, {"candidates": [None]}])
def test_invalid_manifest_shape_has_an_explicit_error(tmp_path: Path, data: object) -> None:
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="manifest"):
        corpus.load_manifest(path)


def _load_one(tmp_path: Path, **extra: object) -> corpus.CandidateDocument:
    path = _write(tmp_path / "manifest.json", [LICENSED])
    data = json.loads(path.read_text())
    data["candidates"][0].pop("allowed_users", None)
    data["candidates"][0].update(extra)
    path.write_text(json.dumps(data))
    return corpus.load_manifest(path)[0]


def test_allowed_users_load_as_a_tuple_and_round_trip(tmp_path: Path) -> None:
    document = replace(LICENSED, allowed_users=("alice", "bob"))
    path = _write(tmp_path / "manifest.json", [document])
    assert corpus.load_manifest(path) == [document]
    assert json.loads(path.read_text())["candidates"][0]["allowed_users"] == ["alice", "bob"]
    assert corpus.find_problems(document) == ()


@pytest.mark.parametrize("extra", [{}, {"allowed_users": None}, {"allowed_users": []}])
def test_missing_null_or_empty_allowed_users_load_as_nobody(
    tmp_path: Path, extra: dict[str, object]
) -> None:
    document = _load_one(tmp_path, **extra)
    assert document.allowed_users == ()
    assert corpus.find_problems(document) == ()


@pytest.mark.parametrize(
    "value", ["alice", 7, {"alice": True}, [""], [" "], ["alice", 3], ["alice", None], [["a"]]]
)
def test_malformed_allowed_users_fail_validation(tmp_path: Path, value: object) -> None:
    document = _load_one(tmp_path, allowed_users=value)
    assert "allowed_users must be a list of non-empty strings" in corpus.find_problems(document)
    assert corpus.evaluate_corpus([document]).rejected


def test_committed_manifest_gives_alice_everything_and_bob_all_but_three() -> None:
    documents = corpus.load_manifest()
    assert all("alice" in document.allowed_users for document in documents)
    alice_only = [d.title for d in documents if "bob" not in d.allowed_users]
    assert sorted(alice_only) == [
        "How and why the leap second affected Cloudflare DNS",
        'Incident Report: November 8, 2021 - Jobs stuck in a "not running" state',
        "Summary of the Amazon EC2, Amazon EBS, and Amazon RDS Service Event in the EU West Region",
    ]


def test_manifest_users_are_sorted_unique_and_manifest_validation_is_enforced(
    tmp_path: Path,
) -> None:
    path = _write(
        tmp_path / "manifest.json",
        [
            replace(LICENSED, allowed_users=("zoe", "alice")),
            replace(UNLICENSED, allowed_users=("alice", "bob")),
        ],
    )

    assert corpus.load_manifest_users(path) == ("alice", "bob", "zoe")

    malformed = _write(
        tmp_path / "malformed.json",
        [replace(LICENSED, allowed_users=("alice", 3))],  # type: ignore[arg-type]
    )
    with pytest.raises(ValueError, match="Invalid manifest"):
        corpus.load_manifest_users(malformed)
