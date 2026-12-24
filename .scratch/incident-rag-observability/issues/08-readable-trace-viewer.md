# 08: Show local traces in a readable terminal view

**What to build:** A maintainer can read a recorded trace as an indented tree of stages, outcomes, durations, skip/reuse events and safe counts, and list recent traces, without installing JSON tooling. This is a read-only terminal view over the existing JSONL; it adds no record fields, dependencies or telemetry of its own.

**Blocked by:** 07: Trace answer/Judge evaluation, budgets and resume.

**Status:** resolved

- [x] `make trace` prints the latest trace and `make trace ID=<trace id>` prints a given one as a tree: operation, outcome (`unfinished` when no terminal record exists), duration, allowlisted attributes, and `skipped`/`reused`/`diagnostic` events in time order under their span.
- [x] `make traces` lists the most recent traces, newest first, with start time, trace ID, root operation, outcome, duration and span count.
- [x] The reader searches the configured `INCIDENT_RAG_LOG_DIR` (default `data/telemetry/`), includes rotated backups, skips malformed lines, and exits non-zero with a stderr message when no trace is found. It never initializes telemetry or writes files.
- [x] It prints only fields already present in the allowlisted records, so it adds no payloads; sentinel content absent from the JSONL is absent from the view.
- [x] A test at the telemetry/trace-reading seam covers nesting, events, error outcomes, listing order, unknown IDs and malformed lines. README and verification docs describe the commands; the spec records that a terminal reader is in scope while a UI trace viewer remains out. `make test` passes.

## Answer

- Added `src/incident_rag/trace_view.py` (`python -m incident_rag.trace_view [ID] [--list] [--dir DIR]`) and the `trace` / `traces` Make targets. It rebuilds span parentage from `operation.started`/`finished` records and attaches `skipped`/`reused`/`diagnostic` events to their spans.
- Tests write real traces through the telemetry module to a temporary directory and assert the rendered tree, listing and failure paths. `make test` passes.
- Checked by hand against a real recorded UI question trace (hybrid retrieval stages, generation with tokens and cost) and `make traces`.
