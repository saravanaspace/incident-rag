# 02: Trace, disable, clear and safely recover the Answer cache

**What to build:** A maintainer can see in a trace whether an answer came from the Answer cache. They can turn the cache off with `ANSWER_CACHE=off` and empty it with `make clear-cache`. A broken cache never breaks answering. See the [spec](../spec.md) sections "Configuration", "Clearing", "Failure handling" and "Telemetry".

**Blocked by:** 01: Answer repeated questions from the Answer cache.

**Status:** ready-for-agent

- [ ] `pipeline.cache_lookup` and `pipeline.cache_write` appear as correctly parented stages under the answer root. On a hit, `pipeline.generation` is recorded as skipped with reason `cache_hit`, and `pipeline.response_validation` still runs. The root records `answer_cached`, plus `answer_cost_usd` 0.0 and `answer_tokens` 0 on a hit. The new names and attribute are on the telemetry allowlist.
- [ ] Sentinel tests show that no question, answer, User, evidence, cache key or path appears in telemetry or warnings at any verbosity.
- [ ] `ANSWER_CACHE` set to `off`, `0` or `false` (case-insensitive) disables reads and writes. Every question then calls the provider, and lookup and write are recorded as skipped with `not_applicable`. Any other value or unset means on. The setting is read per question.
- [ ] A corrupt entry, unknown format version, unreadable directory or failed write is treated as a miss or a skipped write. Generation proceeds and emits one sanitized warning; the answer outcome and exit code are unchanged. A corrupt entry is replaced by the next successful generation.
- [ ] `make clear-cache` removes only the Answer cache directory. The source-text cache, Index, telemetry and eval progress are untouched; a project-level test checks this.
- [ ] The README configuration section documents `ANSWER_CACHE` and `make clear-cache`. The verification guide adds the repeat-question trace check and states that regression reruns and live smoke tests use `ANSWER_CACHE=off`. `make test` passes.
