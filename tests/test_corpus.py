import json
from dataclasses import replace
from pathlib import Path

import incident_rag.corpus as corpus
import pytest

VALID = corpus.CandidateDocument(
    title="Database Outage",
    company="Example Co",
    source_url="https://example.com/pm/0.md",
    license="CC-BY-4.0",
    license_url="https://creativecommons.org/licenses/by/4.0/",
    format="markdown",
    language="en",
    reuse_policy_covers_text=True,
    retrieved_at="2026-01-01T00:00:00+00:00",
    content_sha256=corpus.content_hash("text"),
)


def _many(count: int) -> list[corpus.CandidateDocument]:
    return [replace(VALID, source_url=f"https://example.com/pm/{i}.md") for i in range(count)]


def test_valid_candidate_has_no_problems() -> None:
    assert corpus.find_problems(VALID) == ()


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"title": " "}, "missing title"),
        ({"license_url": ""}, "missing license_url"),
        ({"source_url": "ftp://x/y"}, "source_url is not an http(s) URL"),
        ({"format": "html"}, "source is not plain Markdown"),
        ({"language": "fr"}, "document is not English"),
        ({"reuse_policy_covers_text": False}, "reuse policy does not explicitly cover the text"),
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
    candidates = _many(19) + [replace(VALID, license=""), _many(1)[0]]
    report = corpus.evaluate_corpus(candidates)
    assert report.verified_count == 19
    assert len(report.rejected) == 2
    assert not report.ingestion_enabled


def test_report_lists_count_and_candidates() -> None:
    text = corpus.format_report(corpus.evaluate_corpus(_many(1) + [replace(VALID, license="")]))
    assert "Verified 1 of 20" in text
    assert "DISABLED" in text
    assert "rejected: Database Outage: missing license" in text


def _write(path: Path, candidates: list[corpus.CandidateDocument]) -> Path:
    path.write_text(json.dumps({"candidates": [c.__dict__ for c in candidates]}))
    return path


def test_require_ingestion_enabled_blocks_below_threshold(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="Verified 19 of 20"):
        corpus.require_ingestion_enabled(_write(tmp_path / "m.json", _many(19)))
    assert len(corpus.require_ingestion_enabled(_write(tmp_path / "n.json", _many(20)))) == 20


def test_main_exit_code_reflects_gate(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert corpus.main([str(_write(tmp_path / "m.json", _many(20)))]) == 0
    assert corpus.main([str(_write(tmp_path / "n.json", _many(2)))]) == 1
    assert "Verified 2 of 20" in capsys.readouterr().out


def test_committed_manifest_passes_the_gate() -> None:
    report = corpus.evaluate_corpus(corpus.load_manifest())
    assert report.rejected == ()
    assert corpus.MIN_ELIGIBLE_DOCUMENTS <= report.verified_count <= 30


def test_user_approved_exception_replaces_reuse_flag() -> None:
    exception = replace(VALID, reuse_policy_covers_text=False, user_approved_exception=True)
    assert corpus.find_problems(exception) == ()
