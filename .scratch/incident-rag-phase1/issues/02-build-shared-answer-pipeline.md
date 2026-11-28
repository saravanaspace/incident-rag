# 02: Build the shared evidence-grounded answer pipeline

**What to build:** A shared, typed pipeline that independently answers a question from retrieved local evidence and exposes the answer, citations, retrieved chunks, and abstention outcome to its callers.

**Blocked by:** 01: Scaffold the runnable Python project

**Status:** resolved

- [x] The pipeline uses a fixed, documented top-k retrieval and chunking configuration.
- [x] Embedding and generation providers use environment-configurable model IDs with the specified defaults.
- [x] Generated answers are instructed to use only retrieved evidence and abstain when evidence is insufficient.
- [x] Returned citations include title, company, and source URL, and retrieved chunks include their scores.
- [x] Focused tests use synthetic fixtures and mocked providers, including a supported abstention case.
