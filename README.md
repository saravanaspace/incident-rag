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

The `make ingest`, `make ask QUESTION="..."`, `make eval`, and `make ui`
targets are planned entry points for ingestion, the CLI, evaluation, and the
Streamlit UI. Their application modules are added by subsequent implementation
tasks; evaluation is part of the later evaluation phase.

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
environment variables.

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

## Project direction

The repository's project direction and workflow are described in
[`prompt.md`](prompt.md), with local documentation conventions in
[`docs/agents/`](docs/agents/).

Implementation is planned in phases: first the MVP, then retrieval evaluation
and one measured improvement, followed by optional stretch goals. Once
implemented, the planned commands include `make ingest`, `make ask`,
`make eval`, `make test`, and `make ui`. Setup instructions and evaluation
results will be added when those features exist.
