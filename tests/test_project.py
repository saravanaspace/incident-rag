import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

import pytest

from incident_rag.paths import ANSWER_CACHE_DIR, SOURCE_CACHE_DIR, VECTOR_STORE_DIR


def test_local_data_paths_are_under_project_data_directory() -> None:
    data_dir = Path(__file__).resolve().parents[1] / "data"

    assert SOURCE_CACHE_DIR == data_dir / "cache"
    assert VECTOR_STORE_DIR == data_dir / "chroma"
    assert ANSWER_CACHE_DIR == data_dir / "answer-cache"


SCRATCH_DIR = Path(__file__).resolve().parents[1] / ".scratch"
ROOT = SCRATCH_DIR.parent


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


def _map_problems(map_file: Path, issues: list[Path]) -> list[str]:
    if not map_file.is_file():
        return [f"{map_file}: missing issue map"]
    text = map_file.read_text(encoding="utf-8")
    targets = re.findall(r"\[[^\]]+\]\(([^)\s]+)\)", text)
    local_targets = {
        (map_file.parent / unquote(target.split("#", 1)[0])).resolve()
        for target in targets
        if not target.startswith(("#", "https://", "http://"))
    }
    problems = [
        f"{issue.name}: not linked from {map_file.name}"
        for issue in issues
        if issue.resolve() not in local_targets
    ]
    problems.extend(
        f"{map_file}: broken link to {path}"
        for path in sorted(local_targets)
        if not path.exists()
    )

    header: list[str] = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.startswith("|"):
            header = []
            continue
        cells = [cell.strip() for cell in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
        if not header:
            header = cells
            continue
        if len(cells) != len(header):
            problems.append(f"{map_file}:{number}: expected {len(header)} cells, got {len(cells)}")
            continue
        if all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
            continue
        if any(not cell for cell in cells):
            problems.append(f"{map_file}:{number}: empty required table cell")
        if "Implementation context" in header and (
            not re.search(r"\[[^\]]+\]\([^)]+\)", cells[header.index("Implementation context")])
        ):
            problems.append(f"{map_file}:{number}: implementation context needs a link")
    return problems


def test_issue_maps_have_valid_structure_and_links() -> None:
    problems: list[str] = []
    for map_file in sorted(SCRATCH_DIR.glob("*/map.md")):
        problems.extend(_map_problems(map_file, sorted(map_file.parent.glob("issues/*.md"))))
    for issue in _issue_files():
        if not (issue.parents[1] / "map.md").is_file():
            problems.append(f"{issue.name}: missing issue map")

    assert not problems, "\n".join(problems)


def test_map_check_catches_dropped_cells_missing_context_and_unlinked_issues(tmp_path: Path) -> None:
    issue = tmp_path / "01-task.md"
    issue.touch()
    context = tmp_path / "code.py"
    context.touch()
    map_file = tmp_path / "map.md"
    header = "| Ticket | Blocked by | Delivers | Implementation context |\n| --- | --- | --- | --- |\n"
    row = "| [task](01-task.md) | None | A feature | [code](code.py) |\n"
    map_file.write_text(header + row, encoding="utf-8")
    assert _map_problems(map_file, [issue]) == []

    map_file.write_text(header + row.replace(" A feature |", ""), encoding="utf-8")
    assert any("expected 4 cells, got 3" in p for p in _map_problems(map_file, [issue]))
    map_file.write_text(header + row.replace("A feature", ""), encoding="utf-8")
    assert any("empty required" in p for p in _map_problems(map_file, [issue]))
    map_file.write_text(header + row.replace("[code](code.py)", "code.py"), encoding="utf-8")
    assert any("context needs a link" in p for p in _map_problems(map_file, [issue]))
    map_file.write_text("01-task.md\n[code](missing.py)", encoding="utf-8")
    problems = _map_problems(map_file, [issue])
    assert any("not linked" in p for p in problems)
    assert any("broken link" in p for p in problems)

    map_file.write_text("- [task](01-task.md)\n  - Context: [code](code.py)", encoding="utf-8")
    assert _map_problems(map_file, [issue]) == []


def _dry_run(*arguments: str) -> str:
    return subprocess.run(
        ["make", "--no-print-directory", "-n", *arguments],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def test_make_forwards_args_to_ask_and_eval() -> None:
    ask = _dry_run("ask", "QUESTION=why", "ARGS=--retrieval-mode hybrid")
    assert 'incident_rag.cli "why" --retrieval-mode hybrid' in ask
    assert "incident_rag.eval --retrieval-only" in _dry_run("eval", "ARGS=--retrieval-only")


def test_make_runs_mcp_silently_and_forwards_args(tmp_path: Path) -> None:
    assert _dry_run("mcp", "ARGS=--user alice") == (
        "uv run python -m incident_rag.mcp_server --user alice\n"
    )
    args_file = tmp_path / "uv-args.json"
    fake_uv = tmp_path / "uv"
    fake_uv.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        f"from pathlib import Path\nPath({str(args_file)!r}).write_text("
        "json.dumps(sys.argv[1:]), encoding='utf-8')\n",
        encoding="utf-8",
    )
    fake_uv.chmod(0o755)
    environment = os.environ.copy()
    environment["PATH"] = f"{tmp_path}:{environment['PATH']}"
    environment.pop("MAKELEVEL", None)
    environment.pop("MAKEFLAGS", None)
    command = subprocess.run(
        ["make", "mcp", "ARGS=--user alice"],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
    )
    assert command.returncode == 0
    assert command.stdout == ""
    assert json.loads(args_file.read_text(encoding="utf-8")) == [
        "run",
        "python",
        "-m",
        "incident_rag.mcp_server",
        "--user",
        "alice",
    ]


def _git(repo: Path, *arguments: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *arguments], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def git_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "--initial-branch=main")
    (repo / ".gitignore").write_text(".env\ndata/\n", encoding="utf-8")
    (repo / "tracked.txt").write_text("committed\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(
        repo, "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false",
        "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
        "commit", "-m", "test fixture",
    )
    return repo


def test_make_starts_worktree_with_literal_branch_and_path_arguments(git_repo: Path) -> None:
    (git_repo / "Makefile").write_text((ROOT / "Makefile").read_text(encoding="utf-8"), encoding="utf-8")
    scripts = git_repo / "scripts"
    scripts.mkdir()
    (scripts / "start_worktree.py").write_text(
        (ROOT / "scripts" / "start_worktree.py").read_text(encoding="utf-8"), encoding="utf-8"
    )
    destination = git_repo.parent / "checkout with spaces;literal"
    result = subprocess.run(
        [
            "make", "start-worktree", "BRANCH=fix/literal;branch", "BASE=main",
            f"WORKTREE={destination}",
        ],
        cwd=git_repo, check=True, capture_output=True, text=True,
    )

    assert f"Worktree: {destination}" in result.stdout
    assert _git(destination, "branch", "--show-current") == "fix/literal;branch"


@pytest.mark.parametrize("explicit_path", [False, True])
def test_start_worktree_isolates_changes_without_copying_local_data(
    git_repo: Path, explicit_path: bool
) -> None:
    base = _git(git_repo, "rev-parse", "HEAD")
    _git(git_repo, "tag", "starting-point")
    _git(
        git_repo, "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false",
        "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
        "commit", "--allow-empty", "-m", "advance original checkout",
    )
    (git_repo / "tracked.txt").write_text("uncommitted\n", encoding="utf-8")
    (git_repo / ".env").write_text("TEST_ONLY=fixture\n", encoding="utf-8")
    (git_repo / "data").mkdir()
    (git_repo / "data" / "fixture.txt").write_text("local data\n", encoding="utf-8")
    destination = git_repo.parent / ("checkout with spaces" if explicit_path else "repo-fix-example")
    command = [
        sys.executable, str(ROOT / "scripts" / "start_worktree.py"),
        "--branch", "fix/example", "--base", "starting-point",
    ]
    if explicit_path:
        command.extend(["--path", str(destination)])

    result = subprocess.run(command, cwd=git_repo, check=True, capture_output=True, text=True)

    assert f"Worktree: {destination}" in result.stdout
    assert f"Branch: fix/example\nBase: {base}\nStatus: clean" in result.stdout
    assert _git(destination, "branch", "--show-current") == "fix/example"
    assert _git(destination, "rev-parse", "HEAD") == base
    assert (destination / "tracked.txt").read_text(encoding="utf-8") == "committed\n"
    assert not (destination / ".env").exists()
    assert not (destination / "data").exists()
    assert _git(git_repo, "branch", "--show-current") == "main"
    assert (git_repo / "tracked.txt").read_text(encoding="utf-8") == "uncommitted\n"
    assert (git_repo / ".env").read_text(encoding="utf-8") == "TEST_ONLY=fixture\n"
    assert (git_repo / "data" / "fixture.txt").read_text(encoding="utf-8") == "local data\n"


@pytest.mark.parametrize("failure", ["base", "branch", "destination", "empty-destination"])
def test_start_worktree_reports_git_errors_without_switching_the_original_checkout(
    git_repo: Path, failure: str
) -> None:
    destination = git_repo.parent / "destination"
    if failure in ("destination", "empty-destination"):
        destination.mkdir()
    if failure == "destination":
        (destination / "keep.txt").write_text("existing\n", encoding="utf-8")
    result = subprocess.run(
        [
            sys.executable, str(ROOT / "scripts" / "start_worktree.py"),
            "--branch", "main" if failure == "branch" else "fix/example",
            "--base", "missing-ref" if failure == "base" else "main",
            "--path", str(destination),
        ],
        cwd=git_repo, capture_output=True, text=True,
    )

    assert result.returncode != 0
    assert result.stderr
    assert "Worktree:" not in result.stdout
    assert _git(git_repo, "branch", "--show-current") == "main"
    assert len(_git(git_repo, "worktree", "list", "--porcelain").split("worktree ")) == 2
    if failure == "destination":
        assert (destination / "keep.txt").read_text(encoding="utf-8") == "existing\n"


def test_glossary_defines_each_term_once() -> None:
    glossary = Path(__file__).resolve().parents[1] / "GLOSSARY.md"
    terms = re.findall(r"^\*\*(.+?)\*\* — ", glossary.read_text(encoding="utf-8"), re.MULTILINE)

    duplicates = sorted({term for term in terms if terms.count(term) > 1})
    assert not duplicates, f"terms defined more than once: {duplicates}"


def test_make_clear_cache_removes_only_the_answer_cache(tmp_path: Path) -> None:
    (tmp_path / "Makefile").write_text((ROOT / "Makefile").read_text(encoding="utf-8"), encoding="utf-8")
    kept = [
        tmp_path / "data" / "cache" / "source.md",
        tmp_path / "data" / "chroma" / "index.bin",
        tmp_path / "data" / "telemetry" / "trace.jsonl",
        tmp_path / "data" / "eval-progress.json",
    ]
    cached = tmp_path / "data" / "answer-cache" / "entry.json"
    for path in [*kept, cached]:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")

    subprocess.run(["make", "clear-cache"], cwd=tmp_path, check=True, capture_output=True)

    assert not cached.parent.exists()
    assert all(path.read_text(encoding="utf-8") == "x" for path in kept)
