# Incident RAG Phase 2 issue map

Spec: [spec.md](./spec.md). Build tickets 01–06 together on one integration
branch (Bundle A), pass the baseline gate (07), then build 08–10 (Bundle B).

## Bundle A

- [01: Show latency, estimated cost and a cautious abstention](./issues/01-show-latency-cost-and-cautious-abstention.md)
- [02: Add a validated eval set](./issues/02-eval-set-and-validator.md) (blocked by none)
- [03: Retrieval-only eval for vector mode](./issues/03-retrieval-only-eval-for-vector-mode.md) (blocked by 02)
- [04: Answer-level eval with rate-limit friendliness](./issues/04-answer-level-eval-with-rate-limit-friendliness.md) (blocked by 01, 03)
- [05: Judge pass and resumable runs](./issues/05-judge-pass-and-resumable-runs.md) (blocked by 04)

## Gate (human in the loop)

- [07: Run and commit the vector-only baseline](./issues/07-run-and-commit-vector-only-baseline.md) (blocked by 05, 06)

## Bundle B

- [08: Hybrid retrieval and two-mode eval](./issues/08-hybrid-retrieval-and-two-mode-eval.md) (blocked by 07)
- [09: Run the comparison and decide the default mode](./issues/09-run-comparison-and-decide-default-mode.md) (human in the loop; blocked by 08)
- [10: Document Phase 2 and report acceptance](./issues/10-document-phase2-and-report-acceptance.md) (blocked by 09)
- [11: Complete the two-mode API-backed eval and revisit the default mode](./issues/11-complete-two-mode-api-eval.md) (follow-up to 09 and 10)

## Resolved

- [01: Show latency, estimated cost and a cautious abstention](./issues/01-show-latency-cost-and-cautious-abstention.md)
  - Context: [pipeline implementation](../../src/incident_rag/pipeline.py),
    [CLI](../../src/incident_rag/cli.py), [UI](../../src/incident_rag/ui.py).
- [02: Add a validated eval set](./issues/02-eval-set-and-validator.md): `src/incident_rag/eval.py`, `eval/eval_set.json`, `tests/test_eval.py`, `Makefile`.
- [03: Retrieval-only eval for vector mode](./issues/03-retrieval-only-eval-for-vector-mode.md): `src/incident_rag/pipeline.py`, `src/incident_rag/eval.py`, `tests/test_eval.py`.
- [04: Answer-level eval with rate-limit friendliness](./issues/04-answer-level-eval-with-rate-limit-friendliness.md): `src/incident_rag/eval.py`, `src/incident_rag/pacing.py`, `src/incident_rag/pipeline.py`, `tests/test_eval.py`, `tests/test_pacing.py`.
- [05: Judge pass and resumable runs](./issues/05-judge-pass-and-resumable-runs.md): `src/incident_rag/judge.py`, `src/incident_rag/eval_progress.py`, `src/incident_rag/eval.py`, `tests/test_judge.py`, `tests/test_eval.py`.
- [06: Eval results UI tab](./issues/06-eval-results-ui-tab.md): `src/incident_rag/ui.py`, `src/incident_rag/eval_results.py`, `tests/test_cli_ui.py`.
- [07: Run and commit the vector-only baseline](./issues/07-run-and-commit-vector-only-baseline.md): `eval/baselines/vector-baseline.json` (full set), `eval/baselines/vector-baseline-small.json`, `eval/eval_set_small.json`.
- [08: Hybrid retrieval and two-mode eval](./issues/08-hybrid-retrieval-and-two-mode-eval.md): `src/incident_rag/pipeline.py`, `src/incident_rag/eval.py`, `src/incident_rag/eval_results.py`, `src/incident_rag/cli.py`, `src/incident_rag/ui.py`, `Makefile`, `tests/test_pipeline.py`, `tests/test_eval.py`, `tests/test_cli_ui.py`, `tests/test_project.py`.
- [09: Run the comparison and decide the default mode](./issues/09-run-comparison-and-decide-default-mode.md): `src/incident_rag/pipeline.py`, `src/incident_rag/cli.py`, `src/incident_rag/ui.py`, `docs/adr/0003-hybrid-default-retrieval-mode.md`, `tests/`. Decided on retrieval-only results (hybrid default); answer-level comparison pending.
- [10: Document Phase 2 and report acceptance](./issues/10-document-phase2-and-report-acceptance.md): `README.md`, `GLOSSARY.md`, `docs/agents/verification.md`, `docs/evidence/phase2-acceptance.md`, `docs/evidence/phase2-*.png`. Partly met; see the ticket.
- [12: Refresh evals for the expanded corpus](./issues/12-refresh-evals-for-expanded-corpus.md): `eval/eval_set.json`, `eval/eval_set_original_35.json`, `eval/baselines/corpus-expanded-retrieval-only.json`, `tests/test_eval.py`, `tests/test_readme.py`, `README.md`, `docs/adr/0007-refresh-eval-for-expanded-corpus.md`.
