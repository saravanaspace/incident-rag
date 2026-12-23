"""Propose diverse postmortems from Dan Luu's list for manual review.

Discovery records unknown reuse terms and the actual upstream format. It does
not add entries to the reviewed manifest, cache source text, or replace it.
"""

from __future__ import annotations

import argparse
import re
import sys
import urllib.request
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from bs4 import BeautifulSoup
from markdownify import markdownify

from incident_rag.corpus import (
    DAN_LUU_DISCOVERY_URL,
    MANIFEST_PATH,
    CandidateDocument,
    ReuseTerms,
    SourceFormat,
    content_hash,
    save_manifest,
)
from incident_rag import telemetry
from incident_rag.paths import DATA_DIR

LIST_URL = "https://raw.githubusercontent.com/danluu/post-mortems/master/README.md"
CANDIDATES_PATH = DATA_DIR / "corpus-candidates.json"
MAX_PER_COMPANY = 2
MIN_TEXT_CHARS = 1_500
SKIPPED_CATEGORIES = {"Table of Contents", "Other lists of postmortems", "Analysis", "Contributors"}
EXCLUDED_URLS = {
    "https://status.circleci.com/incidents/8rklh3qqckp1",
    "https://en.wikipedia.org/wiki/Northeast_blackout_of_2003",
    "https://status.cloud.google.com/incidents/fmEL9i2fArADKawkZAa2",
}
TITLE_OVERRIDES = {
    "https://web.archive.org/web/20211201033341/https://codeascraft.com/2012/01/23/solr-bittorrent-index-replication/": "Turbocharging Solr Index Replication with BitTorrent",
    "https://dougseven.com/2014/04/17/knightmare-a-devops-cautionary-tale/": "Knightmare: A DevOps Cautionary Tale",
}
LIST_ENTRY = re.compile(r"^\[([^\]]+)\]\((https?://[^)\s]+)\)\.\s*(.*)$")
ARCHIVED_SOURCE = re.compile(r"^https?://web\.archive\.org/web/[^/]+/(https?://.+)$")


@dataclass(frozen=True)
class ListEntry:
    company: str
    url: str
    summary: str
    category: str


@dataclass(frozen=True)
class FetchedSource:
    text: str
    format: SourceFormat


def parse_list(markdown: str) -> list[ListEntry]:
    entries: list[ListEntry] = []
    category = ""
    for line in markdown.splitlines():
        if line.startswith("## "):
            category = line[3:].strip()
            continue
        match = LIST_ENTRY.match(line)
        if match and category and category not in SKIPPED_CATEGORIES:
            entries.append(ListEntry(match[1], match[2], match[3], category))
    return entries


def select_diverse(entries: Sequence[ListEntry]) -> list[ListEntry]:
    """Order entries round-robin across categories, capping each company."""
    queues: dict[str, deque[ListEntry]] = {}
    for entry in entries:
        queues.setdefault(entry.category, deque()).append(entry)
    per_company: dict[str, int] = {}
    ordered: list[ListEntry] = []
    while any(queues.values()):
        for queue in queues.values():
            while queue:
                entry = queue.popleft()
                if per_company.get(entry.company, 0) < MAX_PER_COMPANY:
                    per_company[entry.company] = per_company.get(entry.company, 0) + 1
                    ordered.append(entry)
                    break
    return ordered


def canonical_source_url(url: str) -> str:
    match = ARCHIVED_SOURCE.match(url)
    return match[1] if match else url


def html_to_markdown(html: str) -> tuple[str, str]:
    """Return the page title and its main content as plain Markdown."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form", "svg"]):
        tag.decompose()
    heading = soup.find("h1") or soup.find("title")
    title = heading.get_text(" ", strip=True) if heading else ""
    root = soup.find("article") or soup.find("main") or soup.body or soup
    text = markdownify(str(root), heading_style="ATX", strip=["img", "picture"])
    return title, re.sub(r"\n{3,}", "\n\n", text).strip()


def fetch(url: str) -> FetchedSource:
    request = urllib.request.Request(url, headers={"User-Agent": "incident-rag-corpus/0.1"})
    with urllib.request.urlopen(request, timeout=30) as response:
        content_type = response.headers.get_content_type()
        if content_type in ("text/html", "application/xhtml+xml"):
            source_format = SourceFormat.HTML
        elif content_type in ("text/markdown", "text/x-markdown") or (
            content_type == "text/plain" and urlparse(url).path.lower().endswith(".md")
        ):
            source_format = SourceFormat.MARKDOWN
        else:
            raise ValueError(f"unsupported source content type: {content_type}")
        charset = response.headers.get_content_charset() or "utf-8"
        return FetchedSource(response.read().decode(charset), source_format)


def build_candidate(
    entry: ListEntry, title: str, text: str, source_format: SourceFormat
) -> CandidateDocument:
    source_url = canonical_source_url(entry.url)
    return CandidateDocument(
        title=title,
        company=entry.company,
        source_url=source_url,
        reuse_terms=ReuseTerms(),
        format=source_format,
        language="en",
        retrieved_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        content_sha256=content_hash(text),
        discovery_url=DAN_LUU_DISCOVERY_URL,
        fetch_url=entry.url if source_url != entry.url else None,
    )


@telemetry.traced("discovery.run")
def discover(limit: int) -> list[CandidateDocument]:
    if limit <= 0:
        raise ValueError("discovery limit must be positive")
    candidates: list[CandidateDocument] = []
    skipped = fetched = 0
    with telemetry.operation("discovery.list_fetch"):
        listing = fetch(LIST_URL)
    with telemetry.operation("discovery.list_parse"):
        entries = select_diverse(parse_list(listing.text))
    for ordinal, entry in enumerate(entries, start=1):
        if len(candidates) >= limit:
            break
        if entry.url in EXCLUDED_URLS:
            telemetry.event(
                "operation.skipped",
                operation_name="discovery.candidate",
                attributes={"ordinal": ordinal, "reason": "excluded_candidate"},
            )
            skipped += 1
            continue
        with telemetry.operation("discovery.candidate", {"ordinal": ordinal}) as candidate_span:
            try:
                with telemetry.operation("discovery.fetch") as fetch_span:
                    try:
                        source = fetch(entry.url)
                    except (OSError, ValueError):
                        fetch_span.set_attributes({"reason": "fetch_failed"})
                        raise
            except (OSError, ValueError) as error:
                telemetry.event(
                    "operation.skipped",
                    operation_name="discovery.candidate",
                    attributes={"ordinal": ordinal, "reason": "fetch_failed"},
                )
                candidate_span.set_outcome("partial")
                skipped += 1
                print(f"skip {entry.url}: {error}", file=sys.stderr)
                continue
            fetched += 1
            if source.format == SourceFormat.HTML:
                with telemetry.operation("discovery.conversion"):
                    title, text = html_to_markdown(source.text)
            else:
                telemetry.event(
                    "operation.skipped",
                    operation_name="discovery.conversion",
                    attributes={"ordinal": ordinal, "reason": "not_applicable"},
                )
                text = source.text
                title = next(
                    (line[2:].strip() for line in text.splitlines() if line.startswith("# ")),
                    "",
                )
            title = TITLE_OVERRIDES.get(entry.url, title)
            if not title or len(text) < MIN_TEXT_CHARS:
                telemetry.event(
                    "operation.skipped",
                    operation_name="discovery.candidate",
                    attributes={"ordinal": ordinal, "reason": "source_unusable"},
                )
                candidate_span.set_outcome("partial")
                skipped += 1
                print(f"skip {entry.url}: missing title or too little text", file=sys.stderr)
                continue
            candidates.append(build_candidate(entry, title, text, source.format))
    telemetry.set_current_attributes(
        {
            "candidate_count": len(candidates),
            "skipped_count": skipped,
            "source_count": fetched,
        }
    )
    return candidates


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=24)
    parser.add_argument("--output", type=Path, default=CANDIDATES_PATH)
    args = parser.parse_args(argv)
    if args.limit <= 0:
        parser.error("--limit must be positive")
    if args.output.resolve() == MANIFEST_PATH.resolve():
        parser.error("discovery cannot write the reviewed manifest")
    if args.output.exists():
        parser.error(f"output already exists; choose a new --output path: {args.output}")
    try:
        telemetry.initialize()
    except telemetry.TelemetryConfigurationError:
        print("error: Telemetry configuration is invalid.", file=sys.stderr)
        return 1
    found: list[CandidateDocument] = []
    error_message: str | None = None
    with telemetry.operation("cli.candidate_discovery", expose_id=True) as span:
        try:
            found = discover(args.limit)
            if not found:
                raise ValueError("no usable candidates found; reviewed manifest is unchanged")
            with telemetry.operation(
                "discovery.persist", {"written_count": len(found)}
            ):
                save_manifest(found, args.output)
        except (OSError, ValueError) as error:
            span.set_outcome("error")
            span.set_error(error)
            error_message = str(error)
    if error_message is not None:
        parser.error(error_message)
    print(
        f"Wrote {len(found)} unreviewed candidates to {args.output}. "
        "Review sources and metadata before copying entries into the reviewed "
        "manifest; the reviewed manifest is unchanged."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
