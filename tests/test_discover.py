import json
import urllib.request
from email.message import Message
from io import BytesIO
from pathlib import Path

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


def test_order_round_robin_alternates_categories_without_dropping_company_entries() -> None:
    selected = discover.order_round_robin(discover.parse_list(LISTING))
    assert [e.url for e in selected] == [
        "https://acme.example/a",
        "https://beta.example/a",
        "https://acme.example/b",
        "https://acme.example/c",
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


def test_discovery_accepts_english_and_skips_declared_or_obvious_other_languages() -> None:
    english = discover.FetchedSource("Details", corpus.SourceFormat.HTML, "en-US")
    korean = discover.FetchedSource("세부 정보", corpus.SourceFormat.HTML, "ko-KR")
    french = discover.FetchedSource("<p>Détails</p>", corpus.SourceFormat.HTML, "fr")

    assert discover.is_english_source(english, "English incident report")
    assert not discover.is_english_source(korean, "Amazon service incident")
    assert not discover.is_english_source(french, "Incident report")
    assert not discover.is_english_source(
        discover.FetchedSource("<p>세부 정보</p>", corpus.SourceFormat.HTML),
        "서울 리전의 이슈 요약",
    )


def test_declared_html_language_reads_the_html_lang_attribute() -> None:
    assert discover.declared_html_language("<html lang='ko-KR'><p>x</p></html>") == "ko-KR"
    assert discover.declared_html_language("<html lang=' '><p>x</p></html>") is None
    assert discover.declared_html_language("<p>no html tag</p>") is None


def test_discovered_candidate_is_unreviewed_with_unknown_license() -> None:
    candidate = discover.build_candidate(
        discover.parse_list(LISTING)[0], "Title", "body", corpus.SourceFormat.HTML
    )
    assert candidate.reuse_terms == corpus.ReuseTerms()
    assert candidate.discovery_url == corpus.DAN_LUU_DISCOVERY_URL
    assert candidate.format == corpus.SourceFormat.HTML
    assert corpus.find_problems(candidate) == ()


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
    assert corpus.load_manifest(output) == [candidate]
    assert reviewed.read_text() == "reviewed corpus"
    assert {path.name for path in tmp_path.iterdir()} == {
        "reviewed.json",
        "proposals.json",
        "telemetry",
    }
    captured = capsys.readouterr()
    assert "unreviewed candidates" in captured.out
    assert captured.err.count("Trace ID: ") == 1
    records = [
        json.loads(line)
        for path in (tmp_path / "telemetry").glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    assert any(
        record["event"] == "operation.finished"
        and record["operation"] == "discovery.persist"
        and record["attributes"]["written_count"] == 1
        for record in records
    )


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


def test_discovery_logs_unreachable_and_reset_pages_and_continues(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    def fake_fetch(url: str) -> discover.FetchedSource:
        if url == discover.LIST_URL:
            return discover.FetchedSource(LISTING, corpus.SourceFormat.MARKDOWN)
        if url == "https://acme.example/a":
            raise ConnectionResetError("connection reset")
        return discover.FetchedSource(
            "<article><h1>Outage</h1><p>" + "incident " * 200 + "</p></article>",
            corpus.SourceFormat.HTML,
        )

    monkeypatch.setattr(discover, "fetch", fake_fetch)
    candidates = discover.discover(1)
    assert len(candidates) == 1
    assert candidates[0].company == "Beta"
    assert "skip https://acme.example/a: connection reset" in capsys.readouterr().err
    records = [
        json.loads(line)
        for path in (tmp_path / "telemetry").glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    assert any(
        record["event"] == "operation.skipped"
        and record["attributes"]["reason"] == "fetch_failed"
        and record["attributes"]["ordinal"] == 1
        for record in records
    )
    root = next(
        record
        for record in records
        if record["event"] == "operation.finished"
        and record["operation"] == "discovery.run"
    )
    candidate_ordinals = [
        record["attributes"]["ordinal"]
        for record in records
        if record["event"] == "operation.started"
        and record["operation"] == "discovery.candidate"
    ]
    assert candidate_ordinals == [1, 2]
    assert root["attributes"]["candidate_count"] == 1
    assert root["attributes"]["skipped_count"] == 1
    rendered = json.dumps(records)
    for sentinel in ("https://acme.example/a", "connection reset", "incident "):
        assert sentinel not in rendered


def test_discovery_records_excluded_and_unusable_candidates_by_ordinal(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    entries = [
        discover.ListEntry("Excluded", "https://excluded.example/pm", "", "Incidents"),
        discover.ListEntry("Short", "https://short.example/pm", "", "Incidents"),
        discover.ListEntry("Good", "https://good.example/pm", "", "Incidents"),
    ]
    fetch_calls: list[str] = []

    def fake_fetch(url: str) -> discover.FetchedSource:
        fetch_calls.append(url)
        if url == discover.LIST_URL:
            return discover.FetchedSource("list sentinel", corpus.SourceFormat.MARKDOWN)
        if url == entries[1].url:
            return discover.FetchedSource(
                "<article><h1>Short</h1><p>short body</p></article>",
                corpus.SourceFormat.HTML,
            )
        return discover.FetchedSource(
            "<article><h1>Good</h1><p>" + "long content " * 20 + "</p></article>",
            corpus.SourceFormat.HTML,
        )

    monkeypatch.setattr(discover, "fetch", fake_fetch)
    monkeypatch.setattr(discover, "parse_list", lambda _: entries)
    monkeypatch.setattr(discover, "EXCLUDED_URLS", {entries[0].url})
    monkeypatch.setattr(discover, "MIN_TEXT_CHARS", 100)

    candidates = discover.discover(1)

    assert len(candidates) == 1
    assert candidates[0].source_url == entries[2].url
    assert fetch_calls == [discover.LIST_URL, entries[1].url, entries[2].url]
    records = [
        json.loads(line)
        for path in (tmp_path / "telemetry").glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    skips = {
        (record["attributes"]["ordinal"], record["attributes"]["reason"])
        for record in records
        if record["event"] == "operation.skipped"
    }
    assert skips == {(1, "excluded_candidate"), (2, "source_unusable")}
    assert "https://excluded.example/pm" not in json.dumps(records)
    assert "https://short.example/pm" not in json.dumps(records)
    assert "short body" not in json.dumps(records)


@pytest.mark.parametrize("telemetry_mode", ["disabled", "unavailable"])
def test_discovery_keeps_fetches_unchanged_when_telemetry_is_unavailable(
    telemetry_mode: str,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    entry = discover.ListEntry("Acme", "https://acme.example/postmortem", "", "Incidents")
    fetch_calls: list[str] = []

    def fake_fetch(url: str) -> discover.FetchedSource:
        fetch_calls.append(url)
        if url == discover.LIST_URL:
            return discover.FetchedSource("list", corpus.SourceFormat.MARKDOWN)
        return discover.FetchedSource(
            "<article><h1>Acme</h1><p>" + "source content " * 120 + "</p></article>",
            corpus.SourceFormat.HTML,
        )

    monkeypatch.setattr(discover, "fetch", fake_fetch)
    monkeypatch.setattr(discover, "parse_list", lambda _: [entry])
    monkeypatch.setattr(discover, "order_round_robin", lambda entries: entries)
    if telemetry_mode == "disabled":
        monkeypatch.setenv("INCIDENT_RAG_TELEMETRY_ENABLED", "false")
        monkeypatch.setenv("INCIDENT_RAG_LOG_LEVEL", "invalid")
        monkeypatch.setenv("INCIDENT_RAG_LOG_DIR", "")
    else:
        invalid_directory = tmp_path / "not-a-directory"
        invalid_directory.write_text("sentinel", encoding="utf-8")
        monkeypatch.setenv("INCIDENT_RAG_LOG_DIR", str(invalid_directory))

    candidates = discover.discover(1)

    assert len(candidates) == 1
    assert fetch_calls == [discover.LIST_URL, entry.url]
    captured = capsys.readouterr()
    if telemetry_mode == "disabled":
        assert captured.err == ""
        assert not (tmp_path / "telemetry").exists()
    else:
        assert captured.err.count("warning: local telemetry recording unavailable") == 1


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


def test_discovery_without_limit_returns_all_distinct_sources(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entries = [
        discover.ListEntry("Acme", "https://acme.example/a", "", "Config Errors"),
        discover.ListEntry("Acme", "https://acme.example/b", "", "Database"),
        discover.ListEntry("Acme", "https://acme.example/a#section", "", "Database"),
    ]

    def fake_fetch(url: str) -> discover.FetchedSource:
        if url == discover.LIST_URL:
            return discover.FetchedSource("list", corpus.SourceFormat.MARKDOWN)
        return discover.FetchedSource(
            "<article><h1>Outage</h1><p>" + "incident " * 200 + "</p></article>",
            corpus.SourceFormat.HTML,
        )

    monkeypatch.setattr(discover, "fetch", fake_fetch)
    monkeypatch.setattr(discover, "parse_list", lambda _: entries)

    candidates = discover.discover()

    assert [candidate.source_url for candidate in candidates] == [
        "https://acme.example/a",
        "https://acme.example/b",
    ]


def test_discovery_skips_known_non_postmortem_sources(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    excluded = [
        "https://en.wikipedia.org/wiki/Northeast_blackout_of_2003",
        "https://en.wikipedia.org/wiki/Mars_Climate_Orbiter",
        "https://datatracker.ietf.org/doc/html/rfc789.html",
        "https://blog.thousandeyes.com/steam-outage-monitor-data-center-connectivity/",
        "https://github.com/valvesoftware/steam-for-linux/issues/3671",
        "http://code.google.com/p/chromium/issues/detail?id=165171",
        "https://status.circleci.com/incidents/8rklh3qqckp1",
        "https://status.cloud.google.com/incidents/fmEL9i2fArADKawkZAa2",
    ]
    non_english = "https://foreign.example/postmortem"
    good = "https://good.example/postmortem"
    entries = [
        discover.ListEntry("Excluded", url, "", "Config Errors") for url in excluded
    ] + [
        discover.ListEntry("Foreign", non_english, "", "Config Errors"),
        discover.ListEntry("Good", good, "", "Database"),
    ]
    fetch_calls: list[str] = []

    def fake_fetch(url: str) -> discover.FetchedSource:
        fetch_calls.append(url)
        if url == discover.LIST_URL:
            return discover.FetchedSource("list", corpus.SourceFormat.MARKDOWN)
        if url == non_english:
            return discover.FetchedSource(
                "<article><h1>Outage</h1><p>" + "incident " * 200 + "</p></article>",
                corpus.SourceFormat.HTML,
                "ko",
            )
        return discover.FetchedSource(
            "<article><h1>Outage</h1><p>" + "incident " * 200 + "</p></article>",
            corpus.SourceFormat.HTML,
        )

    monkeypatch.setattr(discover, "fetch", fake_fetch)
    monkeypatch.setattr(discover, "parse_list", lambda _: entries)

    candidates = discover.discover()

    assert [candidate.source_url for candidate in candidates] == [good]
    assert set(fetch_calls) == {discover.LIST_URL, non_english, good}
    assert not set(excluded) & set(fetch_calls)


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


def test_fetch_records_the_declared_html_language(monkeypatch: pytest.MonkeyPatch) -> None:
    response = _Response("text/html")
    response.seek(0)
    response.truncate()
    response.write(b"<html lang='ko'><body>x</body></html>")
    response.seek(0)
    monkeypatch.setattr(urllib.request, "urlopen", lambda request, timeout: response)
    assert discover.fetch("https://example.com/outage").language == "ko"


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
    assert corpus.find_problems(candidate) == ()


def test_empty_discovery_fails_without_writing_proposals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(discover, "discover", lambda limit: [])
    reviewed = tmp_path / "reviewed.json"
    reviewed.write_text("reviewed manifest", encoding="utf-8")
    monkeypatch.setattr(discover, "MANIFEST_PATH", reviewed)
    output = tmp_path / "proposals.json"
    with pytest.raises(SystemExit) as error:
        discover.main(["--output", str(output)])
    assert error.value.code == 2
    assert not output.exists()
    assert reviewed.read_text(encoding="utf-8") == "reviewed manifest"


def test_fetch_failure_does_not_write_candidates_or_change_reviewed_manifest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    reviewed = tmp_path / "reviewed.json"
    reviewed.write_text("reviewed manifest", encoding="utf-8")
    monkeypatch.setattr(discover, "MANIFEST_PATH", reviewed)
    monkeypatch.setattr(
        discover,
        "parse_list",
        lambda _: [discover.ListEntry("Acme", "https://acme.example/pm", "", "Incidents")],
    )

    def fail_source_fetch(url: str) -> discover.FetchedSource:
        if url == discover.LIST_URL:
            return discover.FetchedSource("list", corpus.SourceFormat.MARKDOWN)
        raise OSError("fetch-error-sentinel")

    monkeypatch.setattr(discover, "fetch", fail_source_fetch)
    output = tmp_path / "proposals.json"
    with pytest.raises(SystemExit) as error:
        discover.main(["--limit", "1", "--output", str(output)])

    assert error.value.code == 2
    assert not output.exists()
    assert reviewed.read_text(encoding="utf-8") == "reviewed manifest"
    assert capsys.readouterr().err.count("Trace ID: ") == 1
    records = [
        json.loads(line)
        for path in (tmp_path / "telemetry").glob("*.jsonl")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    assert any(
        record["event"] == "operation.skipped"
        and record["attributes"]["reason"] == "fetch_failed"
        for record in records
    )
    assert "fetch-error-sentinel" not in json.dumps(records)
