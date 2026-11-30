# 07: Cold-read the README with a Groq key

**What to build:** Follow the README's Quick start from a clean clone using only the README, with a real Groq key in the gitignored `.env`, through `make ingest`, `make ask` and `make ui`, and fix any gap found. Human in the loop: the final-pass worktree for ticket 06 had no key or `.env`, so this part of AC-1 was not run there. Follow-up to ticket 06.

**Blocked by:** none

**Status:** resolved

- [x] From a clean clone, `uv sync --group dev`, `make test`, `make ingest` (twice, the second run reporting every document unchanged), `make ask QUESTION="..."` and `make ui` work as the Quick start says, using only the README.
- [x] Any wrong command, missing prerequisite or unclear wording found is fixed in the README, and `make test` still passes.
- [x] No key or `.env` content is committed or pasted into a report.

## Answer

Followed the README Quick start on 2026-11-30 from a fresh `git clone -b phase4/readme` in `/tmp/coldread` (since deleted), with the user's key copied into its gitignored `.env`.

- **`uv sync --group dev`:** succeeded. **`make test`:** 179 passed, mypy clean.
- **`make ingest`:** first run took about 3 minutes and printed `Indexed 26 documents (503 chunks); 0 unchanged; 0 removed.` The second run printed `Indexed 0 documents (0 chunks); 26 unchanged; 0 removed.`
- **`make ask QUESTION="How did the leap second affect Cloudflare's DNS?"`:** a grounded answer with source `[1]` (Cloudflare), latency 2.38 s and estimated cost $0.000356.
- **`make ui`:** started with the headless setting on port 8599; `/` returned 200 and `/_stcore/health` returned `ok`. The server was stopped and the port no longer answers.
- **Gap found and fixed:** the first ingest warns that the CircleCI page's text "no longer matches the manifest content_sha256". The README documented this only in the corpus section, so Quick start now says it is expected, harmless, and links the corpus notes.
- **Secrets:** `.env` was copied only into the throwaway clone and never printed; nothing secret is in the repo or this report.

## Comments

2026-11-30: opened by ticket 06. Keyless steps (`uv sync --group dev`, `make test`, `make verify-corpus`, `make eval ARGS=--validate-only`) were run in a clean worktree; `make ingest` was skipped there because it downloads the sources and the embedding model. The Ask and UI flows were captured live under ticket 05.
