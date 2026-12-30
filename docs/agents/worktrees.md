# Isolated implementation sessions

Before editing, choose an explicit base and create a new branch and sibling
worktree:

```sh
make start-worktree BRANCH=fix/example BASE=main
```

The command prints the checkout path, branch, resolved base commit and status.
Change into that path before editing or running checks. Pass `WORKTREE=<path>`
to choose a different destination. Existing branches and destinations are not
reused or overwritten; Git errors leave the original checkout unchanged.
This command neither fetches nor pushes, so refresh remote refs separately when
the task requires a newer base.

## Local setup

- Run scripts through `uv run` from the new checkout. Its Python environment is
  separate; install the locked development dependencies with `uv sync --group dev`.
- The clone's Git configuration, including `make hooks`, is shared by its
  worktrees. Run `make hooks` once per clone.
- Credentials, cached source text and the Chroma index are not copied. Offline
  tests use temporary data and mocked providers; they need no local corpus.
- For a live smoke test, configure credentials locally and ingest into this
  checkout's own ignored data directory. Treat a database in an active checkout
  as mutable state, not as a fixture to copy while another session is using it.

## Handoff and cleanup

Report the worktree path, branch, exact base and head commits, uncommitted
changes, checks run against that state and any remaining work or user decision.
Give review tools the absolute worktree path and those same commit references.
For a follow-up session, provide this handoff rather than expecting it to infer
state from another session or rerun completed investigation without a reason.

Keep the worktree while its changes await review or further work. Before
removing it, inspect `git status --short --ignored` there: ignored local data may
still be valuable. With the user's approval, run `git worktree remove <path>`
from another checkout; if Git refuses, resolve the reported state before
retrying. Removing a worktree does not merge or delete its branch. State
explicitly whether ignored data was retained or removed; never imply cleanup
completed unless it was verified.
