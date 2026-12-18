# 06: Show a generic denial for restricted matches

**What to build:** When a named user asks about material they cannot access,
show an explicit but generic denial. Never reveal the restricted document's
title, URL or text. Spec: [spec.md](../spec.md).

**Blocked by:** 02, 05

**Status:** resolved

- [x] A named user with no permitted sources gets generic `Access denied.`
- [x] If a denied vector match is stronger than the best permitted match, both
  retrieval modes raise the same generic denial without generation.
- [x] The denied-source probe requests distances only; allowed retrieval,
  keyword scoring, fusion and generation stay limited to permitted sources.
- [x] No-user questions retain the cautious abstention without embedding or
  generation.
- [x] Retrieval-only evaluation records access-denied results as empty
  retrievals rather than aborting the comparison.
- [x] CLI and UI surface the generic message without restricted document details.
- [x] The spec and ADR record the disclosure and ranking tradeoff; README and
  verification guidance are updated.

## Answer

Implemented `AccessDeniedError` with a generic `Access denied.` message for
users with no permitted sources and for denied vector matches that outrank the
best permitted match. The separate Chroma probe requests only distances; it
never exposes denied text or metadata to the caller or generation. No-user
questions retain their original pre-embedding abstention. Focused tests cover
both retrieval modes, denied-source query shape, no-user behavior, and CLI/UI
messaging. Retrieval-only eval treats the explicit denial as a miss. `make test`
passes (264 tests; strict mypy passes for 24 source files).
