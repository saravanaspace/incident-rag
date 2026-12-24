# 03: Make question traces usable in Streamlit

**What to build:** A UI user can find the trace for each submitted question's answer, Abstention, denial or error, and can tell when recording is unavailable. Streamlit reruns and switching the simulated User do not duplicate or expose another User's trace associations. Evaluation-results loading also gets safe operational diagnostics.

**Blocked by:** 01: Trace a CLI question from start to finish.

**Status:** resolved

- [x] Every actual question submission has one root trace and, after recording starts, a small trace-ID caption beside its successful or unsuccessful outcome. An enclosing UI operation reuses the shared root/nesting contract rather than duplicating pipeline roots.
- [x] UI-only state may retain outcome/ID associations, including failures, without changing answer/result or evaluation-file schemas. Display-only history remains excluded from the next question's context.
- [x] Switching the simulated User clears question trace associations with the existing User-specific history. Rerendering history does not execute or re-log completed questions, reinitialize handlers or reread telemetry settings.
- [x] Explicitly disabled telemetry has no IDs or recording warning. Invalid active settings are surfaced safely before question side effects. An initially unavailable sink does not yield a misleading new ID.
- [x] Sink failure preserves the primary question result/exception and leaves a recording-unavailable status visible across reruns. If an ID was already exposed, its association remains marked potentially incomplete. The process does not retry the sink or re-emit its one-time failure warning on each rerun.
- [x] Evaluation-results loading distinguishes the existing missing-results empty state from unreadable-results errors in safe trace outcomes/reason codes, without logging stored questions, answers, User names, models/configuration dumps, raw errors or absolute paths. Only actual loading work is traced, not every rendered table/history item.
- [x] AppTest and existing UI tests exercise answers, Abstentions, errors/denials, disabled/unavailable modes, repeated reruns, User switching and missing/unreadable results. They assert stable IDs for displayed outcomes, fresh IDs for new submissions, no duplicated work and payload-free telemetry.
- [x] The UI still delegates questions to the shared pipeline and preserves Access control and its simulation caveat; it adds no retrieval/filtering or scoring logic. Detailed inner pipeline stages arrive independently through 02.
- [x] UI trace lookup, unavailable-state behavior and restart recovery are documented. `make test` passes, and the existing UI/question/access-control walkthrough reports whether provider behavior was live or mocked.

## Answer

Each submitted UI question now has a nested root trace whose ID follows the
display-only outcome, including denials and errors. User switching clears the
association with history. Disabled telemetry exposes no IDs or warnings;
unavailable recording remains visible, and any already-exposed ID is marked
potentially incomplete. Evaluation-results loading records safe missing and
unreadable outcomes without changing its file schema.

Verification: AppTest cases cover the question outcomes, reruns, User switching,
disabled/invalid settings, initial and mid-operation sink failures, and missing
or unreadable evaluation files. `make test` passed (313 tests) and strict mypy
passed. Provider behavior remained mocked; no live question or UI smoke was run.
