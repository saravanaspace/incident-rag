# Incident RAG observability issue map

Source: [approved logging and tracing spec](./spec.md).

## Tickets

| Ticket | Blocked by | Delivers | Implementation context |
| --- | --- | --- | --- |
| [01: Trace a CLI question from start to finish](./issues/01-trace-cli-question.md) | None | A usable CLI root trace with safe configuration, local persistence and failure handling. | [telemetry.py](../../src/incident_rag/telemetry.py), [cli.py](../../src/incident_rag/cli.py), [test_telemetry.py](../../tests/test_telemetry.py), [test_cli_ui.py](../../tests/test_cli_ui.py), [README](../../README.md), [gitignore](../../.gitignore) |
| [02: Explain retrieval, generation and unsuccessful questions](./issues/02-trace-shared-pipeline-stages.md) | 01 | Detailed shared-pipeline stages, access-safe outcomes and standalone retrieval. | [pipeline.py](../../src/incident_rag/pipeline.py), [telemetry.py](../../src/incident_rag/telemetry.py), [test_pipeline.py](../../tests/test_pipeline.py), [test_access.py](../../tests/test_access.py), [conftest.py](../../tests/conftest.py), [README](../../README.md), [verification](../../docs/agents/verification.md) |
| [03: Make question traces usable in Streamlit](./issues/03-expose-streamlit-traces.md) | 01 | Question IDs, rerun-safe recording status and evaluation-results loading diagnostics. | [ui.py](../../src/incident_rag/ui.py), [test_cli_ui.py](../../tests/test_cli_ui.py), [README](../../README.md), [verification](../../docs/agents/verification.md) |
| [04: Trace corpus verification and Candidate discovery](./issues/04-trace-corpus-verification-and-discovery.md) | 01 | Command-traced verification and discovery with the Corpus gate outcome, safe discovery counts/reasons and no Manifest edits. | [corpus.py](../../src/incident_rag/corpus.py), [discover.py](../../src/incident_rag/discover.py), [telemetry.py](../../src/incident_rag/telemetry.py), [test_corpus.py](../../tests/test_corpus.py), [test_discover.py](../../tests/test_discover.py), [README](../../README.md), [verification](../../docs/agents/verification.md) |
| [05: Trace ingestion and demonstrate idempotency](./issues/05-trace-ingestion.md) | 01 | A traced ingestion that explains cache use, fetching, embedding and Index mutations, including idempotent no-op reruns. | [ingest.py](../../src/incident_rag/ingest.py), [corpus.py](../../src/incident_rag/corpus.py), [telemetry.py](../../src/incident_rag/telemetry.py), [test_ingest.py](../../tests/test_ingest.py), [README](../../README.md), [verification](../../docs/agents/verification.md) |
| [06: Trace retrieval-only evaluation runs](./issues/06-trace-retrieval-only-evaluation.md) | 02 | Retrieval-only evaluation runs traced from one command ID through each mode/question and results persistence. | [eval.py](../../src/incident_rag/eval.py), [pipeline.py](../../src/incident_rag/pipeline.py), [telemetry.py](../../src/incident_rag/telemetry.py), [test_eval.py](../../tests/test_eval.py), [README](../../README.md), [verification](../../docs/agents/verification.md) |
| [07: Trace answer/Judge evaluation, budgets and resume](./issues/07-trace-answer-evaluation-and-resume.md) | 06 | Answer/Judge stages, pacing, partial outcomes and reuse-aware accounting. | [eval.py](../../src/incident_rag/eval.py), [eval_progress.py](../../src/incident_rag/eval_progress.py), [telemetry.py](../../src/incident_rag/telemetry.py), [test_eval.py](../../tests/test_eval.py), [README](../../README.md), [verification](../../docs/agents/verification.md) |
| [08: Show local traces in a readable terminal view](./issues/08-readable-trace-viewer.md) | 07 | `make trace` / `make traces` tree and list views over the local JSONL. | [trace_view.py](../../src/incident_rag/trace_view.py), [test_telemetry.py](../../tests/test_telemetry.py), [Makefile](../../Makefile), [README](../../README.md), [verification](../../docs/agents/verification.md) |

## Working the frontier

- All eight issues are resolved. Ticket 08 is a follow-up reader added after the seven-ticket feature was complete.
- These are prerequisite edges, not a requirement to finish unrelated workflows before evaluation.
- Every ticket includes its own behavior tests and directly related documentation. No preliminary refactor or separate test-only ticket is required.
- Tickets 01–07 complete the feature. Ticket 07 alone is not feature-wide acceptance.
- To resolve a ticket, verify its criteria, add an `## Answer`, tick the verified boxes, set its status to resolved and add implementation/test context pointers here. No ticket is resolved by publication.

## Spec acceptance coverage

| Spec criterion | Owning tickets |
| --- | --- |
| AC-1: Correlated workflow stages and discoverable IDs | 01 establishes the contract; 02-07 apply it to their workflows. |
| AC-2: Distinct outcomes, skipped/reused work and correct accounting | 01 establishes root outcomes; 02 and 04-07 cover workflow-specific semantics. |
| AC-3: No prohibited payloads or identifiers | 01 establishes safe serialization/errors; 02-07 add workflow-specific leak checks. |
| AC-4: Preserve behavior and provider-call counts | Every ticket verifies the behavior it instruments, enabled and disabled. |
| AC-5: Stable initialization, isolated context and User-switch cleanup | 01 establishes fixed configuration/thread/process behavior; 02 verifies nested/concurrent pipeline context; 03 covers Streamlit reruns and User switching. |
| AC-6: Bounded JSONL, rotation and process isolation | 01. |
| AC-7: Explicit invalid configuration and persistent sink-failure handling | 01 establishes the failure contract; 03 verifies persistent UI presentation; other tickets preserve it. |
| AC-8: Documentation, offline verification and honest smoke evidence | Every ticket documents and verifies its own slice; feature completion requires the combined checks to pass. |
