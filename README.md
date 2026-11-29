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
- A local, persistent Chroma index over eligible Markdown postmortems.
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

The planned flow is: licensed Markdown sources are cached locally, split into
chunks, and embedded into a local Chroma index. For a question, the pipeline
retrieves relevant chunks and sends the question plus those excerpts to the
generation provider. Corpus text is sent to the embedding provider. Answers
must be grounded in retrieved text and cite their sources.

Only postmortems whose text is explicitly covered by a license or reuse policy
will be included. Dan Luu's postmortem list is a discovery index, not a licensed
corpus. The target is 20–30 eligible English postmortems; if fewer than 20 can
be verified, ingestion will stop and report the count rather than relaxing the
eligibility rules. Cached source text and the local vector index will not be
committed.

Candidates are recorded in [`corpus/manifest.json`](corpus/manifest.json) with
title, company, source URL, license, license URL, `format` (`markdown`),
`language` (`en`), `reuse_policy_covers_text`, `retrieved_at` (ISO 8601), and the
`content_sha256` of the fetched text. Run `make verify-corpus` to list verified
and rejected candidates; it exits non-zero while fewer than 20 qualify.
Ingestion must call `incident_rag.corpus.require_ingestion_enabled`, which
raises with the verified count when the gate is closed. The manifest currently
holds 6 Apache-2.0 postmortems from
[Chia-Network/post-mortem](https://github.com/Chia-Network/post-mortem) and 21
pages discovered from Dan Luu's list by `make discover-corpus`. The latter have
no stated reuse license; they are included under an explicit user-approved
exception (`user_approved_exception: true`), converted from HTML to Markdown,
and cached under `data/cache/`. Discovery picks entries round-robin across the
list's categories with at most two per company, skips pages with too little
text, and replaces previously discovered entries on each run. Pages reviewed
and rejected (status dashboards, an encyclopedia article) are listed in
`EXCLUDED_URLS` in `discover.py` and skipped on rerun.

## Project direction

The repository's project direction and workflow are described in
[`prompt.md`](prompt.md), with local documentation conventions in
[`docs/agents/`](docs/agents/).

Implementation is planned in phases: first the MVP, then retrieval evaluation
and one measured improvement, followed by optional stretch goals. Once
implemented, the planned commands include `make ingest`, `make ask`,
`make eval`, `make test`, and `make ui`. Setup instructions and evaluation
results will be added when those features exist.
