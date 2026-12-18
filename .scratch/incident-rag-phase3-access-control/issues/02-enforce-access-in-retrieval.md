# 02: Enforce per-user access in shared retrieval

**What to build:** `retrieve` and `answer_question` take a `user`, and retrieval returns only chunks from documents that list that user, filtered before ranking in both modes. No user, an unknown user or an unreadable manifest yields nothing, never everything. Spec: [spec.md](../spec.md).

**Blocked by:** 01

**Status:** open

- [ ] `retrieve(question, mode, user)` and `answer_question(question, mode, user)` accept `user: str | None`; the permitted source URLs are derived from the manifest on each call, so a manifest edit applies without re-ingesting.
- [ ] The vector query is restricted with a Chroma `where` on `source_url`, and the keyword index is scored over a per-user view of the permitted chunks only, so top-k, document frequencies and fusion never include restricted text. A source absent from the manifest or rejected by validation is visible to nobody.
- [ ] No user, an unknown user, or a user with no documents returns no chunks, and `answer_question` abstains with the cautious message without calling generation; the message does not reveal that restricted documents exist.
- [ ] A missing or invalid manifest at query time raises an error rather than allowing unrestricted retrieval.
- [ ] Tests (real Chroma, fake embeddings, mocked generation) use a restricted document that is the best match on both vector and keyword ranking, and assert that for another user and for no user its text and source never appear in retrieved chunks, citations, the generation prompt or the answer, in both modes, while the permitted user still gets it. A manifest edit changes the outcome with no re-ingest.
- [ ] `make test` passes offline.
