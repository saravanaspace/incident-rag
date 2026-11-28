QUESTION ?=

.PHONY: ingest ask ui test

ingest:
	uv run python -m incident_rag.ingest

ask:
	@test -n "$(QUESTION)" || (echo 'Usage: make ask QUESTION="your question"' >&2; exit 2)
	uv run python -m incident_rag.cli "$(QUESTION)"

ui:
	uv run streamlit run src/incident_rag/ui.py

test:
	uv run --group dev pytest
	uv run --group dev mypy src tests
