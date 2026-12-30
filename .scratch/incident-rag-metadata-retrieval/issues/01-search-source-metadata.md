# 01: Search postmortem source metadata

**What to build:** Make hybrid keyword retrieval find sources by their indexed
title/company metadata, while preserving the existing access filter and vector
mode. Spec: [spec.md](../spec.md).

**Status:** resolved

- [x] Hybrid retrieval can return a source matched through company/title
  metadata even when the name is absent from its body text.
- [x] Metadata candidates pass through the permitted-source view before
  ranking; vector-only and no-user behavior are unchanged.
- [x] A regression test covers metadata-only matching and top-k fusion.
- [x] README, glossary and retrieval spec describe the behavior.

## Investigation findings

The local index already contained the source records and their title/company
metadata. The failure was in retrieval: BM25 considered chunk body text only,
so company/title terms absent from that text could not help retrieval. Even
when body matches existed, they could occupy the fixed top-k after hybrid
fusion. A separate no-user path also returns no evidence by design; it is an
access-policy outcome, not an ingestion failure.

## Answer

Hybrid BM25 now searches chunk text and source metadata. Metadata matches are
prioritized within the keyword candidate ranking before it is fused with the
vector ranking; metadata candidates are drawn from the already-filtered
permitted-source view. The default local hybrid query now returns a matching
source for permitted users without re-ingestion, while vector-only retrieval
and no-user abstention retain their prior behavior.

Verification: the regression test failed before the fix and passed afterward.
`make test` passed with 363 tests and strict mypy across 28 source files. A
direct local retrieval check confirmed the exact symptom was corrected for
both permitted demo users; the no-user query still returned no chunks.
