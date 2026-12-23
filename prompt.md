> Original brief. Where it differs from `.scratch/<feature>/spec.md`, the approved spec wins.

Build "incident-rag": a starter-friendly RAG system over public incident postmortems. Use Python 3.11, uv, pytest, and Streamlit.

Architecture: keep retrieval and generation logic in a pipeline module. The CLI, eval script, and UI must call the same pipeline function; keep business logic out of the UI. Start with one embedding and generation setup rather than building provider/configuration abstractions.

Use a lightweight spec-driven development workflow. Keep approved feature specs at `.scratch/<feature>/spec.md` in line with this repo's local issue-tracker convention; treat them as the source of truth. Before each phase, draft or update a concise spec describing the problem and scope, user-visible behavior, functional requirements, important edge cases, and measurable acceptance criteria. Include a small design/task outline and identify how each acceptance criterion will be verified. Present the spec and plan, then WAIT for my approval before implementation. Implement only against the approved spec; if requirements change, update the spec and get approval first. After implementation, run the relevant tests and report each acceptance criterion as passed or not passed. Avoid speculative requirements and heavyweight process.

Work in phases. After each phase, show the results and relevant tests; once there is a UI, include a screenshot. Then WAIT for my approval before continuing.

Phase 1 (small end-to-end MVP): Build a greenfield Python 3.11 app using uv, pytest, and Streamlit. Ingest a target of 20-30 English postmortems from Markdown sources or HTML converted to Markdown. License is informational, not an eligibility criterion (user decision, 2026-11-30: local prototype). Dan Luu's postmortem list is a discovery index only. Record title, company, source URL, and any known license; fetch/cache source text locally and never commit it. If fewer than 20 valid documents are found, stop and report the count. Use persistent local Chroma storage, excluded from Git, and one shared pipeline for retrieval and generation.
Use local fastembed `BAAI/bge-small-en-v1.5` for embeddings and Groq `openai/gpt-oss-120b` for generation by default (revised 2026-11-30 to stay on free tiers; see ADR 0002), with model IDs and credentials supplied through environment variables. The provider receives each question plus retrieved excerpts for generation. Keep chunking defaults simple and fixed until Phase 2 evaluation. Ground answers only in retrieved text, cite sources, and abstain when evidence is insufficient. First implement `make ask QUESTION="..."`; then add a single-file Streamlit page with a text input, answer, citations, and an expandable "Retrieved chunks" panel with scores. Chat history is for display only; each question is answered independently. Run with `make ui`.
Tests should cover ingestion metadata, retrieval, citations, and abstention. Mock provider calls in automated tests; real API calls are a separate manual smoke test. Keep the implementation small and document provider setup and data flow.

Phase 2 (evaluation, then one improvement): Create a small reviewable eval set, growing toward ~35 questions across factual, cross-document, and unanswerable cases. Include expected source documents so retrieval can be evaluated against known evidence. Measure retrieval hit rate and MRR; record baseline results before adding hybrid search (BM25 + vector). Compare before/after on the same eval set. LLM-as-judge correctness and faithfulness, cost, and latency are optional measurements; label judge results as approximate and report their cost separately. Only add swappable configs if needed to compare the baseline and hybrid pipelines.
UI additions: show latency and estimated cost per answer, provide a cautious "I couldn't find this in the corpus" response when evidence is insufficient, and add an "Eval results" tab that reads the latest eval output.

Phase 3 (optional stretch goals; split by user decision, 2026-12-18: Phase 3a implements only per-document access controls, spec at `.scratch/incident-rag-phase3-access-control/spec.md`; incremental indexing, PII handling and audit logging stay unscheduled): Consider incremental indexing, PII handling, and per-document access controls only after the MVP and evals are working. If implementing ACLs, enforce them in retrieval and test that restricted documents never appear in retrieved results or answers. Any "Act as user" selector is a test simulation, not authentication or a production security boundary. Keep an audit log only if it serves a clear demo purpose.

Phase 4 (docs): Write a README with setup, architecture diagram, UI screenshots or a GIF, evaluation results, what failed, tradeoffs, and a brief "scaling further" section.

Constraints: type hints, small modules, focused tests, and a Makefile with `make ingest`, `make ask`, `make eval`, `make test`, and `make ui`. No hardcoded API keys; use environment variables and document required setup. Keep the UI simple with default Streamlit styling. No authentication or separate application database; a local vector index and eval output files are fine. Commit after each approved phase.

## Approved follow-on: operational logging and tracing

Approved on 2026-12-22; issues 01–03 are implemented, issues 04–06 are in progress, and issue 07 remains pending.
When implementing or reviewing observability, read the
[approved feature spec](.scratch/incident-rag-observability/spec.md)
and work the available frontier in its
[seven-ticket map](.scratch/incident-rag-observability/map.md). The spec is
authoritative for exact contracts and limits; the earlier phases remain unchanged.

- Provide local operational diagnostics across CLI/UI questions, corpus
  verification, Candidate discovery, ingestion, retrieval-only and answer/Judge
  evaluation, pacing, progress persistence and evaluation-results loading.
- Use a small shared standard-library telemetry mechanism with correlated
  operation/stage records. Trace executed work, explain skipped/reused work with
  events, and preserve Independent questions, retrieval behavior, Access control,
  provider-call counts, evaluation scoring and existing result/progress schemas.
- Keep records payload-free at every verbosity, including DEBUG and errors.
  Exclude content, document/User identifiers, source hashes/URLs, credentials,
  headers, raw exception messages, provider bodies and absolute paths; use safe
  fixed categories, counters and application stack locations instead.
- Expose one recorded root trace ID on CLI stderr and per-submission IDs in the
  UI, including unsuccessful outcomes. Preserve answer stdout and clear UI trace
  associations with the existing User-specific history.
- Enable recording by default with an explicit OFF switch. Diagnostic severity
  filters extra messages, not lifecycle or required skip/reuse records. Settings
  are fixed from first workflow initialization until restart. Validate active
  settings before workflow side effects; OFF bypasses unused settings.
- Persist bounded, process-isolated local JSONL with synchronous thread-safe
  writes and restrictive creation permissions. Rotation bounds each process
  stream, not the directory across runs; document manual cleanup and exclude
  generated telemetry from version control.
- On a sink failure, warn once and continue the primary operation with recording
  disabled until restart. Keep UI unavailability visible and label any exposed
  trace as potentially incomplete. Preserve original application errors.
- Give resumed evaluation invocations fresh traces. Label reuse without
  fabricating provider spans or counting saved/shared usage and cost as newly
  incurred. Time application-level provider calls, including SDK retry time,
  without adding per-attempt instrumentation or changing retry policy.

Use the confirmed public pipeline/workflow test seams and the
[observability acceptance checks](docs/agents/verification.md#observability-acceptance).
Document implemented coverage incrementally and report offline tests and live
versus mocked smoke evidence honestly. This feature is not content replay,
durable audit logging, a dashboard, a hosted service or an exporter. Keep
unimplemented settings out of live setup instructions.