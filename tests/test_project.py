import re
from pathlib import Path

from incident_rag.paths import SOURCE_CACHE_DIR, VECTOR_STORE_DIR


def test_local_data_paths_are_under_project_data_directory() -> None:
    data_dir = Path(__file__).resolve().parents[1] / "data"

    assert SOURCE_CACHE_DIR == data_dir / "cache"
    assert VECTOR_STORE_DIR == data_dir / "chroma"


SCRATCH_DIR = Path(__file__).resolve().parents[1] / ".scratch"


def _issue_files() -> list[Path]:
    return sorted(SCRATCH_DIR.glob("*/issues/*.md"))


def test_resolved_issues_have_an_answer_and_no_unchecked_boxes() -> None:
    problems: list[str] = []
    for issue in _issue_files():
        text = issue.read_text(encoding="utf-8")
        if not re.search(r"^\*\*Status:\*\* resolved\b", text, re.MULTILINE):
            continue
        if not re.search(r"^## Answer$", text, re.MULTILINE):
            problems.append(f"{issue.name}: resolved without an '## Answer' section")
        if any(
            line.startswith("- [ ]") and "tracked in issue" not in line
            for line in text.splitlines()
        ):
            problems.append(f"{issue.name}: resolved with unchecked boxes")

    assert not problems, "\n".join(problems)


def test_issue_maps_link_every_issue_file() -> None:
    problems: list[str] = []
    for issue in _issue_files():
        map_file = issue.parents[1] / "map.md"
        if issue.name not in map_file.read_text(encoding="utf-8"):
            problems.append(f"{issue.name}: not linked from {map_file.name}")

    assert not problems, "\n".join(problems)


def _dry_run(*arguments: str) -> str:
    import subprocess

    root = Path(__file__).resolve().parents[1]
    return subprocess.run(
        ["make", "-n", *arguments], cwd=root, check=True, capture_output=True, text=True
    ).stdout


def test_make_forwards_args_to_ask_and_eval() -> None:
    ask = _dry_run("ask", "QUESTION=why", "ARGS=--retrieval-mode hybrid")
    assert 'incident_rag.cli "why" --retrieval-mode hybrid' in ask
    assert "incident_rag.eval --retrieval-only" in _dry_run("eval", "ARGS=--retrieval-only")


def test_glossary_defines_each_term_once() -> None:
    glossary = Path(__file__).resolve().parents[1] / "GLOSSARY.md"
    terms = re.findall(r"^\*\*(.+?)\*\* — ", glossary.read_text(encoding="utf-8"), re.MULTILINE)

    duplicates = sorted({term for term in terms if terms.count(term) > 1})
    assert not duplicates, f"terms defined more than once: {duplicates}"
