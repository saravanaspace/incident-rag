# 0004: Show a generic denial for restricted matches

Status: accepted (2026-12-19)

## Context

Phase 3a originally required users without access to receive the same cautious
abstention as users whose question had no evidence. That avoided signaling the
existence of restricted material, but did not make the access restriction
explicit. The requested behavior is a generic denial for a named user whose
best match is restricted, without disclosing the document's title, URL or text.

## Decision

- A named user with no permitted approved sources receives `Access denied.`
  before the vector store is opened.
- When a named user has permitted sources, normal vector results and hybrid
  keyword/fusion results remain restricted to permitted source URLs. A separate
  Chroma query over denied URLs requests only distances. If its strongest
  vector score exceeds the strongest permitted vector score, retrieval raises
  `AccessDeniedError("Access denied.")`.
- The denied-source probe never requests document text or metadata; denied
  chunks are never returned or sent to generation. CLI and UI surface the
  generic error and skip generation.
- No-user questions keep the cautious abstention without embedding or
  generation. Invalid manifests continue to fail closed.

## Consequences

The generic denial intentionally indicates that access is restricted; it no
longer hides that a question may match inaccessible material. It does not
identify which document matched. Comparing vector scores across permitted and
denied source sets is an intentional exception to the previous rule that all
ranking must occur only within permitted sources. This exception is limited to
distance-only denial classification; user-visible retrieval, keyword statistics,
fusion, citations and generation remain permitted-only.

The simulation does not authenticate users or protect the local index from
direct filesystem access.
