# Incident RAG

Incident RAG is a local retrieval-augmented generation (RAG) app that answers
questions about public incident postmortems. It retrieves the most relevant
passages from a small reviewed corpus and asks a language model to answer using
only those passages, citing its sources or abstaining when the evidence is not
there. It is a local prototype, not a hosted service.

Example question: *How did the leap second affect Cloudflare's DNS?* The answer
cites the Cloudflare postmortem by number; a question the corpus cannot answer,
such as *What is the capital of France?*, gets an abstention instead.

## Contents

- [Quick start](#quick-start)
- [Commands](#commands)
- [Configuration](#configuration)
- [Architecture](#architecture)
- [Screenshots](#screenshots)
- [Evaluation results](#evaluation-results)
- [What failed](#what-failed)
- [Tradeoffs](#tradeoffs)
- [Scaling further](#scaling-further)
- [Corpus and licensing](#corpus-and-licensing)
- [Manual smoke test](#manual-smoke-test)
- [Project status and further reading](#project-status-and-further-reading)

## Quick start

Prerequisites:

- Python 3.11 and [uv](https://docs.astral.sh/uv/).
- A [Groq API key](https://console.groq.com/keys), needed only to ask questions
  (`make ask`, `make ui`) and for a full `make eval`.

From a fresh clone to a first answer:

```sh
uv sync --group dev
make test                        # offline: pytest + strict mypy; no API key, no provider calls
cp .env.example .env             # then put your Groq key in OPENAI_API_KEY in .env (gitignored)
make ingest                      # fetch, cache, chunk, embed and index the corpus; no API key
make ask QUESTION="How did the leap second affect Cloudflare's DNS?"
make ui                          # Streamlit page with answer, sources, retrieved chunks
```

`make test` and `make ingest` need no API key. The first `make ingest` needs
network access to download the sources and, once, the embedding model. Put the
key only in `.env`, which is gitignored; never commit it. `make` loads `.env`
automatically. Run `make hooks` once per clone to run `make test` before every push.

## Commands

The last column says what a command needs beyond a checkout. "Key" is the Groq API key.

| Command | What it does | Needs |
| --- | --- | --- |
| `make ingest` | Fetches manifest sources into `data/cache/` (HTML is converted to Markdown), then indexes them in `data/chroma/`. Safe to rerun: unchanged sources are skipped without re-embedding, changed sources are replaced, and sources removed from the manifest are deleted. | Network on first run (sources, embedding model); no key |
| `make ask QUESTION="..." [ARGS=...]` | Answers one question and prints the answer and numbered sources, then latency (retrieval and generation separately) and an estimated cost. An abstention prints `Abstained: ...` with the same latency and cost line. `ARGS="--retrieval-mode vector"` selects the retrieval mode (default `hybrid`, or `RETRIEVAL_MODE`). Errors (no index, no credentials) print `error: ...` and exit 1. | Key and network; an ingested index |
| `make ui` | Starts one Streamlit page. History is display only: every question is answered independently. A "Retrieval mode" selector (default `hybrid`, or `RETRIEVAL_MODE`) switches between vector and hybrid retrieval. Each answer shows latency and estimated cost and has a "Retrieved chunks" panel with scores (see [Retrieval modes](#retrieval-modes)). The "Eval results" tab shows the latest `make eval` record: one table with a column per retrieval mode (retrieval metrics with question counts, answer-level metrics, and judge scores labelled "approximate" with their denominators and judge cost) and a per-question table with misses marked. The generation and vector-store clients are reused across questions. | Key and network to ask; an ingested index |
| `make verify-corpus` | Lists entries with a recorded license, entries with unverified reuse terms, and rejected entries; exits non-zero unless 20–30 entries are valid. | Nothing (offline) |
| `make discover-corpus` | Proposes new candidates from Dan Luu's list. | Network |
| `make eval` | Validates the eval set, then runs **both retrieval modes** (`vector`, `hybrid`) over the same questions and prints them side by side: retrieval metrics (hit rate, MRR), then every question through the answer function one call at a time within the rate limits (abstention rate, false-abstention rate, latency, cost, failed calls) and the approximate judge scores. If both modes retrieve identical chunks in the same order for a question, its answer and judgement are reused (and count in both modes' cost and token totals). Writes `data/eval-latest.json` (a `modes` section per mode); exits 2 if the run is incomplete (budget reached or failed calls). `ARGS=--retrieval-only` skips generation and judging for both modes (no API key needed); `ARGS=--fresh` discards saved progress and starts over; `ARGS="--modes vector"` runs one mode; `ARGS=--validate-only` only validates. The committed records are listed under [Evaluation results](#evaluation-results). | Key and network for the full run; none with `--retrieval-only` or `--validate-only`; an ingested index except for `--validate-only` |
| `make test` | Runs pytest and strict mypy. Provider calls are mocked. | Nothing (offline) |
| `make hooks` | Makes git run `make test` before every push (once per clone). | Nothing |

## Configuration

Set variables in `.env` (copy [`.env.example`](.env.example)) or in the environment.

| Variable | Purpose | Default |
| --- | --- | --- |
| `OPENAI_API_KEY` | Generation provider key; with the default base URL this is a [Groq](https://console.groq.com/keys) key (required for `ask`, `ui`) | none |
| `OPENAI_BASE_URL` | OpenAI-compatible generation endpoint | `https://api.groq.com/openai/v1` |
| `OPENAI_GENERATION_MODEL` | Answer-generation model | `openai/gpt-oss-120b` |
| `OPENAI_MAX_RETRIES` | Retries for 429 and transient server errors (honours `Retry-After`) | `4` |
| `EVAL_REQUESTS_PER_MINUTE` | Eval pacing: requests in any one-minute window | `20` |
| `EVAL_TOKENS_PER_MINUTE` | Eval pacing: tokens in any one-minute window (reported usage, else characters ÷ 4) | `6000` |
| `EVAL_DAILY_TOKEN_BUDGET` | Eval stops cleanly and is marked incomplete at this many tokens per model per UTC day, counting earlier runs; rerun later | `150000` |
| `JUDGE_MODEL` | Judge model for the approximate correctness/faithfulness pass | `openai/gpt-oss-20b` |
| `JUDGE_INPUT_PRICE_PER_M` / `JUDGE_OUTPUT_PRICE_PER_M` | Judge prices, USD per million tokens (reported separately from answer cost) | `0.075` / `0.30` (default judge only) |
| `OPENAI_INPUT_PRICE_PER_M` | USD per million input tokens, used for the cost estimate | `0.15` (default model only) |
| `OPENAI_OUTPUT_PRICE_PER_M` | USD per million output tokens, used for the cost estimate | `0.60` (default model only) |
| `RETRIEVAL_MODE` | Default retrieval mode for `ask` and `ui`: `vector` or `hybrid` (`make eval` always runs both unless `--modes` is given) | `hybrid` |
| `EMBEDDING_MODEL` | Local [fastembed](https://github.com/qdrant/fastembed) embedding model | `BAAI/bge-small-en-v1.5` |

`make eval` saves progress to `data/eval-progress.json` after each completed
stage and resumes it on rerun when the run configuration (eval set, corpus and
index, models, prompts, prices, schema) is unchanged; otherwise it starts a new
run and keeps the old progress. `make eval ARGS=--fresh` discards saved progress.
It prints the maximum provider calls and estimated tokens and time up front.

Shared answers retain judgement reuse after an interrupted eval resumes. Saved
answers must match before a judgement is shared across modes; independently
generated answers are judged separately.

Embeddings run locally (the model is downloaded once on first use), so `ingest`
needs no API key.

The index records the embedding model it was built with. If you change
`EMBEDDING_MODEL`, querying fails with a message telling you to delete
`data/chroma/` and rerun `make ingest`.

Chunking and top-k are fixed: five chunks are returned; documents are split
into 1,000-character chunks with 200 characters of overlap. The retrieval mode
is the only swappable setting.

Cost is an estimate from the provider-reported token usage and the prices above,
not billing. The defaults are Groq's list price for `openai/gpt-oss-120b`
(verified 2026-11-30 at console.groq.com/docs/model/openai/gpt-oss-120b). With
any other model the defaults do not apply: set both prices or the cost shows
"unavailable". An abstention that skipped generation costs $0.

## Architecture

The diagram shows two flows and one boundary. Everything inside the "Local"
box stays on your machine: the corpus text, the embeddings and the index. Only
the question and the retrieved excerpts go to the generation provider (and
source pages are downloaded, never uploaded, during ingest). The CLI, the UI
and the eval are three callers of the same shared pipeline, so eval numbers
describe the code the app runs.

```mermaid
flowchart TB
  subgraph callers["Three callers"]
    CLI["CLI<br/>make ask"]
    UI["UI<br/>make ui"]
    EVAL["Eval<br/>make eval"]
  end

  subgraph local["Local: nothing here leaves your machine"]
    subgraph ingestFlow["Offline ingest flow: make ingest"]
      MANIFEST["Manifest<br/>corpus/manifest.json"] --> FETCH["Fetch and convert<br/>HTML to Markdown"]
      FETCH --> CACHE["Source cache<br/>data/cache/"]
      CACHE --> CHUNK["Chunks<br/>1,000 chars, 200 overlap"]
      CHUNK --> EMBED["Local embedding<br/>fastembed"]
      EMBED --> INDEX[("Index<br/>data/chroma/")]
    end

    subgraph questionFlow["Per-question flow"]
      PIPE["Shared pipeline<br/>answer_question"] --> QEMBED["Embed the question<br/>locally"]
      QEMBED --> RETRIEVE["Retrieve top 5 chunks<br/>in the chosen retrieval mode:<br/>vector or hybrid"]
      RESULT["Answer with Citations<br/>or Abstention"]
    end
  end

  subgraph remote["Remote: the only data sent out"]
    SOURCES["Publisher sites<br/>download only"]
    GENERATE["Generation provider<br/>Groq by default"]
  end

  CLI --> PIPE
  UI --> PIPE
  EVAL --> PIPE
  SOURCES -->|"postmortem pages"| FETCH
  INDEX -->|"chunks"| RETRIEVE
  RETRIEVE -->|"question and retrieved excerpts only"| GENERATE
  GENERATE -->|"answer text"| RESULT
  RESULT -->|"returned to the caller"| PIPE
```

### Data flow

1. **Ingest.** `make ingest` reads [`corpus/manifest.json`](corpus/manifest.json), downloads
   each source (`fetch_url` when set, otherwise `source_url`), converts HTML to
   Markdown, and caches the text in `data/cache/`.
2. **Index.** Postmortems are split into chunks, which are embedded **locally**
   (fastembed; corpus text never leaves the machine) and stored with their
   source metadata in the persistent local Chroma index (`data/chroma/`).
3. **Retrieve.** For a question, the shared pipeline
   ([`pipeline.answer_question`](src/incident_rag/pipeline.py), called by the
   CLI and the UI; the eval runs the same retrieval and answer functions) embeds the question locally and
   retrieves the top five chunks in the chosen retrieval mode, `vector` or
   `hybrid` (see [Retrieval modes](#retrieval-modes)).
4. **Generate.** It sends the **question plus the retrieved excerpts** to the
   **generation provider** (Groq by default). The prompt requires answers to use
   only the retrieved evidence, cite source numbers such as `[1]`, and reply
   `INSUFFICIENT_EVIDENCE` otherwise.
5. **Cite or abstain.** The returned citations are only the sources the answer
   cites; an answer that cites no retrieved source, or contains the abstention
   token, is treated as an abstention. No calibrated confidence threshold is
   claimed.

Cached source text and the vector index are local only and are never committed
(`data/cache/` and `data/chroma/` are gitignored).

### Retrieval modes

- `vector`: the five closest chunks by cosine similarity. A chunk's
  score is that similarity (higher is closer).
- `hybrid` (default): BM25 over the stored chunk text (lowercase word splitting, built in
  memory on first use and reused while chunk IDs, text and metadata are unchanged;
  refreshed from the stored snapshot after index changes, even at the same chunk count;
  no re-ingestion, no new store)
  and the vector query each return their top 20 chunks, which are merged by
  reciprocal rank fusion (`1 / (60 + rank)` summed over both rankings); the top
  five are returned. It helps keyword-heavy questions (error codes, product names).

**Hybrid scores are fused rank scores, not cosine similarities.** They are small
(at most about 0.033, for a chunk ranked first by both rankings) and only order
the chunks of one question; do not compare them with `vector` scores or across
questions. The UI labels them "Fused rank score". In both modes citation numbers
follow first retrieval and are shared by the prompt, CLI and UI.

`hybrid` is the default because it raised hit rate in the retrieval-only
comparison without lowering hit rate or MRR ([ADR 0003](docs/adr/0003-hybrid-default-retrieval-mode.md)).
Set `RETRIEVAL_MODE=vector` or pass `--retrieval-mode vector` for vector only.

## Screenshots

_Screenshots are added in ticket 05._

## Evaluation results

Every figure below is copied from a committed record, never from the git-ignored latest-results file, and a test (`tests/test_readme.py`) fails if a marked figure drifts from its record. Both records ran on the same [eval set](eval/eval_set.json): 35 <!-- fig:baseline eval_set.size --> questions, of which 15 <!-- fig:baseline metrics.category_counts.factual --> are factual, 10 <!-- fig:baseline metrics.category_counts.cross-document --> cross-document and 10 <!-- fig:baseline metrics.unanswerable --> unanswerable (so 25 <!-- fig:baseline metrics.answerable --> are answerable), SHA-256 prefix `e0525d2e`. The index holds 503 <!-- fig:baseline index.chunks --> chunks with the settings in the record (top-k 5).

**This is a small sample.** One question is worth 4 points of hit rate (1 in 25) and 10 points of cross-document hit rate (1 in 10). Read differences of one or two questions as suggestive, not established.

### Vector baseline

Source: [`eval/baselines/vector-baseline.json`](eval/baselines/vector-baseline.json), a complete answer-level run of `vector` retrieval (generation `openai/gpt-oss-120b`). Two decimals; cost in USD to four decimals; latency in seconds to two. Rounding is half-up on the record's decimal value, not Python's `round`.

Retrieval ([Hit rate and MRR](GLOSSARY.md), answerable questions only):

| Measure | Overall | Factual | Cross-document |
| --- | --- | --- | --- |
| Hit rate | 0.96 <!-- fig:baseline metrics.overall.hit_rate --> | 1.00 <!-- fig:baseline metrics.factual.hit_rate --> | 0.90 <!-- fig:baseline metrics.cross-document.hit_rate --> |
| MRR | 0.93 <!-- fig:baseline metrics.overall.mrr --> | 1.00 <!-- fig:baseline metrics.factual.mrr --> | 0.83 <!-- fig:baseline metrics.cross-document.mrr --> |
| Source coverage (share of expected sources retrieved) | not recorded | not recorded | 0.72 <!-- fig:baseline metrics.cross-document.source_coverage --> |

Answers (every question passed through the answer function once):

| Measure | Value |
| --- | --- |
| Abstention rate on unanswerable questions (higher is better) | 0.90 <!-- fig:baseline answers.metrics.unanswerable.abstention_rate -->: 9 <!-- fig:baseline answers.metrics.unanswerable.abstained --> of 10 <!-- fig:baseline answers.metrics.unanswerable.count --> |
| False-abstention rate on answerable questions (lower is better) | 0.12 <!-- fig:baseline answers.metrics.answerable.false_abstention_rate -->: 3 <!-- fig:baseline answers.metrics.answerable.abstained --> of 25 <!-- fig:baseline answers.metrics.answerable.count --> |
| Mean latency per answer | 1.21 <!-- fig:baseline answers.metrics.latency_seconds.mean -->s (maximum 2.23 <!-- fig:baseline answers.metrics.latency_seconds.max -->s) |
| Estimated generation cost, all 35 questions | $0.0139 <!-- fig:baseline answers.metrics.cost_usd.total --> |
| Failed calls | 0 <!-- fig:baseline answers.metrics.failed --> |

Abstention is the explicit "insufficient evidence" outcome; a false abstention is an abstention on a question the corpus can answer.

Judge scores (**approximate**: `openai/gpt-oss-20b` grades each non-abstained answer from 0 to 2, so treat them as a rough signal, not a measurement) are reported separately from the answer figures above:

| Judge measure | Value |
| --- | --- |
| Answers judged | 23 <!-- fig:baseline judge.metrics.judged --> |
| Mean correctness (0 to 2) | 1.57 <!-- fig:baseline judge.metrics.correctness_mean --> |
| Mean faithfulness (0 to 2) | 1.70 <!-- fig:baseline judge.metrics.faithfulness_mean --> |
| Estimated judge cost, billed on top of generation | $0.0052 <!-- fig:baseline judge.metrics.cost_usd.total --> |

### Vector versus hybrid

Source: [`eval/baselines/comparison-retrieval-only.json`](eval/baselines/comparison-retrieval-only.json), a complete **retrieval-only** run of both [retrieval modes](#retrieval-modes) (`ARGS=--retrieval-only`) on the same eval set and index. Three decimals, rounded half-up on the record's decimal value, so `0.9333…` is shown as `0.933`.

| Measure | `vector` | `hybrid` |
| --- | --- | --- |
| Hit rate | 0.960 <!-- fig:comparison modes.vector.metrics.overall.hit_rate --> | 1.000 <!-- fig:comparison modes.hybrid.metrics.overall.hit_rate --> |
| MRR | 0.933 <!-- fig:comparison modes.vector.metrics.overall.mrr --> | 0.933 <!-- fig:comparison modes.hybrid.metrics.overall.mrr --> |
| Cross-document hit rate | 0.900 <!-- fig:comparison modes.vector.metrics.cross-document.hit_rate --> | 1.000 <!-- fig:comparison modes.hybrid.metrics.cross-document.hit_rate --> |
| Cross-document source coverage | 0.717 <!-- fig:comparison modes.vector.metrics.cross-document.source_coverage --> | 0.833 <!-- fig:comparison modes.hybrid.metrics.cross-document.source_coverage --> |

### What was and was not measured

- **Retrieval only.** The comparison covers retrieval metrics; no answers were generated or judged for `hybrid`. Hybrid search's effect on answers, abstention, latency, cost and judge scores is **unmeasured**; only the vector baseline has answer-level and judge numbers.
- **Hybrid MRR varies by about 0.02 between runs.** The committed record shows 0.933, an earlier run 0.953. Hit rate 1.000 held in every run, so [ADR 0003](docs/adr/0003-hybrid-default-retrieval-mode.md) made `hybrid` the default on hit rate, not MRR.
- **One question carries the gain.** The single vector miss (x10) accounts for the whole hit-rate difference.
- **The gap is still open.** A complete two-mode answer-level and judge run is [Phase 2 ticket 11](.scratch/incident-rag-phase2/issues/11-complete-two-mode-api-eval.md), which stays open because it needs a real API-backed run on free-tier budget that has not been done. Until then the default rests on the retrieval-only evidence in [ADR 0003](docs/adr/0003-hybrid-default-retrieval-mode.md) and the [Phase 2 acceptance report](docs/evidence/phase2-acceptance.md) records the related criteria as partial. If hybrid answers turn out worse, that ADR is to be revisited.

## What failed

_Written in tickets 03/04._

## Tradeoffs

_Written in tickets 03/04._

## Scaling further

_Written in tickets 03/04._

## Corpus and licensing

[`corpus/manifest.json`](corpus/manifest.json) holds 26 reviewed English
postmortems, the count reported by `make verify-corpus` (6 with a recorded
license and 20 with unverified reuse terms). Six are Markdown postmortems from
[Chia-Network/post-mortem](https://github.com/Chia-Network/post-mortem)
(Apache-2.0, recorded in the license fields); the rest are HTML pages discovered
through [Dan Luu's list](https://github.com/danluu/post-mortems), converted to
Markdown.

**License is not an eligibility criterion** for this local prototype
([ADR 0001](docs/adr/0001-drop-license-eligibility-for-local-prototype.md)).
Reuse terms are recorded when known and are null otherwise; the list's URL is
provenance, not a license, and nothing here establishes reuse rights for the
unlicensed entries. **Keep the cache and index local: cached source text and the
vector index are never committed.**

Each entry records `title`, `company`, canonical `source_url`, `license`,
`license_url`, upstream `format` (`markdown` or `html`), `language` (`en`),
`reuse_policy_covers_text`, `retrieved_at`, the `content_sha256` of the
native or converted Markdown, optional `discovery_url`, and `fetch_url` when the
download location differs from the canonical URL (an archive snapshot or a raw
GitHub URL). Ingestion is enabled only when 20 to 30 entries are valid. If the cached or fetched text no longer matches
`content_sha256`, ingestion still indexes it and warns; delete that file in
`data/cache/` to refetch.

`make discover-corpus` visits incident categories round-robin with at most two
proposals per company, processes text in memory, and writes metadata to
`data/corpus-candidates.json`. It never edits the reviewed manifest; copy
entries into it only after reviewing them. Existing proposal files are not
overwritten:

```sh
uv run python -m incident_rag.discover --limit 24 --output data/corpus-candidates-next.json
```

## Manual smoke test

Last verified 2026-11-30; the Phase 1 walkthrough is kept as historical evidence in [`ui-walkthrough.png`](docs/evidence/ui-walkthrough.png), with the Phase 2 screenshots in [`docs/evidence/`](docs/evidence/phase2-acceptance.md). The steps and what they must show are in [verification and review](docs/agents/verification.md).

Automated tests mock all provider calls. With `OPENAI_API_KEY` (Groq key) set in `.env`:

1. `make ingest`, then run it again; the second run should report every
   document as unchanged.
2. `make ask QUESTION="<question the corpus answers>"` should print an answer
   with numbered sources.
3. `make ask QUESTION="What is the capital of France?"` should print
   `Abstained: ...`.
4. `make ui`, ask two unrelated questions, and confirm each answer is
   independent of the earlier one.
5. `make eval ARGS=--retrieval-only` prints both modes side by side; the
   "Eval results" tab shows the same rows.

## Project status and further reading

- **Phase 1 (MVP): done.** Ingestion, local index, cited answers and
  abstention, CLI and UI. Spec: [`.scratch/incident-rag-phase1/spec.md`](.scratch/incident-rag-phase1/spec.md).
- **Phase 2 (evaluation and hybrid retrieval): done, with one gap.** `make eval`,
  the committed baseline and comparison records, and hybrid retrieval as the
  default. The complete two-mode answer-level and judge run was not finished
  ([ticket 11](.scratch/incident-rag-phase2/issues/11-complete-two-mode-api-eval.md) stays open). Spec:
  [`.scratch/incident-rag-phase2/spec.md`](.scratch/incident-rag-phase2/spec.md);
  acceptance report: [`docs/evidence/phase2-acceptance.md`](docs/evidence/phase2-acceptance.md).
- **Phase 3 (stretch goals): not attempted.** Incremental indexing, PII handling,
  access controls and an audit log were optional and were never specified or built.
- **Phase 4 (this write-up): in progress.** The README rewrite, with no change to
  application behaviour. Spec: [`.scratch/incident-rag-phase4/spec.md`](.scratch/incident-rag-phase4/spec.md).

Further reading:

- [`GLOSSARY.md`](GLOSSARY.md): the domain vocabulary used here (Postmortem,
  Chunk, Index, Retrieval mode, Hybrid search, Citation, Abstention, Hit rate, MRR).
- [`docs/adr/`](docs/adr/): [0001 license is not eligibility](docs/adr/0001-drop-license-eligibility-for-local-prototype.md),
  [0002 local embeddings and Groq generation](docs/adr/0002-local-embeddings-and-groq-generation.md),
  [0003 hybrid as the default retrieval mode](docs/adr/0003-hybrid-default-retrieval-mode.md).
- [`prompt.md`](prompt.md) and [`docs/agents/`](docs/agents/) for the project's
  workflow and local documentation conventions, including
  [verification and review](docs/agents/verification.md). Where `prompt.md` and an
  approved spec differ (for example, the license rule), the spec is the source of truth.
