# 01: Trace a CLI question from start to finish

**What to build:** A maintainer can ask a question through the CLI, find its root trace using the ID on stderr, and inspect a safe local operational record without changing the answer on stdout. Deliver the reusable telemetry foundation through this working flow, including configuration, bounded storage and explicit failure behavior. Detailed inner pipeline stages belong to 02; this slice must already classify the question's root outcome correctly.

**Blocked by:** None (can start immediately).

**Status:** resolved

- [x] An actual CLI question emits a fresh root start/finish pair with the approved versioned JSONL fields, UTC timestamps, opaque correlation IDs, null root parent, non-negative monotonic duration and correct success, Abstention, denial, error or cancellation outcome when applicable. Existing results, exceptions, stdout and exit codes are preserved apart from agreed telemetry diagnostics.
- [x] Exactly one root trace ID is printed to stderr only after its start record is successfully written. Direct context-only pipeline calls need not print IDs. The shared interface supports enclosing/nested operations and safe recording-availability reporting for later CLI/UI callers without changing answer/result schemas.
- [x] The shared telemetry mechanism uses standard-library facilities, synchronous thread-safe writes and context-local state. It initializes lazily, never on import, leaves the root logger alone, reads settings only once and installs no duplicate handlers. Context resets after normal or exceptional execution.
- [x] The three approved environment settings work with enabled/INFO defaults and the project's local telemetry data directory. Enablement accepts exactly lowercase true/false; invalid active values fail safely before workflow side effects. Explicit OFF bypasses unused directory/level validation and creates no files, records, IDs or telemetry warnings.
- [x] All supported diagnostic thresholds preserve lifecycle and required semantic trace records. Extra diagnostic messages respect the configured threshold; DEBUG never permits payload capture.
- [x] Local process-specific streams use a process ID and random startup suffix, owner-only creation permissions where supported, 5-MiB rotation with four backups and a 16-KiB serialized-record bound. Optional diagnostic frames alone may be truncated with an explicit marker; core records stay valid JSON. The default telemetry directory is ignored by version control.
- [x] Opening, writing or rotating the validly configured sink can fail without changing the primary question result/exception. The failure emits one fixed payload-free stderr warning, disables recording without per-request retries until restart and does not present an unrecorded new ID or claim completeness after a mid-operation failure.
- [x] Records use allowlisted fields only. Questions, answers, prompts, evidence, embeddings, document/User identifiers, source hashes/URLs, secrets, headers, provider bodies, environment dumps and absolute paths are excluded. Raw exception strings/chains and dependency records are never forwarded; safe error categories and application-only module/function/line locations follow the spec.
- [x] Offline tests through the public question/CLI seams inspect real temporary JSONL for schema, outcomes, disabled-mode behavior, unchanged application results and absence of sentinel payloads at INFO/DEBUG. Deterministic failure injection covers startup/write/rotation failures and preservation of the original error.
- [x] Focused persistence tests demonstrate record-size limits and rotation with small injected limits, thread-safe valid records and isolated streams from two processes; initialization/configuration-lifetime tests prove no import side effects or rereading settings.
- [x] Related operator documentation explains configuration, trace-ID lookup/filtering, local privacy boundaries, synchronous-write latency limitations, per-process rather than global storage bounds, manual old-stream cleanup, restart recovery and best-effort delivery. It states that this slice supplies root question traces, not yet every inner stage or workflow.
- [x] Relevant offline tests and strict typing pass through `make test`. Any question/access-control smoke check reports honestly whether a live provider or a mock was used. No new provider behavior, paid telemetry service, exporter or background queue is introduced.

## Answer

Implemented the shared local telemetry recorder and CLI question root trace in
`src/incident_rag/telemetry.py` and `src/incident_rag/cli.py`. Added offline CLI,
privacy, configuration, nested/concurrent context, cancellation, process
isolation, rotation and sink-failure tests; updated the operator docs and ignored
the default telemetry directory. Inner pipeline stages and workflows remain
tracked by issues 02–07.

Verified with `make test`: 289 tests passed and strict mypy reported no issues
in 26 source files. `git diff --check` passed. Provider-dependent question and
access-control smoke checks were not run live; the new behavior tests mock the
question pipeline and do not require credentials or network access.
