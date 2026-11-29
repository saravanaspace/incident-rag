"""Discover candidate postmortems from Dan Luu's list and cache them as Markdown.

The list is a discovery index only. Linked pages carry no stated reuse terms, so
every entry produced here is recorded as a user-approved exception rather than
as licensed content. Cached text stays under ``data/cache/`` and is not committed.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import urllib.request
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup
from markdownify import markdownify

from incident_rag.corpus import MANIFEST_PATH, CandidateDocument, content_hash
from incident_rag.paths import SOURCE_CACHE_DIR

LIST_URL = "https://raw.githubusercontent.com/danluu/post-mortems/master/README.md"
LIST_LICENSE_URL = "https://github.com/danluu/post-mortems"
UNLICENSED = "None stated (user-approved exception)"
MAX_PER_COMPANY = 2
MIN_TEXT_CHARS = 1_500
SKIPPED_CATEGORIES = {"Table of Contents", "Other lists of postmortems", "Analysis", "Contributors"}
# Pages reviewed and rejected: status dashboards and encyclopedia articles.
EXCLUDED_URLS = {
    "https://status.circleci.com/incidents/8rklh3qqckp1",
    "https://en.wikipedia.org/wiki/Northeast_blackout_of_2003",
    "https://status.cloud.google.com/incidents/fmEL9i2fArADKawkZAa2",
}
# Pages whose HTML title is a generic site name rather than the article title.
TITLE_OVERRIDES = {
    "https://web.archive.org/web/20211201033341/https://codeascraft.com/2012/01/23/solr-bittorrent-index-replication/": "Turbocharging Solr Index Replication with BitTorrent",
    "https://dougseven.com/2014/04/17/knightmare-a-devops-cautionary-tale/": "Knightmare: A DevOps Cautionary Tale",
}
ENTRY = re.compile(r"^\[([^\]]+)\]\((https?://[^)\s]+)\)\.\s*(.*)$")


@dataclass(frozen=True)
class ListEntry:
    company: str
    url: str
    summary: str
    category: str


def parse_list(markdown: str) -> list[ListEntry]:
    entries: list[ListEntry] = []
    category = ""
    for line in markdown.splitlines():
        if line.startswith("## "):
            category = line[3:].strip()
            continue
        match = ENTRY.match(line)
        if match and category and category not in SKIPPED_CATEGORIES:
            entries.append(ListEntry(match[1], match[2], match[3], category))
    return entries


def select_diverse(entries: Sequence[ListEntry]) -> list[ListEntry]:
    """Order entries round-robin across categories, capping each company."""
    queues: dict[str, list[ListEntry]] = {}
    for entry in entries:
        queues.setdefault(entry.category, []).append(entry)
    per_company: dict[str, int] = {}
    ordered: list[ListEntry] = []
    while any(queues.values()):
        for queue in queues.values():
            while queue:
                entry = queue.pop(0)
                if per_company.get(entry.company, 0) < MAX_PER_COMPANY:
                    per_company[entry.company] = per_company.get(entry.company, 0) + 1
                    ordered.append(entry)
                    break
    return ordered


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


def fetch(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "incident-rag-corpus/0.1"})
    with urllib.request.urlopen(request, timeout=30) as response:
        charset = response.headers.get_content_charset() or "utf-8"
        return str(response.read().decode(charset, errors="replace"))


def build_candidate(entry: ListEntry, title: str, text: str) -> CandidateDocument:
    return CandidateDocument(
        title=title or f"{entry.company} postmortem",
        company=entry.company,
        source_url=entry.url,
        license=UNLICENSED,
        license_url=LIST_LICENSE_URL,
        format="markdown",
        language="en",
        reuse_policy_covers_text=False,
        retrieved_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        content_sha256=content_hash(text),
        user_approved_exception=True,
    )


def discover(limit: int, cache_dir: Path = SOURCE_CACHE_DIR) -> list[CandidateDocument]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    candidates: list[CandidateDocument] = []
    for entry in select_diverse(parse_list(fetch(LIST_URL))):
        if entry.url in EXCLUDED_URLS:
            continue
        if len(candidates) >= limit:
            break
        try:
            title, text = html_to_markdown(fetch(entry.url))
        except Exception as error:  # unreachable or malformed pages are skipped
            print(f"skip {entry.url}: {error}", file=sys.stderr)
            continue
        if len(text) < MIN_TEXT_CHARS:
            print(f"skip {entry.url}: too little text", file=sys.stderr)
            continue
        candidate = build_candidate(entry, TITLE_OVERRIDES.get(entry.url, title), text)
        name = hashlib.sha256(entry.url.encode()).hexdigest()[:16]
        (cache_dir / f"{name}.md").write_text(text, encoding="utf-8")
        candidates.append(candidate)
    return candidates


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    limit = int(args[0]) if args else 24
    found = discover(limit)
    data: dict[str, Any] = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    kept = [c for c in data["candidates"] if not c.get("user_approved_exception")]
    data["candidates"] = kept + [asdict(c) for c in found]
    MANIFEST_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Added {len(found)} Dan Luu-sourced candidates; {len(kept)} licensed kept.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
