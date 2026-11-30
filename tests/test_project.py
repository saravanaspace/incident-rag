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
