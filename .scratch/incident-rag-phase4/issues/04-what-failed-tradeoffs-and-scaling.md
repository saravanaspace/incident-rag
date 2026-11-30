# 04: Write "What failed", "Tradeoffs" and "Scaling further"

**What to build:** The three reflective sections, sourced from the repository's own history (ADRs, the Phase 2 acceptance report, ticket answers, commit messages) rather than invented. Bundle A.

**Blocked by:** 01: Add README consistency checks

**Status:** ready-for-agent

- [ ] "What failed" lists real failures, each with what was done or why it remains and a resolving evidence link: free-tier token limits and the daily budget stopping the complete two-mode eval; Chroma's approximate candidates varying hybrid MRR between processes; non-`[n]` citation markers from the model; false abstentions on answerable questions; unanswerable questions that still retrieve plausible chunks. Any other entry must have a pointer in the repository.
- [ ] "Tradeoffs" covers local versus hosted embeddings, Groq free tier versus a paid model, fixed chunking and top-k, in-memory BM25 versus a search service, a local index versus a managed vector store, and prompt-and-citation abstention versus a calibrated threshold, each naming what was gained and given up.
- [ ] "Scaling further" is brief, marked "not built", and covers corpus size, incremental indexing, a real search backend, reranking and query rewriting, access control and PII handling, caching and rate limits, observability and eval at scale. It states that Phase 3 stretch goals were not attempted.
- [ ] Every link in these sections resolves (check from 01). Each evidence pointer is a Markdown link to a repository file (ADR, ticket, record or report), not bare text such as "ticket 11", so the check covers it.
