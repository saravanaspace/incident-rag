# Incident RAG Phase 1: End-to-End MVP

**Status:** Approved — implementation not started
**Scope:** Phase 1 only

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
- Repeatable ingestion of English postmortems from plain Markdown sources, with approved Dan Luu source exceptions described below.
- Candidate discovery from Dan Luu's list; proposals require review before entering the approved manifest.
- Persistent local Chroma vector index.
- OpenAI embeddings and generation with environment-based configuration.
- Grounded answers, source citations, and an abstention when retrieved evidence is insufficient.
- CLI first, followed by a minimal Streamlit UI.
- Focused offline automated tests and documented manual API-backed smoke checks.

### Out of scope

- Formal retrieval metrics, LLM-as-judge evaluation, or hybrid search (Phase 2).
- Numeric confidence thresholds or configurable retrieval/chunking controls.
- Authentication, multi-user behavior, access controls, or audit logging.
- HTML scraping/conversion outside the approved Dan Luu source workflow, arbitrary web crawling, or a hosted database.
- Persistent conversational memory.

## Corpus eligibility and ingestion gate

Target **20–30** approved English postmortems. A document is verified eligible when it is stored upstream as plain Markdown and an explicit license or reuse policy clearly covers its text. A repository-level license is acceptable only when it applies to the selected document.

The `danluu/post-mortems` list may be used to discover candidate URLs, but is not itself a licensed postmortem corpus. Do not treat linked pages as reusable merely because they are public.

The user approved a limited exception for reviewed postmortems linked from that list: their reuse terms may be unverified, and upstream HTML may be converted to Markdown. Record `user_approved_exception: true` and the discovery-list URL for each reviewed exception. Unknown license and license URL values remain null; the list's URL is provenance, not a license. User approval does not establish reuse rights. Record the actual upstream format, a canonical publisher URL, and a separate fetch URL when an archive is used. Discovery must produce unreviewed proposals in a separate manifest, never approve sources automatically or overwrite the reviewed manifest. To propose diverse examples, discovery visits incident categories round-robin with at most two proposals per company.

Source discovery and eligibility verification are implementation tasks; they do not block scaffolding or offline pipeline work. Before ingesting content:

1. Prepare a manifest of candidate postmortems with their upstream formats.
2. Review each document's title, company, canonical source URL, upstream format, and reuse terms or approved-exception provenance.
3. Enable ingestion only when at least 20 documents pass review, counting verified eligible documents and explicitly approved exceptions. Report those counts separately; do not describe exceptions as license-verified.
4. If fewer than 20 are approved, stop and report the counts and candidates. Other license or source-format exceptions require further user approval.

Record retrieval time and the SHA-256 of the Markdown text to support repeatability, including converted text for approved HTML sources. Verification may fetch and convert text in memory but must not cache source text or index it. Fetch approved source text into a local cache during ingestion. Do not commit source text. Keep raw text and the local vector index out of version control.

## Functional requirements

### FR-1: Repeatable ingestion

- `make ingest` ingests only manifest entries that passed the corpus approval gate.
- Store source metadata with each document/chunk: title, company, canonical source URL, upstream format, license and license URL (null when unknown), and approved-exception provenance. Preserve a separate fetch URL when needed.
- Re-running ingestion for unchanged sources must not create duplicate indexed documents.
- Persist the Chroma index locally so it remains available after the process exits.

### FR-2: Shared question-answer pipeline

- The CLI and UI call the same pipeline function; neither contains retrieval or generation business logic.
- `make ask QUESTION="..."` answers one question per invocation and prints the answer and source citations.
- Retrieve a fixed top-k set of chunks using simple, documented chunk-size and overlap defaults.
- Use `text-embedding-3-small` for embeddings and `gpt-6-luna` for answer generation by default. Allow model IDs to be set through environment variables. Read credentials from environment variables; never hardcode or commit secrets.
- Send corpus text to the embedding API and the question plus retrieved excerpts to the generation API. Document this data flow.

### FR-3: Grounded answers and citations

- Instruct generation to answer only from retrieved chunks and to abstain when those chunks do not support an answer.
- Include source citations with title, company, and source URL.
- Do not present an unsupported answer as successful when the model cannot find supporting evidence.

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
| AC-1 | A manifest contains 20–30 approved postmortems with required metadata, verified reuse terms or explicitly reviewed Dan Luu exceptions, and native or converted Markdown text. The gate reports verified and exception-approved counts separately and stops below 20 approved documents. Discovery never approves or replaces reviewed sources. | Review the manifest and run the corpus approval check and offline tests. |
| AC-2 | `make ingest` fetches/caches only approved sources, converts approved HTML sources to Markdown, creates a persistent local Chroma index, and is safe to rerun without duplicating unchanged documents. | Run ingestion twice; inspect counts and index persistence. |
| AC-3 | `make ask QUESTION="..."` returns a generated answer with citations that map to source metadata. | Automated test with mocked provider calls, plus a manual API-backed smoke query. |
| AC-4 | The shared pipeline is used by both CLI and UI; neither interface implements its own retrieval or generation logic. | Automated tests and code review of call paths. |
| AC-5 | The generation instructions require evidence-grounded answers and abstention when retrieved context is insufficient. | Automated prompt/pipeline test with mocked abstention plus a manual unanswerable smoke query. No calibrated confidence threshold is claimed. |
| AC-6 | The UI displays the answer, title/company/source URL citations, and retrieved chunks with scores; each question is independent of displayed history. | UI test or manual walkthrough with a screenshot and two unrelated questions. |
| AC-7 | `make test` runs without API credentials or network access. | Run the test target with provider calls mocked. |
| AC-8 | Setup documentation explains ingestion, commands, required environment variables, model defaults, and provider data flow without containing secrets. | Review documentation and check tracked files for credentials/source text. |

## Implementation sequence

1. Scaffold the Python project, dependencies, Makefile, and ignored local data paths.
2. Implement the shared pipeline and offline tests with synthetic fixtures; keep real corpus ingestion disabled until source eligibility is verified.
3. As an implementation task, discover candidates, verify source terms or explicitly review permitted Dan Luu exceptions, and prepare the source manifest. If fewer than 20 documents are approved, pause ingestion and report separate counts; do not extend the approved exceptions without user approval.
4. Implement repeatable ingestion and persistent Chroma storage for approved manifest entries.
5. Add the CLI and verify citations and abstention behavior.
6. Add the Streamlit UI using the same pipeline; capture a screenshot.
7. Document local setup, API configuration, corpus restrictions, commands, and data flow.

## Approval gate

This document is approved for Phase 1. Do not begin implementation until the user directs that work to start. If a requirement or source constraint changes, update the spec and request approval before proceeding.

The user explicitly approved retaining the Dan Luu license exception and converting reviewed linked HTML postmortems to Markdown. No broader crawling or automatic source approval is authorized.
