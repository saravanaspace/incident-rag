# 07: Document and verify the Phase 1 workflow

**What to build:** Complete local setup and operational documentation plus verification evidence showing that the Phase 1 application can be tested offline and manually exercised with configured APIs.

**Blocked by:** 05: Expose the answer pipeline through the CLI; 06: Expose independent questions through the Streamlit UI

**Status:** claimed — documentation done; manual API-backed checks need `OPENAI_API_KEY`

- [x] Documentation explains setup, ingestion, asking questions, starting the UI, and running tests ([README](../../../README.md)).
- [x] Required environment variables, model defaults, provider data flow, and secret-handling rules are documented.
- [x] Corpus handling (license not an eligibility criterion, local-only text and index) and the insufficient-corpus behavior are documented.
- [x] The test target is verified without network access or API credentials (`make test`: 67 tests, strict mypy).
- [ ] Manual API-backed answer and unanswerable-question checks are recorded.
- [ ] A UI walkthrough with two unrelated questions confirms independent answers and captured screenshot evidence.

## Comments

- The README's "Manual smoke test" section lists the exact steps for the two
  unchecked items.
