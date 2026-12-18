# 02: Enforce per-user access in shared retrieval

**What to build:** `retrieve` and `answer_question` take a `user`, and retrieval returns only chunks from documents that list that user, filtered before ranking in both modes. No user, an unknown user or an unreadable manifest yields nothing, never everything. Spec: [spec.md](../spec.md).

**Blocked by:** 01

**Status:** resolved

- [x] `retrieve(question, mode, user)` and `answer_question(question, mode, user)` accept `user: str | None`; the permitted source URLs are derived from the manifest on each call, so a manifest edit applies without re-ingesting.
- [x] The vector query is restricted with a Chroma `where` on `source_url`, and the keyword index is scored over a per-user view of the permitted chunks only, so top-k, document frequencies and fusion never include restricted text. A source absent from the manifest or rejected by validation is visible to nobody.
- [x] No user, an unknown user, or a user with no documents returns no chunks, and `answer_question` abstains with the cautious message without calling generation; the message does not reveal that restricted documents exist.
- [x] A missing or invalid manifest at query time raises an error rather than allowing unrestricted retrieval.
- [x] Tests (real Chroma, fake embeddings, mocked generation) use a restricted document that is the best match on both vector and keyword ranking, and assert that for another user and for no user its text and source never appear in retrieved chunks, citations, the generation prompt or the answer, in both modes, while the permitted user still gets it. A manifest edit changes the outcome with no re-ingest.
- [x] `make test` passes offline.

## Answer

Implemented in [`pipeline.py`](../../../src/incident_rag/pipeline.py): both public
functions take an optional user, defaulting to no access. Each retrieval reloads
and validates the manifest, derives permitted approved source URLs, and pushes a
`source_url` `$in` filter into Chroma before vector ranking. Hybrid retrieval
derives a permitted-only view of the cached keyword index, including term counts,
document frequencies and average length, before BM25 scoring and fusion. Unlisted
and rejected sources (including ambiguous duplicate URLs) are denied.

Missing/unreadable files, invalid JSON/structure/field types and malformed ACLs
raise an explicit `AccessManifestError` without source details or an unrestricted
fallback. Missing/null/empty ACLs deny everyone. No user or no accessible sources
returns the existing cautious abstention without opening the vector store,
embedding or generation.

The no-access message described here was superseded by follow-up ticket
[06](./06-explicit-access-denial.md): a named user with no permitted sources
now gets a generic `Access denied.` error, while no-user questions still
abstain.

Evidence:

- [`tests/test_access.py`](../../../tests/test_access.py): 42 cases using real
  Chroma, fake embeddings and mocked generation. Restricted best matches exceed
  the candidate pool; both modes still fill top-k from permitted sources. Checks
  cover retrieved text/sources, citations, generation prompts and answers for
  alice and bob; omitted/no/unknown/case-mismatched users; empty ACLs; live
  grant/revoke edits without ingestion; manifest failures after a successful
  query; and rejected/non-manifest sources. A worked keyword-ranking example
  verifies that restricted document frequencies and lengths cannot change the
  permitted ranking or fused scores.
- Focused pipeline/access/ingestion run: **85 passed**. Existing
  [`test_pipeline.py`](../../../tests/test_pipeline.py),
  [`test_ingest.py`](../../../tests/test_ingest.py), and
  [`test_eval.py`](../../../tests/test_eval.py) now explicitly authorize their
  synthetic sources/users, preserving their earlier behavioral assertions.
  Eval tests use the existing retrieval callback seam; no eval application code
  or ticket 03 behavior changed.
- `make test`: **234 passed**, strict mypy clean across **24 source files**, offline.
- `make verify-corpus`: **26 approved**, ingestion enabled, with **6** recorded
  licenses and **20** unverified reuse terms; the approved ACL split is unchanged.
- `git diff --check`: clean. README documents the shared API and partial rollout;
  glossary defines User and Access control.

Live-provider/UI smoke was not run: CLI/eval user propagation and the UI selector
remain in tickets 03/04. The shared-pipeline behavior is verified offline here;
full command/UI acceptance remains with those tickets and ticket 05.
