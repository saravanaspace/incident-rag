# 07: Document and verify the Phase 1 workflow

**What to build:** Complete local setup and operational documentation plus verification evidence showing that the Phase 1 application can be tested offline and manually exercised with configured APIs.

**Blocked by:** 05: Expose the answer pipeline through the CLI; 06: Expose independent questions through the Streamlit UI

**Status:** resolved

- [x] Documentation explains setup, ingestion, asking questions, starting the UI, and running tests ([README](../../../README.md)).
- [x] Required environment variables, model defaults, provider data flow, and secret-handling rules are documented.
- [x] Corpus handling (license not an eligibility criterion, local-only text and index) and the insufficient-corpus behavior are documented.
- [x] The test target is verified without network access or API credentials (`make test`: 71 tests, strict mypy).
- [x] Manual API-backed answer and unanswerable-question checks are recorded.
- [x] A UI walkthrough with two unrelated questions confirms independent answers and captured screenshot evidence.

## Answer

Manual checks ran on 2026-11-30 with the Groq key from the gitignored `.env`
(no secrets committed):

- `make ingest` re-run: `Indexed 0 documents (0 chunks); 26 unchanged; 0 removed.`
- `make ask QUESTION="What caused the incident and how did the team respond to a
  database outage?"` returned a grounded answer with
  `[1] Outage report 7 July 2020 — PythonAnywhere` as its numbered source.
- `make ask QUESTION="What is the capital of France?"` printed
  `Abstained: I couldn't find supporting evidence in the retrieved documents.`
- `make ui` walkthrough with two unrelated questions (a PythonAnywhere outage,
  then the capital of France): the first was answered with a citation, the second
  abstained with no carry-over from the first. Screenshot:
  [ui-walkthrough.png](../../../docs/evidence/ui-walkthrough.png).
- `make test`: 71 tests and strict mypy pass offline.

## Comments

- The README's "Manual smoke test" section lists the exact steps for the two
  unchecked items.
