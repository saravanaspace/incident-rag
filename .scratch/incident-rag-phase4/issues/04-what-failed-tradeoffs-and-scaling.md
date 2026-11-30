# 04: Write "What failed", "Tradeoffs" and "Scaling further"

**What to build:** The three reflective sections, sourced from the repository's own history (ADRs, the Phase 2 acceptance report, ticket answers, commit messages) rather than invented. Bundle A.

**Blocked by:** 01: Add README consistency checks

**Status:** resolved

- [x] "What failed" lists real failures, each with what was done or why it remains and a resolving evidence link: free-tier token limits and the daily budget stopping the complete two-mode eval; Chroma's approximate candidates varying hybrid MRR between processes; non-`[n]` citation markers from the model; false abstentions on answerable questions; unanswerable questions that still retrieve plausible chunks. Any other entry must have a pointer in the repository.
- [x] "Tradeoffs" covers local versus hosted embeddings, Groq free tier versus a paid model, fixed chunking and top-k, in-memory BM25 versus a search service, a local index versus a managed vector store, and prompt-and-citation abstention versus a calibrated threshold, each naming what was gained and given up.
- [x] "Scaling further" is brief, marked "not built", and covers corpus size, incremental indexing, a real search backend, reranking and query rewriting, access control and PII handling, caching and rate limits, observability and eval at scale. It states that Phase 3 stretch goals were not attempted.
- [x] Every link in these sections resolves (check from 01). Each evidence pointer is a Markdown link to a repository file (ADR, ticket, record or report), not bare text such as "ticket 11", so the check covers it.

## Answer

`README.md` now has the three sections (the `## Evaluation results` section is ticket 03's and untouched); `GLOSSARY.md` gains *False abstention* and *Judge*, which the sections use.

- **What failed:** five entries, each with what was done, what remains and a Markdown evidence link. Each claim was checked against its cited file: the token limits and the stopped run against the Phase 2 acceptance report, ADR 0003 and ticket 11 (still open); the Chroma variance against ADR 0003; the non-`[n]` markers against ticket 07 and `_cited_sources` in `src/incident_rag/pipeline.py` (commit abd9b37); the false abstentions (f07, f14, x02) and the one answered unanswerable question (u01) against `eval/baselines/vector-baseline.json`. No figures are quoted, so nothing is test-checked for them.
- **Tradeoffs:** a table of the six named choices, each with gained, given up and a repository source (ADRs 0001 and 0002, the Phase 1 spec, tickets 07 and 08, the acceptance report).
- **Scaling further:** one short bullet per theme, each marked "not built"; states that the Phase 3 stretch goals (incremental indexing, PII handling, access controls, audit log) were not attempted and links to the project status.
- **Links:** `uv run pytest tests/test_readme.py tests/test_project.py` passes the link-resolution, section-order and tracker checks. The only failure is `test_readme_evaluation_figures_match_the_committed_records`, red until ticket 03 marks the figures.
