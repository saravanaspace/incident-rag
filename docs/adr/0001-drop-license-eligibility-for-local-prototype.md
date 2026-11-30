# 0001: Drop license eligibility for the local prototype

**Status:** Accepted (2026-11-30)

## Context

Phase 1 originally admitted a postmortem only with verified reuse terms or an
approved exception (Dan Luu's list links many posts with no stated license).
That excluded most useful sources and needed a per-document exception field.

## Decision

License and reuse terms are not an eligibility criterion. A manifest entry is
eligible when its metadata is valid. License fields stay as informational
metadata, null when unknown, and the gate reports *licensed* and *unverified
reuse terms* entries separately.

The app makes no claim to rights it has not verified: source text and the
vector index stay local and are never committed, and only manifest-listed
sources are fetched.

## Consequences

- The `user_approved_exception` field was removed from the manifest schema.
- Publishing the corpus or the index would need a fresh licensing review and
  would supersede this ADR.
