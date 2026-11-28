# 03: Verify the eligible postmortem corpus

**What to build:** A reviewed manifest of reusable English Markdown postmortems that records the metadata and reuse terms needed to safely enable ingestion.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] Each candidate records its title, company, canonical source URL, license, and license URL.
- [ ] Each selected document is plain Markdown and has an explicit reuse policy that covers its text.
- [ ] Retrieval time and a content hash are recorded for repeatability.
- [ ] Ingestion is enabled only when at least 20 eligible documents are verified.
- [ ] If fewer than 20 documents qualify, the workflow reports the verified count and candidates without relaxing the gate.
