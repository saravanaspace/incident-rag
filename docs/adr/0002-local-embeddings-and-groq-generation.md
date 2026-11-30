# 0002: Local embeddings and Groq generation

**Status:** Accepted (2026-11-30)

## Context

The original brief used OpenAI `text-embedding-3-small` for embeddings and
`gpt-6-luna` for generation. Both need paid credentials, and embedding sent the
whole corpus to a provider.

## Decision

Embed locally with fastembed `BAAI/bge-small-en-v1.5`. Generate through the
OpenAI-compatible client against Groq (`openai/gpt-oss-120b`), with the endpoint
defaulting to `https://api.groq.com/openai/v1`. Model IDs and the endpoint stay
overridable through environment variables.

## Consequences

- Corpus text never leaves the machine; only each question and its retrieved
  excerpts go to the generation provider.
- The index records its embedding model; changing `EMBEDDING_MODEL` requires
  deleting `data/chroma/` and re-ingesting.
- The client's own default endpoint is OpenAI's, so the Groq default is set
  explicitly in the pipeline and covered by a test.
