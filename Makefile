QUESTION ?=
ARGS ?=
ID ?=
BRANCH ?=
BASE ?=
WORKTREE ?=
export BRANCH BASE WORKTREE

# Load local settings (e.g. OPENAI_API_KEY) from .env when present.
-include .env
export

.PHONY: discover-corpus verify-corpus ingest ask eval ui mcp trace traces clear-cache test hooks start-worktree

start-worktree:
	@test -n "$$BRANCH" -a -n "$$BASE" || (echo 'Usage: make start-worktree BRANCH=<new-branch> BASE=<ref> [WORKTREE=<path>]' >&2; exit 2)
	@set --; if test -n "$$WORKTREE"; then set -- --path "$$WORKTREE"; fi; \
	uv run --no-project python scripts/start_worktree.py --branch "$$BRANCH" --base "$$BASE" "$$@"

discover-corpus:
	uv run python -m incident_rag.discover

verify-corpus:
	uv run python -m incident_rag.corpus

ingest:
	uv run python -m incident_rag.ingest

ask:
	@test -n "$(QUESTION)" || (echo 'Usage: make ask QUESTION="your question"' >&2; exit 2)
	uv run python -m incident_rag.cli "$(QUESTION)" $(ARGS)

eval:
	uv run python -m incident_rag.eval $(ARGS)

ui:
	uv run streamlit run src/incident_rag/ui.py

mcp:
	@uv run python -m incident_rag.mcp_server $(ARGS)

trace:
	uv run python -m incident_rag.trace_view $(ID)

traces:
	uv run python -m incident_rag.trace_view --list

clear-cache:
	rm -rf data/answer-cache

test:
	uv run --group dev pytest
	uv run --group dev mypy src tests scripts

hooks:
	git config core.hooksPath .githooks
