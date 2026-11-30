# Incident RAG

A starter-friendly retrieval-augmented generation (RAG) app for exploring
public incident postmortems. The approved Phase 1 specification and acceptance
criteria are in
[`.scratch/incident-rag-phase1/spec.md`](.scratch/incident-rag-phase1/spec.md).

## Development setup

The project targets Python 3.11 and uses [uv](https://docs.astral.sh/uv/) for
dependency management:

```sh
uv sync --group dev
make test
```

`make test` runs the offline pytest suite and strict mypy checks. Neither
requires API credentials or makes network requests.

The `make ingest`, `make ask QUESTION="..."`, and `make ui` targets are the
planned entry points for ingestion, the CLI, and Streamlit UI; their application
modules are added by subsequent implementation tasks. The shared
`incident_rag.pipeline.answer_question` function is implemented and is the
common interface those callers will use. Evaluation is part of the later
evaluation phase.

Source cache files belong in `data/cache/`, and the persistent Chroma index
belongs in `data/chroma/`. Both paths, along with local environment files, are
excluded from version control.

## Planned MVP

The first phase will provide:

- A CLI and a minimal Streamlit UI backed by one shared retrieval-and-answer
  pipeline.
- A local, persistent Chroma index over approved postmortems in native or
  converted Markdown.
- Grounded answers with source citations and an abstention when retrieved
  evidence is insufficient.
- Offline automated tests with provider calls mocked.

The planned defaults are OpenAI `text-embedding-3-small` embeddings and
`gpt-6-luna` generation, configurable along with credentials through
environment variables. Set `OPENAI_API_KEY` for credentials; override the
models with `OPENAI_EMBEDDING_MODEL` and `OPENAI_GENERATION_MODEL`.

The shared answer pipeline retrieves the five closest chunks from a cosine
similarity index. Documents are split into fixed 1,000-character chunks with
200 characters of overlap. The generation prompt requires answers to use only
retrieved evidence, cite source numbers, and abstain when evidence is
insufficient. Returned citations are only the sources the answer cites by
number; an answer citing no retrieved source is treated as an abstention. These settings are fixed for Phase 1 rather than user-configurable.

## Data flow and corpus requirements

The planned flow is: approved sources are cached locally as native Markdown or
converted Markdown for reviewed HTML exceptions, split into chunks, and
embedded into a local Chroma index. For a question, the pipeline
retrieves relevant chunks and sends the question plus those excerpts to the
generation provider. Corpus text is sent to the embedding provider. Answers
must be grounded in retrieved text and cite their sources.

The default eligibility rule requires upstream Markdown whose text is explicitly
covered by a license or reuse policy. The user approved a limited exception for
reviewed postmortems linked from Dan Luu's list: reuse terms may be unverified,
and HTML may be converted to Markdown. The list is discovery provenance, not a
license, and user approval does not establish reuse rights. The target is 20–30
approved English postmortems; below 20, ingestion stops and reports licensed and
exception-approved counts separately. Cached source text and the local vector
index will not be committed.

Candidates are recorded in [`corpus/manifest.json`](corpus/manifest.json) with
title, company, canonical source URL, license, license URL, upstream `format`
(`markdown` or `html`),
`language` (`en`), `reuse_policy_covers_text`, `retrieved_at` (ISO 8601), and the
`content_sha256` of the native or converted Markdown. Reviewed exceptions record
`user_approved_exception: true` and `discovery_url`; unknown license fields are
null. An archive snapshot is recorded separately as `fetch_url`, not as the
canonical source URL. Run `make verify-corpus` to list licensed, exception-approved,
and rejected candidates; it exits non-zero while fewer than 20 are approved.
Ingestion must call `incident_rag.corpus.require_ingestion_enabled`, which
raises with those counts when the gate is closed. The manifest contains 26
reviewed sources from 16 publishers: 6 Apache-2.0 Markdown postmortems from
[Chia-Network/post-mortem](https://github.com/Chia-Network/post-mortem) and 20
Dan Luu HTML-source exceptions. The licensed subset leaves room for diverse
examples within the target corpus size; exceptions are not reported as
license-verified.

`make discover-corpus` fetches candidates from Dan Luu's list, visiting incident
categories round-robin with at most two proposals per company. It processes text
in memory and writes metadata to `data/corpus-candidates.json`; it does not cache
source text, approve exceptions, or rewrite the reviewed manifest. Review the
sources, titles, formats, and provenance before explicitly approving entries in
the reviewed manifest. Existing proposal files are not overwritten; choose a new
output path for another run:

```sh
uv run python -m incident_rag.discover --limit 24 --output data/corpus-candidates-next.json
```

Discovery needs network access. Manifest verification and automated tests do not.
Caching and indexing approved source text remain part of the ingestion task.

## Project direction

The repository's project direction and workflow are described in
[`prompt.md`](prompt.md), with local documentation conventions in
[`docs/agents/`](docs/agents/).

Implementation is planned in phases: first the MVP, then retrieval evaluation
and one measured improvement, followed by optional stretch goals. Once
implemented, the planned commands include `make ingest`, `make ask`,
`make eval`, `make test`, and `make ui`. Setup instructions and evaluation
results will be added when those features exist.
