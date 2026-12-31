# Incident RAG

Incident RAG is a local retrieval-augmented generation (RAG) app that answers
questions about public incident postmortems. It retrieves the most relevant
passages from a small reviewed corpus and asks a language model to answer using
only those passages, citing its sources or abstaining when the evidence is not
there. It is a local prototype, not a hosted service.

Example question: *How did the leap second affect Cloudflare's DNS?* The answer
cites the Cloudflare postmortem by number; a question the corpus cannot answer,
such as *What is the capital of France?*, gets an abstention instead.

**Access control (breaking default):** every question is asked *as a user*. Pass
`--user` (or set `INCIDENT_RAG_USER`); with no user nothing is accessible, so
`make ask` gives the cautious abstention without a provider call. This follows
from deny by default: a document is visible only to users listed in its manifest
`allowed_users`. A named user with no permitted sources, or a restricted best
match, gets a generic `Access denied.` message without revealing document
details.
The user selector is a simulation for testing, **not authentication**. Details:
[Shared-pipeline access control](#shared-pipeline-access-control).

## Contents

- [Quick start](#quick-start)
- [Commands](#commands)
- [Configuration](#configuration)
- [MCP server](#mcp-server)
- [Architecture](#architecture)
- [Operational logging and tracing](#operational-logging-and-tracing)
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

- git, `make` and [uv](https://docs.astral.sh/uv/). The project pins Python 3.11
  (`>=3.11,<3.12`); `uv sync` uses a matching interpreter or downloads one.
- A [Groq API key](https://console.groq.com/keys), needed only to ask questions
  (`make ask`, `make ui`) and for a full `make eval`.

From a fresh clone to a first answer:

```sh
uv sync --group dev
make test                        # offline: pytest + strict mypy; no API key, no provider calls
cp .env.example .env             # then put your Groq key in OPENAI_API_KEY in .env (gitignored)
make ingest                      # fetch, cache, chunk, embed and index the corpus; no API key
make ask QUESTION="How did the leap second affect Cloudflare's DNS?" ARGS="--user alice"
make ui                          # Streamlit page with answer, sources, retrieved chunks
```

`make test` and `make ingest` need no API key. The first `make ingest` needs
network access to download the sources and, once, the embedding model (about three
minutes in total). A warning that one source's text "no longer matches the manifest
content_sha256" is expected: the page changed upstream, it is still indexed, and the
[corpus notes](#corpus-and-licensing) explain how to refetch it. Put the
key only in `.env`, which is gitignored; never commit it. `make` loads `.env`
automatically. Run `make hooks` once per clone to run `make test` before every push.

## Commands

The last column says what a command needs beyond a checkout. "Key" is the Groq API key.

| Command | What it does | Needs |
| --- | --- | --- |
| `make ingest` | Fetches manifest sources into `data/cache/` (HTML is converted to Markdown), then indexes them in `data/chroma/`. Safe to rerun: unchanged sources are skipped without re-embedding, changed sources are replaced, and sources removed from the manifest are deleted. | Network on first run (sources, embedding model); no key |
| `make ask QUESTION="..." [ARGS=...]` | Answers one question as a user: `ARGS="--user alice"` or `INCIDENT_RAG_USER` (a simulation, not authentication; with no user nothing is accessible and the answer is the cautious abstention, with no generation call). A named user with no permitted sources or a restricted best match gets generic `Access denied.` without document details. Prints the answer and numbered sources, then latency (retrieval and generation separately) and an estimated cost. An abstention prints `Abstained: ...` with the same latency and cost line. `ARGS="--retrieval-mode vector"` selects the retrieval mode (default `hybrid`, or `RETRIEVAL_MODE`). Errors (no index, no credentials) print `error: ...` and exit 1. | Key and network; an ingested index |
| `make ui` | Starts one Streamlit page. History is display only: every question is answered independently. An "Act as user" selector (a simulation, not authentication; default `INCIDENT_RAG_USER` if listed, else no user, who sees nothing) controls which documents are visible, and switching user clears the display history. A named user with no permitted sources or a restricted best match sees generic `Access denied.` without document details. A "Retrieval mode" selector (default `hybrid`, or `RETRIEVAL_MODE`) switches between vector and hybrid retrieval. Each answer shows latency and estimated cost and has a "Retrieved chunks" panel with scores (see [Retrieval modes](#retrieval-modes)). The "Eval results" tab shows the latest `make eval` record: one table with a column per retrieval mode (retrieval metrics with question counts, answer-level metrics, and judge scores labelled "approximate" with their denominators and judge cost) and a per-question table with misses marked. The generation and vector-store clients are reused across questions. | Key and network to ask; an ingested index |
| `make mcp ARGS="--user alice"` | Starts a local stdio MCP server for one simulated User with three read-only tools: `list_postmortems`, `search_postmortems` and `ask_postmortems`. Listing and search need no key; ask spends generation tokens and needs `OPENAI_API_KEY`. No network listener. | `ask` spends tokens; list and search are free |
| `make verify-corpus` | Lists entries with a recorded license, entries with unverified reuse terms, and rejected entries; exits non-zero unless at least 20 entries are valid. | Nothing (offline) |
| `make discover-corpus` | Proposes new candidates from Dan Luu's list. | Network |
| `make eval` | Validates the eval set, then runs **both retrieval modes** (`vector`, `hybrid`) over the same questions and prints them side by side: retrieval metrics (hit rate, MRR), then every question through the answer function one call at a time within the rate limits (abstention rate, false-abstention rate, latency, cost, failed calls) and the approximate judge scores. If both modes retrieve identical chunks in the same order for a question, its answer and judgement are reused (and count in both modes' cost and token totals). Writes `data/eval-latest.json` (a `modes` section per mode); exits 2 if the run is incomplete (budget reached or failed calls). `ARGS=--retrieval-only` skips generation and judging for both modes (no API key needed); `ARGS=--fresh` discards saved progress and starts over; `ARGS=--no-cache` bypasses the [answer cache](#answer-cache) for that run (saved progress still resumes first, so combine it with `--fresh` to regenerate every answer; otherwise cached answers cost no tokens, never wait on pacing or the daily budget, are still judged, and are counted in the results with `answer_cache_enabled`); `ARGS="--modes vector"` runs one mode; `ARGS=--validate-only` only validates. A scoring run needs a user (`ARGS="--user alice"` or `INCIDENT_RAG_USER`); the user is recorded in the results and the run fingerprint. The committed records are listed under [Evaluation results](#evaluation-results). | Key and network for the full run; none with `--retrieval-only` or `--validate-only`; an ingested index except for `--validate-only` |
| `make clear-cache` | Deletes `data/answer-cache/` (the [answer cache](#answer-cache)) and nothing else: not the source-text cache, the index, telemetry or eval progress. | Nothing |
| `make test` | Runs pytest and strict mypy. Provider calls are mocked. | Nothing (offline) |
| `make hooks` | Makes git run `make test` before every push (once per clone). | Nothing |

## Configuration

Set variables in `.env` (copy [`.env.example`](.env.example)) or in the environment.

| Variable | Purpose | Default |
| --- | --- | --- |
| `OPENAI_API_KEY` | Generation provider key; with the default base URL this is a [Groq](https://console.groq.com/keys) key (required for `ask`, `ui`) | none |
| `OPENAI_BASE_URL` | OpenAI-compatible generation endpoint | `https://api.groq.com/openai/v1` |
| `OPENAI_GENERATION_MODEL` | Answer-generation model | `openai/gpt-oss-120b` |
| `ANSWER_CACHE` | `off` (also `0` or `false`, case-insensitive) disables reading and writing the [answer cache](#answer-cache); anything else or unset leaves it on | on |
| `OPENAI_MAX_RETRIES` | Retries for 429 and transient server errors (honours `Retry-After`) | `4` |
| `EVAL_REQUESTS_PER_MINUTE` | Eval pacing: requests in any one-minute window | `20` |
| `EVAL_TOKENS_PER_MINUTE` | Eval pacing: tokens in any one-minute window (reported usage, else characters ÷ 4) | `6000` |
| `EVAL_DAILY_TOKEN_BUDGET` | Eval stops cleanly and is marked incomplete at this many tokens per model per UTC day, counting earlier runs; rerun later | `150000` |
| `JUDGE_MODEL` | Judge model for the approximate correctness/faithfulness pass | `openai/gpt-oss-20b` |
| `JUDGE_INPUT_PRICE_PER_M` / `JUDGE_OUTPUT_PRICE_PER_M` | Judge prices, USD per million tokens (reported separately from answer cost) | `0.075` / `0.30` (default judge only) |
| `OPENAI_INPUT_PRICE_PER_M` | USD per million input tokens, used for the cost estimate | `0.15` (default model only) |
| `OPENAI_OUTPUT_PRICE_PER_M` | USD per million output tokens, used for the cost estimate | `0.60` (default model only) |
| `INCIDENT_RAG_USER` | Default User for `ask`, `eval`, the UI and MCP, matched exactly (case-sensitive); a simulation, not authentication. Unset or blank means no User: nothing is accessible, `ask` abstains, and `eval` scoring runs refuse to start | none |
| `RETRIEVAL_MODE` | Default retrieval mode for `ask`, `ui` and MCP startup: `vector` or `hybrid` (`make eval` always runs both unless `--modes` is given) | `hybrid` |
| `EMBEDDING_MODEL` | Local [fastembed](https://github.com/qdrant/fastembed) embedding model | `BAAI/bge-small-en-v1.5` |
| `INCIDENT_RAG_TELEMETRY_ENABLED` | Enables local application operational logs; accepts exactly lowercase `true` or `false`. `false` disables files, records, IDs and telemetry warnings and ignores the other telemetry settings | `true` |
| `INCIDENT_RAG_LOG_LEVEL` | Additional diagnostic threshold (`DEBUG`, `INFO`, `WARNING`, `ERROR`). Diagnostic events are `WARNING` records, so `ERROR` drops them; lifecycle and skip/reuse records remain at every threshold, failed finishes are `ERROR` records, and DEBUG adds only safe diagnostic stack locations and never captures payloads | `INFO` |
| `INCIDENT_RAG_LOG_DIR` | Directory for process-specific local JSON Lines streams | `data/telemetry/` |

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

### MCP server

The MCP server is a local stdio process launched by an **agent host**. Add this
configuration to the host, replacing the checkout path and choosing the
simulated User. The `make` invocation loads `.env` from the checkout; keep API
keys there, never in the host configuration:

```json
{
  "mcpServers": {
    "incident-rag": {
      "command": "make",
      "args": [
        "--no-print-directory",
        "-C",
        "/absolute/path/to/incident-rag",
        "mcp",
        "ARGS=--user alice"
      ]
    }
  }
}
```

Omit `ARGS=--user alice` to use `INCIDENT_RAG_USER`, or to run with no User if
that variable is unset or blank. The server fixes one simulated User for its
whole process; tool calls cannot switch Users. This is a permission simulation,
not authentication or a security boundary.

All three tools are read-only and take no `user` argument. Question and query
text must be non-blank and at most 2,000 characters; `retrieval_mode` is
`vector` or `hybrid` and defaults to `RETRIEVAL_MODE`, otherwise `hybrid`.
Every call is independent of earlier ones, and every result is also returned as
JSON text for hosts without structured-output support.

| Tool | What it returns | Cost |
| --- | --- | --- |
| `list_postmortems(filter?, limit?, offset?)` | The User's permitted Postmortems (title, company, source URL) sorted by company then title, with `total` and `returned`; `limit` is 1-100 (default 25). Reads only the Manifest. | Free; no key, Index or embedder |
| `search_postmortems(query, retrieval_mode?)` | Up to five excerpts in rank order, each with its text, score and numbered Citation, plus the mode used. Hybrid scores are reciprocal-rank-fusion rank scores; compare scores only within one result. No generation call. | Free; no generation key |
| `ask_postmortems(question, retrieval_mode?)` | A grounded, cited answer or an explicit Abstention (`abstained`), `cached`, the mode used, and the CLI's latency, token and estimated-cost figures. It returns no excerpt text. | Spends generation tokens; needs `OPENAI_API_KEY` |

The embedding model loads on the first search or ask, not at startup, so that
call is slower; the handshake stays fast. A repeated identical permitted
question is served from the [Answer cache](#answer-cache) (`cached: true`, $0)
unless `ANSWER_CACHE=off`. Because `ask` spends your provider budget, keep it
off any automatic-approval list in the host: the host's per-tool allow list is
the control, and a host that approves read-only tools without prompting will
approve `ask` too. Restricted best matches return only the generic
`Access denied.`; no User returns empty results or an Abstention without
embedding or generation. Failures are tool errors with fixed messages: an
unready Index or Manifest asks the operator to act, a missing key or provider
failure says answer generation is unavailable and that search still works, and
none includes a path, provider text or key fragment. Trace IDs go to stderr
only; stdout carries protocol messages only.

What leaves your machine: the excerpts and metadata the tools return go to the
agent host and whichever model provider that host uses
([ADR 0008](docs/adr/0008-agent-host-data-egress.md)). `ask` also sends your
question and the retrieved excerpts to the generation provider, as `make ask`
does. There is no full-text, export or resource tool, and the server opens no
network listener.

### Answer cache

After permitted retrieval, the pipeline looks up the exact generation request
(question, formatted evidence, model, endpoint and system prompt). A hit reuses the
stored provider response: no provider call, 0 tokens, `$0.000000` cost, and the
metrics line ends with `· Cached (no provider call)`. Retrieval and Access control
still run on every question, and the answer is validated again on a hit, so a cached
answer is never reused across Users with different permitted evidence or after a
corpus, prompt or model change. Model abstentions are cached; provider failures and
blank responses are not.

Entries are hash-named JSON files in `data/answer-cache/` (gitignored, created
owner-only where supported) holding the answer text and token usage, never the
question, User or API key. There is no expiry or size limit: `make clear-cache` empties
it, and `ANSWER_CACHE=off` bypasses it, which regression reruns and live smoke tests
should use to observe fresh generation. An unreadable or corrupt cache falls back to
generation with a sanitized warning in the trace. In a trace, a hit shows
`pipeline.generation` skipped with reason `cache_hit`.

### Shared-pipeline access control

`retrieve(question, mode="hybrid", user=None)` and
`answer_question(question, mode=None, user=None)` read
`corpus/manifest.json` on every call. Pass an exact, case-sensitive user name,
for example `answer_question("What restored service?", user="alice")`.
Only approved manifest sources listing that user in `allowed_users` are eligible;
changing access requires no re-ingestion. Missing, null or empty user lists deny
everyone. Rejected or unlisted sources cannot be retrieved.

Vector search filters source URLs before top-k. Hybrid search also derives its
keyword statistics and rankings solely from permitted chunks before fusion.
For a named user, a separate vector-distance-only probe detects when a denied
source is a stronger match than the best permitted source. That case, and a
named user with no permitted documents, raises a generic `Access denied.` error;
the probe does not return restricted document text or metadata, and generation
does not run. No user remains a cautious abstention without embedding or
generation. Unreadable/malformed manifests or malformed user lists raise
`AccessManifestError` rather than falling back to unrestricted retrieval.

User selection is a test simulation, not authentication or a production security
boundary. Local corpus files and the index are not protected from disk access.
The generic denial intentionally indicates that access is restricted, but never
identifies the document.

On the UI's Ask tab, **Act as user** lists the manifest's user names and
**(no user)**. It defaults to `INCIDENT_RAG_USER` if that exact name is listed,
otherwise to no user. Switching users clears all display-only history, including
answers, citations and retrieved chunks. Every question remains independent;
the selector only passes the chosen user to the shared pipeline.

Cost is an estimate from the provider-reported token usage and the prices above,
not billing. The defaults are Groq's list price for `openai/gpt-oss-120b`
(verified 2026-11-30 at console.groq.com/docs/model/openai/gpt-oss-120b). With
any other model the defaults do not apply: set both prices or the cost shows
"unavailable". An abstention that skipped generation costs $0.

## Architecture

The diagram shows the local processing flows and the data-egress boundary.
The corpus text, embeddings and Index stay on your machine. The
question and the retrieved excerpts go to the generation provider (and source
pages are downloaded, never uploaded, during ingest). `make eval` also sends
data out in its judge pass: for each non-abstained answer, the judge model (a
call to the same provider, see `JUDGE_MODEL`) receives the question, the
model's answer, the expected source URLs from the eval set and the retrieved
excerpts. With `ARGS=--retrieval-only` the eval sends nothing. The CLI, the UI,
the eval and MCP server are four callers of the shared pipeline. MCP listing
returns permitted metadata and search returns permitted excerpts to the agent
host, which may send them to its selected model provider; `ask` additionally
sends the question and excerpts to the generation provider. Only `ask` makes a
provider call.

```mermaid
flowchart TB
  subgraph callers["Four callers"]
    CLI["CLI<br/>make ask"]
    UI["UI<br/>make ui"]
    EVAL["Eval<br/>make eval"]
    MCP["MCP server<br/>make mcp (stdio)"]
  end

  subgraph local["Local: corpus and processing"]
    MANIFEST["Manifest<br/>corpus/manifest.json"]
    subgraph ingestFlow["Offline ingest flow: make ingest"]
      MANIFEST --> FETCH["Fetch and convert<br/>HTML to Markdown"]
      FETCH --> CACHE["Source cache<br/>data/cache/"]
      CACHE --> CHUNK["Chunks<br/>1,000 chars, 200 overlap"]
      CHUNK --> EMBED["Local embedding<br/>fastembed"]
      EMBED --> INDEX[("Index<br/>data/chroma/")]
    end

    subgraph questionFlow["Per-question flow"]
      PIPE["Shared pipeline<br/>answer_question / list_permitted_postmortems"] --> QEMBED["Embed the question<br/>locally"]
      QEMBED --> RETRIEVE["Retrieve top 5 chunks<br/>in the chosen retrieval mode:<br/>vector or hybrid"]
      RESULT["Answer with Citations<br/>or Abstention"]
    end
    LIST["List permitted metadata<br/>title, company, source URL"]
    MANIFEST --> LIST
  end

  subgraph remote["Remote: where data leaves your machine"]
    SOURCES["Publisher sites<br/>download only"]
    GENERATE["Generation provider<br/>Groq by default<br/>also called by the eval judge"]
    HOST["Agent host's selected<br/>model provider"]
  end

  CLI --> PIPE
  UI --> PIPE
  EVAL --> PIPE
  MCP --> PIPE
  PIPE --> LIST
  LIST -->|"permitted metadata"| HOST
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
   `INSUFFICIENT_EVIDENCE` otherwise. The eval's judge pass is a second remote
   call per non-abstained answer (question, answer, expected source URLs and
   retrieved excerpts); retrieval-only eval makes no remote call.
5. **Cite or abstain.** The returned citations are only the sources the answer
   cites; an answer that cites no retrieved source, or contains the abstention
   token, is treated as an abstention. No calibrated confidence threshold is
   claimed.

Cached source text and the vector index are local only and are never committed
(`data/cache/` and `data/chroma/` are gitignored).

### Retrieval modes

- `vector`: the five closest chunks by cosine similarity. A chunk's
  score is that similarity (higher is closer).
- `hybrid` (default): BM25 over chunk text and title/company metadata, plus the
  vector query, each return up to 20 chunks. Matching source metadata is ranked
  ahead of body-only keyword matches; the two rankings are merged by reciprocal
  rank fusion (`1 / (60 + rank)` summed across rankings), and the top five are
  returned. The in-memory indexes are reused while chunk IDs, text and metadata
  are unchanged and refreshed after index changes; no re-ingestion or new store
  is needed. It helps keyword-heavy questions, including searches by company or
  postmortem title.

**Hybrid scores are fused rank scores, not cosine similarities.** They are small
(at most about 0.033, for a chunk ranked first in both rankings) and only order
the chunks of one question; do not compare them with `vector` scores or across
questions. The UI labels them "Fused rank score". In both modes citation numbers
follow first retrieval and are shared by the prompt, CLI and UI.

`hybrid` is the default because it raised hit rate in the retrieval-only
comparison without lowering hit rate or MRR ([ADR 0003](docs/adr/0003-hybrid-default-retrieval-mode.md)).
Set `RETRIEVAL_MODE=vector` or pass `--retrieval-mode vector` for vector only.

## Operational logging and tracing

Issues 01–07 implement the shared recorder, CLI workflow roots, question
pipeline stages, Corpus verification, Candidate discovery, ingestion and
retrieval-only and answer-level evaluation. A question trace covers access/manifest validation,
Index opening, embedding, vector retrieval, distance-only denial
classification, hybrid keyword search and fusion, generation, and response
validation when those stages execute. Skipped work is identified by
fixed-reason events; standalone retrieval gets its own root without printing an
ID. Each submitted UI question retains its trace ID beside its outcome;
disabled telemetry shows no ID, while unavailable recording remains visible
and marks exposed traces potentially incomplete. Evaluation-results loading
distinguishes a missing file from an unreadable one without adding payloads to
telemetry. Corpus
verification records gate counts and fixed reason codes; discovery records
accepted/skipped counts and executed fetch, conversion and persistence stages.
Per-Candidate events use ephemeral ordinals and fixed skip reasons, never
document identifiers or source text; discovery still writes only unreviewed
Candidates and does not change the reviewed Manifest. Ingestion traces Corpus
validation, Index opening, per-document cache/fetch/conversion/chunking,
embedding batches and Index mutations. Its counts make unchanged reruns
visible: skipped embedding and write events appear without fabricated stages.
Ingestion events use ephemeral ordinals and exclude source metadata and
content.
Retrieval-only evaluation traces one run across each mode and question, using
per-run ordinals, fixed categories and the selected mode. Scores for denied
retrievals remain unchanged; answer and Judge work are marked not applicable,
not executed. Results persistence is traced, while questions, question IDs,
source metadata and User names remain excluded.
Answer-level evaluation extends the same run/mode/question structure with
executed answer, Judge, pacing-wait and progress/results persistence stages.
Saved progress and earlier-mode sharing appear as `operation.reused` events
with an `origin` of `saved_progress` or `earlier_mode`, never as provider
spans; budget stops appear as `budget_reached` skip events and a partial
outcome.
See the [ticket map](.scratch/incident-rag-observability/map.md) and
[approved spec](.scratch/incident-rag-observability/spec.md).

Telemetry is enabled by default and stays on the local machine. Each top-level
CLI workflow, including `make verify-corpus` and `make discover-corpus`, prints
one `Trace ID: ...` line to stderr after its root start record is written;
existing stdout and exit behavior are unchanged. Set
`INCIDENT_RAG_TELEMETRY_ENABLED=false` to turn recording off. Active settings
are read once per process; malformed values fail before the workflow starts.
If the validly configured sink cannot be opened or written, the app warns once,
continues the workflow, and stops attempting telemetry until restart. A trace ID
printed before a later sink failure may refer to an incomplete trace.

Each process writes UTF-8 JSON Lines to a uniquely named file under
`data/telemetry/` by default. Records are allowlisted and exclude questions,
answers, prompts, evidence, document and User identifiers, URLs, secrets,
provider bodies and raw exception text at every diagnostic level. This does not
sanitize independent output from third-party dependencies.

Streams are written synchronously, rotate at 5 MiB with four backups, and are
bounded to approximately 25 MiB plus one record per process. Individual
records are limited to 16 KiB. New telemetry directories/files use owner-only
permissions where supported; restrict access to any pre-existing or custom
directory yourself. Rotation is not a global disk quota: remove old process
streams manually when no longer needed. Synchronous writes can add local I/O
latency. Crashes, rotation and sink failures can leave incomplete traces, so
these diagnostics are best-effort and are not an audit log. Generation-stage
durations include SDK-owned retries; individual attempts are not recorded, and
telemetry does not change retry behavior.

`make ingest` prints its trace ID to stderr. Filter that trace to compare
`added_count`, `unchanged_count`, `removed_count`, `drifted_count` and
`added_chunk_count` across runs. Cache hits, unchanged documents and other
skipped work have fixed-reason events; telemetry never records per-document
identifiers, source text or embeddings. A second unchanged ingestion should
not contain embedding or Index-add spans for those documents.

`make eval ARGS=--retrieval-only` prints a run trace ID to stderr. Follow its
mode and question spans by ordinal and retrieval mode; ordinals align across
modes, and category is recorded without question text or question IDs. Denials
retain their existing zero-retrieval scoring treatment. No generation or Judge
call is made, and results persistence appears only when it executes.

Plain `make eval` also prints one trace ID. Each resumed invocation gets a
fresh trace with no link to earlier ones. On the root `evaluation.run` span,
`answer_count` and `judge_count` are calls newly executed, while
`answer_reuse_count`, `judge_reuse_count` and `retrieval_reuse_count` are
reused work; tokens and cost cover executed calls only, so saved or shared
results are never charged twice. Unknown usage or cost is `null` and makes that
total `null`. `failure_count` and `not_run_count` explain a partial outcome
(budget stop or failed calls), which matches exit status 2 and the results
file's `incomplete` status. Provider timing covers the whole application-level
call, including SDK retries, excluding the separate `evaluation.pacing_wait`.

For a readable view, `make traces` lists recent traces (newest first, with root,
outcome, duration and span count), `make trace` prints the latest one and
`make trace ID=<trace id>` prints a specific one as an indented tree of stages,
outcomes, durations, safe counts and skipped/reused events. It reads
`INCIDENT_RAG_LOG_DIR` (default `data/telemetry/`) including rotated backups,
shows only fields already in the allowlisted records, and starts no telemetry
of its own:

```text
ui.question  success  1.53s  retrieval_mode=hybrid user_present=True
└ pipeline.answer  success  1.53s  ...
  ├ pipeline.retrieval  success  106ms  retrieval_mode=hybrid
  │ ├ pipeline.embedding  success  32ms  batch_size=1
  │ ├ · skipped pipeline.denial_classification (not_applicable)
  │ └ pipeline.fusion  success  0ms  candidate_count=32
  └ pipeline.generation  success  1.42s  generation_tokens=2044
```

To inspect the raw records instead, filter the JSONL streams by its ID: the `Trace ID:` line
that a CLI workflow prints to stderr, or the one shown under an answer in
`make ui`. Each process writes its own file, so search the whole directory
(`data/telemetry/` by default):

```sh
TRACE_ID=<trace id>
grep -h "$TRACE_ID" data/telemetry/*.jsonl                                    # raw records
jq -c --arg id "$TRACE_ID" 'select(.trace_id == $id)' data/telemetry/*.jsonl  # if jq is installed
```

Without `jq`, print each finished stage's outcome, duration and attributes:

```sh
uv run python - "$TRACE_ID" <<'EOF'
import glob, json, sys
for path in sorted(glob.glob("data/telemetry/*.jsonl")):
    for line in open(path, encoding="utf-8"):
        r = json.loads(line)
        if r.get("trace_id") == sys.argv[1] and r["event"] != "operation.started":
            print(r["event"], r["operation"], r.get("outcome", ""), r.get("duration_ms", ""), r.get("attributes", {}))
EOF
```

To try this from the UI, run `make ui`, pick a user under "Act as user", ask a
question and use the Trace ID shown beneath the answer. A question trace should
show access validation, index open, embedding, retrieval, generation and
response validation, with fixed-reason skip events for stages that did not run.
With `INCIDENT_RAG_TELEMETRY_ENABLED=false` no ID is shown.

The shared pipeline remains the agreed behavior seam, with offline tests using
the existing workflow boundaries. All seven tickets are implemented, plus the
terminal trace reader of ticket 08; see
[verification and review](docs/agents/verification.md#observability-acceptance).

## Screenshots

![Ask tab answering an RRDNS leap-second question in hybrid mode, with a numbered source, latency and estimated cost, and the Retrieved chunks panel showing a fused rank score](docs/evidence/phase4-ask-answer.png)

_A grounded answer with a numbered source, latency, estimated cost and the expanded Retrieved chunks panel (hybrid mode, "Fused rank score"), with the retrieval mode selector above; captured 2026-11-30._

![Ask tab showing an off-topic question answered with the cautious abstention wording, plus latency and estimated cost](docs/evidence/phase4-ask-abstention.png)

_An off-topic question abstains in the cautious wording and still reports latency and estimated cost; captured 2026-11-30._

![Eval results tab with the vector and hybrid retrieval metrics side by side and a per-question table](docs/evidence/phase4-eval-results.png)

_The Eval results tab showing the retrieval-only comparison of vector and hybrid modes over the 35-question eval set; captured 2026-11-30. It shows a local run, so its hybrid MRR (0.953) differs from the committed record (0.933) by the run-to-run variance described under [What was and was not measured](#what-was-and-was-not-measured). The 0.953 is from that local run only; it is not in a committed record, and the screenshot has no answer-level or judge rows because it was retrieval-only._

## Evaluation results

Every figure below is copied from a committed record, never from the git-ignored latest-results file, and a test (`tests/test_readme.py`) fails if a marked figure drifts from its record. The historical records ran on the same [original eval set](eval/eval_set_original_35.json): 35 <!-- fig:baseline eval_set.size --> questions, of which 15 <!-- fig:baseline metrics.category_counts.factual --> are factual, 10 <!-- fig:baseline metrics.category_counts.cross-document --> cross-document and 10 <!-- fig:baseline metrics.unanswerable --> unanswerable (so 25 <!-- fig:baseline metrics.answerable --> are answerable), SHA-256 prefix `e0525d2e`. The index held 503 <!-- fig:baseline index.chunks --> chunks with the settings in those records (top-k 5).

These committed results are historical and use the original 26-document corpus.
The current default [eval set](eval/eval_set.json) has 50 questions (27 factual,
14 cross-document, 9 unanswerable); four questions previously marked
unanswerable are now factual because their sources were ingested.

### Expanded-corpus retrieval-only record

[`eval/baselines/corpus-expanded-retrieval-only.json`](eval/baselines/corpus-expanded-retrieval-only.json)
records `make eval ARGS="--retrieval-only --user alice"` on the expanded
184-document Chroma index (3,239 <!-- fig:expanded index.chunks --> chunks). The run measures retrieval only, not
answer quality, abstention, latency, or generation cost.

| Measure | Vector | Hybrid |
| --- | --- | --- |
| Hit rate | 0.902 <!-- fig:expanded modes.vector.metrics.overall.hit_rate --> | 0.927 <!-- fig:expanded modes.hybrid.metrics.overall.hit_rate --> |
| MRR | 0.801 <!-- fig:expanded modes.vector.metrics.overall.mrr --> | 0.878 <!-- fig:expanded modes.hybrid.metrics.overall.mrr --> |
| Factual hit rate | 1.000 <!-- fig:expanded modes.vector.metrics.factual.hit_rate --> | 1.000 <!-- fig:expanded modes.hybrid.metrics.factual.hit_rate --> |
| Cross-document hit rate | 0.714 <!-- fig:expanded modes.vector.metrics.cross-document.hit_rate --> | 0.786 <!-- fig:expanded modes.hybrid.metrics.cross-document.hit_rate --> |
| Cross-document source coverage | 0.488 <!-- fig:expanded modes.vector.metrics.cross-document.source_coverage --> | 0.619 <!-- fig:expanded modes.hybrid.metrics.cross-document.source_coverage --> |

**These are small samples.** The historical results have 25 answerable and 10
cross-document questions; the expanded set has 41 answerable and 14
cross-document questions. Treat differences of only a few hits as suggestive,
not established.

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
- **Hybrid MRR varies by about 0.02 between runs.** The committed record shows 0.933 <!-- fig:comparison modes.hybrid.metrics.overall.mrr -->; a separate local run gave 0.953, which is not a committed record and has no file to check it against. Hit rate 1.000 held in every run, so [ADR 0003](docs/adr/0003-hybrid-default-retrieval-mode.md) made `hybrid` the default on hit rate, not MRR.
- **One question carries the gain.** The single vector miss (x10) accounts for the whole hit-rate difference.
- **The gap is still open.** A complete two-mode answer-level and judge run is [Phase 2 ticket 11](.scratch/incident-rag-phase2/issues/11-complete-two-mode-api-eval.md), which stays open because it needs a real API-backed run on free-tier budget that has not been done. Until then the default rests on the retrieval-only evidence in [ADR 0003](docs/adr/0003-hybrid-default-retrieval-mode.md) and the [Phase 2 acceptance report](docs/evidence/phase2-acceptance.md) records the related criteria as partial. If hybrid answers turn out worse, that ADR is to be revisited.

## What failed

Real problems from this project's history, each with what was done and what
remains.

- **Free-tier token limits stopped the complete two-mode eval.** Each answer
  call carries five chunks, so the free tier's tokens-per-minute and daily
  limits, not request counts, were the binding constraint. Done: `make eval`
  paces calls, stops cleanly at a daily token budget, resumes saved progress and
  reuses answers for identical retrievals. Remains: the answer-level and judge
  run for both modes was never finished, so the default mode was chosen on
  retrieval-only results and its answer-level effect is unverified.
  Evidence: [Phase 2 acceptance report](docs/evidence/phase2-acceptance.md),
  [ADR 0003](docs/adr/0003-hybrid-default-retrieval-mode.md) and
  [open ticket 11](.scratch/incident-rag-phase2/issues/11-complete-two-mode-api-eval.md).
- **Chroma's approximate candidates made hybrid MRR vary between processes.**
  Vector candidates beyond roughly the top six differ per process for the same
  query, so hybrid MRR moves by about ±0.02 between runs. Done: the default was
  decided on hit rate, which held in every run, and the variance is documented.
  Remains: it is not pinned down, so small MRR differences should not be read as
  real. Evidence: [ADR 0003](docs/adr/0003-hybrid-default-retrieval-mode.md).
- **The model emitted citation markers that were not `[n]`.** It wrote forms
  like `【1†…】`, which the parser did not read, so valid answers counted as
  abstentions and the first baseline attempt was discarded. Done: the parser
  accepts that form and the prompt requires plain square brackets. Remains: any
  other marker style is read as "cites nothing" and becomes an abstention.
  Evidence: [vector baseline ticket](.scratch/incident-rag-phase2/issues/07-run-and-commit-vector-only-baseline.md).
- **False abstentions on answerable questions.** In the vector baseline a few
  answerable questions (f07, f14 and x02) got an abstention. Remains: the
  repository records no per-question diagnosis and chunking and top-k were not
  tuned. Hybrid's effect on false abstentions was never measured, because that
  needs the unfinished answer-level run. Evidence: [vector baseline record](eval/baselines/vector-baseline.json).
- **Unanswerable questions still retrieve plausible chunks.** Retrieval always
  returns the top five chunks, so an out-of-corpus question gets nearby
  postmortems. Abstention relies on the prompt and the citation check. Most
  unanswerable questions abstained, but one (u01) was answered, which counts as
  incorrect. Remains: there is no relevance cutoff or calibrated threshold.
  Evidence: [vector baseline ticket](.scratch/incident-rag-phase2/issues/07-run-and-commit-vector-only-baseline.md)
  and [record](eval/baselines/vector-baseline.json).

### Company/title queries missed metadata-only matches

- **Issue:** The index stored company and title as chunk metadata, but hybrid
  keyword retrieval searched only chunk text. A query using a company/title
  absent from the postmortem body could miss the source and abstain. Separately,
  no-user mode intentionally returns no evidence, so check the active user too.
- **Improvement:** Hybrid keyword retrieval now considers title/company metadata
  before body-only keyword matches, while still filtering to the active user's
  permitted sources. No re-ingestion is needed.
- **Lesson learned:** Storing metadata is not enough; retrieval must search the
  fields users ask about. Test exact metadata-only queries through the shared
  pipeline and distinguish access-policy abstentions from retrieval misses.
- **Evidence:** [investigation and regression test](.scratch/incident-rag-metadata-retrieval/issues/01-search-source-metadata.md).

## Tradeoffs

| Choice | Gained | Given up | Where decided |
| --- | --- | --- | --- |
| Local embeddings (fastembed `bge-small-en-v1.5`) over a hosted embedding API | No key or cost for ingest; corpus text never leaves the machine | A one-time model download; no comparison with a hosted model; changing the model means deleting the index and re-ingesting | [ADR 0002](docs/adr/0002-local-embeddings-and-groq-generation.md) |
| Groq free tier (`openai/gpt-oss-120b`) over a paid model | Nothing to pay; an OpenAI-compatible endpoint, with model and URL overridable | Tight token limits that stretch a full eval over days and left it unfinished; no paid model was compared | [ADR 0002](docs/adr/0002-local-embeddings-and-groq-generation.md), [acceptance report](docs/evidence/phase2-acceptance.md) |
| Fixed chunking (1,000 characters, 200 overlap) and top five over tuning | One documented setting, so eval numbers describe one configuration | Any gain from other sizes or a different top-k; retrieval mode is the only setting that varies | [Phase 1 spec](.scratch/incident-rag-phase1/spec.md) |
| BM25 built in memory over a search service | No new dependency, store or re-ingestion; built from the stored chunks | Rebuilt per process and only simple lowercase word splitting; performance has not been benchmarked at the expanded corpus size | [Hybrid ticket](.scratch/incident-rag-phase2/issues/08-hybrid-retrieval-and-two-mode-eval.md) |
| Local Chroma index over a managed vector store | Nothing to host; the index stays on the machine, as [ADR 0001](docs/adr/0001-drop-license-eligibility-for-local-prototype.md) requires | Sharing, concurrent use and access control; approximate candidates that vary between processes | [Phase 1 spec](.scratch/incident-rag-phase1/spec.md) |
| Abstention by prompt and citation over a calibrated threshold | No labelled calibration data needed; abstains on `INSUFFICIENT_EVIDENCE` or when nothing is cited | A confidence score; some false abstentions and one answered unanswerable question | [Phase 1 spec](.scratch/incident-rag-phase1/spec.md), [baseline ticket](.scratch/incident-rag-phase2/issues/07-run-and-commit-vector-only-baseline.md) |

## Scaling further

**None of the scaling options are built.** Operational logging and tracing have
partial implementation; the other items are sketches beyond a local prototype,
not commitments.
The remaining Phase 3 stretch goals (incremental indexing,
PII handling and an audit log) were not attempted; they are the
natural next steps (see [Project status](#project-status-and-further-reading)).

- **Corpus scaling** (not tested): the gate has no upper limit; very large corpora may stress local storage and in-memory hybrid retrieval.
- **Incremental indexing** (not built): `make ingest` skips unchanged sources, but there is no streaming or scheduled update.
- **A real search backend** (not built): replace the in-memory BM25 and local Chroma index with a service.
- **Reranking and query rewriting** (not built): retrieval is one pass, with no second-stage ranking or rewritten queries.
- **Access control and PII handling** (not built): every document is visible to every question and nothing is redacted.
- **Caching and rate limits** (not built): no answer cache; only the eval is paced.
- **Operational logging and tracing** (partially implemented): local,
  payload-free question, corpus, discovery, ingestion and retrieval-only and
  answer-level evaluation traces. See the
  [approved scope](#operational-logging-and-tracing). Metrics servers, hosted
  dashboards and audit logging remain out of scope.
- **Eval at scale** (not built): the current 50-question eval set runs on demand, and the *Judge* is approximate.

## Corpus and licensing

[`corpus/manifest.json`](corpus/manifest.json) holds 184 <!-- fig:corpus approved --> reviewed English
postmortems, the count reported by `make verify-corpus` (6 <!-- fig:corpus licensed --> with a recorded
license and 178 <!-- fig:corpus unverified --> with unverified reuse terms). 6 <!-- fig:corpus markdown --> are Markdown postmortems from
[Chia-Network/post-mortem](https://github.com/Chia-Network/post-mortem)
(Apache-2.0, recorded in the license fields); the other 178 <!-- fig:corpus html --> are HTML pages discovered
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
GitHub URL). Ingestion is enabled when at least 20 entries are valid, with no
upper limit. The expanded corpus policy is recorded in
[ADR 0006](docs/adr/0006-expand-corpus-to-all-list-candidates.md). If the cached or fetched text no longer matches
`content_sha256`, ingestion still indexes it and warns; delete that file in
`data/cache/` to refetch.

`make discover-corpus` visits incident categories round-robin and proposes all
usable, distinct sources by default. It skips known non-postmortems (Wikipedia
articles, reviewed status dashboards, an RFC, bug reports) and pages declared
non-English. It processes text in memory and writes
metadata to `data/corpus-candidates.json`. It never edits the reviewed
manifest; copy entries into it only after reviewing them. Use `--limit N` to
cap proposals. Existing proposal files are not overwritten:

```sh
uv run python -m incident_rag.discover --limit 24 --output data/corpus-candidates-next.json
```

## Manual smoke test

Last verified 2026-11-30; the Phase 1 walkthrough is kept as historical evidence in [`ui-walkthrough.png`](docs/evidence/ui-walkthrough.png), with the Phase 2 screenshots in [`docs/evidence/`](docs/evidence/phase2-acceptance.md). The steps and what they must show are in [verification and review](docs/agents/verification.md).

Automated tests mock all provider calls. With `OPENAI_API_KEY` (Groq key) set in `.env`:

1. `make ingest`, then run it again; the second run should report every
   document as unchanged.
2. `make ask QUESTION="<question the corpus answers>" ARGS="--user alice"` should print an answer
   with numbered sources.
3. `make ask QUESTION="What is the capital of France?" ARGS="--user alice"` should print
   `Abstained: ...`.
4. `make ui`, ask two unrelated questions, and confirm each answer is
   independent of the earlier one.
5. `make eval ARGS="--retrieval-only --user alice"` prints both modes side by side; the
   "Eval results" tab shows the same rows.
6. Access control: ask one question as three users (see
   [verification](docs/agents/verification.md#access-control-smoke-check)).
7. MCP: connect a host using the configuration above and, as alice, bob and
   with no User, call `list_postmortems`, `search_postmortems` in both modes
   and `ask_postmortems` with the access-control question (see
   [verification](docs/agents/verification.md#mcp-smoke-check)). Verify a tool
   call cannot override the configured User.

## Project status and further reading

- **Phase 1 (MVP): done.** Ingestion, local index, cited answers and
  abstention, CLI and UI. Spec: [`.scratch/incident-rag-phase1/spec.md`](.scratch/incident-rag-phase1/spec.md).
- **Phase 2 (evaluation and hybrid retrieval): done, with one gap.** `make eval`,
  the committed baseline and comparison records, and hybrid retrieval as the
  default. The complete two-mode answer-level and judge run was not finished
  ([ticket 11](.scratch/incident-rag-phase2/issues/11-complete-two-mode-api-eval.md) stays open). Spec:
  [`.scratch/incident-rag-phase2/spec.md`](.scratch/incident-rag-phase2/spec.md);
  acceptance report: [`docs/evidence/phase2-acceptance.md`](docs/evidence/phase2-acceptance.md).
- **Phase 3 (stretch goals): per-document access control implemented; acceptance
  partial.** Access control (Phase 3a) is built and its criteria are reported in
  [`docs/evidence/phase3-access-control-acceptance.md`](docs/evidence/phase3-access-control-acceptance.md);
  the live-provider check did not pass (provider key returned 401), so the UI was verified
  with real local retrieval and a local mock generator. Spec:
  [`.scratch/incident-rag-phase3-access-control/spec.md`](.scratch/incident-rag-phase3-access-control/spec.md).
  Incremental indexing, PII handling and an audit log were not specified or built.
- **Phase 4 (this write-up): implemented, pending review.** The README rewrite, with no change to
  application behaviour; acceptance report: [`docs/evidence/phase4-acceptance.md`](docs/evidence/phase4-acceptance.md). Spec: [`.scratch/incident-rag-phase4/spec.md`](.scratch/incident-rag-phase4/spec.md).
- **Operational logging and tracing: implemented.** Issues 01–07 provide the
  payload-free recorder, question traces, UI associations, corpus/discovery/
  ingestion and retrieval-only and answer-level evaluation, tracked by the
  [implementation tickets](.scratch/incident-rag-observability/map.md).
  This does not implement the audit log deferred by Phase 3.

Further reading:

- [`GLOSSARY.md`](GLOSSARY.md): the domain vocabulary used here (Postmortem,
  Chunk, Index, Retrieval mode, Hybrid search, Citation, Abstention, False
  abstention, Hit rate, MRR, Judge).
- [`docs/adr/`](docs/adr/): [0001 license is not eligibility](docs/adr/0001-drop-license-eligibility-for-local-prototype.md),
  [0002 local embeddings and Groq generation](docs/adr/0002-local-embeddings-and-groq-generation.md),
  [0003 hybrid as the default retrieval mode](docs/adr/0003-hybrid-default-retrieval-mode.md),
  [0007 refresh evals for the expanded corpus](docs/adr/0007-refresh-eval-for-expanded-corpus.md).
- [`prompt.md`](prompt.md) and [`docs/agents/`](docs/agents/) for the project's
  workflow and local documentation conventions, including
  [verification and review](docs/agents/verification.md). Where `prompt.md` and an
  approved spec differ (for example, the license rule), the spec is the source of truth.
