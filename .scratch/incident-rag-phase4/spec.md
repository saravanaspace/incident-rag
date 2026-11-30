# Incident RAG Phase 4: README write-up

**Status:** Implemented on branch `phase4/readme` (final pass on `phase4/t06`), pending user review and approval; nothing is merged to `main`. Acceptance report: [phase4-acceptance.md](../../docs/evidence/phase4-acceptance.md) (AC-1 partly keyless only, AC-2, AC-3 and AC-5 to AC-8 need the user's review; a with-key cold read is tracked in issue 07).
**Triage:** ready-for-agent
**Scope:** Phase 4 only (docs). Builds on the approved [Phase 1](../incident-rag-phase1/spec.md) and [Phase 2](../incident-rag-phase2/spec.md) specs, whose behaviour is unchanged. Phase 3 (incremental indexing, PII handling, access controls) was optional and was never specified or built; this phase documents it as not done.

## Problem Statement

A newcomer who opens the repository sees a README that grew phase by phase. Setup, commands, configuration, evaluation results and project history are interleaved, there is no picture of how the pieces fit together, the only UI screenshots are in an evidence folder the README barely mentions, and nothing says what did not work, what was traded away, or what would change at larger scale. The evaluation numbers are quoted by hand, so they can drift from the committed records. I cannot hand this repository to someone as a portfolio piece or a starting point without explaining it in person.

## Solution

Rewrite the README so a reader can go from zero to a running, evaluated Incident RAG app and understand the design without help. It gains: a short overview, a setup section, an architecture diagram, UI screenshots, an evaluation results section whose numbers come from the committed records, an honest "what failed" section, a "tradeoffs" section, and a brief "scaling further" section. Repo-consistency tests keep the README's links, commands, settings and quoted figures in step with the code and the committed eval records, so it cannot silently go stale.

## User Stories

1. As a first-time reader, I want a two-or-three sentence overview at the top of the README, so that I know what Incident RAG is and what it is not (a local prototype) within seconds.
2. As a first-time reader, I want to know which questions the app can answer and see one example, so that I can judge whether it is relevant to me.
3. As a developer setting up the project, I want prerequisites (Python 3.11, uv, a Groq key) listed in one place, so that I know what I need before I start.
4. As a developer setting up the project, I want copy-pasteable setup steps from clone to first answer, so that I get a working app without reading code.
5. As a developer setting up the project, I want to be told that `make test` and `make ingest` need no API key, so that I can verify my environment before getting credentials.
6. As a developer, I want the README to say where to get a Groq key and where to put it (the gitignored `.env`), so that I never commit a secret.
7. As a developer, I want a single table of every `make` target with what it does and which need credentials or network, so that I can choose the right command.
8. As a developer, I want a single table of every environment variable with purpose and default, so that I can configure models, prices, pacing and retrieval mode.
9. As a developer, I want the documented environment variables to match the ones the code reads, so that the README never lists a setting that does nothing.
10. As a reader, I want an architecture diagram showing how the manifest, source cache, chunks, index, shared pipeline, CLI, UI and eval relate, so that I understand the system at a glance.
11. As a reader, I want the diagram to show which data stays on the machine (corpus text, embeddings, index) and what is sent to the generation provider (the question plus retrieved excerpts), so that I understand the privacy boundary.
12. As a reader, I want the diagram to show that the CLI, the UI and the eval all call the same shared pipeline, so that I trust that eval numbers describe the app users see.
13. As a reader, I want the diagram to render on GitHub without extra tooling, so that I do not need to build or open an image editor.
14. As a reader, I want a short data-flow walkthrough next to the diagram (ingest, retrieve, generate, cite or abstain), so that I can follow one question through the system.
15. As a reader, I want the terms *Postmortem*, *Chunk*, *Index*, *Retrieval mode*, *Hybrid search*, *Citation*, *Abstention*, *Hit rate* and *MRR* used consistently with the glossary, so that the README and code speak the same language.
16. As a reader, I want a pointer to the glossary and ADRs, so that I can find the reasons behind decisions.
17. As a reader, I want UI screenshots of the Ask tab showing an answer, numbered sources, latency, estimated cost and the Retrieved chunks panel, so that I see the product without running it.
18. As a reader, I want a screenshot of an abstention in the cautious wording, so that I see how the app behaves when evidence is missing.
19. As a reader, I want a screenshot of the Eval results tab with real results, so that I see how quality is reported.
20. As a reader, I want every screenshot to carry a one-line caption saying what it shows and when it was taken, so that I can tell whether it is current.
21. As a maintainer, I want screenshots to show the current UI (including the retrieval mode selector), so that the README does not show a layout that no longer exists.
22. As a maintainer, I want screenshots to be small enough to keep the repository light, so that cloning stays fast.
23. As a reader, I want an optional short GIF or video of the Ask flow if one was recorded, so that I see the interaction, without the README depending on it.
24. As a reader, I want an Evaluation results section that states the eval set size and composition (factual, cross-document, unanswerable), so that I know how much weight the numbers carry.
25. As a reader, I want the vector baseline numbers (hit rate, MRR, per-category, abstention and false-abstention rates, latency, cost) in a table, so that I know where we started.
26. As a reader, I want the vector-versus-hybrid retrieval comparison in a side-by-side table, so that I can see whether hybrid helped.
27. As a reader, I want each results table to name the committed file it came from, so that I can verify every number.
28. As a maintainer, I want a test that fails when a figure in the README differs from the committed eval record, so that the numbers cannot drift.
29. As a reader, I want the run-to-run variance of hybrid MRR mentioned next to the comparison, so that I do not over-read a 0.02 difference.
30. As a reader, I want LLM-judge scores labelled approximate and reported with their own cost, so that I do not treat them as exact.
31. As a reader, I want an explicit statement that the complete two-mode answer-level and judge run was not finished and what that means for the claims, so that I do not assume hybrid answers were measured.
32. As a reader, I want the small sample (35 questions, 25 answerable) called out as a limitation, so that I do not overgeneralise.
33. As a reader, I want a "What failed" section listing real failures (free-tier token limits and the daily budget stopping the eval; Chroma's approximate candidates varying hybrid MRR between processes; the model emitting citation markers in a non-`[n]` form; false abstentions on answerable questions; unanswerable questions that still retrieved plausible chunks), so that I learn from the project's actual problems.
34. As a reader, I want each failure to say what was done about it or why it remains, so that the section is useful rather than a confession list.
35. As a reader, I want a Tradeoffs section (local embeddings versus a hosted embedding API; Groq free tier versus a paid model; fixed chunking and top-k versus tuning; BM25 built in memory versus a search service; a local index versus a managed vector store; abstention by prompt and citation versus a calibrated threshold), so that I understand why the design is what it is.
36. As a reader, I want each tradeoff to name what was gained and what was given up, so that I can disagree with the decision on informed grounds.
37. As a reader, I want a brief "Scaling further" section covering corpus size, incremental indexing, a real search backend, reranking, query rewriting, access control and PII handling, caching and rate limits, observability, and evaluation at scale, so that I know the path beyond a prototype.
38. As a reader, I want "Scaling further" to be clearly marked as not implemented, so that I do not mistake it for features.
39. As a reader, I want the README to state plainly that Phase 3 stretch goals (incremental indexing, PII handling, access controls, audit log) were not built, so that I do not look for them.
40. As a reader, I want the licensing stance (license is informational for this local prototype, ADR 0001) and the rule that cached text and the index are never committed, so that I use the data responsibly.
41. As a maintainer, I want the corpus count quoted from `make verify-corpus` and not from memory, so that the README stays true.
42. As a maintainer, I want the manual smoke test steps kept in the README and updated for the current features, so that a change can be verified end to end.
43. As a maintainer, I want the stale "project direction" wording (evaluation "will be added", Phase 2 "followed by stretch goals") replaced with the actual state, so that the README is not self-contradictory.
44. As a maintainer, I want every relative link and image in the README to resolve to a file in the repository, so that nothing is broken on GitHub.
45. As a maintainer, I want every `make` target named in the README to exist in the Makefile, so that documented commands work.
46. As a maintainer, I want required README sections to be checked by a test, so that a later edit cannot delete one unnoticed.
47. As a maintainer, I want the README to stay readable (a table of contents or clear headings, no section that is a wall of text), so that it is skimmable.
48. As a maintainer, I want an acceptance report for Phase 4, so that each criterion is reported passed or not passed before anything merges.
49. As a maintainer, I want no application behaviour to change in this phase, so that the evaluated numbers still describe the code.
50. As the project owner, I want the work on a separate branch with no merge to `main` without my approval, so that I stay in control.
51. As a reviewer, I want the README to be understandable by someone who has not read `prompt.md` or any spec, so that it works as a standalone entry point.
52. As a reader on a screen reader or text-only view, I want screenshots to have meaningful alt text, so that the content is not lost.

## Implementation Decisions

- **Docs-only phase.** No change to retrieval, generation, ingestion, eval or UI behaviour, and no new runtime dependency. The only code touched is the repo-consistency test module. If writing the README exposes a real bug, record it as a separate ticket rather than fixing it here.
- **One README, one entry point.** The README remains the single top-level document. It is reorganised, not split into a docs site. Reference detail that is already authoritative elsewhere (specs, ADRs, glossary, the acceptance report, verification guide) is linked, not copied.
- **Section order.** Overview; Quick start (prerequisites, setup, first question); Commands; Configuration; Architecture (diagram and data flow); Screenshots; Evaluation results; What failed; Tradeoffs; Scaling further; Corpus and licensing; Manual smoke test; Project status and further reading. Existing accurate content (command and configuration tables, retrieval-mode explanation, fused-score note, corpus and discovery notes) is kept and moved, not rewritten for its own sake.
- **Architecture diagram as Mermaid in the README.** A fenced Mermaid block renders on GitHub, is reviewable as text and cannot drift into an unreadable binary. It shows two flows: an offline ingest flow (manifest, fetch, source cache, chunking, local embedding, index) and a per-question flow (question, local embedding, retrieval in the chosen retrieval mode, shared pipeline, generation provider, answer with citations or abstention), plus CLI, UI and eval as three callers of the shared pipeline. It marks the local/remote boundary. The diagram uses glossary terms.
- **UI media.** Screenshots live under the existing evidence folder and are embedded with captions and alt text. The existing Phase 2 screenshots are reused only if they match the current UI; any that are stale are retaken against the running app. `docs/evidence/ui-walkthrough.png` is Phase 1 evidence linked from the Phase 1 map and ticket 07, so the file stays whatever happens to it in the README; the README's Screenshots section embeds only current images, and the manual smoke test may link it as historical evidence. An abstention screenshot is added. A GIF or WebM of the Ask flow is optional: record one only if it stays small and needs no secret on screen, and never make a README section depend on it. Capturing needs a Groq key, so it is a human-in-the-loop step. No `.env` content or key may appear in any image.
- **Evaluation results come from committed records.** The README tables are written from the committed baseline and comparison files, not from memory or from the git-ignored latest-results file. Each table names its source file and the eval set size and hash prefix. Precision is fixed per table and stated in the README: the baseline table uses two decimals (cost in USD uses four, latency in seconds two); the vector-versus-hybrid comparison table uses three decimals. Rounding is half-up on the record's decimal value (`Decimal(str(value))`, `ROUND_HALF_UP`), not Python's banker's `round`.
- **Figure markers.** Every figure the test checks is a table cell of the form `0.96 <!-- fig:baseline metrics.overall.hit_rate -->`. The marker is an HTML comment holding a record alias and a dotted path: `baseline` is `eval/baselines/vector-baseline.json` and `comparison` is `eval/baselines/comparison-retrieval-only.json` (for example `comparison modes.hybrid.metrics.cross-document.source_coverage`). The test resolves the path in the record, rounds it to the number of decimals of the figure immediately before the marker (integers such as abstention counts compare exactly) and fails on any difference. Hit rate, MRR, per-category values, cross-document source coverage, abstention and false-abstention rates, latency and cost are all marked. Baseline hit rate and MRR live under `metrics`; its abstention, latency, cost and token figures live under `answers.metrics` in the same file.
- **Variance is prose only.** The README's note that hybrid MRR varies by about 0.02 between runs is prose and is not tested. The committed MRR figures are still compared exactly against the committed record, so the test fails only when the README and the record disagree, not when a rerun would differ.
- **Honest claims.** The README says exactly what was measured: vector baseline has retrieval, answer-level and judge numbers; the vector-versus-hybrid comparison is retrieval-only; hybrid's effect on answers is unmeasured. Hybrid MRR variance is stated. Judge numbers are labelled approximate with their cost reported separately. Ticket 11 of Phase 2 (the complete two-mode API eval) stays open and is linked as the way to close the gap; if it completes before Phase 4 is merged, the README reflects the new record instead.
- **What failed and Tradeoffs are sourced from the repository's own history.** Entries are taken from ADRs, the Phase 2 acceptance report, ticket answers and commit messages, not invented. Each has a one-line evidence pointer (an ADR, ticket, or committed record).
- **Scaling further is brief.** One short paragraph or bullet per theme, each marked "not built". No code, no commitments, no new requirements.
- **Phase 3 status.** The README and the Phase 4 spec state that Phase 3 stretch goals were not attempted; Scaling further points to them as the natural next steps. No Phase 3 spec is created here.
- **Glossary.** New README vocabulary is checked against the glossary; add a term only if the README introduces a domain concept that is missing. The glossary has no entries for *Judge* (the approximate LLM correctness and faithfulness pass) or *False abstention* (an abstention on an answerable question); add them if the README uses them as domain terms. No renames.
- **Repo-consistency checks are the only new automated seam.** See Testing Decisions.
- **Spec and tracker hygiene.** The Phase 4 map links every ticket; resolved tickets carry an Answer, ticked boxes and a map entry with context pointers, as `make test` enforces. The Phase 4 acceptance report is saved with the other evidence. Spec edits land in the same commit as the work they govern.
- **Branching.** All work is on a dedicated Phase 4 branch cut from `main` after the Phase 2 hybrid work was merged. Commit with conventional-commit messages (`docs(...)`, `test(...)`). Nothing is pushed or merged to `main` without explicit approval.

## Testing Decisions

- **What makes a good test here:** assert observable properties of the README against the repository (does this link resolve, does this command exist, does this figure equal the committed record), never prose quality or exact wording. A test must fail for a real drift and must not fail for a harmless rewording.
- **One seam: the existing repo-consistency tests.** These tests already check that resolved tickets have answers, that maps link every ticket and that `make` forwards arguments. Phase 4 extends that seam. It checks:
  - required top-level sections exist (setup, architecture, evaluation results, what failed, tradeoffs, scaling further);
  - every relative link and image target in the README exists in the repository;
  - every `make` target the README names exists in the Makefile;
  - every environment variable in the README configuration table is read by `src/` (the primary check, since `.env.example` alone would let a dead setting pass), and every variable `.env.example` lists appears in the README (the reverse check); variables the code reads that are in neither place, such as `OPENAI_MAX_RETRIES` and the `EVAL_*` pacing settings, are covered by the source check;
  - the architecture diagram is a Mermaid block whose text names each of the shared pipeline, CLI, UI, eval, index and generation provider. This is a presence check only; that the three callers connect to the shared pipeline and the local/remote boundary is drawn correctly is reviewed by the user on the rendered diagram, so AC-2 is not claimed as fully automated;
  - the marked evaluation figures in the README (see Figure markers) equal the committed baseline and comparison records after rounding;
  - every image has non-empty alt text and no image exceeds 150 KB (the existing screenshots are 22 to 94 KB).
- **Not tested:** screenshot content, GIF content, writing quality, the correctness of the tradeoff reasoning. Those are reviewed by the user. Screenshots are verified by the manual walkthrough.
- **No provider calls.** Tests are offline, read only committed files and run with `make test` (pytest and strict mypy) with no credentials.
- **Prior art:** the issue and map consistency tests, and the Makefile dry-run test, in the repo-consistency test module; the eval-record loading tests in the eval tests for reading committed records.

### Acceptance criteria and verification

| ID | Acceptance criterion | Verification |
| --- | --- | --- |
| AC-1 | A newcomer can go from clone to a first answer using only the README's setup section; prerequisites, credentials location and which commands need a key or network are stated. | Cold-read walkthrough by the user or a reviewer following only the README; consistency tests for commands and settings. |
| AC-2 | The README contains an architecture diagram (Mermaid) showing ingest, per-question flow, the shared pipeline's three callers and the local/remote boundary. | Consistency test for the diagram's presence and components; user review of the rendered diagram on GitHub. |
| AC-3 | The README embeds UI screenshots of the Ask tab (answer, sources, latency and cost, Retrieved chunks), an abstention, and the Eval results tab, each with caption and alt text, matching the current UI. | Consistency test for images, alt text and size; manual walkthrough and review of the images. |
| AC-4 | The Evaluation results section reports eval set size and composition, the vector baseline, and the vector-versus-hybrid comparison, each naming its committed source, and every figure equals the committed record. | Consistency test comparing README figures to the committed records. |
| AC-5 | The README states what was and was not measured (retrieval-only comparison; unmeasured hybrid answer quality; approximate judge scores with separate cost; hybrid MRR variance; small sample). | Review against the Phase 2 acceptance report and ADR 0003. |
| AC-6 | A "What failed" section lists real failures with what was done or why they remain, each with an evidence pointer. | Review; every evidence pointer link resolves (consistency test). |
| AC-7 | A "Tradeoffs" section names what was gained and given up for each major design choice. | User review. |
| AC-8 | A brief "Scaling further" section is marked as not built and states that Phase 3 stretch goals were not attempted. | User review. |
| AC-9 | Every relative link and image resolves; every named `make` target exists; every documented environment variable is read by the code or `.env.example`. | Consistency tests. |
| AC-10 | No application behaviour changed: the only code change is to tests, and `make test` (pytest and strict mypy) passes offline with no credentials. | `git diff` of the branch limited to docs, evidence, tickets and tests; `make test`. |
| AC-11 | No secret, cached source text, index or `.env` content appears in the commit or any image. | Review of the diff and images; `git diff --check` is clean. |
| AC-12 | The Phase 4 map, tickets and acceptance report are complete, and each criterion above is reported passed or not passed. | `make test` (map and answer checks); the acceptance report. |

## Out of Scope

- Any change to retrieval, chunking, top-k, models, prompts, pacing, the UI or the eval logic.
- Phase 3 stretch goals (incremental indexing, PII handling, access controls, audit log, "Act as user"). They are documented as not done, not specified here.
- Completing the two-mode answer-level and judge eval run (Phase 2 ticket 11). Phase 4 reports the state of the records at the time of writing.
- Re-running the eval to improve numbers; Phase 4 reports committed records only.
- A docs website, a hosted demo, deployment, containerisation or CI changes.
- Translating the README, or per-audience variants of it.
- New eval questions or corpus changes.
- Marketing copy or claims beyond what the committed records support.
- Merging into `main`.

## Further Notes

- Per `prompt.md` and `AGENTS.md`: implement only against the approved spec; after implementation, report each acceptance criterion as passed or not passed; update the spec first if requirements change. All work stays on a separate branch until the user approves a merge.
- Quote corpus counts from `make verify-corpus` and eval figures from the committed records, never from other docs.
- The latest-results file used by the Eval results tab is git-ignored and may differ from the committed records; the README must not cite it.
- If Phase 2 ticket 11 completes while this phase is in progress, update the Evaluation results and What failed sections from the new record in the same change that lands it, and revisit ADR 0003 as that ticket requires.
- Suggested order: (1) consistency checks, red first; (2) README restructure and architecture diagram; (3) evaluation results, what failed, tradeoffs and scaling content; (4) UI media (human in the loop, needs a Groq key); (5) final pass, acceptance report and map.
- Seam to confirm: the single seam is the existing repo-consistency tests. If you want it dropped, the criteria that rely on it (AC-4, AC-6, AC-9) fall back to manual review.
