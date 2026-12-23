"""Corpus manifest validation and the ingestion gate.

License data is recorded for transparency but never restricts ingestion: any
structurally valid manifest entry counts toward the approved corpus.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import cast
from urllib.parse import urlparse

from incident_rag import telemetry
from incident_rag.paths import PROJECT_ROOT

MANIFEST_PATH = PROJECT_ROOT / "corpus" / "manifest.json"
DAN_LUU_DISCOVERY_URL = "https://github.com/danluu/post-mortems"
MIN_APPROVED_DOCUMENTS = 20
MAX_APPROVED_DOCUMENTS = 30
REQUIRED_METADATA_FIELDS = ("title", "company", "source_url")


class SourceFormat(str, Enum):
    MARKDOWN = "markdown"
    HTML = "html"


@dataclass(frozen=True)
class ReuseTerms:
    license: str | None = None
    license_url: str | None = None
    covers_text: bool = False


@dataclass(frozen=True)
class CandidateDocument:
    """A candidate postmortem and the evidence of its reuse terms."""

    title: str
    company: str
    source_url: str
    reuse_terms: ReuseTerms
    format: SourceFormat
    language: str
    retrieved_at: str
    content_sha256: str
    discovery_url: str | None = None
    fetch_url: str | None = None
    allowed_users: tuple[str, ...] = ()


@dataclass(frozen=True)
class CorpusReport:
    licensed: tuple[CandidateDocument, ...]
    unlicensed: tuple[CandidateDocument, ...]
    rejected: tuple[tuple[CandidateDocument, tuple[str, ...]], ...]

    @property
    def licensed_count(self) -> int:
        return len(self.licensed)

    @property
    def approved_documents(self) -> tuple[CandidateDocument, ...]:
        return self.licensed + self.unlicensed

    @property
    def approved_count(self) -> int:
        return len(self.approved_documents)

    @property
    def ingestion_enabled(self) -> bool:
        return MIN_APPROVED_DOCUMENTS <= self.approved_count <= MAX_APPROVED_DOCUMENTS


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
    """Return reasons a candidate cannot pass the approved corpus gate."""
    problems = [
        f"missing {field}"
        for field in REQUIRED_METADATA_FIELDS
        if not getattr(candidate, field).strip()
    ]
    terms = candidate.reuse_terms
    for field, value in (
        ("source_url", candidate.source_url),
        ("license_url", terms.license_url),
        ("discovery_url", candidate.discovery_url),
        ("fetch_url", candidate.fetch_url),
    ):
        if value and not _is_http_url(value):
            problems.append(f"{field} is not an http(s) URL")
    if urlparse(candidate.source_url).hostname == "web.archive.org":
        problems.append("source_url is not canonical; put the archive URL in fetch_url")
    if terms.license_url == DAN_LUU_DISCOVERY_URL:
        problems.append("discovery-list URL is not a license URL")
    if candidate.language != "en":
        problems.append("document is not English")
    if terms.covers_text:
        if not terms.license or not terms.license.strip():
            problems.append("missing license")
        if not terms.license_url or not terms.license_url.strip():
            problems.append("missing license_url")
    if not _is_timestamp(candidate.retrieved_at):
        problems.append("missing or invalid retrieved_at")
    if not _is_sha256(candidate.content_sha256):
        problems.append("missing or invalid content_sha256")
    users: object = candidate.allowed_users
    if not isinstance(users, tuple) or not all(
        isinstance(user, str) and user.strip() for user in users
    ):
        problems.append("allowed_users must be a list of non-empty strings")
    return tuple(problems)


def evaluate_corpus(candidates: Sequence[CandidateDocument]) -> CorpusReport:
    licensed: list[CandidateDocument] = []
    unlicensed: list[CandidateDocument] = []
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
            if candidate.reuse_terms.covers_text:
                licensed.append(candidate)
            else:
                unlicensed.append(candidate)
    return CorpusReport(tuple(licensed), tuple(unlicensed), tuple(rejected))


def _candidate_from_json(raw: object) -> CandidateDocument:
    if not isinstance(raw, dict):
        raise ValueError("each manifest candidate must be an object")
    data = raw

    def text(key: str) -> str:
        value: object = data.get(key, "")
        if not isinstance(value, str):
            raise ValueError(f"{key} must be a string")
        return value

    def optional_text(key: str) -> str | None:
        value: object = data.get(key)
        if value is not None and not isinstance(value, str):
            raise ValueError(f"{key} must be a string or null")
        return value

    def flag(key: str) -> bool:
        value: object = data.get(key, False)
        if not isinstance(value, bool):
            raise ValueError(f"{key} must be a boolean")
        return value

    def users() -> tuple[str, ...]:
        # A malformed value is kept as-is so find_problems rejects it, never treated as empty.
        value: object = data.get("allowed_users")
        if value is None:
            return ()
        if isinstance(value, list):
            return tuple(value)
        return cast(tuple[str, ...], value)

    return CandidateDocument(
        title=text("title"),
        company=text("company"),
        source_url=text("source_url"),
        reuse_terms=ReuseTerms(
            license=optional_text("license"),
            license_url=optional_text("license_url"),
            covers_text=flag("reuse_policy_covers_text"),
        ),
        format=SourceFormat(text("format")),
        language=text("language"),
        retrieved_at=text("retrieved_at"),
        content_sha256=text("content_sha256"),
        discovery_url=optional_text("discovery_url"),
        fetch_url=optional_text("fetch_url"),
        allowed_users=users(),
    )


def load_manifest(path: Path = MANIFEST_PATH) -> list[CandidateDocument]:
    data: object = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("candidates"), list):
        raise ValueError("manifest must be an object containing a candidates list")
    return [_candidate_from_json(raw) for raw in data["candidates"]]


def load_manifest_users(path: Path = MANIFEST_PATH) -> tuple[str, ...]:
    """Return sorted unique users from a valid manifest."""
    candidates = load_manifest(path)
    if any(find_problems(candidate) for candidate in candidates):
        raise ValueError("Invalid manifest")
    return tuple(
        sorted(
            {
                user
                for document in candidates
                for user in document.allowed_users
            }
        )
    )


def save_manifest(candidates: Sequence[CandidateDocument], path: Path) -> None:
    """Write a new manifest without overwriting an existing reviewed file."""
    records = [
        {
            "title": candidate.title,
            "company": candidate.company,
            "source_url": candidate.source_url,
            "license": candidate.reuse_terms.license,
            "license_url": candidate.reuse_terms.license_url,
            "format": candidate.format.value,
            "language": candidate.language,
            "reuse_policy_covers_text": candidate.reuse_terms.covers_text,
            "retrieved_at": candidate.retrieved_at,
            "content_sha256": candidate.content_sha256,
            "discovery_url": candidate.discovery_url,
            "fetch_url": candidate.fetch_url,
            "allowed_users": list(candidate.allowed_users),
        }
        for candidate in candidates
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as output:
        json.dump({"candidates": records}, output, indent=2)
        output.write("\n")


def require_ingestion_enabled(path: Path = MANIFEST_PATH) -> tuple[CandidateDocument, ...]:
    """Return the approved documents, or raise unless 20 to 30 are approved."""
    report = evaluate_corpus(load_manifest(path))
    if not report.ingestion_enabled:
        raise RuntimeError(format_report(report))
    return report.approved_documents


def _telemetry_reason(problem: str) -> str:
    fixed_reasons = {
        "duplicate source_url": "duplicate_source",
        "source_url is not canonical; put the archive URL in fetch_url": "noncanonical_source",
        "discovery-list URL is not a license URL": "invalid_license_provenance",
        "document is not English": "unsupported_language",
        "missing or invalid retrieved_at": "invalid_timestamp",
        "missing or invalid content_sha256": "invalid_content_hash",
        "allowed_users must be a list of non-empty strings": "invalid_access_list",
    }
    if problem in fixed_reasons:
        return fixed_reasons[problem]
    if problem.endswith("is not an http(s) URL"):
        return "invalid_url"
    if problem in {"missing license", "missing license_url"}:
        return "invalid_license"
    return "invalid_metadata"


@telemetry.traced("corpus.verification")
def verify_corpus(path: Path = MANIFEST_PATH) -> CorpusReport:
    with telemetry.operation("corpus.manifest_load"):
        candidates = load_manifest(path)
    with telemetry.operation("corpus.gate") as span:
        report = evaluate_corpus(candidates)
        span.set_attributes(
            {
                "candidate_count": len(candidates),
                "source_count": report.approved_count,
                "skipped_count": len(report.rejected),
                "ingestion_enabled": report.ingestion_enabled,
            }
        )
        reason_counts: dict[str, int] = {}
        for _, problems in report.rejected:
            for reason in {_telemetry_reason(problem) for problem in problems}:
                reason_counts[reason] = reason_counts.get(reason, 0) + 1
        for reason, count in sorted(reason_counts.items()):
            telemetry.event(
                "operation.diagnostic",
                attributes={"reason": reason, "skipped_count": count},
            )
    return report


def format_report(report: CorpusReport) -> str:
    status = "enabled" if report.ingestion_enabled else "DISABLED"
    lines = [
        f"{report.licensed_count} documents with a recorded license; "
        f"{len(report.unlicensed)} with unverified reuse terms.",
        f"Approved {report.approved_count} of {MIN_APPROVED_DOCUMENTS} required "
        f"documents (at most {MAX_APPROVED_DOCUMENTS}); ingestion {status}.",
    ]
    for label, candidates in (("licensed", report.licensed), ("unlicensed", report.unlicensed)):
        for candidate in candidates:
            lines.append(
                f"  {label}: {candidate.company} - {candidate.title} "
                f"({candidate.source_url}; upstream {candidate.format.value})"
            )
    for candidate, problems in report.rejected:
        label = candidate.title or candidate.source_url or "(unnamed candidate)"
        lines.append(f"  rejected: {label}: {'; '.join(problems)}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", nargs="?", type=Path, default=MANIFEST_PATH)
    args = parser.parse_args(argv)
    try:
        telemetry.initialize()
    except telemetry.TelemetryConfigurationError:
        print("error: Telemetry configuration is invalid.", file=sys.stderr)
        return 1
    report: CorpusReport | None = None
    error_message: str | None = None
    with telemetry.operation("cli.corpus_verification", expose_id=True) as span:
        try:
            report = verify_corpus(args.manifest)
        except (OSError, ValueError) as error:
            span.set_outcome("error")
            span.set_error(error)
            error_message = str(error)
        else:
            print(format_report(report))
    if error_message is not None:
        parser.error(error_message)
    if report is None:
        return 1
    return 0 if report.ingestion_enabled else 1


if __name__ == "__main__":
    raise SystemExit(main())
