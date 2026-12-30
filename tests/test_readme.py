"""Repo-consistency checks for README.md (Phase 4).

The README is compared with the repository, never judged for wording: links,
`make` targets, environment variables, the architecture diagram, images and the
evaluation figures marked as ``0.96 <!-- fig:baseline metrics.overall.hit_rate -->``.
The helpers take text and paths as arguments so the self-tests at the bottom can
prove them on synthetic input, independently of the real README.
"""

import json
import re
from collections.abc import Mapping
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import unquote

from incident_rag import corpus

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
MAX_IMAGE_BYTES = 150 * 1024

RECORDS = {
    "baseline": ROOT / "eval" / "baselines" / "vector-baseline.json",
    "comparison": ROOT / "eval" / "baselines" / "comparison-retrieval-only.json",
    "expanded": ROOT / "eval" / "baselines" / "corpus-expanded-retrieval-only.json",
}

# Spec order; each pattern is matched against a heading of level 1 or 2.
SECTIONS: list[tuple[str, str]] = [
    ("setup", r"\b(set-?up|quick\s*start|getting\s+started|installation)\b"),
    ("architecture", r"\barchitecture\b"),
    ("evaluation results", r"\beval(uation)?\s+results?\b"),
    ("what failed", r"\bwhat\s+(failed|didn.t\s+work|went\s+wrong)\b"),
    ("tradeoffs", r"\btrade-?offs?\b"),
    ("scaling further", r"\bscaling\s+further\b"),
]

DIAGRAM_TERMS: dict[str, str] = {
    "shared pipeline": r"\bshared(?:\s|<br\s*/?>)+pipeline\b",
    "CLI": r"\bcli\b",
    "UI": r"\bui\b",
    "eval": r"\beval",
    "MCP server": r"\bmcp(?:\s|<br\s*/?>)+server\b",
    "index": r"\bindex",
    "generation provider": r"\bgeneration(?:\s|<br\s*/?>)+provider\b",
}

# Figures every README must mark: (record alias, dotted path).
REQUIRED_FIGURES: set[tuple[str, str]] = {
    ("corpus", "approved"),
    ("corpus", "licensed"),
    ("corpus", "unverified"),
    ("corpus", "markdown"),
    ("corpus", "html"),
    ("baseline", "metrics.overall.hit_rate"),
    ("baseline", "metrics.overall.mrr"),
    ("baseline", "metrics.factual.hit_rate"),
    ("baseline", "metrics.factual.mrr"),
    ("baseline", "metrics.cross-document.hit_rate"),
    ("baseline", "metrics.cross-document.mrr"),
    ("baseline", "metrics.cross-document.source_coverage"),
    ("baseline", "answers.metrics.unanswerable.abstention_rate"),
    ("baseline", "answers.metrics.answerable.false_abstention_rate"),
    ("baseline", "answers.metrics.latency_seconds.mean"),
    ("baseline", "answers.metrics.cost_usd.total"),
    *{
        ("comparison", f"modes.{mode}.metrics.{path}")
        for mode in ("vector", "hybrid")
        for path in (
            "overall.hit_rate",
            "overall.mrr",
            "cross-document.hit_rate",
            "cross-document.source_coverage",
        )
    },
    *{
        ("expanded", f"modes.{mode}.metrics.{path}")
        for mode in ("vector", "hybrid")
        for path in (
            "overall.hit_rate",
            "overall.mrr",
            "factual.hit_rate",
            "cross-document.hit_rate",
            "cross-document.source_coverage",
        )
    },
}


class Heading(NamedTuple):
    level: int
    title: str
    line: int


class Link(NamedTuple):
    line: int
    target: str
    is_image: bool
    alt: str


class Marker(NamedTuple):
    line: int
    figure: str
    alias: str
    path: str


# --- Markdown scanning -----------------------------------------------------

_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})\s*([^`\s]*)")


def _fenced_blocks(text: str) -> tuple[list[str], list[tuple[str, str]]]:
    """Return the lines with fenced code blanked, and the (info, body) of each fence."""
    outside: list[str] = []
    blocks: list[tuple[str, str]] = []
    fence: str | None = None
    info = ""
    body: list[str] = []
    for line in text.splitlines():
        match = _FENCE.match(line)
        if fence is None:
            if match:
                fence, info, body = match.group(1), match.group(2).lower(), []
            outside.append("" if match else line)
        elif match and match.group(1)[0] == fence[0] and len(match.group(1)) >= len(fence):
            blocks.append((info, "\n".join(body)))
            fence = None
            outside.append("")
        else:
            body.append(line)
            outside.append("")
    if fence is not None:
        blocks.append((info, "\n".join(body)))
    return outside, blocks


def _outside_fences(text: str) -> str:
    return "\n".join(_fenced_blocks(text)[0])


def _inline_code_spans(text: str) -> list[str]:
    return re.findall(r"`+([^`\n]+)`+", _outside_fences(text))


def _headings(text: str) -> list[Heading]:
    found: list[Heading] = []
    for number, line in enumerate(_outside_fences(text).splitlines(), start=1):
        match = re.match(r"^ {0,3}(#{1,6})\s+(.*?)\s*#*\s*$", line)
        if match:
            found.append(Heading(len(match.group(1)), match.group(2), number))
    return found


def _section_problems(text: str) -> list[str]:
    top = [h for h in _headings(text) if h.level <= 2]
    problems: list[str] = []
    positions: list[tuple[str, int]] = []
    for name, pattern in SECTIONS:
        hit = next((h for h in top if re.search(pattern, h.title, re.IGNORECASE)), None)
        if hit is None:
            problems.append(f"missing a top-level (# or ##) section for: {name}")
        else:
            positions.append((name, hit.line))
    lines = [line for _, line in positions]
    if lines != sorted(lines):
        order = " < ".join(name for name, _ in sorted(positions, key=lambda p: p[1]))
        problems.append(f"sections are out of spec order (found: {order})")
    return problems


# --- Links and images ------------------------------------------------------

_INLINE_LINK = re.compile(
    r"(?P<bang>!?)\[(?P<text>(?:[^\[\]\n]|\[[^\]\n]*\])*)\]"
    r"\((?P<target><[^>\n]*>|[^)\s]*)(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)"
)
_REFERENCE_DEFINITION = re.compile(r"^ {0,3}\[[^\]\n]+\]:\s*<?(\S+?)>?(?:\s|$)")
_HTML_TAG = re.compile(r"<(?P<tag>img|a)\b(?P<attrs>[^>]*)>", re.IGNORECASE)


def _attribute(attrs: str, name: str) -> str | None:
    match = re.search(rf"\b{name}\s*=\s*(?:\"([^\"]*)\"|'([^']*)')", attrs, re.IGNORECASE)
    return None if match is None else (match.group(1) if match.group(1) is not None else match.group(2))


def _links(text: str) -> list[Link]:
    found: list[Link] = []
    for number, line in enumerate(_outside_fences(text).splitlines(), start=1):
        line = re.sub(r"`+[^`\n]*`+", lambda m: " " * len(m.group(0)), line)

        def scan(chunk: str) -> None:
            for match in _INLINE_LINK.finditer(chunk):
                target = match.group("target").strip("<>")
                found.append(Link(number, target, bool(match.group("bang")), match.group("text")))
                scan(match.group("text"))

        scan(line)
        definition = _REFERENCE_DEFINITION.match(line)
        if definition:
            found.append(Link(number, definition.group(1), False, ""))
        for tag in _HTML_TAG.finditer(line):
            is_image = tag.group("tag").lower() == "img"
            target = _attribute(tag.group("attrs"), "src" if is_image else "href")
            if target is not None:
                alt = _attribute(tag.group("attrs"), "alt") or ""
                found.append(Link(number, target, is_image, alt))
    return found


def _is_external(target: str) -> bool:
    return bool(re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target)) or target.startswith("//")


def _local_path(target: str, base: Path, root: Path) -> Path | None:
    """Resolve a relative link target to a path, or None for external and anchor-only ones."""
    if _is_external(target) or target.startswith("#"):
        return None
    path = unquote(re.split(r"[#?]", target, maxsplit=1)[0])
    if not path:
        return None
    return root / path.lstrip("/") if path.startswith("/") else base / path


def _missing_link_targets(text: str, base: Path, root: Path) -> list[str]:
    problems: list[str] = []
    for link in _links(text):
        path = _local_path(link.target, base, root)
        if path is not None and not path.exists():
            kind = "image" if link.is_image else "link"
            problems.append(f"line {link.line}: {kind} target does not exist: {link.target}")
    return problems


def _image_problems(text: str, base: Path, root: Path, max_bytes: int = MAX_IMAGE_BYTES) -> list[str]:
    problems: list[str] = []
    for link in _links(text):
        if not link.is_image:
            continue
        if not link.alt.strip():
            problems.append(f"line {link.line}: image has empty alt text: {link.target}")
        path = _local_path(link.target, base, root)
        if path is None:
            problems.append(f"line {link.line}: image must be a committed file: {link.target}")
        elif path.is_file() and path.stat().st_size > max_bytes:
            problems.append(
                f"line {link.line}: image is {path.stat().st_size} bytes, over {max_bytes}: {link.target}"
            )
    return problems


# --- make targets ----------------------------------------------------------


def _makefile_targets(makefile: str) -> set[str]:
    return set(re.findall(r"^([A-Za-z0-9_][\w.-]*)\s*:(?!=)", makefile, re.MULTILINE))


def _readme_make_targets(text: str) -> set[str]:
    code = [body for _, body in _fenced_blocks(text)[1]] + _inline_code_spans(text)
    return {
        match.group(1)
        for chunk in code
        for match in re.finditer(r"(?<![\w-])make\s+([A-Za-z0-9_][\w.-]*)", chunk)
    }


def _undefined_make_targets(text: str, makefile: str) -> list[str]:
    defined = _makefile_targets(makefile)
    return sorted(_readme_make_targets(text) - defined)


# --- environment variables -------------------------------------------------

_ENV_NAME = re.compile(r"[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*")


def _config_table_variables(text: str) -> set[str]:
    """Variables named (in backticks) in the first column of tables under a Configuration heading."""
    lines = _outside_fences(text).splitlines()
    headings = _headings(text)
    names: set[str] = set()
    for index, heading in enumerate(headings):
        if not re.search(r"\bconfiguration\b", heading.title, re.IGNORECASE):
            continue
        end = next(
            (h.line - 1 for h in headings[index + 1 :] if h.level <= heading.level), len(lines)
        )
        for line in lines[heading.line : end]:
            if not line.lstrip().startswith("|"):
                continue
            first_cell = line.strip().strip("|").split("|", 1)[0]
            names.update(
                span for span in re.findall(r"`([^`]+)`", first_cell) if _ENV_NAME.fullmatch(span)
            )
    return names


def _env_example_variables(env_example: str) -> set[str]:
    return set(re.findall(r"^\s*#?\s*([A-Z][A-Z0-9_]*)=", env_example, re.MULTILINE))


def _variables_not_read(names: set[str], source: str) -> list[str]:
    return sorted(n for n in names if not re.search(rf"[\"']{re.escape(n)}[\"']", source))


def _variables_not_in_readme(names: set[str], text: str) -> list[str]:
    return sorted(n for n in names if not re.search(rf"(?<![A-Z0-9_]){re.escape(n)}(?![A-Z0-9_])", text))


# --- architecture diagram --------------------------------------------------


def _diagram_problems(text: str) -> list[str]:
    diagrams = [body for info, body in _fenced_blocks(text)[1] if info == "mermaid"]
    if not diagrams:
        return ["no fenced mermaid block"]
    missing_per_block = [
        [name for name, pattern in DIAGRAM_TERMS.items() if not re.search(pattern, body, re.IGNORECASE)]
        for body in diagrams
    ]
    if any(not missing for missing in missing_per_block):
        return []
    best = min(missing_per_block, key=len)
    return [f"no mermaid block names all of the components; closest is missing: {', '.join(best)}"]


# --- evaluation figures ----------------------------------------------------

_MARKER = re.compile(
    r"(?<![\d.,])(?P<figure>\d[\d,]*(?:\.\d+)?)[*_`]*s?[*_`]*[ \t]*"
    r"<!--\s*fig:(?P<alias>\S+)\s+(?P<path>\S+?)\s*-->"
)
_MARKER_START = re.compile(r"<!--\s*fig:")


def _figure_markers(text: str) -> tuple[list[Marker], list[str]]:
    """Return the well-formed markers and a problem for each malformed one."""
    body = _outside_fences(text)
    markers: list[Marker] = []
    spans: set[int] = set()
    for match in _MARKER.finditer(body):
        line = body.count("\n", 0, match.start()) + 1
        markers.append(Marker(line, match.group("figure"), match.group("alias"), match.group("path")))
        spans.add(body.index("<!--", match.start("figure")))
    problems = [
        f"line {body.count(chr(10), 0, start.start()) + 1}: malformed figure marker "
        "(expected `<figure> <!-- fig:<record-alias> <dotted.path> -->`)"
        for start in _MARKER_START.finditer(body)
        if start.start() not in spans
    ]
    return markers, problems


def _resolve(record: Any, dotted: str) -> Any:
    current = record
    for part in dotted.split("."):
        if isinstance(current, Mapping) and part in current:
            current = current[part]
        elif isinstance(current, list) and part.isdigit() and int(part) < len(current):
            current = current[int(part)]
        else:
            raise KeyError(dotted)
    return current


def _round_half_up(value: float | int, decimals: int) -> Decimal:
    return Decimal(str(value)).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)


def _figure_problems(text: str, records: Mapping[str, Any]) -> list[str]:
    markers, problems = _figure_markers(text)
    for marker in markers:
        where = f"line {marker.line}: {marker.figure} <!-- fig:{marker.alias} {marker.path} -->"
        if marker.alias not in records:
            problems.append(f"{where}: unknown record alias (use {', '.join(sorted(records))})")
            continue
        try:
            value = _resolve(records[marker.alias], marker.path)
        except KeyError:
            problems.append(f"{where}: path does not resolve in the {marker.alias} record")
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            problems.append(f"{where}: resolved value is not a number: {value!r}")
            continue
        shown = Decimal(marker.figure.replace(",", ""))
        decimals = max(0, -int(shown.as_tuple().exponent))
        expected = Decimal(str(value)) if decimals == 0 else _round_half_up(value, decimals)
        if expected != shown:
            problems.append(f"{where}: record has {value} (shown as {expected})")
    marked = {(m.alias, m.path) for m in markers}
    for alias, path in sorted(REQUIRED_FIGURES - marked):
        problems.append(f"required figure is not marked: <!-- fig:{alias} {path} -->")
    return problems


def _load_records() -> dict[str, Any]:
    records = {alias: json.loads(path.read_text(encoding="utf-8")) for alias, path in RECORDS.items()}
    report = corpus.evaluate_corpus(corpus.load_manifest())
    records["corpus"] = {
        "approved": report.approved_count,
        "licensed": report.licensed_count,
        "unverified": len(report.unlicensed),
        "markdown": sum(
            document.format == corpus.SourceFormat.MARKDOWN for document in report.approved_documents
        ),
        "html": sum(
            document.format == corpus.SourceFormat.HTML for document in report.approved_documents
        ),
    }
    return records


def _readme() -> str:
    return README.read_text(encoding="utf-8")


def _source() -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted((ROOT / "src").rglob("*.py")))


# --- README checks against the repository ----------------------------------


def test_readme_has_the_required_sections_in_spec_order() -> None:
    problems = _section_problems(_readme())

    assert not problems, "\n".join(problems)


def test_readme_relative_links_and_images_exist() -> None:
    problems = _missing_link_targets(_readme(), README.parent, ROOT)

    assert not problems, "\n".join(problems)


def test_readme_make_targets_exist_in_the_makefile() -> None:
    text = _readme()
    assert _readme_make_targets(text), "the README names no `make` target"

    problems = _undefined_make_targets(text, (ROOT / "Makefile").read_text(encoding="utf-8"))

    assert not problems, f"README names make targets missing from the Makefile: {problems}"


def test_readme_config_table_variables_are_read_by_src() -> None:
    names = _config_table_variables(_readme())
    assert names, "no environment variables found in a table under a Configuration heading"

    unread = _variables_not_read(names, _source())

    assert not unread, f"configuration table lists variables src/ never reads: {unread}"


def test_env_example_variables_appear_in_the_readme() -> None:
    names = _env_example_variables((ROOT / ".env.example").read_text(encoding="utf-8"))
    assert names, "no variables found in .env.example"

    missing = _variables_not_in_readme(names, _readme())

    assert not missing, f".env.example variables missing from the README: {missing}"


def test_readme_architecture_diagram_is_mermaid_naming_the_components() -> None:
    problems = _diagram_problems(_readme())

    assert not problems, "\n".join(problems)


def test_readme_images_have_alt_text_and_stay_small() -> None:
    problems = _image_problems(_readme(), README.parent, ROOT)

    assert not problems, "\n".join(problems)


def test_readme_figures_match_the_manifest_and_committed_records() -> None:
    problems = _figure_problems(_readme(), _load_records())

    assert not problems, "\n".join(problems)


# --- helper self-tests on synthetic text ------------------------------------


def test_sections_accept_rewording_and_report_missing_and_misordered() -> None:
    good = "\n".join(
        f"## {title}"
        for title in (
            "Quick start",
            "How it works: Architecture",
            "Evaluation results",
            "What failed",
            "Trade-offs",
            "Scaling further (not built)",
        )
    )
    assert _section_problems(good) == []

    assert _section_problems("## Setup\n### Architecture\n```\n## What failed\n```") != []
    swapped = "## Setup\n## Evaluation results\n## Architecture\n## What failed\n## Tradeoffs\n## Scaling further"
    assert any("out of spec order" in p for p in _section_problems(swapped))
    missing = [p for p in _section_problems("## Setup\n## Architecture") if "missing" in p]
    assert len(missing) == 4


def test_links_ignore_code_and_external_targets_and_find_images_and_html() -> None:
    text = (
        "[ok](docs/a.md) [web](https://x.io/a.md) [mail](mailto:a@b.c) [top](#top)\n"
        "`[code](nope.md)` and ![shot](img/a.png \"title\") and [![b](img/b.png)](docs/a.md)\n"
        "<img src=\"img/c.png\" alt=\"c\"> <a href='docs/d.md'>d</a>\n"
        "[ref]: docs/e.md\n"
        "```\n[fenced](nope2.md)\n```\n"
    )
    targets = [(link.target, link.is_image) for link in _links(text)]

    assert targets == [
        ("docs/a.md", False),
        ("https://x.io/a.md", False),
        ("mailto:a@b.c", False),
        ("#top", False),
        ("img/a.png", True),
        ("docs/a.md", False),
        ("img/b.png", True),
        ("img/c.png", True),
        ("docs/d.md", False),
        ("docs/e.md", False),
    ]


def test_missing_link_targets_resolve_relative_to_the_readme_and_strip_fragments(
    tmp_path: Path,
) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "a b.md").write_text("x", encoding="utf-8")
    (tmp_path / "root.md").write_text("x", encoding="utf-8")
    text = "[a](docs/a%20b.md#part) [r](/root.md) [q](root.md?x=1) [gone](docs/gone.md) ![i](nope.png)"

    problems = _missing_link_targets(text, tmp_path, tmp_path)

    assert [p.split(": ", 1)[1] for p in problems] == [
        "link target does not exist: docs/gone.md",
        "image target does not exist: nope.png",
    ]


def test_image_checks_cover_alt_text_size_and_remote_images(tmp_path: Path) -> None:
    (tmp_path / "small.png").write_bytes(b"x" * 10)
    (tmp_path / "big.png").write_bytes(b"x" * 11)
    text = (
        "![good alt](small.png) ![](small.png) ![  ](small.png) ![big](big.png)\n"
        "![remote](https://x.io/a.png) <img src=\"small.png\">\n"
    )

    problems = _image_problems(text, tmp_path, tmp_path, max_bytes=10)

    assert len(problems) == 5
    assert sum("empty alt text" in p for p in problems) == 3
    assert any("over 10" in p for p in problems)
    assert any("committed file" in p for p in problems)


def test_make_targets_come_from_code_only_and_makefile_rules() -> None:
    text = (
        "Make sure you run `make ingest` first. Then:\n"
        "```sh\nmake ask QUESTION=\"x\"   # comment\nuv run make -n eval\nmake nothing-here\n```\n"
        "Prose: make progress, `make ui`, [x](make-not-a-target)\n"
    )
    makefile = "QUESTION ?=\nVAR := 1\n.PHONY: ingest\n\ningest:\n\tx\nask:\n\ty\nui:\n\tz\n"

    assert _readme_make_targets(text) == {"ingest", "ask", "nothing-here", "ui"}
    assert _makefile_targets(makefile) == {"ingest", "ask", "ui"}
    assert _undefined_make_targets(text, makefile) == ["nothing-here"]


def test_config_table_variables_are_read_from_the_first_column_of_that_section() -> None:
    text = (
        "# T\n## Quick start\n| `OTHER_VAR` | x |\n"
        "## Configuration\n| Variable | Purpose |\n| --- | --- |\n"
        "| `OPENAI_API_KEY` | key, mentions `NOT_FIRST_COL` |\n"
        "| `JUDGE_INPUT_PRICE_PER_M` / `JUDGE_OUTPUT_PRICE_PER_M` | prices |\n"
        "| `make eval` | not a variable |\n"
        "### Sub\n| `SUB_VAR` | y |\n"
        "## Next\n| `AFTER_VAR` | z |\n"
    )

    assert _config_table_variables(text) == {
        "OPENAI_API_KEY",
        "JUDGE_INPUT_PRICE_PER_M",
        "JUDGE_OUTPUT_PRICE_PER_M",
        "SUB_VAR",
    }


def test_env_name_checks_use_exact_quoted_names_and_whole_words() -> None:
    source = 'os.getenv("EVAL_TOKENS_PER_MINUTE")\nname = \'OPENAI_MAX_RETRIES\'\nDEFAULT_JUDGE_MODEL = 1'

    assert _variables_not_read(
        {"EVAL_TOKENS_PER_MINUTE", "OPENAI_MAX_RETRIES", "JUDGE_MODEL"}, source
    ) == ["JUDGE_MODEL"]

    example = "# Copy to .env (gitignored)\nOPENAI_API_KEY=\n# RETRIEVAL_MODE=hybrid\nEMBEDDING_MODEL=x\n"
    assert _env_example_variables(example) == {"OPENAI_API_KEY", "RETRIEVAL_MODE", "EMBEDDING_MODEL"}
    assert _variables_not_in_readme(
        {"RETRIEVAL_MODE", "EMBEDDING_MODEL"}, "Set `RETRIEVAL_MODE`; MY_EMBEDDING_MODEL_X"
    ) == ["EMBEDDING_MODEL"]


def test_diagram_check_needs_one_mermaid_block_naming_every_component() -> None:
    nodes = "CLI --> P[Shared<br/>pipeline]\nUI --> P\nEval --> P\nMCP --> P[MCP server]\nP --> I[(Index)]\nP --> G[Generation provider]"
    assert _diagram_problems(f"```mermaid\nflowchart LR\n{nodes}\n```") == []
    assert _diagram_problems(f"~~~mermaid\nflowchart LR\n{nodes}\n~~~") == []

    assert _diagram_problems(f"```text\n{nodes}\n```") == ["no fenced mermaid block"]
    without_ui = nodes.replace("UI --> P\n", "")
    (problem,) = _diagram_problems(f"```mermaid\n{without_ui}\n```")
    assert problem.endswith("missing: UI")
    assert _diagram_problems(f"```mermaid\n{without_ui}\n```\n```mermaid\n{nodes}\n```") == []
    assert _diagram_problems("```mermaid\nflowchart LR\nbuild --> guide\n```") != []


def test_figure_markers_parse_decorated_figures_and_flag_malformed_ones() -> None:
    text = (
        "| 0.96 <!-- fig:baseline metrics.overall.hit_rate --> | **1.21** <!--fig:baseline a.b--> |\n"
        "| 62,834 <!-- fig:baseline answers.metrics.tokens -->| 1.21s <!-- fig:comparison x.y -->|\n"
        "| $0.0139 <!-- fig:baseline c.d --> |\n"
        "| <!-- fig:baseline no.figure --> | 0.5 <!-- fig:baseline --> | 0.5 <!-- fig: baseline x -->|\n"
        "```\n0.1 <!-- fig:baseline in.fence -->\n```\n"
    )
    markers, problems = _figure_markers(text)

    assert [(m.figure, m.alias, m.path) for m in markers] == [
        ("0.96", "baseline", "metrics.overall.hit_rate"),
        ("1.21", "baseline", "a.b"),
        ("62,834", "baseline", "answers.metrics.tokens"),
        ("1.21", "comparison", "x.y"),
        ("0.0139", "baseline", "c.d"),
    ]
    assert [p.split(":")[0] for p in problems] == ["line 4"] * 3


def test_path_resolution_walks_dotted_keys_and_rejects_unknown_ones() -> None:
    record = {"metrics": {"cross-document": {"hit_rate": 0.9}, "lst": [{"v": 3}]}}

    assert _resolve(record, "metrics.cross-document.hit_rate") == 0.9
    assert _resolve(record, "metrics.lst.0.v") == 3
    for bad in ("metrics.nope", "metrics.cross-document.hit_rate.x", "metrics.lst.1", "x"):
        try:
            _resolve(record, bad)
        except KeyError:
            continue
        raise AssertionError(f"{bad} should not resolve")


def test_rounding_is_half_up_on_the_decimal_value() -> None:
    assert _round_half_up(0.125, 2) == Decimal("0.13")  # banker's round() gives 0.12
    assert _round_half_up(0.285, 2) == Decimal("0.29")  # round(0.285, 2) gives 0.28
    assert _round_half_up(0.9333333333333332, 3) == Decimal("0.933")
    assert _round_half_up(0.013881000000000001, 4) == Decimal("0.0139")
    assert _round_half_up(1.2128578931, 2) == Decimal("1.21")
    assert _round_half_up(0.96, 2) == Decimal("0.96")


def test_figure_comparison_rounds_per_figure_and_fails_on_drift_or_bad_paths() -> None:
    records = {
        "baseline": {"m": {"rate": 0.125, "mean": 1.2128578, "count": 9, "frac": 0.9, "flag": True}},
        "comparison": {"m": {"rate": 0.9333333333333332}},
    }

    def run(cells: str) -> list[str]:
        problems = _figure_problems(cells, records)
        return [p for p in problems if "required figure is not marked" not in p]

    assert run(
        "0.13 <!-- fig:baseline m.rate --> 0.125 <!-- fig:baseline m.rate --> "
        "1.21 <!-- fig:baseline m.mean --> 1.2129 <!-- fig:baseline m.mean --> "
        "9 <!-- fig:baseline m.count --> 0.933 <!-- fig:comparison m.rate --> "
        "0.93 <!-- fig:comparison m.rate -->"
    ) == []

    assert len(run("0.12 <!-- fig:baseline m.rate -->")) == 1
    assert len(run("1.3 <!-- fig:baseline m.mean -->")) == 1
    assert len(run("1 <!-- fig:baseline m.frac -->")) == 1  # integers compare exactly
    assert len(run("0.90 <!-- fig:baseline m.count -->")) == 1
    assert "does not resolve" in run("1 <!-- fig:baseline m.gone -->")[0]
    assert "unknown record alias" in run("1 <!-- fig:latest m.rate -->")[0]
    assert "not a number" in run("1 <!-- fig:baseline m.flag -->")[0]
    assert "malformed" in run("<!-- fig:baseline m.rate -->")[0]


def test_required_figures_must_be_marked_and_exist_in_the_committed_records() -> None:
    records = _load_records()
    assert {alias for alias, _ in REQUIRED_FIGURES} == set(records)
    for alias, path in REQUIRED_FIGURES:
        assert isinstance(_resolve(records[alias], path), (int, float)), (alias, path)

    problems = _figure_problems("no markers at all", records)

    assert len(problems) == len(REQUIRED_FIGURES)
    assert all(p.startswith("required figure is not marked") for p in problems)
