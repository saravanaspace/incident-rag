"""Start an isolated implementation checkout without copying local data."""

import argparse
import subprocess
from pathlib import Path


def _git(*arguments: str) -> str:
    return subprocess.run(
        ["git", *arguments], check=True, stdout=subprocess.PIPE, text=True
    ).stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--branch", required=True, help="New implementation branch")
    parser.add_argument("--base", required=True, help="Existing commit, branch or tag")
    parser.add_argument("--path", type=Path, help="Destination (default: a sibling checkout)")
    args = parser.parse_args()

    try:
        root = Path(_git("rev-parse", "--show-toplevel"))
        _git("check-ref-format", "--branch", args.branch)
        base = _git("rev-parse", "--verify", "--end-of-options", f"{args.base}^{{commit}}")
        destination = (
            args.path.expanduser().resolve()
            if args.path is not None
            else root.parent / f"{root.name}-{args.branch.replace('/', '-')}"
        )
        if destination.exists():
            parser.error(f"destination already exists: {destination}")
        _git("worktree", "add", "-b", args.branch, str(destination), base)
        status = _git("-C", str(destination), "status", "--short")
    except subprocess.CalledProcessError as error:
        return error.returncode

    print(f"Worktree: {destination}\nBranch: {args.branch}\nBase: {base}")
    print(f"Status: {status or 'clean'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
