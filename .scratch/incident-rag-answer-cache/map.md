# Answer cache issue map

Source: [answer cache spec](./spec.md), from GitHub issue #24.

## Tickets

| Ticket | Blocked by | Delivers | Implementation context |
| --- | --- | --- | --- |
| [01: Answer repeated questions from the Answer cache](./issues/01-answer-repeated-questions-from-cache.md) | None | Cached, $0 repeat answers in the CLI and UI after permitted retrieval, with a visible marker. | [pipeline.py](../../src/incident_rag/pipeline.py), [paths.py](../../src/incident_rag/paths.py), [test_pipeline.py](../../tests/test_pipeline.py), [test_access.py](../../tests/test_access.py), [conftest.py](../../tests/conftest.py), [README](../../README.md), [glossary](../../GLOSSARY.md) |
| [02: Trace, disable, clear and safely recover the Answer cache](./issues/02-observe-control-and-recover-cache.md) | 01 | Cache telemetry, the `ANSWER_CACHE` off switch, `make clear-cache`, and fallback to generation on cache failure. | [pipeline.py](../../src/incident_rag/pipeline.py), [telemetry.py](../../src/incident_rag/telemetry.py), [Makefile](../../Makefile), [test_pipeline.py](../../tests/test_pipeline.py), [test_project.py](../../tests/test_project.py), [verification](../../docs/agents/verification.md) |
| [03: Reuse cached answers in answer evaluation](./issues/03-reuse-cached-answers-in-evaluation.md) | 01, 02 | Cached answers in `make eval` that skip pacing, plus `--no-cache` and cached counts in results. | [eval.py](../../src/incident_rag/eval.py), [eval_progress.py](../../src/incident_rag/eval_progress.py), [test_eval.py](../../tests/test_eval.py), [README](../../README.md) |

All three tickets are resolved.

## Working the frontier

- Start with ticket 01. Tickets 02 and 03 follow in order and can be built later.
- Implementation context lists the expected starting points; replace it with the actual files when resolving each ticket.
- To resolve a ticket, verify its criteria, add an `## Answer`, tick the verified boxes, set its status to resolved and update this map. Publication does not resolve a ticket.
