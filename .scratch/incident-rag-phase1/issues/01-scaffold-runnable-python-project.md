# 01: Scaffold the runnable Python project

**What to build:** A reproducible Python 3.11/uv project foundation with dependency management, Make targets, typed test support, and safe local paths for cached source data and the vector index.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] The project installs and runs with Python 3.11 through uv.
- [x] Make targets exist for ingestion, asking questions, starting the UI, and running tests.
- [x] Local caches, indexes, credentials, and source text are excluded from version control.
- [x] The test target runs offline without API credentials.

## Answer

Scaffolded the uv/Python 3.11 project with a [Makefile](../../../Makefile),
[pyproject](../../../pyproject.toml), and gitignored local paths in
[paths](../../../src/incident_rag/paths.py). `make test` runs offline without
API credentials.
