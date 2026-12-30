# Incident RAG Phase 1: End-to-End MVP

**Status:** Approved — implemented and manually verified (2026-11-30)
**Scope:** Phase 1 only
**Revision (2026-11-30, providers):** Per the user, embeddings moved from OpenAI `text-embedding-3-small` to local fastembed `BAAI/bge-small-en-v1.5`, and generation from `gpt-6-luna` to Groq `openai/gpt-oss-120b`, to stay on free tiers. 429 retry is deferred.
**Revision (2026-11-30):** Per the user, the license/reuse-terms eligibility restriction is dropped. This is a local prototype; any reviewed manifest source counts toward the corpus. License fields remain informational metadata. Source text and the index stay local and uncommitted.
**Revision (2026-12-30):** Per the user, remove the 30-document maximum and include all viable, distinct postmortems from Dan Luu's list. Keep the 20-document minimum, category round-robin ordering, source-quality checks, and explicit review of candidates; remove the per-company discovery cap. Exclude known non-postmortems, sources declared non-English, and duplicate canonical source URLs.

## Goal

Build a small, runnable RAG application over a curated set of public incident postmortems. A user can ask one question through a CLI or a minimal Streamlit UI and receive a source-grounded answer with citations and inspectable retrieved chunks.

## Users and use cases

- A developer runs ingestion locally, then asks a question from the CLI.
- A user asks a question in the local Streamlit UI and inspects the answer, citations, and retrieved chunks.

Each question is answered independently. Displayed chat history does not become context for later answers.

## Scope

### In scope

- Greenfield Python 3.11 project using `uv`, `pytest`, and Streamlit.
- One pipeline module owns ingestion/retrieval/answering behavior shared by CLI and UI.
- Repeatable ingestion of English postmortems from the reviewed manifest (Markdown sources, or HTML converted to Markdown).
- Candidate discovery from Dan Luu's list; proposals require review before entering the reviewed manifest.
- Persistent local Chroma vector index.
- Local fastembed embeddings and OpenAI-compatible (Groq) generation with environment-based configuration.
- Grounded answers, source citations, and an abstention when retrieved evidence is insufficient.
- CLI first, followed by a minimal Streamlit UI.
- Focused offline automated tests and documented manual API-backed smoke checks.

### Out of scope

- Formal retrieval metrics, LLM-as-judge evaluation, or hybrid search (Phase 2).
- Numeric confidence thresholds or configurable retrieval/chunking controls.
- Authentication, multi-user behavior, access controls, or audit logging.
- Arbitrary web crawling (only manifest-listed sources are fetched), or a hosted database.
- Persistent conversational memory.

## Corpus and ingestion gate

Target all viable English postmortems in a reviewed manifest, with a **minimum of 20 and no upper limit** (user decision, 2026-12-30). **License and reuse terms are not an eligibility criterion** (user decision, 2026-11-30: local prototype). A document is eligible when its manifest entry has valid metadata and is either upstream Markdown or HTML that is converted to Markdown.

The `danluu/post-mortems` list is used to discover candidate URLs. Where a license is known it is recorded (`license`, `license_url`, `reuse_policy_covers_text: true`); otherwise those fields are null and the entry is reported as having unverified reuse terms. Unknown reuse terms never block ingestion, but the app does not claim rights it has not verified: source text and the vector index stay local and are never committed. Record the actual upstream format, a canonical publisher URL, and a separate `fetch_url` whenever the download location differs (an archive snapshot, or the raw URL of a GitHub Markdown file). Discovery produces unreviewed proposals in a separate file and never edits the reviewed manifest; entries enter it only by explicit review. Discovery visits incident categories round-robin without a per-company cap, deduplicates canonical source URLs, and omits known non-postmortems and pages declared in a non-English language.

Before ingesting content:

1. Prepare a manifest of candidate postmortems with their upstream formats.
2. Review each document's title, company, canonical source URL, upstream format, and any known license.
3. Enable ingestion only when at least 20 manifest entries are valid. Report entries with a recorded license and entries with unverified reuse terms separately, plus rejected entries and their reasons.
4. If fewer than 20 are valid, stop and report the counts and candidates. There is no upper limit (revised 2026-12-30 at the user's request).

Record retrieval time and the SHA-256 of the Markdown text (converted text for HTML sources) to support repeatability. Verification may fetch and convert text in memory but must not cache source text or index it. Ingestion fetches source text into a local cache keyed by the fetched URL, and reuses the cache on later runs. If cached or refetched text no longer matches `content_sha256`, ingestion still indexes it, warns, and records the actual hash on the chunks. Do not commit source text; keep raw text and the local vector index out of version control.

## Functional requirements

### FR-1: Repeatable ingestion

- `make ingest` ingests only manifest entries that pass the corpus gate (at least 20 valid entries).
- Store source metadata with each chunk: title, company, canonical source URL, upstream format, license and license URL (omitted when unknown), discovery URL, fetch URL (when different), and the Markdown `content_sha256`.
- Re-running ingestion for unchanged sources must not create duplicate indexed documents or call the embedding API. Changed sources replace their chunks; sources no longer in the manifest are removed.
- Persist the Chroma index locally so it remains available after the process exits. The index records its embedding model; querying or ingesting with a different model fails with instructions to rebuild.

### FR-2: Shared question-answer pipeline

- The CLI and UI call the same pipeline function; neither contains retrieval or generation business logic.
- `make ask QUESTION="..."` answers one question per invocation and prints the answer and source citations.
- Retrieve a fixed top-k set of chunks using simple, documented chunk-size and overlap defaults.
- Use local fastembed `BAAI/bge-small-en-v1.5` for embeddings and Groq `openai/gpt-oss-120b` (via the OpenAI-compatible client and `OPENAI_BASE_URL`) for answer generation by default. Allow model IDs to be set through environment variables (`EMBEDDING_MODEL`, `OPENAI_GENERATION_MODEL`). Read credentials from environment variables or a gitignored `.env`; never hardcode or commit secrets.
- Embed corpus text and questions locally; send only the question plus retrieved excerpts to the generation API. Document this data flow.

### FR-3: Grounded answers and citations

- Instruct generation to answer only from retrieved chunks and to abstain when those chunks do not support an answer.
- Include source citations with title, company, and source URL.
- Do not present an unsupported answer as successful when the model cannot find supporting evidence. An answer is an abstention when the model replies with the abstention token (anywhere in the reply) or cites no retrieved source; citations are the sources the answer cites by number (`[1]`, `[1][2]`, `[1, 2]`, `[1-3]`).
- Number citations by source in order of first retrieval; the same numbers are used in the evidence prompt, CLI output, and UI.
- If the index is missing, empty, or built with a different embedding model, fail with an explicit message (before any provider call) rather than abstaining. The CLI prints abstentions as `Abstained: ...` (exit 0) and errors to stderr (exit 1).

### FR-4: Minimal Streamlit UI

- `make ui` starts one simple Streamlit page using default styling.
- The page accepts a question and displays the answer and source citations.
- An expandable "Retrieved chunks" panel displays the retrieved text and its retrieval score for that answer.
- Chat history is visual only; a new question is answered independently.
- UI code delegates to the shared pipeline.

## Design and operational constraints

- Use local project data/index paths and add them to `.gitignore`; no source text, vector index, API key, or other secret is committed.
- Mock provider calls in automated tests so `make test` needs no API credentials and incurs no API cost.
- Real API-backed checks are manual and require user-configured credentials.
- Keep modules small, typed, and limited to the Phase 1 scope.

## Acceptance criteria and verification

| ID | Acceptance criterion | Verification |
| --- | --- | --- |
| AC-1 | A reviewed manifest contains all viable, distinct English postmortems from the current Dan Luu list, with required metadata (license fields null when unknown) and native or converted Markdown hashes. The gate reports entries with a recorded license and with unverified reuse terms separately, requires at least 20 valid entries, and has no upper limit. Discovery never edits the reviewed manifest. | Review proposals and the manifest, then run `make verify-corpus` and the offline tests. |
| AC-2 | `make ingest` fetches/caches only manifest sources, converts HTML sources to Markdown, creates a persistent local Chroma index with full source metadata, and is safe to rerun without duplicating unchanged documents. | Offline ingestion tests (real Chroma, mocked embeddings) plus running `make ingest` twice against the real corpus and comparing counts. |
| AC-3 | `make ask QUESTION="..."` returns a generated answer with citations that map to source metadata. | Automated test with mocked provider calls, plus a manual API-backed smoke query. |
| AC-4 | The shared pipeline is used by both CLI and UI; neither interface implements its own retrieval or generation logic. | Automated tests and code review of call paths. |
| AC-5 | The generation instructions require evidence-grounded answers and abstention when retrieved context is insufficient. | Automated prompt/pipeline test with mocked abstention plus a manual unanswerable smoke query. No calibrated confidence threshold is claimed. |
| AC-6 | The UI displays the answer, title/company/source URL citations, and retrieved chunks with scores; each question is independent of displayed history. | UI test or manual walkthrough with a screenshot and two unrelated questions. |
| AC-7 | `make test` runs without API credentials or network access. | Run the test target with provider calls mocked. |
| AC-8 | Setup documentation explains ingestion, commands, required environment variables, model defaults, and provider data flow without containing secrets. | Review documentation and check tracked files for credentials/source text. |

## Implementation sequence

1. Scaffold the Python project, dependencies, Makefile, and ignored local data paths.
2. Implement the shared pipeline and offline tests with synthetic fixtures.
3. Discover all viable candidates and prepare the reviewed source manifest. If fewer than 20 valid entries exist, pause ingestion and report counts.
4. Implement repeatable ingestion and persistent Chroma storage for manifest entries.
5. Add the CLI and verify citations and abstention behavior.
6. Add the Streamlit UI using the same pipeline; capture a screenshot.
7. Document local setup, API configuration, corpus handling, commands, and data flow.

## Approval gate

This document is approved for Phase 1, including the revisions that remove license restrictions for this local prototype and expand the corpus to all viable entries from Dan Luu's list. Discovery remains limited to that list and never edits the reviewed manifest; the user's 2026-12-30 request authorizes batch review of all viable, distinct entries from that list.
