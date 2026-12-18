# Incident RAG Phase 3a (access control) issue map

Spec: [spec.md](./spec.md). Build in dependency order; 03 and 04 can run in parallel once 02 lands.

## Open

- [03: Take the user in the CLI and eval](./issues/03-cli-and-eval-user-argument.md) (blocked by 02)
- [04: Add an "Act as user" selector to the UI](./issues/04-act-as-user-selector-in-ui.md) (blocked by 02)
- [05: Document access control and report acceptance](./issues/05-document-and-report-acceptance.md) (blocked by 03, 04)

## Resolved

- [01: Add `allowed_users` to the corpus manifest](./issues/01-manifest-allowed-users.md) (blocked by none). Context: `src/incident_rag/corpus.py`, `corpus/manifest.json`, `tests/test_corpus.py`.
- [02: Enforce per-user access in shared retrieval](./issues/02-enforce-access-in-retrieval.md) (blocked by 01, resolved). Context: [pipeline](../../src/incident_rag/pipeline.py), [access tests](../../tests/test_access.py), [pipeline tests](../../tests/test_pipeline.py), [ingestion tests](../../tests/test_ingest.py), [eval tests](../../tests/test_eval.py), [README](../../README.md), [glossary](../../GLOSSARY.md).
