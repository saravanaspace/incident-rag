import incident_rag.corpus as corpus
import incident_rag.discover as discover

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


def test_discovered_candidate_is_an_exception_not_a_licensed_document() -> None:
    entry = discover.parse_list(LISTING)[0]
    candidate = discover.build_candidate(entry, "Title", "body")
    assert candidate.user_approved_exception
    assert not candidate.reuse_policy_covers_text
    assert corpus.find_problems(candidate) == ()
