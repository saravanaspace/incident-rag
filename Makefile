QUESTION ?=
ARGS ?=

# Load local settings (e.g. OPENAI_API_KEY) from .env when present.
-include .env
export

.PHONY: discover-corpus verify-corpus ingest ask eval ui test hooks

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

test:
	uv run --group dev pytest
	uv run --group dev mypy src tests

hooks:
	git config core.hooksPath .githooks
