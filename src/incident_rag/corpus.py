"""Corpus manifest verification and the ingestion eligibility gate."""

from __future__ import annotations

import hashlib
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlparse

from incident_rag.paths import PROJECT_ROOT

MANIFEST_PATH = PROJECT_ROOT / "corpus" / "manifest.json"
MIN_ELIGIBLE_DOCUMENTS = 20
TEXT_FIELDS = ("title", "company", "source_url", "license", "license_url")


@dataclass(frozen=True)
class CandidateDocument:
    """A candidate postmortem and the evidence of its reuse terms."""

    title: str
    company: str
    source_url: str
    license: str
    license_url: str
    format: str
    language: str
    reuse_policy_covers_text: bool
    retrieved_at: str
    content_sha256: str
    # The user approved ingesting this source without an explicit reuse license.
    user_approved_exception: bool = False


@dataclass(frozen=True)
class CorpusReport:
    verified: tuple[CandidateDocument, ...]
    rejected: tuple[tuple[CandidateDocument, tuple[str, ...]], ...]

    @property
    def verified_count(self) -> int:
        return len(self.verified)

    @property
    def ingestion_enabled(self) -> bool:
        return self.verified_count >= MIN_ELIGIBLE_DOCUMENTS


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _is_http_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _is_timestamp(value: str) -> bool:
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def _is_sha256(value: str) -> bool:
    return len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def find_problems(candidate: CandidateDocument) -> tuple[str, ...]:
    """Return the reasons a candidate is not eligible; empty means eligible."""
    problems = [
        f"missing {field}"
        for field in TEXT_FIELDS
        if not getattr(candidate, field).strip()
    ]
    for field in ("source_url", "license_url"):
        value = getattr(candidate, field)
        if value.strip() and not _is_http_url(value):
            problems.append(f"{field} is not an http(s) URL")
    if candidate.format != "markdown":
        problems.append("source is not plain Markdown")
    if candidate.language != "en":
        problems.append("document is not English")
    if not (candidate.reuse_policy_covers_text or candidate.user_approved_exception):
        problems.append("reuse policy does not explicitly cover the text")
    if not _is_timestamp(candidate.retrieved_at):
        problems.append("missing or invalid retrieved_at")
    if not _is_sha256(candidate.content_sha256):
        problems.append("missing or invalid content_sha256")
    return tuple(problems)


def evaluate_corpus(candidates: Sequence[CandidateDocument]) -> CorpusReport:
    verified: list[CandidateDocument] = []
    rejected: list[tuple[CandidateDocument, tuple[str, ...]]] = []
    seen_urls: set[str] = set()
    for candidate in candidates:
        problems = find_problems(candidate)
        if not problems and candidate.source_url in seen_urls:
            problems = ("duplicate source_url",)
        if problems:
            rejected.append((candidate, problems))
        else:
            seen_urls.add(candidate.source_url)
            verified.append(candidate)
    return CorpusReport(tuple(verified), tuple(rejected))


def _candidate_from_json(raw: dict[str, Any]) -> CandidateDocument:
    def text(key: str) -> str:
        value = raw.get(key, "")
        return value if isinstance(value, str) else ""

    return CandidateDocument(
        title=text("title"),
        company=text("company"),
        source_url=text("source_url"),
        license=text("license"),
        license_url=text("license_url"),
        format=text("format"),
        language=text("language"),
        reuse_policy_covers_text=raw.get("reuse_policy_covers_text") is True,
        retrieved_at=text("retrieved_at"),
        content_sha256=text("content_sha256"),
        user_approved_exception=raw.get("user_approved_exception") is True,
    )


def load_manifest(path: Path = MANIFEST_PATH) -> list[CandidateDocument]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [_candidate_from_json(raw) for raw in cast(list[Any], data["candidates"])]


def require_ingestion_enabled(path: Path = MANIFEST_PATH) -> tuple[CandidateDocument, ...]:
    """Return verified documents, or raise if the corpus gate is closed."""
    report = evaluate_corpus(load_manifest(path))
    if not report.ingestion_enabled:
        raise RuntimeError(format_report(report))
    return report.verified


def format_report(report: CorpusReport) -> str:
    status = "enabled" if report.ingestion_enabled else "DISABLED"
    lines = [
        f"Verified {report.verified_count} of {MIN_ELIGIBLE_DOCUMENTS} required "
        f"eligible documents; ingestion {status}.",
    ]
    for candidate in report.verified:
        lines.append(f"  verified: {candidate.company} - {candidate.title}")
    for candidate, problems in report.rejected:
        label = candidate.title or candidate.source_url or "(unnamed candidate)"
        lines.append(f"  rejected: {label}: {'; '.join(problems)}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    path = Path(args[0]) if args else MANIFEST_PATH
    report = evaluate_corpus(load_manifest(path))
    print(format_report(report))
    return 0 if report.ingestion_enabled else 1


if __name__ == "__main__":
    raise SystemExit(main())
