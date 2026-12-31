# Glossary

Domain vocabulary for Incident RAG. Use these terms in issues, code, and tests.

**Postmortem** — A public, English-language write-up of one incident, from one company.

**Manifest** — The reviewed list of postmortems in `corpus/manifest.json`. Entries
join it only by explicit review; discovery never edits it.

**User** — The exact, case-sensitive name asking a question in the access-control
simulation; it is not an authenticated identity. The UI's *Act as user* selector
switches this simulated User and clears display-only history.

**MCP server** — The local stdio process that exposes the shared pipeline to an
Agent host as read-only tools.

**Agent host** — The application that launches an MCP server and lets a model
call its tools.

**Access control** — Per-postmortem permission for named Users to see its evidence,
citations and supported answers. No User means cautious abstention; an explicit
User with no permission or a restricted best match gets generic `Access denied.`
without document details.

**Corpus gate** — The check that enables ingestion only when at least 20 manifest
entries are valid; there is no upper limit.

**Licensed** — A manifest entry with a recorded `license` and `license_url`.

**Unverified reuse terms** — A manifest entry whose license fields are null. It is
still eligible: license is informational, not an eligibility criterion
([ADR 0001](docs/adr/0001-drop-license-eligibility-for-local-prototype.md)).

**Candidate** — An unreviewed postmortem proposed by discovery, written to a
separate file.

**Chunk** — A fixed-size, overlapping slice of a postmortem's Markdown, indexed
with its source metadata.

**Index** — The persistent local Chroma collection of chunks. It records the
embedding model it was built with.

**Retrieved chunk** — A chunk returned for a question, with its retrieval score.

**Eval set** — The committed, reviewed list of questions with known expected source
postmortems (`eval/eval_set.json`), in three categories: factual, cross-document and
unanswerable.

**Hit rate** — The share of answerable eval questions whose retrieved chunks include
at least one expected source postmortem.

**MRR** — Mean reciprocal rank: the mean of 1 / (rank of the first expected source
among the distinct retrieved sources), counting 0 for a miss.

**Retrieval mode** — How chunks are retrieved: `vector` (cosine similarity) or `hybrid`
(the default, [ADR 0003](docs/adr/0003-hybrid-default-retrieval-mode.md)). The only swappable retrieval setting; chunking, chunk size,
overlap and top-k are fixed.

**Hybrid search** — Retrieval that merges a BM25 ranking over chunk text and
source title/company metadata with the vector ranking by reciprocal rank
fusion. Its chunk score is a fused rank score, not a cosine similarity.

**Baseline** — The committed vector-only eval record
(`eval/baselines/vector-baseline.json`, 35 questions) that hybrid search is compared
against. The two-mode retrieval-only comparison is
`eval/baselines/comparison-retrieval-only.json`.

**Citation** — A numbered reference (title, company, source URL) to a source
postmortem, numbered by first retrieval and shared by the evidence prompt, CLI, and UI.

**Abstention** — The explicit outcome when retrieved evidence does not support an
answer (the model replies `INSUFFICIENT_EVIDENCE`, or cites nothing). It is never
presented as a successful answer.

**False abstention** — An Abstention on an answerable eval question. The answer-level
eval reports its rate over answerable questions.

**Answer cache** — The local store of successful generation responses in
`data/answer-cache/`, keyed by the exact generation request (question, formatted
evidence, model, endpoint and system prompt). It is consulted after permitted retrieval,
so Access control always runs first. A reused response is a cache hit (never a
provider call) and a new generation is a cache miss.

**Judge** — The approximate LLM pass (`JUDGE_MODEL`) that scores each non-abstained
answer once for correctness and faithfulness, 0 to 2. Its scores are labelled
approximate and never decide the default Retrieval mode.

**Independent question** — Each question is answered only from retrieved evidence;
earlier questions and answers, including displayed UI history, are never context.
