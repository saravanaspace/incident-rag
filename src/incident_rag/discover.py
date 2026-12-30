"""Propose usable postmortems from Dan Luu's list for manual review.

Discovery records unknown reuse terms and the actual upstream format. It does
not add entries to the reviewed manifest, cache source text, or replace it.
"""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
import urllib.request
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urldefrag, urlparse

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
MIN_TEXT_CHARS = 1_500
SKIPPED_CATEGORIES = {"Table of Contents", "Other lists of postmortems", "Analysis", "Contributors"}
EXCLUDED_URLS = {
    "https://en.wikipedia.org/wiki/Northeast_blackout_of_2003",
    "https://en.wikipedia.org/wiki/Cluster_%28spacecraft%29?oldid=217305667",
    "https://datatracker.ietf.org/doc/html/rfc789.html",
    "https://blog.thousandeyes.com/steam-outage-monitor-data-center-connectivity/",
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
    language: str | None = None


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
    """Order every entry round-robin across categories."""
    queues: dict[str, deque[ListEntry]] = {}
    for entry in entries:
        queues.setdefault(entry.category, deque()).append(entry)
    ordered: list[ListEntry] = []
    while any(queues.values()):
        for queue in queues.values():
            if queue:
                ordered.append(queue.popleft())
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


def is_english_source(source: FetchedSource, title: str) -> bool:
    language = source.language
    if source.format == SourceFormat.HTML:
        soup = BeautifulSoup(source.text, "html.parser")
        html_tag = soup.find("html")
        page_language = html_tag.get("lang") if html_tag else None
        if isinstance(page_language, str) and page_language.strip():
            language = page_language
    if language and language.split("-", maxsplit=1)[0].lower() != "en":
        return False
    letters = [character for character in title if character.isalpha()]
    non_latin = sum(
        not unicodedata.name(character, "").startswith("LATIN ") for character in letters
    )
    return not letters or non_latin <= len(letters) / 2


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
        language = response.headers.get("Content-Language")
        if language:
            language = language.split(",", maxsplit=1)[0].strip()
        return FetchedSource(response.read().decode(charset), source_format, language or None)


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
def discover(limit: int | None = None) -> list[CandidateDocument]:
    if limit is not None and limit <= 0:
        raise ValueError("discovery limit must be positive")
    candidates: list[CandidateDocument] = []
    skipped = fetched = 0
    seen_source_urls: set[str] = set()
    with telemetry.operation("discovery.list_fetch"):
        listing = fetch(LIST_URL)
    with telemetry.operation("discovery.list_parse"):
        entries = select_diverse(parse_list(listing.text))
    for ordinal, entry in enumerate(entries, start=1):
        if limit is not None and len(candidates) >= limit:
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
            if not is_english_source(source, title):
                telemetry.event(
                    "operation.skipped",
                    operation_name="discovery.candidate",
                    attributes={"ordinal": ordinal, "reason": "unsupported_language"},
                )
                candidate_span.set_outcome("partial")
                skipped += 1
                print(f"skip {entry.url}: source is not English", file=sys.stderr)
                continue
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
            candidate = build_candidate(entry, title, text, source.format)
            source_identity = urldefrag(candidate.source_url).url
            if source_identity in seen_source_urls:
                telemetry.event(
                    "operation.skipped",
                    operation_name="discovery.candidate",
                    attributes={"ordinal": ordinal, "reason": "duplicate_source"},
                )
                candidate_span.set_outcome("partial")
                skipped += 1
                continue
            seen_source_urls.add(source_identity)
            candidates.append(candidate)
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
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="maximum number of usable proposals (default: all)",
    )
    parser.add_argument("--output", type=Path, default=CANDIDATES_PATH)
    args = parser.parse_args(argv)
    if args.limit is not None and args.limit <= 0:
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
