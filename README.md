# Incident RAG

A starter-friendly retrieval-augmented generation (RAG) app for exploring
public incident postmortems. It is a local prototype. The approved Phase 1
specification and acceptance criteria are in
[`.scratch/incident-rag-phase1/spec.md`](.scratch/incident-rag-phase1/spec.md).

## Quick start

The project targets Python 3.11 and uses [uv](https://docs.astral.sh/uv/):

```sh
uv sync --group dev
cp .env.example .env            # then put your Groq API key in .env (gitignored)
make ingest                      # fetch, cache, chunk, embed and index the corpus
make ask QUESTION="How did Cloudflare's leap second incident happen?"
make ask QUESTION="..." ARGS="--retrieval-mode vector"   # hybrid (BM25 + vector) is the default
make ui                          # Streamlit page with answer, sources, retrieved chunks
make test                        # offline: pytest + strict mypy
make hooks                       # once per clone: run `make test` before every push
```

`make test` needs no API credentials and makes no network requests.
`make verify-corpus` validates the manifest and prints the corpus counts.

| Command | What it does |
| --- | --- |
| `make ingest` | Fetches manifest sources into `data/cache/` (HTML is converted to Markdown), then indexes them in `data/chroma/`. Safe to rerun: unchanged sources are skipped without re-embedding, changed sources are replaced, and sources removed from the manifest are deleted. |
| `make ask QUESTION="..." [ARGS=...]` | Answers one question and prints the answer and numbered sources, then latency (retrieval and generation separately) and an estimated cost. An abstention prints `Abstained: ...` with the same latency and cost line. `ARGS="--retrieval-mode vector"` selects the retrieval mode (default `hybrid`, or `RETRIEVAL_MODE`). Errors (no index, no credentials) print `error: ...` and exit 1. |
| `make ui` | Starts one Streamlit page. History is display only: every question is answered independently. A "Retrieval mode" selector (default `hybrid`, or `RETRIEVAL_MODE`) switches between vector and hybrid retrieval. Each answer shows latency and estimated cost and has a "Retrieved chunks" panel with scores (see [Retrieval modes](#retrieval-modes)). The "Eval results" tab shows the latest `make eval` record: one table with a column per retrieval mode (retrieval metrics with question counts, answer-level metrics, and judge scores labelled "approximate" with their denominators and judge cost) and a per-question table with misses marked. The generation and vector-store clients are reused across questions. |
| `make verify-corpus` | Lists entries with a recorded license, entries with unverified reuse terms, and rejected entries; exits non-zero unless 20–30 entries are valid. |
| `make discover-corpus` | Proposes new candidates from Dan Luu's list (needs network). |
| `make eval` | Validates the eval set, then runs **both retrieval modes** (`vector`, `hybrid`) over the same questions and prints them side by side: retrieval metrics (hit rate, MRR), then every question through the answer function one call at a time within the rate limits (abstention rate, false-abstention rate, latency, cost, failed calls) and the approximate judge scores. If both modes retrieve identical chunks in the same order for a question, its answer and judgement are reused (and count in both modes' cost and token totals). Writes `data/eval-latest.json` (a `modes` section per mode); exits 2 if the run is incomplete (budget reached or failed calls). `ARGS=--retrieval-only` skips generation and judging for both modes (no API key needed); `ARGS=--fresh` discards saved progress and starts over; `ARGS="--modes vector"` runs one mode; `ARGS=--validate-only` only validates. The committed records are listed under [Evaluation results](#evaluation-results). |

## Configuration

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

`make` loads `.env` automatically. Embeddings run locally (the model is
downloaded once on first use), so `ingest` needs no API key.

The index records the embedding model it was built with. If you change
`EMBEDDING_MODEL`, querying fails with a message telling you to delete
`data/chroma/` and rerun `make ingest`.

Chunking and top-k are fixed: five chunks are returned; documents are split
into 1,000-character chunks with 200 characters of overlap. The retrieval mode
is the only swappable setting.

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

### Evaluation results

All results rest on the 35-question eval set (`eval/eval_set.json`, sha256
`e0525d2e…`; 25 answerable: 15 factual and 10 cross-document, plus 10
unanswerable). That is a small sample.

- **Baseline** (`eval/baselines/vector-baseline.json`): complete vector-only,
  answer-level and judge run. Hit rate 0.96, MRR 0.93; cross-document 0.90 / 0.83;
  9 of 10 unanswerable questions abstained, 3 of 25 answerable ones abstained falsely.
- **Comparison** (`eval/baselines/comparison-retrieval-only.json`): complete
  retrieval-only, both modes, same set. Hit rate 0.960 → 1.000 (vector → hybrid);
  MRR 0.933 → 0.933 (hybrid varies by about ±0.02 between runs because Chroma's
  approximate vector candidates differ per process); cross-document hit rate
  0.90 → 1.00, source coverage 0.717 → 0.833.

A complete two-mode answer-level and judge run was not finished (free-tier daily
token budget), so hybrid's effect on answers is not yet measured. Judge scores
are approximate and never decide the default. See
[`docs/evidence/phase2-acceptance.md`](docs/evidence/phase2-acceptance.md).

## Data flow

1. `make ingest` reads [`corpus/manifest.json`](corpus/manifest.json), downloads
   each source (`fetch_url` when set, otherwise `source_url`), converts HTML to
   Markdown, and caches the text in `data/cache/`.
2. Chunks are embedded **locally** (fastembed; corpus text never leaves the
   machine) and stored with their
   source metadata in a persistent local Chroma index (`data/chroma/`).
3. For a question, the shared pipeline
   ([`pipeline.answer_question`](src/incident_rag/pipeline.py), used by both the
   CLI and the UI) embeds the question locally, retrieves the top chunks, and sends the
   **question plus the retrieved excerpts** to the **generation provider** (Groq by default).
4. The prompt requires answers to use only the retrieved evidence, cite source
   numbers such as `[1]`, and reply `INSUFFICIENT_EVIDENCE` otherwise. The
   returned citations are only the sources the answer cites; an answer that
   cites no retrieved source, or contains the abstention token, is treated as
   an abstention. No calibrated confidence threshold is claimed.

Cached source text and the vector index are local only and are never committed
(`data/cache/` and `data/chroma/` are gitignored).

## Corpus

[`corpus/manifest.json`](corpus/manifest.json) holds 26 reviewed English
postmortems from 16 publishers: 6 Markdown postmortems from
[Chia-Network/post-mortem](https://github.com/Chia-Network/post-mortem)
(Apache-2.0, recorded in the license fields) and 20 HTML pages discovered
through [Dan Luu's list](https://github.com/danluu/post-mortems), converted to
Markdown.

**License is not an eligibility criterion** for this local prototype. Reuse
terms are recorded when known and are null otherwise; the list's URL is
provenance, not a license, and nothing here establishes reuse rights for the
unlicensed entries. Keep the cache and index local.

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

Last verified 2026-11-30; see [`ui-walkthrough.png`](docs/evidence/ui-walkthrough.png) and the Phase 2 screenshots in [`docs/evidence/`](docs/evidence/phase2-acceptance.md).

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

## Project direction

The project direction and workflow are described in [`prompt.md`](prompt.md),
with local documentation conventions in [`docs/agents/`](docs/agents/)
(including [verification and review](docs/agents/verification.md)). Where
`prompt.md` and the approved spec differ (for example, the license rule), the
spec is the source of truth.

Implementation is planned in phases: the MVP (Phase 1), then retrieval
evaluation with one measured improvement (Phase 2: `make eval` and hybrid
retrieval; spec in
[`.scratch/incident-rag-phase2/spec.md`](.scratch/incident-rag-phase2/spec.md)),
followed by optional stretch goals.

Cost is an estimate from the provider-reported token usage and the prices above,
not billing. The defaults are Groq's list price for `openai/gpt-oss-120b`
(verified 2026-11-30 at console.groq.com/docs/model/openai/gpt-oss-120b). With
any other model the defaults do not apply: set both prices or the cost shows
"unavailable". An abstention that skipped generation costs $0.
