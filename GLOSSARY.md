# Glossary

Domain vocabulary for Incident RAG. Use these terms in issues, code, and tests.

**Postmortem** — A public, English-language write-up of one incident, from one company.

**Manifest** — The reviewed list of postmortems in `corpus/manifest.json`. Entries
join it only by explicit review; discovery never edits it.

**Corpus gate** — The check that enables ingestion only when 20 to 30 manifest
entries are valid.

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

**Citation** — A numbered reference (title, company, source URL) to a source
postmortem, numbered by first retrieval and shared by the evidence prompt, CLI, and UI.

**Abstention** — The explicit outcome when retrieved evidence does not support an
answer (the model replies `INSUFFICIENT_EVIDENCE`, or cites nothing). It is never
presented as a successful answer.

**Independent question** — Each question is answered only from retrieved evidence;
earlier questions and answers, including displayed UI history, are never context.
