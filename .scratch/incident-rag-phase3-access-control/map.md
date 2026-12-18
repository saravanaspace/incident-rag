# Incident RAG Phase 3a (access control) issue map

Spec: [spec.md](./spec.md). Build in dependency order; 03 and 04 can run in parallel once 02 lands.

## Open

None.

## Resolved

- [01: Add `allowed_users` to the corpus manifest](./issues/01-manifest-allowed-users.md) (blocked by none). Context: `src/incident_rag/corpus.py`, `corpus/manifest.json`, `tests/test_corpus.py`.
- [02: Enforce per-user access in shared retrieval](./issues/02-enforce-access-in-retrieval.md) (blocked by 01, resolved). Context: [pipeline](../../src/incident_rag/pipeline.py), [access tests](../../tests/test_access.py), [pipeline tests](../../tests/test_pipeline.py), [ingestion tests](../../tests/test_ingest.py), [eval tests](../../tests/test_eval.py), [README](../../README.md), [glossary](../../GLOSSARY.md).
- [03: Take the user in the CLI and eval](./issues/03-cli-and-eval-user-argument.md) (blocked by 02, resolved). Context: [CLI](../../src/incident_rag/cli.py), [eval](../../src/incident_rag/eval.py), [eval results](../../src/incident_rag/eval_results.py), [UI](../../src/incident_rag/ui.py), [CLI/UI tests](../../tests/test_cli_ui.py), [eval tests](../../tests/test_eval.py).
- [04: Add an "Act as user" selector to the UI](./issues/04-act-as-user-selector-in-ui.md) (resolved; Chromium walkthroughs used real Chroma retrieval with local mock and live generation; live AC-6 smoke passed). Context: [Ask UI](../../src/incident_rag/ui.py), [AppTests](../../tests/test_cli_ui.py), [README](../../README.md), [glossary](../../GLOSSARY.md), [mock Alice evidence](../../docs/evidence/phase3-04-ask-alice.png), [live Alice evidence](../../docs/evidence/phase3-live-ask-alice.png), [live Bob evidence](../../docs/evidence/phase3-live-ask-bob.png), [live no-user evidence](../../docs/evidence/phase3-live-ask-no-user.png).
- [05: Document access control and report acceptance](./issues/05-document-and-report-acceptance.md) (blocked by 03, 04, resolved; AC-1 to AC-8 passed). Context: [acceptance report](../../docs/evidence/phase3-access-control-acceptance.md), [README](../../README.md), [glossary](../../GLOSSARY.md), [verification guide](../../docs/agents/verification.md).
- [06: Show a generic denial for restricted matches](./issues/06-explicit-access-denial.md) (blocked by 02 and 05, resolved; generic denial does not reveal document details). Context: [spec](../spec.md), [ADR 0004](../../docs/adr/0004-generic-access-denial.md), [pipeline](../../src/incident_rag/pipeline.py), [access tests](../../tests/test_access.py), [CLI/UI tests](../../tests/test_cli_ui.py).
