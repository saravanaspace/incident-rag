# 02: Build the shared evidence-grounded answer pipeline

**What to build:** A shared, typed pipeline that independently answers a question from retrieved local evidence and exposes the answer, citations, retrieved chunks, and abstention outcome to its callers.

**Blocked by:** 01: Scaffold the runnable Python project

**Status:** ready-for-agent

- [ ] The pipeline uses a fixed, documented top-k retrieval and chunking configuration.
- [ ] Embedding and generation providers use environment-configurable model IDs with the specified defaults.
- [ ] Generated answers are instructed to use only retrieved evidence and abstain when evidence is insufficient.
- [ ] Returned citations include title, company, and source URL, and retrieved chunks include their scores.
- [ ] Focused tests use synthetic fixtures and mocked providers, including a supported abstention case.
