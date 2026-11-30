import json
from dataclasses import replace
from pathlib import Path

import incident_rag.corpus as corpus
import pytest

VALID = corpus.CandidateDocument(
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

APPROVED_EXCEPTION = replace(
    VALID,
    title="Another Outage",
    source_url="https://another.example/postmortem",
    reuse_terms=corpus.ReuseTerms(),
    format=corpus.SourceFormat.HTML,
    user_approved_exception=True,
    discovery_url=corpus.DAN_LUU_DISCOVERY_URL,
)


def _many(count: int) -> list[corpus.CandidateDocument]:
    return [replace(VALID, source_url=f"https://example.com/pm/{i}.md") for i in range(count)]


def test_valid_candidate_has_no_problems() -> None:
    assert corpus.find_problems(VALID) == ()


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"title": " "}, "missing title"),
        ({"reuse_terms": replace(VALID.reuse_terms, license_url=None)}, "missing license_url"),
        ({"source_url": "ftp://x/y"}, "source_url is not an http(s) URL"),
        ({"format": corpus.SourceFormat.HTML}, "HTML source requires an approved Dan Luu exception"),
        ({"language": "fr"}, "document is not English"),
        ({"reuse_terms": corpus.ReuseTerms()}, "reuse policy does not explicitly cover the text"),
        ({"retrieved_at": "yesterday"}, "missing or invalid retrieved_at"),
        ({"content_sha256": "abc"}, "missing or invalid content_sha256"),
    ],
)
def test_ineligible_candidates_report_reason(changes: dict[str, object], problem: str) -> None:
    assert problem in corpus.find_problems(replace(VALID, **changes))  # type: ignore[arg-type]


def test_gate_requires_twenty_verified_documents() -> None:
    assert not corpus.evaluate_corpus(_many(19)).ingestion_enabled
    assert corpus.evaluate_corpus(_many(20)).ingestion_enabled


def test_gate_is_not_relaxed_by_ineligible_or_duplicate_candidates() -> None:
    candidates = _many(19) + [
        replace(VALID, reuse_terms=replace(VALID.reuse_terms, license=None)),
        _many(1)[0],
    ]
    report = corpus.evaluate_corpus(candidates)
    assert report.verified_count == 19
    assert len(report.rejected) == 2
    assert not report.ingestion_enabled


def test_report_lists_count_and_candidates() -> None:
    candidates = _many(1) + [
        APPROVED_EXCEPTION,
        replace(VALID, reuse_terms=replace(VALID.reuse_terms, license=None)),
    ]
    text = corpus.format_report(corpus.evaluate_corpus(candidates))
    assert "Verified 1 licensed Markdown documents; 1 user-approved exceptions." in text
    assert "Approved 2 of 20" in text
    assert "DISABLED" in text
    assert "rejected: Database Outage: missing license" in text
    assert "upstream html; unverified reuse terms" in text


def _write(path: Path, candidates: list[corpus.CandidateDocument]) -> Path:
    corpus.save_manifest(candidates, path)
    return path


def test_require_ingestion_enabled_blocks_below_threshold(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="Approved 19 of 20"):
        corpus.require_ingestion_enabled(_write(tmp_path / "m.json", _many(19)))
    assert len(corpus.require_ingestion_enabled(_write(tmp_path / "n.json", _many(20)))) == 20


def test_main_exit_code_reflects_gate(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert corpus.main([str(_write(tmp_path / "m.json", _many(20)))]) == 0
    assert corpus.main([str(_write(tmp_path / "n.json", _many(2)))]) == 1
    assert "Approved 2 of 20" in capsys.readouterr().out


def test_committed_manifest_passes_the_gate() -> None:
    report = corpus.evaluate_corpus(corpus.load_manifest())
    assert report.rejected == ()
    assert corpus.MIN_APPROVED_DOCUMENTS <= report.approved_count <= 30
    assert report.verified
    assert report.approved_exceptions
    assert len({candidate.company for candidate in report.approved_exceptions}) > 1


def test_gate_counts_reviewed_exceptions_separately(tmp_path: Path) -> None:
    candidates = _many(19) + [APPROVED_EXCEPTION]
    report = corpus.evaluate_corpus(candidates)
    assert report.verified_count == 19
    assert report.approved_exceptions == (APPROVED_EXCEPTION,)
    assert report.approved_count == 20
    assert report.ingestion_enabled
    approved = corpus.require_ingestion_enabled(_write(tmp_path / "manifest.json", candidates))
    assert approved == tuple(candidates)


@pytest.mark.parametrize("format", [corpus.SourceFormat.MARKDOWN, corpus.SourceFormat.HTML])
def test_reviewed_dan_luu_exceptions_allow_unknown_terms(format: corpus.SourceFormat) -> None:
    assert corpus.find_problems(replace(APPROVED_EXCEPTION, format=format)) == ()


@pytest.mark.parametrize(
    "candidate",
    [
        replace(APPROVED_EXCEPTION, user_approved_exception=False),
        replace(APPROVED_EXCEPTION, discovery_url=None),
        replace(APPROVED_EXCEPTION, discovery_url="https://example.com/list"),
        replace(APPROVED_EXCEPTION, source_url=VALID.source_url),
    ],
)
def test_unreviewed_unrelated_or_duplicate_exceptions_cannot_open_gate(
    candidate: corpus.CandidateDocument,
) -> None:
    report = corpus.evaluate_corpus(_many(19) + [candidate])
    assert report.approved_count == 19
    assert not report.ingestion_enabled
    assert report.rejected


def test_archive_url_is_fetch_metadata_not_canonical_source() -> None:
    archive = "https://web.archive.org/web/20200101/https://another.example/postmortem"
    assert corpus.find_problems(replace(APPROVED_EXCEPTION, fetch_url=archive)) == ()
    assert "source_url is not canonical; put the archive URL in fetch_url" in corpus.find_problems(
        replace(APPROVED_EXCEPTION, source_url=archive)
    )


def test_discovery_provenance_is_not_a_license() -> None:
    terms = replace(VALID.reuse_terms, license_url=corpus.DAN_LUU_DISCOVERY_URL)
    assert "discovery-list URL is not a license URL" in corpus.find_problems(
        replace(VALID, reuse_terms=terms)
    )


def test_manifest_round_trip_preserves_honest_exception_metadata(tmp_path: Path) -> None:
    path = _write(tmp_path / "manifest.json", [VALID, APPROVED_EXCEPTION])
    assert corpus.load_manifest(path) == [VALID, APPROVED_EXCEPTION]
    exception = json.loads(path.read_text())["candidates"][1]
    assert exception["license"] is None
    assert exception["license_url"] is None
    assert exception["discovery_url"] == corpus.DAN_LUU_DISCOVERY_URL
    assert exception["format"] == "html"


def test_save_manifest_never_overwrites_existing_file(tmp_path: Path) -> None:
    path = _write(tmp_path / "manifest.json", [VALID])
    original = path.read_bytes()
    with pytest.raises(FileExistsError):
        corpus.save_manifest([APPROVED_EXCEPTION], path)
    assert path.read_bytes() == original


@pytest.mark.parametrize("data", [{"candidates": {}}, {"candidates": [None]}])
def test_invalid_manifest_shape_has_an_explicit_error(tmp_path: Path, data: object) -> None:
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="manifest"):
        corpus.load_manifest(path)
