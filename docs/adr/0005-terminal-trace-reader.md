# 0005: Add a read-only terminal trace reader

Status: accepted (2026-12-23)

## Context

The approved observability spec excluded a trace-viewer UI and "a separate
trace-query command". Recorded traces were JSON Lines that needed `jq` or
manual filtering to read, which made the feature hard to use on a local
prototype.

## Decision

- `make trace [ID=<id>]` and `make traces` read the local JSONL (including
  rotated backups) and print an indented stage tree or a recent-trace list.
- The reader is read-only: it adds no record fields or dependencies, never
  initializes telemetry and shows only fields already in the allowlisted
  records, so it adds no payloads.
- A UI viewer, a query service and any export remain out of scope.

## Consequences

The spec's out-of-scope list now allows this one terminal query surface. The
reader inherits the recorder's best-effort retention: rotated-away spans can
appear as orphan roots, which the reader lists after true roots.
