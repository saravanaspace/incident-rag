import urllib.request
from email.message import Message
from io import BytesIO
from pathlib import Path
from urllib.error import URLError

import incident_rag.corpus as corpus
import incident_rag.discover as discover
import pytest

LISTING = """# A List of Post-mortems!

## Table of Contents

[Skipped](https://example.com/toc). Not an entry.

## Config Errors

[Acme](https://acme.example/a). Bad config.

[Acme](https://acme.example/b). Another.

[Acme](https://acme.example/c). Third.

## Database

[Beta](https://beta.example/a). Lost data.

## Analysis

[Gamma](https://gamma.example/a). Not a postmortem.
"""


def test_parse_list_reads_entries_and_skips_non_postmortem_sections() -> None:
    entries = discover.parse_list(LISTING)
    assert [(e.company, e.category) for e in entries] == [
        ("Acme", "Config Errors"),
        ("Acme", "Config Errors"),
        ("Acme", "Config Errors"),
        ("Beta", "Database"),
    ]


def test_select_diverse_alternates_categories_and_caps_companies() -> None:
    selected = discover.select_diverse(discover.parse_list(LISTING))
    assert [e.url for e in selected] == [
        "https://acme.example/a",
        "https://beta.example/a",
        "https://acme.example/b",
    ]


def test_html_to_markdown_extracts_article_text() -> None:
    html = (
        "<html><head><title>T</title></head><body><nav>menu</nav>"
        "<article><h1>Outage</h1><p>A <b>bad</b> deploy.</p></article>"
        "<script>x()</script></body></html>"
    )
    title, text = discover.html_to_markdown(html)
    assert title == "Outage"
    assert "menu" not in text and "x()" not in text
    assert "A **bad** deploy." in text


def test_discovered_candidate_is_unreviewed_with_unknown_license() -> None:
    candidate = discover.build_candidate(
        discover.parse_list(LISTING)[0], "Title", "body", corpus.SourceFormat.HTML
    )
    assert not candidate.user_approved_exception
    assert candidate.reuse_terms == corpus.ReuseTerms()
    assert candidate.discovery_url == corpus.DAN_LUU_DISCOVERY_URL
    assert candidate.format == corpus.SourceFormat.HTML
    assert corpus.find_problems(candidate)


def test_archived_candidate_records_publisher_and_fetch_urls() -> None:
    publisher = "https://example.com/outage"
    archive = f"https://web.archive.org/web/20200101/{publisher}"
    entry = discover.ListEntry("Example", archive, "Outage", "Database")
    candidate = discover.build_candidate(entry, "Title", "body", corpus.SourceFormat.HTML)
    assert candidate.source_url == publisher
    assert candidate.fetch_url == archive


def test_discovery_writes_separate_unreviewed_proposals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    reviewed = tmp_path / "reviewed.json"
    reviewed.write_text("reviewed corpus")
    monkeypatch.setattr(discover, "MANIFEST_PATH", reviewed)
    candidate = discover.build_candidate(
        discover.parse_list(LISTING)[0], "Title", "body", corpus.SourceFormat.HTML
    )
    monkeypatch.setattr(discover, "discover", lambda limit: [candidate])
    output = tmp_path / "proposals.json"
    assert discover.main(["--limit", "1", "--output", str(output)]) == 0
    proposals = corpus.load_manifest(output)
    assert not proposals[0].user_approved_exception
    assert reviewed.read_text() == "reviewed corpus"
    assert {path.name for path in tmp_path.iterdir()} == {"reviewed.json", "proposals.json"}
    assert "unreviewed candidates" in capsys.readouterr().out


@pytest.mark.parametrize("output_name", ["reviewed.json", "existing-proposals.json"])
def test_discovery_refuses_to_replace_existing_manifests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, output_name: str
) -> None:
    reviewed = tmp_path / "reviewed.json"
    reviewed.write_text("reviewed corpus")
    output = tmp_path / output_name
    output.write_text("existing data")
    monkeypatch.setattr(discover, "MANIFEST_PATH", reviewed)

    def must_not_discover(limit: int) -> list[corpus.CandidateDocument]:
        pytest.fail("refused outputs must be checked before fetching")

    monkeypatch.setattr(discover, "discover", must_not_discover)
    with pytest.raises(SystemExit) as error:
        discover.main(["--output", str(output)])
    assert error.value.code == 2
    assert output.read_text() == "existing data"


def test_discovery_logs_unreachable_pages_and_continues(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fake_fetch(url: str) -> discover.FetchedSource:
        if url == discover.LIST_URL:
            return discover.FetchedSource(LISTING, corpus.SourceFormat.MARKDOWN)
        if url == "https://acme.example/a":
            raise URLError("unreachable")
        return discover.FetchedSource(
            "<article><h1>Outage</h1><p>" + "incident " * 200 + "</p></article>",
            corpus.SourceFormat.HTML,
        )

    monkeypatch.setattr(discover, "fetch", fake_fetch)
    candidates = discover.discover(1)
    assert len(candidates) == 1
    assert candidates[0].company == "Beta"
    assert "skip https://acme.example/a: <urlopen error unreachable>" in capsys.readouterr().err


def test_unexpected_discovery_errors_are_not_swallowed(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken_fetch(url: str) -> discover.FetchedSource:
        if url == discover.LIST_URL:
            return discover.FetchedSource(LISTING, corpus.SourceFormat.MARKDOWN)
        raise RuntimeError("programming error")

    monkeypatch.setattr(discover, "fetch", broken_fetch)
    with pytest.raises(RuntimeError, match="programming error"):
        discover.discover(1)


def test_discovery_rejects_nonpositive_limit() -> None:
    with pytest.raises(ValueError, match="positive"):
        discover.discover(0)


class _Response(BytesIO):
    def __init__(self, content_type: str) -> None:
        super().__init__(b"# Outage\n\nIncident details.\n")
        self.headers = Message()
        self.headers["Content-Type"] = content_type


@pytest.mark.parametrize(
    ("url", "content_type", "source_format"),
    [
        ("https://example.com/outage", "text/html", corpus.SourceFormat.HTML),
        ("https://example.com/outage.md", "text/html", corpus.SourceFormat.HTML),
        ("https://example.com/outage.md", "text/plain", corpus.SourceFormat.MARKDOWN),
        ("https://example.com/outage", "text/markdown", corpus.SourceFormat.MARKDOWN),
    ],
)
def test_fetch_preserves_the_upstream_format(
    monkeypatch: pytest.MonkeyPatch,
    url: str,
    content_type: str,
    source_format: corpus.SourceFormat,
) -> None:
    monkeypatch.setattr(
        urllib.request, "urlopen", lambda request, timeout: _Response(content_type)
    )
    source = discover.fetch(url)
    assert source.format == source_format
    assert source.text == "# Outage\n\nIncident details.\n"


def test_fetch_rejects_unsupported_content_instead_of_labelling_it_html(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda request, timeout: _Response("application/pdf"),
    )
    with pytest.raises(ValueError, match="unsupported source content type: application/pdf"):
        discover.fetch("https://example.com/outage")


def test_native_markdown_is_not_converted_or_automatically_approved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    text = "# Outage\n\n" + "incident " * 200 + "\n"

    def fake_fetch(url: str) -> discover.FetchedSource:
        return discover.FetchedSource(
            LISTING if url == discover.LIST_URL else text, corpus.SourceFormat.MARKDOWN
        )

    monkeypatch.setattr(discover, "fetch", fake_fetch)
    candidate = discover.discover(1)[0]
    assert candidate.title == "Outage"
    assert candidate.format == corpus.SourceFormat.MARKDOWN
    assert candidate.content_sha256 == corpus.content_hash(text)
    assert not candidate.user_approved_exception
    assert corpus.find_problems(candidate) == (
        "reuse policy does not explicitly cover the text",
    )


def test_empty_discovery_fails_without_writing_proposals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(discover, "discover", lambda limit: [])
    output = tmp_path / "proposals.json"
    with pytest.raises(SystemExit) as error:
        discover.main(["--output", str(output)])
    assert error.value.code == 2
    assert not output.exists()
