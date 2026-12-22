# 07: Trace answer/Judge evaluation, budgets and resume

**What to build:** A maintainer can follow answer-level evaluation through generation, Judge calls, deliberate pacing, progress persistence and budget stops, then distinguish newly executed work from reused progress on a later invocation. Failures and partial results are explicit without changing existing evaluation behavior or double-counting provider use.

**Blocked by:** 06: Trace retrieval-only evaluation runs.

**Status:** ready-for-agent

- [ ] Answer-level runs extend the shared run/mode/question structure with executed answer, Judge, pacing-wait and progress/results persistence stages. Generation and Judge provider work are distinguishable; nested calls share the evaluation trace and print no extra CLI IDs.
- [ ] Application-level provider timing includes SDK retry time without tracing individual attempts, adding calls or changing retries. Safe usage/cost attributes represent unavailable data as null; provider failure categories/status codes follow the approved allowlist.
- [ ] Resumed invocations have fresh root traces without persisted cross-run trace links. Saved progress and earlier-mode reuse produce enclosing-operation events identifying their approved origin, not fabricated provider spans.
- [ ] Reused answers/judgements and cached retrieval are counted separately from newly executed work. Newly incurred usage/cost is aggregated once for executed calls and never charged again for saved or cross-mode shared results. Existing evaluation output metrics retain their established meaning and schema.
- [ ] Question ordinals remain consistent across modes within one invocation only. The telemetry never records raw questions, answers, evidence, expected source identifiers, User names, raw Judge/provider content or unvalidated question IDs.
- [ ] Pacing waits, daily-budget stops and consequent skipped work are observable without changing pacing/budget policies. Budget-limited or failure-incomplete runs are partial according to existing result/exit semantics, not falsely reported complete.
- [ ] Answer failures, Judge failures and progress/results write failures are safely attributed to their executed stage. Existing continue/stop behavior, saved progress, fingerprints, scoring denominators and original exceptions remain unchanged. Telemetry sink failure never masks the primary operation.
- [ ] Existing injected-callable/fake-pacing/progress-store tests cover fresh execution, saved-progress resume, cross-mode sharing, abstained answers that skip Judge, provider/Judge failure, budget stops, waits and persistence failure. Compare actual provider calls and newly incurred accounting against emitted records, enabled and disabled.
- [ ] Sentinel-leak checks inspect INFO/DEBUG telemetry and new warnings, including exception chains/provider bodies and stored-progress content. Lifecycle and required reuse/skip events survive all diagnostic thresholds.
- [ ] Evaluation trace lookup, partial-run interpretation, reuse accounting, retry limitations and best-effort delivery are documented. `make test` passes; any full/live evaluation evidence states whether it completed or stopped, what was mocked and what provider usage actually occurred.
